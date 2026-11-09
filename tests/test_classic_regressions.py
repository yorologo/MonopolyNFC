"""Regresiones clásicas comprobadas: liquidez, cartas, NFC y quiebras."""
from __future__ import annotations

import sqlite3
import json
import hashlib
import sys
import tempfile
import unittest
from contextlib import closing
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

    def test_late_rent_debt_payment_preserves_next_players_roll(self):
        g=self.start(players=3)
        debtor,creditor,_=[p['id'] for p in g['players']]
        self.fixture_owner(3,creditor)
        self.fixture_owner(24,debtor)
        self.fixture_spend(debtor,0)
        self.act('ROLL',die_a=1,die_b=2)
        self.act('CONFIRM_MOVE')
        claim=self.game['claims'][0]
        self.act('END_TURN')
        self.act('CLAIM_RENT',claim_id=claim['id'],player_id=creditor)
        self.act('MORTGAGE',position=24)
        self.act('PAUSE')
        self.game=get_game(g['id'],self.instance)
        self.act('RESUME')
        self.act('PAY_DEBT',debt_id=self.game['debts'][0]['id'])
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.assertEqual(self.game['turn_order'],1)
        self.act('ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['pending']['player_id'],creditor)

    def test_late_rent_bankruptcy_does_not_skip_creditors_turn(self):
        g=self.start(players=3)
        debtor,creditor,_=[p['id'] for p in g['players']]
        self.fixture_owner(3,creditor)
        self.fixture_spend(debtor,0)
        self.act('ROLL',die_a=1,die_b=2)
        self.act('CONFIRM_MOVE')
        claim=self.game['claims'][0]
        self.act('END_TURN')
        self.act('CLAIM_RENT',claim_id=claim['id'],player_id=creditor)
        self.act('BANKRUPTCY',player_id=debtor,confirmation='QUIEBRA')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.act('ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['pending']['player_id'],creditor)

    def test_building_shortage_withdrawal_preserves_unrolled_turn(self):
        self.start(players=3)
        owner,_=self.shortage_fixture()
        self.act('BUY_BUILDING',position=1)
        self.act('WITHDRAW_BUILDING_REQUEST',player_id=owner,position=1)
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.act('ROLL',die_a=1,die_b=2)

    def test_building_shortage_fixed_sale_preserves_unrolled_turn(self):
        self.start(players=3)
        self.shortage_fixture()
        self.act('BUY_BUILDING',position=1)
        self.act('RESOLVE_BUILDING_SHORTAGE',confirmation='SIN COMPETENCIA')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.act('ROLL',die_a=1,die_b=2)

    def test_building_shortage_auction_preserves_unrolled_turn(self):
        self.start(players=3)
        _,rival=self.shortage_fixture()
        self.act('BUY_BUILDING',position=1)
        self.act('BUILDING_REQUEST',player_id=rival,position=6)
        self.act('RESOLVE_BUILDING_SHORTAGE',confirmation='ABRIR SUBASTA')
        self.act('BID',player_id=rival,amount=1)
        self.act('CLOSE_AUCTION')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.act('ROLL',die_a=1,die_b=2)

    def test_building_shortage_no_bids_preserves_unrolled_turn(self):
        self.start(players=3)
        _,rival=self.shortage_fixture()
        self.act('BUY_BUILDING',position=1)
        self.act('BUILDING_REQUEST',player_id=rival,position=6)
        self.act('RESOLVE_BUILDING_SHORTAGE',confirmation='ABRIR SUBASTA')
        self.act('CLOSE_AUCTION')
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.assertEqual(self.game['bank']['houses'],1)

    def test_building_shortage_after_roll_preserves_end_and_doubles(self):
        self.start(players=3)
        self.shortage_fixture()
        self.act('ROLL',die_a=1,die_b=1)
        self.act('CONFIRM_MOVE')
        self.act('CHOOSE_CARD',card_id='CC-02')
        self.act('BUY_BUILDING',position=1)
        self.act('RESOLVE_BUILDING_SHORTAGE',confirmation='SIN COMPETENCIA')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.assertEqual(self.game['turn_state'],'READY_END')
        self.assertTrue(self.game['extra_roll'])
        self.act('END_TURN')
        self.assertEqual(self.game['turn_order'],0)
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')

    def test_jail_third_roll_debt_consumes_roll_after_payment_and_movement(self):
        g=self.start(players=3)
        debtor=g['players'][0]['id']
        self.fixture_owner(24,debtor)
        self.fixture_spend(debtor,0)
        conn=connect(self.instance)
        try:
            conn.execute('UPDATE game_players SET in_jail=1,jail_attempts=2,position=10 WHERE id=?',
                         (debtor,))
        finally:conn.close()
        self.game=get_game(g['id'],self.instance)
        self.act('JAIL_ROLL',die_a=1,die_b=2)
        self.act('MORTGAGE',position=24)
        self.act('PAY_DEBT',debt_id=self.game['debts'][0]['id'])
        self.act('CONFIRM_MOVE')
        self.act('OPEN_AUCTION')
        self.act('CLOSE_AUCTION')
        self.assertEqual(self.game['players'][0]['position'],13)
        self.assertFalse(self.game['players'][0]['in_jail'])
        self.assertEqual(self.game['turn_state'],'READY_END')
        self.act('END_TURN')
        self.assertEqual(self.game['turn_order'],1)

    def test_late_rent_chain_bankruptcies_and_bank_auction_keep_next_roll(self):
        g=self.start(players=4)
        debtor,next_player,creditor,buyer=[p['id'] for p in g['players']]
        self.fixture_owner(3,debtor)
        self.act('MORTGAGE',position=3)
        self.fixture_spend(debtor,0)
        self.fixture_owner(12,creditor)
        self.fixture_spend(creditor,0)
        self.fixture_position(1)
        self.act('ROLL',die_a=5,die_b=6)
        self.act('CONFIRM_MOVE')
        claim=self.game['claims'][0]
        self.act('END_TURN')
        self.act('TRADE',position=12,buyer_id=buyer,amount=1,
                 seller_accepted=True,buyer_accepted=True)
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.act('CLAIM_RENT',claim_id=claim['id'],player_id=creditor)
        self.act('BANKRUPTCY',player_id=debtor,confirmation='QUIEBRA')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.assertEqual(self.game['debts'][0]['amount'],3)
        self.act('BANKRUPTCY',player_id=creditor,confirmation='QUIEBRA')
        self.act('CONFIRM_PHYSICAL',physical_id=self.game['physical_actions'][0]['id'])
        self.act('NEXT_BANK_AUCTION')
        self.game=get_game(g['id'],self.instance)
        self.act('CLOSE_AUCTION')
        self.assertEqual(self.game['turn_state'],'AWAITING_ROLL')
        self.act('ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['pending']['player_id'],next_player)

    def test_correct_roll_changes_only_preview_until_confirmation(self):
        self.start()
        self.act('ROLL',die_a=1,die_b=1)
        self.act('CORRECT_ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['pending']['destination'],3)
        self.assertEqual(self.game['players'][0]['position'],0)
        self.assertEqual([p['balance'] for p in self.game['players']],[1500,1500])
        self.assertFalse(self.game['extra_roll'])
        self.assertEqual(self.game['consecutive_doubles'],0)
        self.act('CONFIRM_MOVE')
        self.assertEqual(self.game['players'][0]['position'],3)
        self.reject('GAME_LOCKED','CORRECT_ROLL',die_a=3,die_b=3)

    def test_correct_roll_restores_previous_doubles_and_can_reverse_third_double(self):
        self.start()
        self.act('ROLL',die_a=1,die_b=1)
        self.act('CONFIRM_MOVE')
        self.act('CHOOSE_CARD',card_id='CC-02')
        self.act('END_TURN')
        self.act('ROLL',die_a=2,die_b=2)
        self.act('CONFIRM_MOVE')
        self.act('OPEN_AUCTION')
        self.act('CLOSE_AUCTION')
        self.act('END_TURN')
        self.act('ROLL',die_a=1,die_b=2)
        self.act('CORRECT_ROLL',die_a=6,die_b=6)
        self.assertTrue(self.game['pending']['direct_jail'])
        self.assertEqual(self.game['pending']['destination'],10)
        self.game=get_game(self.game['id'],self.instance)
        self.act('CORRECT_ROLL',die_a=1,die_b=2)
        self.assertFalse(self.game['pending']['direct_jail'])
        self.assertEqual(self.game['pending']['destination'],9)
        self.act('CORRECT_ROLL',die_a=4,die_b=4)
        self.act('CONFIRM_MOVE')
        self.assertTrue(self.game['players'][0]['in_jail'])
        self.assertFalse(self.game['extra_roll'])

    def test_correct_roll_invalid_and_legacy_preview_fail_without_mutation(self):
        self.start()
        self.reject('GAME_LOCKED','CORRECT_ROLL',die_a=1,die_b=2)
        self.act('ROLL',die_a=1,die_b=2)
        for value in (0,7,True,1.5,'2'):
            self.reject('INVALID_INPUT','CORRECT_ROLL',die_a=value,die_b=2)
        conn=connect(self.instance)
        try:
            preview=dict(self.game['pending'])
            preview.pop('roll',None)
            conn.execute('UPDATE games SET pending_json=? WHERE id=?',
                         (json.dumps(preview),self.game['id']))
        finally:conn.close()
        self.game=get_game(self.game['id'],self.instance)
        self.reject('ROLL_CORRECTION_UNAVAILABLE','CORRECT_ROLL',die_a=1,die_b=1)

    def test_correct_roll_salary_paid_once_and_nfc_still_required_for_move(self):
        self.start(cards=True)
        self.fixture_position(39)
        self.act('ROLL',die_a=1,die_b=1)
        self.act('CORRECT_ROLL',die_a=1,die_b=2)
        self.assertEqual(self.game['players'][0]['balance'],1500)
        self.reject('NFC_CARD_REQUIRED','CONFIRM_MOVE')
        self.act('CONFIRM_MOVE',nfc_token=self.tokens[0]['payload'])
        self.assertEqual(self.game['players'][0]['balance'],1700)
        self.assertEqual(self.game['players'][0]['position'],2)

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
        self.reject("NFC_CARD_REQUIRED","CHOOSE_CARD",card_id="CC-09")
        self.act("CHOOSE_CARD",card_id="CC-09",nfc_token=self.tokens[0]["payload"])
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [1500,1500,1500])  # Ninguna J de deudor autorizó todavía el pago.
        self.reject("NFC_CARD_REQUIRED","CONTINUE_CARD")
        self.reject("NFC_CARD_MISMATCH","CONTINUE_CARD",
                    nfc_token=self.tokens[0]["payload"])
        self.act("CONTINUE_CARD",nfc_token=self.tokens[1]["payload"])
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [1510,1490,1500])
        self.reject("NFC_CARD_MISMATCH","CONTINUE_CARD",
                    nfc_token=self.tokens[1]["payload"])
        self.act("CONTINUE_CARD",nfc_token=self.tokens[2]["payload"])
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [1520,1490,1490])
        self.assertIsNone(self.game["pending"])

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



    def test_legacy_parallel_creditors_never_lose_debt_on_bankruptcy(self):
        game=self.start(players=3)
        debtor=game["players"][0]["id"]
        self.fixture_spend(debtor,0)
        conn=connect(self.instance)
        try:
            conn.execute("BEGIN IMMEDIATE")
            for i in (1,2):
                conn.execute("""INSERT INTO debts
                    (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
                    VALUES (?,?,?,?,50,?,'OPEN','2026-11-08T00:00:00Z')""",
                    (f"legacy-debt-{i}",game["id"],debtor,
                     game["players"][i]["id"],f"legacy:{i}"))
            conn.execute("""UPDATE games SET pending_json=?,turn_state='BLOCKED'
                WHERE id=?""", (json.dumps({
                    "kind":"DEBT","debt_id":"legacy-debt-1"}),game["id"]))
            conn.commit()
        finally:
            conn.close()
        self.game=get_game(game["id"],self.instance)
        self.reject("CONFIRMATION_REQUIRED","BANKRUPTCY",
                    player_id=debtor,confirmation="QUIEBRA")
        self.assertEqual(len(self.game["debts"]),2)
        self.assertTrue(all(x["status"]=="OPEN" for x in self.game["debts"]))
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA",
                 multiple_creditors_acknowledged=True)
        self.assertEqual(self.game["players"][0]["status"],"BANKRUPT")
        self.assertEqual(self.game["debts"],[])
        self.assertEqual(len([h for h in self.game["history"]
                              if h["kind"]=="BANKRUPTCY_UNPAID"]),2)
        with closing(connect(self.instance)) as conn, conn:
            statuses=[row["status"] for row in conn.execute(
                "SELECT status FROM debts WHERE game_id=?",(game["id"],))]
        self.assertEqual(statuses,["BANKRUPTCY_RESOLVED"]*2)
        self.assertTrue(all(p["balance"]==1500 for p in self.game["players"][1:]))
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"ACTIVE")
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_debt_sale_can_rescue_debtor_without_deleting_obligation(self):
        game=self.start()
        debtor,buyer=[p["id"] for p in game["players"]]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        self.reject("INVALID_INPUT","TRADE",position=3,buyer_id=buyer,
                    amount=0,seller_accepted=True,buyer_accepted=True)
        self.reject("CONSENT_REQUIRED","TRADE",position=3,buyer_id=buyer,
                    amount=200,seller_accepted=True)
        self.act("TRADE",position=3,buyer_id=buyer,amount=200,
                 seller_accepted=True,buyer_accepted=True)
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        self.assertEqual(self.game["players"][0]["balance"],200)
        self.assertEqual(self.game["players"][1]["balance"],1300)
        self.assertEqual(next(x["owner_id"] for x in self.game["properties"]
                              if x["position"]==3),buyer)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("PAY_DEBT",debt_id=self.game["debts"][0]["id"])
        self.assertEqual(self.game["players"][0]["status"],"ACTIVE")
        self.assertEqual(self.game["debts"],[])
        self.assertIsNone(self.game["pending"])
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_debt_sale_of_mortgaged_title_pays_bank_interest(self):
        game=self.start()
        debtor,buyer=[p["id"] for p in game["players"]]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("MORTGAGE",position=3)
        self.assertEqual(self.game["players"][0]["balance"],30)
        self.act("TRADE",position=3,buyer_id=buyer,amount=170,
                 seller_accepted=True,buyer_accepted=True)
        self.assertEqual([p["balance"] for p in self.game["players"]],[200,1327])
        self.assertTrue(next(p["mortgaged"] for p in self.game["properties"]
                             if p["position"]==3))
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("PAY_DEBT",debt_id=self.game["debts"][0]["id"])
        self.assertEqual(self.game["debts"],[])

    def test_debt_sale_cannot_transfer_someone_elses_title(self):
        game=self.start(players=3)
        debtor,buyer,other=[p["id"] for p in game["players"]]
        self.fixture_owner(3,other)
        self.fixture_spend(debtor,0)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.reject("DEBT_DUE","TRADE",position=3,buyer_id=buyer,amount=200,
                    seller_accepted=True,buyer_accepted=True)
        self.assertEqual(next(p["owner_id"] for p in self.game["properties"]
                              if p["position"]==3),other)

    def test_debt_sale_nfc_requires_both_cards_and_title(self):
        title=self.register_card("PROPERTY",position=3)
        game=self.start(cards=True)
        debtor,buyer=[p["id"] for p in game["players"]]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        self.fixture_position(1)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        deal={"position":3,"buyer_id":buyer,"amount":200,
              "seller_accepted":True,"buyer_accepted":True}
        self.reject("NFC_CARD_REQUIRED","TRADE",**deal)
        self.reject("NFC_CARD_REQUIRED","TRADE",**deal,
                    nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_PROPERTY_REQUIRED","TRADE",**deal,
                    nfc_token=self.tokens[0]["payload"],
                    buyer_nfc_token=self.tokens[1]["payload"])
        self.act("TRADE",**deal,nfc_token=self.tokens[0]["payload"],
                 buyer_nfc_token=self.tokens[1]["payload"],
                 nfc_property_token=title["payload"])
        self.assertEqual(self.game["players"][0]["balance"],200)

    def test_legacy_multi_creditor_with_assets_remains_fail_closed(self):
        game=self.start(players=3)
        debtor=game["players"][0]["id"]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        with closing(connect(self.instance)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for i in (1,2):
                conn.execute("""INSERT INTO debts
                    (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
                    VALUES (?,?,?,?,50,?,'OPEN','2026-11-08T00:00:00Z')""",
                    (f"legacy-asset-{i}",game["id"],debtor,
                     game["players"][i]["id"],f"legacy:{i}"))
            conn.execute("""UPDATE games SET pending_json=?,turn_state='BLOCKED'
                WHERE id=?""",(json.dumps({"kind":"DEBT",
                                            "debt_id":"legacy-asset-1"}),game["id"]))
        self.game=get_game(game["id"],self.instance)
        self.reject("MULTIPLE_CREDITORS_UNRESOLVED","BANKRUPTCY",
                    player_id=debtor,confirmation="QUIEBRA",
                    multiple_creditors_acknowledged=True)
        self.assertEqual(len(self.game["debts"]),2)
        self.assertEqual(next(p["owner_id"] for p in self.game["properties"]
                              if p["position"]==3),debtor)

    def test_multi_creditor_no_assets_nfc_requires_all_creditors(self):
        game=self.start(players=3,cards=True)
        debtor=game["players"][0]["id"]
        self.fixture_spend(debtor,0)
        with closing(connect(self.instance)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for i in (1,2):
                conn.execute("""INSERT INTO debts
                    (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
                    VALUES (?,?,?,?,50,?,'OPEN','2026-11-08T00:00:00Z')""",
                    (f"legacy-nfc-{i}",game["id"],debtor,
                     game["players"][i]["id"],f"legacy:{i}"))
            conn.execute("""UPDATE games SET pending_json=?,turn_state='BLOCKED'
                WHERE id=?""",(json.dumps({"kind":"DEBT",
                                            "debt_id":"legacy-nfc-1"}),game["id"]))
        self.game=get_game(game["id"],self.instance)
        data={"player_id":debtor,"confirmation":"QUIEBRA",
              "multiple_creditors_acknowledged":True,
              "nfc_token":self.tokens[0]["payload"],
              "creditor_nfc_token":self.tokens[1]["payload"]}
        self.reject("NFC_CARD_REQUIRED","BANKRUPTCY",**data)
        self.reject("NFC_CARD_MISMATCH","BANKRUPTCY",**data,
                    creditor_nfc_tokens={game["players"][2]["id"]:
                                         self.tokens[0]["payload"]})
        self.act("BANKRUPTCY",**data,
                 creditor_nfc_tokens={game["players"][2]["id"]:
                                      self.tokens[2]["payload"]})
        self.assertEqual(self.game["players"][0]["status"],"BANKRUPT")
        self.assertEqual(self.game["debts"],[])

    def test_two_players_three_requested_units_two_available(self):
        game=self.start()
        a,b=[p["id"] for p in game["players"]]
        self.fixture_owner(1,a)
        self.fixture_owner(3,a)
        entries=[(1,1,a),(3,2,a)]
        entries.extend((pos,3,b) for pos in (6,8,9,11,13,14,16,18,19))
        with closing(connect(self.instance)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for pos,level,owner in entries:
                db.execute("UPDATE game_properties SET owner_id=?,level=? WHERE game_id=? AND position=?",
                           (owner,level,game["id"],pos))
            db.execute("UPDATE games SET houses_bank=2 WHERE id=?",(game["id"],))
        self.game=get_game(game["id"],self.instance)
        self.act("BUY_BUILDING",position=1)
        self.assertEqual(self.game["pending"]["kind"],"BUILDING_SHORTAGE")
        self.assertEqual(self.game["bank"]["houses"],2)
        self.act("BUILDING_REQUEST",player_id=a,position=3)
        self.act("BUILDING_REQUEST",player_id=b,position=6)
        self.assertEqual(len(self.game["pending"]["building_orders"]),3)
        self.reject("CONFIRMATION_REQUIRED","RESOLVE_BUILDING_SHORTAGE",
                    confirmation="SIN COMPETENCIA")
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.assertEqual(len(self.game["pending"]["building_orders"]),3)
        self.act("BID",player_id=b,amount=80)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(self.game["pending"]["kind"],"AUCTION")
        self.assertEqual(len(self.game["pending"]["building_orders"]),2)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("BID",player_id=a,amount=75)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertIsNone(self.game["pending"])
        levels={p["position"]:p["level"] for p in self.game["properties"]}
        self.assertEqual([levels[1],levels[3],levels[6]],[2,2,4])
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_same_buyer_can_win_two_houses_with_separate_bids(self):
        game=self.start()
        a,b=[p["id"] for p in game["players"]]
        entries=[(1,1,a),(3,2,a)]
        entries.extend((pos,3,b) for pos in (6,8,9,11,13,14,16,18,19))
        with closing(connect(self.instance)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for pos,level,owner in entries:
                db.execute("UPDATE game_properties SET owner_id=?,level=? WHERE game_id=? AND position=?",
                           (owner,level,game["id"],pos))
            db.execute("UPDATE games SET houses_bank=2 WHERE id=?",(game["id"],))
        self.game=get_game(game["id"],self.instance)
        self.act("BUY_BUILDING",position=1)
        self.act("BUILDING_REQUEST",player_id=a,position=3)
        self.act("BUILDING_REQUEST",player_id=b,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("BID",player_id=a,amount=60)
        self.act("CLOSE_AUCTION")
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.assertEqual(self.game["pending"]["building_requests"][a],3)
        self.act("BID",player_id=a,amount=75)
        self.act("CLOSE_AUCTION")
        levels={p["position"]:p["level"] for p in self.game["properties"]}
        self.assertEqual([levels[1],levels[3],levels[6]],[2,3,3])
        self.assertEqual(self.game["bank"]["houses"],0)

    def test_card_pay_each_sequential_bankruptcy_has_no_parallel_creditors(self):
        g=self.start(players=3)
        debtor=g["players"][0]["id"]
        creditor1=g["players"][1]["id"]
        creditor2=g["players"][2]["id"]
        self.fixture_owner(3,debtor)
        self.fixture_spend(debtor,0)
        self.act("ROLL",die_a=3,die_b=4)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CH-11")
        self.assertEqual(self.game["debts"],[])
        self.assertEqual(self.game["pending"]["kind"],"CARD_QUEUE")
        self.assertEqual(len(self.game["pending"]["queue"]),2)
        self.reject("GAME_LOCKED","BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA")
        self.act("CONTINUE_CARD")
        self.assertEqual(len(self.game["debts"]),1)
        self.assertEqual(self.game["debts"][0]["creditor_id"],creditor1)
        self.assertEqual(len(self.game["pending"]["card_queue"]),1)
        self.reject("GAME_LOCKED","CONTINUE_CARD")
        self.act("BANKRUPTCY",player_id=debtor,confirmation="QUIEBRA")
        self.assertEqual(self.game["players"][0]["status"],"BANKRUPT")
        self.assertEqual(self.game["pending"]["kind"],"CARD_QUEUE")
        self.assertEqual(self.game["pending"]["queue"][0]["receiver"],creditor2)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("CONTINUE_CARD")
        self.assertIsNone(self.game["pending"])
        # La obligación posterior no se borra silenciosamente como PAID:
        # se registra explícitamente como no ejecutable por quiebra.
        self.assertEqual(self.game["players"][2]["balance"],1500)
        self.assertEqual(self.game["debts"],[])
        self.assertTrue(any(h["kind"]=="CARD_PAYMENT_SKIPPED" for h in self.game["history"]))
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"ACTIVE")

    def test_card_pay_each_partially_paid_then_insolvency(self):
        g=self.start(players=3)
        self.fixture_spend(g["players"][0]["id"],60)
        self.act("ROLL",die_a=3,die_b=4)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CH-11")
        self.assertEqual([p["balance"] for p in self.game["players"]],[60,1500,1500])
        self.assertEqual(self.game["pending"]["kind"],"CARD_QUEUE")
        self.act("CONTINUE_CARD")
        self.assertEqual([p["balance"] for p in self.game["players"]],[10,1550,1500])
        self.assertEqual(self.game["pending"]["kind"],"CARD_QUEUE")
        self.act("CONTINUE_CARD")
        self.assertEqual(self.game["pending"]["kind"],"DEBT")
        self.assertEqual(len(self.game["debts"]),1)
        self.assertEqual(self.game["debts"][0]["creditor_id"],g["players"][2]["id"])
        self.act("BANKRUPTCY",player_id=g["players"][0]["id"],confirmation="QUIEBRA")
        self.assertEqual([p["balance"] for p in self.game["players"]],[0,1550,1510])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("END_TURN")
        self.assertEqual(self.game["status"],"ACTIVE")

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

    def test_house_auction_accepts_bids_below_printed_build_cost(self):
        self.start()
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.assertEqual(self.game["profile"]["auction_start"],1)
        self.assertEqual(self.game["profile"]["auction_step"],1)
        for amount in (1,10,49):
            with self.subTest(amount=amount):
                self.act("BID",player_id=second,amount=amount)
                self.assertEqual(self.game["auctions"][0]["winning_amount"],amount)
        self.reject("LOW_BID","BID",player_id=first,amount=49)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][1]["balance"],1451)
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==6),1)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_house_auction_low_cash_bid_can_win_at_minimum(self):
        self.start()
        first,second=self.shortage_fixture()
        self.fixture_spend(second,1)
        self.act("BUY_BUILDING",position=1)
        self.assertEqual(self.game["pending"]["kind"],"BUILDING_SHORTAGE")
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.reject("INSUFFICIENT_FUNDS","BID",player_id=second,amount=2)
        self.act("BID",player_id=second,amount=1)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][1]["balance"],0)
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==6),1)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_auction_start_and_step_apply_to_both_auction_types(self):
        game=self.start()
        self.set_profile_policy(auction_start=10,auction_step=3)
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.act("OPEN_AUCTION")
        self.reject("LOW_BID","BID",player_id=game["players"][0]["id"],amount=9)
        self.act("BID",player_id=game["players"][0]["id"],amount=10)
        self.reject("LOW_BID","BID",player_id=game["players"][1]["id"],amount=12)
        self.act("BID",player_id=game["players"][1]["id"],amount=13)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][1]["balance"],1487)

    def test_house_auction_respects_configured_step(self):
        self.start()
        self.set_profile_policy(auction_start=10,auction_step=3)
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.reject("LOW_BID","BID",player_id=first,amount=9)
        self.act("BID",player_id=second,amount=10)
        self.reject("LOW_BID","BID",player_id=first,amount=12)
        self.act("BID",player_id=first,amount=13)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["players"][0]["balance"],1487)
        self.assertEqual(self.game["bank"]["houses"],0)

    def test_low_cash_request_can_be_withdrawn_without_frozen_state(self):
        game=self.start()
        a,b=[p["id"] for p in game["players"]]
        entries=[(1,1,a),(3,2,a)]
        entries.extend((pos,3,b) for pos in (6,8,9,11,13,14,16,18,19))
        with closing(connect(self.instance)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            for pos,level,owner in entries:
                db.execute("""UPDATE game_properties SET owner_id=?,level=?
                    WHERE game_id=? AND position=?""",
                           (owner,level,game["id"],pos))
            db.execute("UPDATE games SET houses_bank=2 WHERE id=?",(game["id"],))
        self.game=get_game(game["id"],self.instance)
        self.fixture_spend(b,1)
        self.act("BUY_BUILDING",position=1)
        self.act("BUILDING_REQUEST",player_id=b,position=6)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(self.game["pending"]["building_orders"][0]["player_id"],b)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.reject("INSUFFICIENT_FUNDS","RESOLVE_BUILDING_SHORTAGE",
                    confirmation="SIN COMPETENCIA")
        self.reject("BUILDING_REQUEST_REQUIRED","WITHDRAW_BUILDING_REQUEST",
                    player_id=b,position=8)
        self.act("WITHDRAW_BUILDING_REQUEST",player_id=b,position=6)
        self.assertIsNone(self.game["pending"])
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(self.game["players"][1]["balance"],1)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_withdraw_request_requires_player_and_property_nfc(self):
        title=self.register_card("PROPERTY",position=6)
        self.start(cards=True)
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1,
                 nfc_token=self.tokens[0]["payload"])
        self.act("BUILDING_REQUEST",player_id=second,position=6,
                 nfc_token=self.tokens[1]["payload"],
                 nfc_property_token=title["payload"])
        args={"player_id":second,"position":6}
        self.reject("NFC_CARD_REQUIRED","WITHDRAW_BUILDING_REQUEST",**args)
        self.reject("NFC_CARD_MISMATCH","WITHDRAW_BUILDING_REQUEST",**args,
                    nfc_token=self.tokens[0]["payload"],
                    nfc_property_token=title["payload"])
        self.reject("NFC_PROPERTY_REQUIRED","WITHDRAW_BUILDING_REQUEST",**args,
                    nfc_token=self.tokens[1]["payload"])
        self.act("WITHDRAW_BUILDING_REQUEST",**args,
                 nfc_token=self.tokens[1]["payload"],
                 nfc_property_token=title["payload"])
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(len(self.game["pending"]["building_orders"]),1)
        self.assertEqual(self.game["pending"]["building_orders"][0]["player_id"],first)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA",
                 nfc_token=self.tokens[0]["payload"])
        self.assertEqual(self.game["bank"]["houses"],0)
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

    def test_shortage_pending_from_v07_can_resume(self):
        game=self.start()
        first,second=self.shortage_fixture()
        self.act("BUY_BUILDING",position=1)
        with closing(connect(self.instance)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            old={"kind":"BUILDING_SHORTAGE","building_kind":"HOUSE",
                 "requests":{first:1},"request_order":[first],"stock":1}
            conn.execute("UPDATE games SET pending_json=? WHERE id=?",
                         (json.dumps(old),game["id"]))
        self.game=get_game(game["id"],self.instance)
        self.act("BUILDING_REQUEST",player_id=second,position=6)
        self.assertEqual(len(self.game["pending"]["building_orders"]),2)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        with closing(connect(self.instance)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            old_auction=dict(self.game["pending"])
            old_auction.pop("building_orders")
            conn.execute("UPDATE games SET pending_json=? WHERE id=?",
                         (json.dumps(old_auction),game["id"]))
        self.game=get_game(game["id"],self.instance)
        self.act("BID",player_id=second,amount=70)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==6),1)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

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



    def set_profile_policy(self, **updates):
        """Perfil solo del fixture; la app de producción permanece DEMO fija."""
        db=connect(self.instance)
        try:
            row=db.execute("SELECT profile_json FROM games WHERE id=?",
                           (self.game["id"],)).fetchone()
            profile=json.loads(row["profile_json"])
            profile.update(updates)
            raw=json.dumps(profile,sort_keys=True,separators=(",",":"),
                           ensure_ascii=False)
            digest=hashlib.sha256(raw.encode("utf-8")).hexdigest()
            db.execute("UPDATE games SET profile_json=?,profile_sha256=? WHERE id=?",
                       (raw,digest,self.game["id"]))
        finally:db.close()
        self.game=get_game(self.game["id"],self.instance)

    def many_house_requests_fixture(self):
        """30 casas ocupadas, 2 en banco y 4 propietarios elegibles."""
        owners=[p["id"] for p in self.game["players"]]
        self.assertEqual(len(owners),4)
        levels=[(1,2,0),(3,1,0)]
        for pid,group in ((1,(11,13,14)),(2,(16,18,19)),(3,(21,23,24))):
            levels.extend((pos,3,pid) for pos in group)
        db=connect(self.instance)
        try:
            db.execute("BEGIN IMMEDIATE")
            for pos,level,idx in levels:
                db.execute("""UPDATE game_properties SET owner_id=?,level=?
                    WHERE game_id=? AND position=?""",
                    (owners[idx],level,self.game["id"],pos))
            db.execute("UPDATE games SET houses_bank=2 WHERE id=?",
                       (self.game["id"],))
            db.commit()
        finally:db.close()
        self.game=get_game(self.game["id"],self.instance)
        self.assertEqual(self.game["bank"]["houses"],2)
        return owners,[3,11,16,21]

    def test_shortage_matrix_three_buyers_two_houses(self):
        self.start(players=4)
        owners,pos=self.many_house_requests_fixture()
        self.act("BUY_BUILDING",position=pos[0])
        self.assertEqual(self.game["pending"]["stock"],2)
        self.assertEqual(self.game["bank"]["houses"],2)
        for idx in (1,2):
            self.act("BUILDING_REQUEST",player_id=owners[idx],position=pos[idx])
        self.assertEqual(len(self.game["pending"]["requests"]),3)
        self.reject("CONFIRMATION_REQUIRED","RESOLVE_BUILDING_SHORTAGE",
                    confirmation="SIN COMPETENCIA")
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("BID",player_id=owners[1],amount=1)
        self.reject("LOW_BID","BID",player_id=owners[1],amount=1)
        self.reject("BUILDING_REQUEST_REQUIRED","BID",player_id=owners[3],amount=75)
        self.act("BID",player_id=owners[1],amount=110)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==11)["level"],4)
        self.assertEqual(self.game["pending"]["kind"],"AUCTION")
        self.assertEqual(self.game["pending"]["building_stock"],1)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("BID",player_id=owners[2],amount=140)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertIsNone(self.game["pending"])
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==16)["level"],4)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==3)["level"],1)
        self.assertEqual(self.game["players"][1]["balance"],1390)
        self.assertEqual(self.game["players"][2]["balance"],1360)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_shortage_matrix_four_buyers_two_houses(self):
        self.start(players=4)
        owners,pos=self.many_house_requests_fixture()
        self.act("BUY_BUILDING",position=pos[0])
        for idx in (1,2,3):
            self.act("BUILDING_REQUEST",player_id=owners[idx],position=pos[idx])
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("BID",player_id=owners[0],amount=60)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["pending"]["kind"],"AUCTION")
        self.assertEqual(len(self.game["pending"]["building_requests"]),3)
        self.assertEqual(self.game["bank"]["houses"],1)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("BID",player_id=owners[3],amount=180)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==3)["level"],2)
        self.assertEqual(next(p for p in self.game["properties"] if p["position"]==21)["level"],4)
        self.assertIsNone(self.game["pending"])
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_shortage_declared_demand_not_more_than_two_pieces(self):
        self.start(players=4)
        owners,pos=self.many_house_requests_fixture()
        self.act("BUY_BUILDING",position=pos[0])
        self.act("BUILDING_REQUEST",player_id=owners[1],position=pos[1])
        self.reject("CONFIRMATION_REQUIRED","RESOLVE_BUILDING_SHORTAGE",
                    confirmation="ABRIR SUBASTA")
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertEqual(self.game["pending"]["kind"],"BUILDING_SHORTAGE")
        self.assertEqual(list(self.game["pending"]["requests"]),[owners[1]])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA")
        self.assertEqual(self.game["bank"]["houses"],0)
        self.assertIsNone(self.game["pending"])

    def test_shortage_no_competition_with_two_pieces(self):
        self.start(players=4)
        owners,pos=self.many_house_requests_fixture()
        self.act("BUY_BUILDING",position=pos[0])
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="SIN COMPETENCIA")
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertIsNone(self.game["pending"])

    def test_shortage_policy_last_piece_retains_old_rule(self):
        self.start(players=4)
        self.set_profile_policy(building_shortage_policy="LAST_PIECE")
        owners,pos=self.many_house_requests_fixture()
        self.act("BUY_BUILDING",position=pos[0])
        self.assertEqual(self.game["bank"]["houses"],1)
        self.assertIsNone(self.game["pending"])

    def test_income_tax_choice_percent_only_in_opted_profile(self):
        self.start()
        self.set_profile_policy(income_tax_policy="CHOICE_FIXED_OR_WORTH")
        self.act("ROLL",die_a=1,die_b=3)
        self.act("CONFIRM_MOVE")
        self.assertEqual(self.game["pending"]["kind"],"TAX_CHOICE")
        self.assertEqual(self.game["players"][0]["balance"],1500)
        self.reject("INVALID_INPUT","CHOOSE_TAX",choice="HALF")
        self.act("CHOOSE_TAX",choice="PERCENT")
        self.assertEqual(self.game["players"][0]["balance"],1350)
        self.assertIsNone(self.game["pending"])
        self.assertTrue(any(h["kind"]=="INCOME_TAX_CHOSEN" for h in self.game["history"]))

    def test_income_tax_choice_fixed_and_noninteger_fail_closed(self):
        self.start()
        self.set_profile_policy(income_tax_policy="CHOICE_FIXED_OR_WORTH")
        self.fixture_spend(self.game["players"][0]["id"],1499)
        self.act("ROLL",die_a=1,die_b=3)
        self.act("CONFIRM_MOVE")
        self.reject("TAX_ROUNDING_UNVERIFIED","CHOOSE_TAX",choice="PERCENT")
        self.act("CHOOSE_TAX",choice="FIXED")
        self.assertEqual(self.game["players"][0]["balance"],1299)
        self.assertIsNone(self.game["pending"])

    def test_jail_card_sale_keeps_exactly_one_physical_copy(self):
        self.start()
        self.act("ROLL",die_a=1,die_b=1)
        self.act("CONFIRM_MOVE")
        self.act("CHOOSE_CARD",card_id="CC-05")
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        p1,p2=self.game["players"]
        self.assertEqual(len(self.game["held_cards"]),1)
        initial=[p["balance"] for p in self.game["players"]]
        self.reject("CONSENT_REQUIRED","TRANSFER_JAIL_CARD",card_id="CC-05",
                    buyer_id=p2["id"],amount=50,seller_accepted=True)
        self.act("TRANSFER_JAIL_CARD",card_id="CC-05",buyer_id=p2["id"],
                 amount=50,seller_accepted=True,buyer_accepted=True)
        self.assertEqual([p["balance"] for p in self.game["players"]],
                         [initial[0]+50,initial[1]-50])
        self.assertEqual(self.game["held_cards"][0]["player_id"],p2["id"])
        self.assertEqual([p["held_jail_cards"] for p in self.game["players"]],[0,1])
        self.assertEqual(len(self.game["held_cards"]),1)
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        self.reject("NOT_FOUND","TRANSFER_JAIL_CARD",card_id="NO-CARD",
                    buyer_id=p1["id"],amount=1,seller_accepted=True,buyer_accepted=True)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_last_hotel_one_piece_two_eligible_players(self):
        self.start(players=3)
        p1,p2,p3=[p["id"] for p in self.game["players"]]
        db=connect(self.instance)
        try:
            db.execute("BEGIN IMMEDIATE")
            levels=[(pos,4,p1) for pos in (1,3)]+[
                    (pos,4,p2) for pos in (37,39)]+[
                    (pos,5,p3) for pos in (6,8,9,11,13,14,16,18,19,21,23)]+[
                    (24,4,p3)]
            for pos,level,owner in levels:
                db.execute("""UPDATE game_properties SET owner_id=?,level=?
                    WHERE game_id=? AND position=?""",
                    (owner,level,self.game["id"],pos))
            db.execute("UPDATE games SET houses_bank=12,hotels_bank=1 WHERE id=?",
                       (self.game["id"],))
            db.commit()
        finally:db.close()
        self.game=get_game(self.game["id"],self.instance)
        self.assertEqual(self.game["bank"]["hotels"],1)
        self.act("BUY_BUILDING",position=1)
        self.assertEqual(self.game["pending"]["kind"],"BUILDING_SHORTAGE")
        self.assertEqual(self.game["pending"]["building_kind"],"HOTEL")
        self.act("BUILDING_REQUEST",player_id=p2,position=37)
        self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
        self.act("BID",player_id=p2,amount=1)
        self.reject("LOW_BID","BID",player_id=p2,amount=1)
        self.act("BID",player_id=p2,amount=220)
        self.act("CLOSE_AUCTION")
        self.assertEqual(self.game["bank"]["hotels"],0)
        self.assertEqual(self.game["bank"]["houses"],16)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==37),5)
        self.assertEqual(next(p["level"] for p in self.game["properties"]
                              if p["position"]==1),4)
        self.assertEqual(self.game["players"][1]["balance"],1280)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_jail_card_sale_nfc_needs_both_cards(self):
        self.start(cards=True)
        self.act("ROLL",die_a=1,die_b=1)
        self.act("CONFIRM_MOVE",nfc_token=self.tokens[0]["payload"])
        self.act("CHOOSE_CARD",card_id="CC-05",nfc_token=self.tokens[0]["payload"])
        self.act("CONFIRM_PHYSICAL",physical_id=self.game["physical_actions"][0]["id"])
        props={"card_id":"CC-05","buyer_id":self.game["players"][1]["id"],
               "amount":0,"seller_accepted":True,"buyer_accepted":True}
        self.reject("NFC_CARD_REQUIRED","TRANSFER_JAIL_CARD",**props)
        self.reject("NFC_CARD_REQUIRED","TRANSFER_JAIL_CARD",
                    **props,nfc_token=self.tokens[0]["payload"])
        self.reject("NFC_CARD_MISMATCH","TRANSFER_JAIL_CARD",
                    **props,nfc_token=self.tokens[1]["payload"],
                    buyer_nfc_token=self.tokens[0]["payload"])
        self.act("TRANSFER_JAIL_CARD",**props,nfc_token=self.tokens[0]["payload"],
                 buyer_nfc_token=self.tokens[1]["payload"])
        self.assertEqual(self.game["held_cards"][0]["player_id"],props["buyer_id"])



if __name__=="__main__":
    unittest.main()
