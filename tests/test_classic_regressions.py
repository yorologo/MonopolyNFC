"""Regresiones clásicas comprobadas: liquidez, cartas, NFC y quiebras."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.db import init_database, connect, check_database
from monopoly_nfc.engine import create_game, execute, get_game, GameError, _game, _event, _transfer
from monopoly_nfc.nfc import prepare, verify


class ClassicRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="monopoly-v4-regression-")
        self.addCleanup(self.temp.cleanup)
        self.instance=Path(self.temp.name)/"instance"
        init_database(self.instance)
        self.seq=0
        self.game=None
        self.tokens=[]

    def key(self):
        self.seq+=1
        return f"regression-key-{self.seq:013d}"

    def register_card(self,kind="PLAYER",position=None):
        card=prepare(kind,self.key(),
                     "DEMO_US_CLASSIC" if kind=="PROPERTY" else None,
                     position,self.instance)
        verify(card["tag_id"],card["payload"],self.instance)
        return card

    def start(self,players=2,cards=False):
        if cards:
            self.tokens=[self.register_card() for i in range(players)]
        self.game=create_game("DEMO_US_CLASSIC",self.key(),self.instance,
                              require_player_cards=cards)
        icons=["🚗","🎩","🐈","🚢","🐕","🧵"]
        for i in range(players):
            data={"name":f"Jugador{i+1}","icon":icons[i]}
            if cards:data["nfc_token"]=self.tokens[i]["payload"]
            self.act("JOIN",**data)
        self.act("START")
        return self.game

    def act(self,action,**payload):
        self.game=execute(self.game["id"],action,payload,self.key(),
                          self.game["state_version"],self.instance)
        return self.game

    def reject(self,code,action,**payload):
        old=self.game["state_version"]
        with self.assertRaises(GameError) as raised:
            self.act(action,**payload)
        self.assertEqual(raised.exception.code,code)
        self.assertEqual(get_game(self.game["id"],self.instance)["state_version"],old)

    def fixture_spend(self,pid,retain):
        conn=connect(self.instance)
        try:
            conn.execute("BEGIN IMMEDIATE")
            g=_game(conn,self.game["id"])
            funds=conn.execute("SELECT balance FROM accounts WHERE game_id=? AND player_id=?",
                               (g["id"],pid)).fetchone()["balance"]
            amount=funds-retain
            if amount>0:
                ev=_event(conn,g,"FIXTURE_SPEND",pid,{"amount":amount})
                _transfer(conn,g,ev,pid,None,amount,"fixture:"+ev,self.key())
            conn.commit()
        finally:
            conn.close()
        self.game=get_game(self.game["id"],self.instance)

    def fixture_owner(self,position,owner):
        conn=connect(self.instance)
        try:
            conn.execute("UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=?",
                         (owner,self.game["id"],position))
        finally:conn.close()
        self.game=get_game(self.game["id"],self.instance)

    def fixture_position(self,position,idx=0):
        conn=connect(self.instance)
        try:
            conn.execute("UPDATE game_players SET position=? WHERE id=?",
                         (position,self.game["players"][idx]["id"]))
        finally:conn.close()
        self.game=get_game(self.game["id"],self.instance)

    def test_high_bid_rejected_before_settlement(self):
        g=self.start()
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("OPEN_AUCTION")
        self.reject("INSUFFICIENT_FUNDS","BID",
                    player_id=g["players"][0]["id"],amount=999_999_999)
        self.act("BID",player_id=g["players"][1]["id"],amount=100)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][1]["balance"],1400)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==3)["owner_id"],
                         g["players"][1]["id"])

    def test_bid_invalidated_if_cash_spent_after_offer(self):
        g=self.start()
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("OPEN_AUCTION")
        self.act("BID",player_id=g["players"][1]["id"],amount=60)
        self.act("BID",player_id=g["players"][0]["id"],amount=120)
        self.fixture_spend(g["players"][0]["id"],20)
        self.act("CLOSE_AUCTION")  # invalida líder, NO liquida al segundo sin otra autorización
        self.assertEqual(self.game["auctions"][0]["winning_player_id"],g["players"][1]["id"])
        self.assertEqual(self.game["auctions"][0]["winning_amount"],60)
        self.assertEqual(self.game["pending"]["kind"],"AUCTION")
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][1]["balance"],1440)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==3)["owner_id"],
                         g["players"][1]["id"])

    def test_rent_expires_before_same_players_extra_roll(self):
        g=self.start()
        self.fixture_owner(12,g["players"][1]["id"])
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE")
        self.assertEqual(len(self.game["claims"]),1)
        cid=self.game["claims"][0]["id"]
        self.act("END_TURN")
        self.act("ROLL",die_a=1,die_b=1)
        self.assertEqual(len(self.game["claims"]),0)
        self.reject("RENT_CLAIM_EXPIRED","CLAIM_RENT",claim_id=cid,
                    player_id=g["players"][1]["id"])

    def test_chance_unowned_utility_is_purchase_decision(self):
        self.start()
        self.act("ROLL",die_a=3,die_b=4)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CH-04")
        self.act("CONFIRM_MOVE")
        self.assertEqual(self.game["pending"]["kind"],"PURCHASE_DECISION")
        self.assertEqual(self.game["pending"]["position"],12)

    def test_single_held_jail_card_cannot_duplicate_and_returns_to_its_deck(self):
        self.start()
        self.act("ROLL",die_a=1,die_b=1)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CC-05")
        conn=connect(self.instance,readonly=True)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM game_held_jail_cards").fetchone()[0],1)
        finally:conn.close()
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.fixture_position(0)
        conn=connect(self.instance)
        conn.execute("""UPDATE games SET turn_state='AWAITING_ROLL',extra_roll=0,
                       consecutive_doubles=0 WHERE id=?""",(self.game["id"],))
        conn.close()
        self.act("ROLL",die_a=1,die_b=1)
        self.act("CONFIRM_MOVE")
        self.reject("CARD_ALREADY_HELD","CHOOSE_CARD",card_id="CC-05")
        conn=connect(self.instance)
        conn.execute("UPDATE game_players SET in_jail=1 WHERE id=?",
                     (self.game["players"][0]["id"],))
        conn.execute("UPDATE games SET pending_json=NULL,turn_state='AWAITING_ROLL' WHERE id=?",
                     (self.game["id"],))
        conn.close()
        self.act("JAIL_CARD")
        self.assertEqual(self.game["players"][0]["held_jail_cards"],0)
        self.assertIn("CC-05",self.game["physical_actions"][0]["instruction"])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.assertEqual(check_database(self.instance)["schema_version"],4)

    def test_bank_bankruptcy_cancels_mortgage_and_finishes(self):
        g=self.start()
        self.fixture_owner(3,g["players"][0]["id"])
        self.act("MORTGAGE",position=3)
        self.fixture_spend(g["players"][0]["id"],20)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("BANKRUPTCY",player_id=g["players"][0]["id"],confirmation="QUIEBRA")
        prop=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertIsNone(prop["owner_id"])
        self.assertFalse(prop["mortgaged"])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"FINISHED")
        self.assertEqual(self.game["players"][1]["status"],"ACTIVE")

    def test_player_creditor_inherited_mortgage_pays_interest_and_gets_cards(self):
        g=self.start()
        debtor=g["players"][0]["id"];creditor=g["players"][1]["id"]
        self.fixture_owner(3,debtor)
        self.act("MORTGAGE",position=3)
        self.fixture_spend(debtor,0)
        # El jugador 1 aterriza en Electric Company del 2 (renta reclamada).
        self.fixture_owner(12,creditor)
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE")
        claim=self.game["claims"][0]
        self.act("CLAIM_RENT",claim_id=claim["id"],player_id=creditor)
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        initial_creditor=self.game["players"][1]["balance"]
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA")
        title=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertEqual(title["owner_id"],creditor)
        self.assertEqual(title["mortgaged"],1)
        # Baltic mortgage $30: 10% = $3 inmediatamente al banco.
        self.assertEqual(self.game["players"][1]["balance"],initial_creditor-3)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"FINISHED")

    def test_nfc_actor_and_property_both_required_for_purchase(self):
        title=self.register_card("PROPERTY",position=3)
        g=self.start(cards=True)
        self.act("ROLL",die_a=1,die_b=2)
        self.reject("NFC_CARD_REQUIRED","CONFIRM_MOVE")
        self.reject("NFC_CARD_MISMATCH","CONFIRM_MOVE",nfc_token=self.tokens[1]["payload"])
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_REQUIRED","BUY")
        self.reject("NFC_PROPERTY_REQUIRED","BUY",nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_MISMATCH","BUY",nfc_token=self.tokens[1]["payload"],
                    nfc_property_token=title["payload"])
        self.act("BUY",nfc_token=self.tokens[0]["payload"],
                 nfc_property_token=title["payload"])
        self.assertEqual(self.game["players"][0]["balance"],1440)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==3)["owner_id"],
                         self.game["players"][0]["id"])

    def test_nfc_trade_requires_both_player_cards_and_property_card(self):
        title=self.register_card("PROPERTY",position=3)
        g=self.start(cards=True)
        self.fixture_owner(3,g["players"][0]["id"])
        original=[p["balance"] for p in self.game["players"]]
        trade={"position":3,"buyer_id":g["players"][1]["id"],"amount":100,
               "seller_accepted":True,"buyer_accepted":True}
        self.reject("NFC_CARD_REQUIRED","TRADE",**trade)
        self.reject("NFC_CARD_REQUIRED","TRADE",**trade,
                    nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_PROPERTY_REQUIRED","TRADE",**trade,
                    nfc_token=self.tokens[0]["payload"],
                    buyer_nfc_token=self.tokens[1]["payload"])
        self.act("TRADE",**trade,nfc_token=self.tokens[0]["payload"],
                 buyer_nfc_token=self.tokens[1]["payload"],
                 nfc_property_token=title["payload"])
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [original[0]+100,original[1]-100])


    def test_interest_on_inherited_mortgage_opens_second_debt_if_creditor_poor(self):
        g=self.start()
        debtor=g["players"][0]["id"];creditor=g["players"][1]["id"]
        self.fixture_owner(3,debtor)
        self.act("MORTGAGE",position=3)
        self.fixture_spend(debtor,0)
        self.fixture_spend(creditor,0)
        self.fixture_owner(12,creditor)
        self.fixture_owner(24,creditor)  # reserva legal para hipotecar
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE")
        claim=self.game["claims"][0]
        self.act("CLAIM_RENT",claim_id=claim["id"],player_id=creditor)
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA")
        interest=self.game["debts"]
        self.assertEqual(len(interest),1)
        self.assertEqual(interest[0]["debtor_id"],creditor)
        self.assertEqual(interest[0]["amount"],3)
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("MORTGAGE",position=24)
        self.act("PAY_DEBT",debt_id=interest[0]["id"])
        self.assertEqual(self.game["debts"],[])
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"FINISHED")

    def test_bank_auction_queue_with_three_players_after_bankruptcy(self):
        g=self.start(players=3)
        self.fixture_owner(3,g["players"][0]["id"])
        self.act("MORTGAGE",position=3)
        self.fixture_spend(g["players"][0]["id"],0)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("BANKRUPTCY",player_id=g["players"][0]["id"],confirmation="QUIEBRA")
        self.assertEqual(self.game["pending"]["kind"],"BANK_AUCTION_QUEUE")
        p=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertIsNone(p["owner_id"])
        self.assertFalse(p["mortgaged"])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("NEXT_BANK_AUCTION")
        self.act("BID",player_id=g["players"][1]["id"],amount=35)
        self.act("CLOSE_AUCTION")
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("END_TURN")
        self.assertEqual(self.game["turn_order"],1)
        self.assertEqual(self.game["status"],"ACTIVE")
        self.assertEqual(next(p for p in self.game["properties"]
                              if p["position"]==3)["owner_id"],g["players"][1]["id"])

    def test_nfc_claim_rent_requires_creditor_and_debtor_cards(self):
        g=self.start(cards=True)
        self.fixture_owner(12,g["players"][1]["id"])
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        claim=self.game["claims"][0]
        data={"claim_id":claim["id"],"player_id":g["players"][1]["id"]}
        self.reject("NFC_CARD_REQUIRED","CLAIM_RENT",**data)
        self.reject("NFC_CARD_REQUIRED","CLAIM_RENT",**data,
                    nfc_token=self.tokens[1]["payload"])
        self.act("CLAIM_RENT",**data,nfc_token=self.tokens[1]["payload"],
                 debtor_nfc_token=self.tokens[0]["payload"])
        self.assertEqual(self.game["players"][0]["balance"],1452)
        self.assertEqual(self.game["players"][1]["balance"],1548)

    def test_nfc_collect_each_card_requires_each_payer_card(self):
        g=self.start(players=3,cards=True)
        self.act("ROLL",die_a=1,die_b=1)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_REQUIRED","CHOOSE_CARD",card_id="CC-09",
                    nfc_token=self.tokens[0]["payload"])
        self.act("CHOOSE_CARD",card_id="CC-09",nfc_token=self.tokens[0]["payload"],
                 other_player_tokens={
                     g["players"][1]["id"]:self.tokens[1]["payload"],
                     g["players"][2]["id"]:self.tokens[2]["payload"]})
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [1520,1490,1490])

    def test_nfc_bankruptcy_requires_creditor_and_title_tags(self):
        deed=self.register_card("PROPERTY",position=3)
        g=self.start(cards=True)
        debtor=g["players"][0]["id"];creditor=g["players"][1]["id"]
        self.fixture_owner(3,debtor)
        self.act("MORTGAGE",position=3,nfc_token=self.tokens[0]["payload"],
                 nfc_property_token=deed["payload"])
        self.fixture_spend(debtor,0)
        self.fixture_owner(12,creditor)
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        claim=self.game["claims"][0]
        self.act("CLAIM_RENT",claim_id=claim["id"],player_id=creditor,
                 nfc_token=self.tokens[1]["payload"],
                 debtor_nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_REQUIRED","BANKRUPTCY",player_id=debtor,
                    confirmation="QUIEBRA")
        self.reject("NFC_CARD_REQUIRED","BANKRUPTCY",player_id=debtor,
                    confirmation="QUIEBRA",nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_PROPERTY_REQUIRED","BANKRUPTCY",player_id=debtor,
                    confirmation="QUIEBRA",nfc_token=self.tokens[0]["payload"],
                    creditor_nfc_token=self.tokens[1]["payload"])
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA",
                 nfc_token=self.tokens[0]["payload"],
                 creditor_nfc_token=self.tokens[1]["payload"],
                 property_nfc_tokens={"3":deed["payload"]})
        title=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertEqual(title["owner_id"],creditor)
        self.assertTrue(title["mortgaged"])



    def test_nfc_liquidate_group_requires_every_linked_property_tag(self):
        tag1=self.register_card("PROPERTY",position=1)
        tag3=self.register_card("PROPERTY",position=3)
        g=self.start(cards=True)
        self.fixture_owner(1,g["players"][0]["id"])
        self.fixture_owner(3,g["players"][0]["id"])
        db=connect(self.instance)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""UPDATE game_properties SET level=1
                WHERE game_id=? AND position IN (1,3)""",(g["id"],))
            db.execute("UPDATE games SET houses_bank=30 WHERE id=?",(g["id"],))
            db.commit()
        finally:db.close()
        self.game=get_game(g["id"],self.instance)
        self.reject("NFC_PROPERTY_REQUIRED","LIQUIDATE_GROUP",position=3,
                    nfc_token=self.tokens[0]["payload"],
                    nfc_property_token=tag3["payload"])
        self.act("LIQUIDATE_GROUP",position=3,
                 nfc_token=self.tokens[0]["payload"],
                 nfc_property_token=tag3["payload"],
                 property_nfc_tokens={"1":tag1["payload"]})
        self.assertEqual(self.game["bank"]["houses"],32)
        self.assertTrue(all(p["level"]==0 for p in self.game["properties"]
                            if p["position"] in (1,3)))

    def test_nfc_pay_debt_requires_both_debtor_and_creditor_cards(self):
        g=self.start(cards=True)
        self.fixture_owner(12,g["players"][1]["id"])
        self.fixture_owner(24,g["players"][0]["id"])
        self.fixture_spend(g["players"][0]["id"],0)
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        claim=self.game["claims"][0]
        self.act("CLAIM_RENT",claim_id=claim["id"],player_id=g["players"][1]["id"],
                 nfc_token=self.tokens[1]["payload"],
                 debtor_nfc_token=self.tokens[0]["payload"])
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        self.act("MORTGAGE",position=24,nfc_token=self.tokens[0]["payload"])
        debt=self.game["debts"][0]
        self.reject("NFC_CARD_REQUIRED","PAY_DEBT",debt_id=debt["id"],
                    nfc_token=self.tokens[0]["payload"])
        self.act("PAY_DEBT",debt_id=debt["id"],
                 nfc_token=self.tokens[0]["payload"],
                 creditor_nfc_token=self.tokens[1]["payload"])
        self.assertEqual(self.game["debts"],[])

    def test_nfc_bankruptcy_creditor_card_required_for_unmortgaged_title(self):
        g=self.start(cards=True)
        debtor=g["players"][0]["id"]
        creditor=g["players"][1]["id"]
        self.fixture_owner(3,debtor)
        self.fixture_owner(12,creditor)
        self.fixture_spend(debtor,0)
        self.act("ROLL",die_a=6,die_b=6)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        claim=self.game["claims"][0]
        self.act("CLAIM_RENT",claim_id=claim["id"],player_id=creditor,
                 nfc_token=self.tokens[1]["payload"],
                 debtor_nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_REQUIRED","BANKRUPTCY",player_id=debtor,
                    confirmation="QUIEBRA",nfc_token=self.tokens[0]["payload"])
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA",
                 nfc_token=self.tokens[0]["payload"],
                 creditor_nfc_token=self.tokens[1]["payload"])
        self.assertEqual(next(p["owner_id"] for p in self.game["properties"]
                              if p["position"]==3),creditor)



    def test_bankruptcy_two_creditors_fails_closed_with_no_state_changes(self):
        g=self.start(players=3)
        debtor=g["players"][0]["id"]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        self.act("ROLL",die_a=3,die_b=4)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CH-11")
        self.assertEqual(len(self.game["debts"]),2)
        self.assertEqual(len({d["creditor_id"] for d in self.game["debts"]}),2)
        previous_owner=next(p["owner_id"] for p in self.game["properties"] if p["position"]==3)
        self.reject("MULTIPLE_CREDITORS_UNRESOLVED","BANKRUPTCY",
                    player_id=debtor,confirmation="QUIEBRA")
        self.assertEqual(next(p["owner_id"] for p in self.game["properties"]
                              if p["position"]==3),previous_owner)
        self.assertEqual(len(self.game["debts"]),2)
        self.assertTrue(all(d["status"]=="OPEN" for d in self.game["debts"]))

    def test_mortgaged_trade_charges_immediate_interest_to_bank(self):
        g=self.start()
        seller=g["players"][0]["id"];buyer=g["players"][1]["id"]
        self.fixture_owner(3,seller)
        self.act("MORTGAGE",position=3)
        initial=[p["balance"] for p in self.game["players"]]
        self.act("TRADE",position=3,buyer_id=buyer,amount=100,
                 seller_accepted=True,buyer_accepted=True)
        prop=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertEqual(prop["owner_id"],buyer)
        self.assertTrue(prop["mortgaged"])
        # Baltic: $30 mortgage, $3 interest; $100 paid to seller.
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [initial[0]+100,initial[1]-103])
        self.assertEqual(self.game["debts"],[])

    def test_mortgaged_trade_optional_lift_and_cash_free_transfer(self):
        g=self.start()
        seller=g["players"][0]["id"];buyer=g["players"][1]["id"]
        self.fixture_owner(3,seller)
        self.act("MORTGAGE",position=3)
        initial=[p["balance"] for p in self.game["players"]]
        self.act("TRADE",position=3,buyer_id=buyer,amount=0,
                 unmortgage_on_transfer=True,
                 seller_accepted=True,buyer_accepted=True)
        prop=next(p for p in self.game["properties"] if p["position"]==3)
        self.assertEqual(prop["owner_id"],buyer)
        self.assertFalse(prop["mortgaged"])
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [initial[0],initial[1]-33])

    def test_mortgaged_trade_insufficient_fee_rolls_back(self):
        g=self.start()
        seller=g["players"][0]["id"];buyer=g["players"][1]["id"]
        self.fixture_owner(3,seller)
        self.act("MORTGAGE",position=3)
        self.fixture_spend(buyer,100)
        self.reject("INSUFFICIENT_FUNDS","TRADE",position=3,buyer_id=buyer,
                    amount=98,seller_accepted=True,buyer_accepted=True)
        self.assertEqual(next(p["owner_id"] for p in self.game["properties"]
                              if p["position"]==3),seller)



    def shortage_fixture(self):
        # 31 casas: marrón 2+2, rosa/naranja/rojo 3 en cada una
        # de sus nueve propiedades. Azul claro libre y completo de P2.
        g=self.game
        first=g["players"][0]["id"]; second=g["players"][1]["id"]
        db=connect(self.instance)
        try:
            db.execute("BEGIN IMMEDIATE")
            for pos in (1,3):
                db.execute("""UPDATE game_properties SET owner_id=?,level=2
                    WHERE game_id=? AND position=?""",(first,g["id"],pos))
            for pos in (11,13,14,16,18,19,21,23,24):
                db.execute("""UPDATE game_properties SET owner_id=?,level=3
                    WHERE game_id=? AND position=?""",(first,g["id"],pos))
            for pos in (6,8,9):
                db.execute("""UPDATE game_properties SET owner_id=?
                    WHERE game_id=? AND position=?""",(second,g["id"],pos))
            db.execute("UPDATE games SET houses_bank=1 WHERE id=?",(g["id"],))
            db.commit()
        finally:db.close()
        self.game=get_game(g["id"],self.instance)
        self.assertEqual(self.game["bank"]["houses"],1)
        return first,second

    def test_last_house_competition_auction_uses_winners_street(self):
        self.start(players=3)
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        self.assertEqual(self.game["pending"]["kind"],"BUILDING_SHORTAGE")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.reject("CONFIRMATION_REQUIRED","RESOLVE_BUILDING_SHORTAGE",
                    confirmation="ABRIR SUBASTA")
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.assertEqual(self.game["pending"]["auction_mode"],"BUILDING")
        self.assertEqual(self.game["pending"]["building_requests"][second],6)
        self.reject("BUILDING_REQUEST_REQUIRED","BID",
                    player_id=self.game["players"][2]["id"],amount=10)
        self.act("BID",player_id=first,amount=60)
        self.act("BID",player_id=second,amount=80)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"] if p["position"]==1),2)
        self.assertEqual(next(p["level"] for p in self.game["properties"] if p["position"]==6),1)
        self.assertEqual(self.game["players"][1]["balance"],1420)
        self.assertIsNone(self.game["pending"])
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_last_house_without_rival_needs_banker_confirmation(self):
        self.start()
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        self.reject("CONFIRMATION_REQUIRED","RESOLVE_BUILDING_SHORTAGE")
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"] if p["position"]==1),3)
        self.assertEqual(self.game["players"][0]["balance"],1450)

    def test_last_house_no_bid_keeps_piece_available(self):
        self.start()
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertTrue(all(p["level"]==0 for p in self.game["properties"]
                            if p["position"]==6))
        self.assertIsNone(self.game["pending"])

    def test_last_house_nfc_authorization_and_title_per_winner(self):
        title1=self.register_card("PROPERTY",position=1)
        title6=self.register_card("PROPERTY",position=6)
        self.start(cards=True)
        first,second=self.shortage_fixture()
        self.reject("NFC_CARD_REQUIRED","BUY_BUILDING",position=1)
        self.act("BUY_BUILDING",position=1,
                 nfc_token=self.tokens[0]["payload"],nfc_property_token=title1["payload"])
        self.reject("NFC_CARD_REQUIRED","BUILDING_REQUEST",player_id=second,position=6)
        self.act("BUILDING_REQUEST",player_id=second,position=6,
                 nfc_token=self.tokens[1]["payload"],nfc_property_token=title6["payload"])
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("BID",player_id=second,amount=70,nfc_token=self.tokens[1]["payload"])
        self.reject("NFC_CARD_REQUIRED","CLOSE_AUCTION")
        self.reject("NFC_PROPERTY_REQUIRED","CLOSE_AUCTION",
                    nfc_token=self.tokens[1]["payload"])
        self.act("CLOSE_AUCTION",nfc_token=self.tokens[1]["payload"],
                 nfc_property_token=title6["payload"])
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==6),1)



if __name__=="__main__":
    unittest.main()
