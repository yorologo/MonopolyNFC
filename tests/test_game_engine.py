"""Regresiones del motor de juego DEMO, finanzas, concurrencia y NFC."""
from __future__ import annotations

import copy
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.catalog import ProfileError, load_profile, validate_profile
from monopoly_nfc.db import (
    connect, init_database, check_database, backup_database, upgrade_database, _migrations,
)
from monopoly_nfc.engine import (
    GameError, create_game, execute, get_game, current_game, _event, _transfer,
)
from monopoly_nfc.nfc import prepare, verify, resolve
from monopoly_nfc.rules import (
    passing_go, compute_rent, nearest, plan_build, plan_group_liquidation, RuleError,
)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="monopoly-game-test-")
        self.addCleanup(self.tmp.cleanup)
        self.instance=Path(self.tmp.name)/"instance"
        init_database(self.instance)
        self.next_key=0

    def key(self):
        self.next_key+=1
        return "request-key-%012d" % self.next_key

    def game(self, players=2):
        g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        icons=["🚗","🐈","🎩","🐕","🚢","🧵"]
        for i in range(players):
            g=self.act(g,"JOIN",name="Jugador"+str(i+1),icon=icons[i])
        g=self.act(g,"START")
        return g

    def act(self,g,action,**data):
        return execute(g["id"],action,data,self.key(),g["state_version"],self.instance)

    def force_position(self,g,player_index,position):
        # Solo fixture de pruebas: posiciones normalmente provienen de los dados.
        conn=connect(self.instance)
        conn.execute("UPDATE game_players SET position=? WHERE id=?",
                     (position,g["players"][player_index]["id"]))
        conn.close()
        return get_game(g["id"],self.instance)

    def force_owner(self,g,position,player_index=0):
        conn=connect(self.instance)
        conn.execute("UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=?",
                     (g["players"][player_index]["id"],g["id"],position))
        conn.close()
        return get_game(g["id"],self.instance)

    def land(self,g,a,b):
        g=self.act(g,"ROLL",die_a=a,die_b=b)
        return self.act(g,"CONFIRM_MOVE")

    def confirm_physical(self,g):
        for item in list(g["physical_actions"]):
            g=self.act(g,"CONFIRM_PHYSICAL",physical_id=item["id"])
        return g

    def test_profile_structure_and_unverified_official(self):
        p=load_profile("DEMO_US_CLASSIC")
        self.assertEqual((len(p["board"]),len(p["properties"])),(40,28))
        self.assertEqual((len(p["cards"]["CHANCE"]),len(p["cards"]["CHEST"])),(16,16))
        self.assertEqual(p["status"],"DRAFT")
        q=copy.deepcopy(p)
        q["mode"]="OFFICIAL_STRICT"
        with self.assertRaises(ProfileError):
            validate_profile(q)
        q=copy.deepcopy(p)
        q["properties"][0]["rents"]=[]
        with self.assertRaises(ProfileError):
            validate_profile(q)

    def test_unverified_rule_policies_fail_closed_at_profile_boundary(self):
        profile=load_profile("DEMO_US_CLASSIC")
        self.assertEqual(profile["income_tax_policy"],"FIXED")
        self.assertEqual(profile["building_shortage_policy"],"EXCESS_DEMAND")
        self.assertEqual(profile["card_payment_order"],"TURN_ORDER_DEMO")
        for field,invalid in (
            ("income_tax_policy","UNDOCUMENTED_PERCENT"),
            ("building_shortage_policy","AUTO_BUY"),
            ("card_payment_order","RANDOM_CREDITOR"),
        ):
            with self.subTest(field=field):
                changed=copy.deepcopy(profile)
                changed[field]=invalid
                with self.assertRaises(ProfileError):
                    validate_profile(changed)
        choice=copy.deepcopy(profile)
        choice["income_tax_policy"]="CHOICE_FIXED_OR_WORTH"
        self.assertIs(validate_profile(choice),choice)

    def test_turn_and_initial_cash_and_single_open_game(self):
        g=self.game(6)
        self.assertEqual(len(g["players"]),6)
        self.assertEqual([p["balance"] for p in g["players"]],[1500]*6)
        self.assertEqual([p["turn_order"] for p in g["players"]],list(range(6)))
        with self.assertRaisesRegex(GameError,"Ya existe una partida"):
            create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        conn=connect(self.instance,readonly=True)
        self.assertEqual(conn.execute("SELECT SUM(balance) FROM accounts").fetchone()[0],0)
        conn.close()

    def test_too_few_players_rejected_and_no_double_register(self):
        g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        with self.assertRaises(GameError):
            self.act(g,"START")
        g=self.act(g,"JOIN",name="Jugador",icon="🚗")
        with self.assertRaises(GameError):
            self.act(g,"JOIN",name="Jugador2",icon="🚗")
        self.assertEqual(get_game(g["id"],self.instance)["players"][0]["balance"],1500)

    def test_replayed_action_returns_original_receipt_no_new_money(self):
        g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        idem=self.key()
        args={"name":"Gato","icon":"🐈"}
        once=execute(g["id"],"JOIN",args,idem,g["state_version"],self.instance)
        twice=execute(g["id"],"JOIN",args,idem,g["state_version"],self.instance)
        self.assertEqual(once,twice)
        self.assertEqual(len(get_game(g["id"],self.instance)["players"]),1)
        with self.assertRaises(GameError):
            execute(g["id"],"JOIN",{"name":"Otro","icon":"🚗"},idem,g["state_version"],self.instance)

    def test_purchase_with_physical_reconciliation(self):
        g=self.game()
        g=self.land(g,1,2) # 3 Baltic Avenue, sin dueño
        self.assertEqual(g["pending"]["kind"],"PURCHASE_DECISION")
        balance=g["players"][0]["balance"]
        g=self.act(g,"BUY")
        self.assertEqual(g["players"][0]["balance"],balance-60)
        self.assertEqual(next(p for p in g["properties"] if p["position"]==3)["owner_id"],g["players"][0]["id"])
        with self.assertRaises(GameError):
            self.act(g,"END_TURN")
        g=self.confirm_physical(g)
        g=self.act(g,"END_TURN")
        self.assertEqual(g["turn_order"],1)

    def test_auction_winner_pays_no_bids_keeps_bank(self):
        g=self.game()
        g=self.land(g,1,2)
        g=self.act(g,"OPEN_AUCTION")
        bidder=g["players"][1]["id"]
        g=self.act(g,"BID",player_id=bidder,amount=75)
        with self.assertRaises(GameError):
            self.act(g,"BID",player_id=bidder,amount=75)
        g=self.act(g,"CLOSE_AUCTION")
        self.assertEqual(next(p for p in g["properties"] if p["position"]==3)["owner_id"],bidder)
        self.assertEqual(g["players"][1]["balance"],1425)
        g=self.confirm_physical(g)
        self.assertEqual(len(g["auctions"]),0)

    def test_rent_claim_snapshot_and_expiry(self):
        g=self.game()
        g=self.force_owner(g,3,1)
        g=self.land(g,1,2)
        self.assertEqual(len(g["claims"]),1)
        claim=g["claims"][0]
        self.assertEqual(claim["amount"],4)
        g=self.act(g,"END_TURN")
        g=self.act(g,"ROLL",die_a=1,die_b=2)
        self.assertEqual(len(g["claims"]),0)
        with self.assertRaises(GameError):
            self.act(g,"CLAIM_RENT",claim_id=claim["id"],player_id=g["players"][1]["id"])

    def test_rent_reclaimed_paid_once_and_property_transfer_snapshot(self):
        g=self.game()
        g=self.force_owner(g,3,1)
        g=self.land(g,1,2)
        claim=g["claims"][0]
        g=self.act(g,"CLAIM_RENT",claim_id=claim["id"],player_id=g["players"][1]["id"])
        self.assertEqual(g["players"][0]["balance"],1496)
        self.assertEqual(g["players"][1]["balance"],1504)
        with self.assertRaises(GameError):
            self.act(g,"CLAIM_RENT",claim_id=claim["id"],player_id=g["players"][1]["id"])

    def test_card_credit_extra_roll_and_buy(self):
        g=self.game()
        g=self.land(g,1,1) # Chest, dobles
        self.assertTrue(g["extra_roll"])
        g=self.act(g,"CHOOSE_CARD",card_id="CC-02")
        self.assertEqual(g["players"][0]["balance"],1700)
        g=self.act(g,"END_TURN")
        self.assertEqual(g["turn_order"],0)
        g=self.land(g,1,2) # Reading railroad
        g=self.act(g,"BUY")
        g=self.confirm_physical(g)
        self.assertEqual(g["players"][0]["balance"],1500)

    def test_three_consecutive_doubles_go_to_jail_without_last_move(self):
        g=self.game()
        g=self.land(g,1,1)
        g=self.act(g,"CHOOSE_CARD",card_id="CC-02")
        g=self.act(g,"END_TURN")
        g=self.land(g,2,2) # from 2 to 6 (title)
        g=self.act(g,"OPEN_AUCTION")
        g=self.act(g,"CLOSE_AUCTION")
        g=self.act(g,"END_TURN")
        g=self.act(g,"ROLL",die_a=3,die_b=3)
        self.assertEqual(g["pending"]["destination"],10)
        self.assertTrue(g["pending"]["direct_jail"])
        g=self.act(g,"CONFIRM_MOVE")
        self.assertTrue(g["players"][0]["in_jail"])
        self.assertEqual(g["players"][0]["position"],10)
        self.assertFalse(g["extra_roll"])

    def test_salary_and_backward_passing_rules(self):
        self.assertTrue(passing_go(39,1))
        self.assertTrue(passing_go(38,0))
        self.assertFalse(passing_go(0,5))
        self.assertFalse(passing_go(1,39,direction="BACKWARD"))
        g=self.game()
        g=self.force_position(g,0,39)
        g=self.land(g,1,1) # passes go => chest
        self.assertEqual(g["players"][0]["balance"],1700)

    def test_building_and_mortgage_constraints(self):
        g=self.game()
        g=self.force_owner(g,1)
        g=self.force_owner(g,3)
        pos=1
        g=self.act(g,"BUY_BUILDING",position=pos)
        self.assertEqual(g["bank"]["houses"],31)
        with self.assertRaises(GameError):
            self.act(g,"MORTGAGE",position=1)
        g=self.confirm_physical(g)
        g=self.act(g,"BUY_BUILDING",position=3)
        g=self.confirm_physical(g)
        g=self.act(g,"SELL_BUILDING",position=1)
        g=self.confirm_physical(g)
        g=self.act(g,"SELL_BUILDING",position=3)
        g=self.confirm_physical(g)
        g=self.act(g,"MORTGAGE",position=1)
        self.assertEqual(next(p for p in g["properties"] if p["position"]==1)["mortgaged"],1)
        with self.assertRaises(GameError):
            self.act(g,"BUY_BUILDING",position=3)
        g=self.act(g,"UNMORTGAGE",position=1)
        self.assertEqual(next(p for p in g["properties"] if p["position"]==1)["mortgaged"],0)

    def test_hotel_and_group_liquidation_conserve_physical_supply(self):
        g=self.game()
        g=self.force_owner(g,1)
        g=self.force_owner(g,3)
        for level in range(4):
            for position in [1,3]:
                g=self.act(g,"BUY_BUILDING",position=position)
                g=self.confirm_physical(g)
        self.assertEqual(g["bank"]["houses"],24)
        g=self.act(g,"BUY_BUILDING",position=1)
        g=self.confirm_physical(g)
        self.assertEqual(g["bank"]["houses"],28)
        self.assertEqual(g["bank"]["hotels"],11)
        g=self.act(g,"LIQUIDATE_GROUP",position=1)
        g=self.confirm_physical(g)
        self.assertEqual(g["bank"]["houses"],32)
        self.assertEqual(g["bank"]["hotels"],12)
        self.assertTrue(all(p["level"]==0 for p in g["properties"] if p["position"] in (1,3)))

    def test_trade_requires_explicit_two_party_consent(self):
        g=self.game()
        g=self.force_owner(g,1)
        buyer=g["players"][1]["id"]
        with self.assertRaises(GameError):
            self.act(g,"TRADE",position=1,buyer_id=buyer,amount=90)
        g=self.act(g,"TRADE",position=1,buyer_id=buyer,amount=90,
                   seller_accepted=True,buyer_accepted=True)
        self.assertEqual(g["players"][0]["balance"],1590)
        self.assertEqual(g["players"][1]["balance"],1410)
        g=self.confirm_physical(g)
        self.assertEqual(next(p for p in g["properties"] if p["position"]==1)["owner_id"],buyer)

    def test_another_game_property_cannot_be_traded(self):
        g=self.game()
        with self.assertRaises(GameError):
            self.act(g,"TRADE",position=1,buyer_id="p-not-real",amount=1)

    def test_cannot_build_on_railroad(self):
        p=load_profile("DEMO_US_CLASSIC")
        state=[{"position":pr["position"],"owner_id":"p1","level":0,"mortgaged":0} for pr in p["properties"]]
        with self.assertRaises(RuleError):
            plan_build(p,state,5,"p1","BUY_BUILDING")

    def test_nfc_preparation_and_resolution_without_money_movement(self):
        key=self.key()
        r=prepare("PLAYER",key,instance=self.instance)
        again=prepare("PLAYER",key,instance=self.instance)
        self.assertEqual(r,again)
        self.assertEqual(verify(r["tag_id"],r["payload"],self.instance)["status"],"ACTIVE")
        self.assertEqual(resolve(r["payload"],self.instance)["kind"],"PLAYER")
        prop=prepare("PROPERTY",self.key(),"DEMO_US_CLASSIC",1,self.instance)
        self.assertEqual(verify(prop["tag_id"],prop["payload"],self.instance)["kind"],"PROPERTY")
        self.assertEqual(resolve(prop["payload"],self.instance)["position"],1)
        with self.assertRaises(GameError):
            prepare("PROPERTY",self.key(),"DEMO_US_CLASSIC",1,self.instance)
        g=self.game()
        with self.assertRaises(GameError):
            prepare("PLAYER",self.key(),instance=self.instance)
        conn=connect(self.instance,readonly=True)
        self.assertEqual(conn.execute("SELECT SUM(balance) FROM accounts").fetchone()[0],0)
        conn.close()

    def test_player_nfc_tag_reusable_between_games_but_unique_per_game(self):
        tag=prepare("PLAYER",self.key(),instance=self.instance)
        verify(tag["tag_id"],tag["payload"],self.instance)
        prop=prepare("PROPERTY",self.key(),"DEMO_US_CLASSIC",1,self.instance)
        verify(prop["tag_id"],prop["payload"],self.instance)
        g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        g=self.act(g,"JOIN",name="Uno",icon="🚗",nfc_token=tag["payload"])
        self.assertEqual(g["players"][0]["balance"],1500)
        with self.assertRaisesRegex(GameError,"tarjeta ya está asignada"):
            self.act(g,"JOIN",name="Dos",icon="🐈",nfc_token=tag["payload"])
        self.assertEqual(len(get_game(g["id"],self.instance)["players"]),1)
        with self.assertRaises(GameError):
            self.act(g,"JOIN",name="Dos",icon="🐈",nfc_token=prop["payload"])

    def test_no_game_mode_official_without_verified_catalog(self):
        with self.assertRaises(ProfileError):
            create_game("NON_EXISTING_OFFICIAL",self.key(),self.instance)

    def test_concurrent_state_versions_accept_one_commit(self):
        g=self.game()
        ids=[g["players"][0]["id"]]
        barrier=threading.Barrier(2)
        results=[]
        def work(index):
            barrier.wait()
            try:
                response=execute(g["id"],"ROLL",{"die_a":1,"die_b":2},
                    "concurrency-key-000"+str(index),g["state_version"],self.instance)
                results.append(("ok",response["state_version"]))
            except GameError as exc:
                results.append(("error",exc.code))
        a=threading.Thread(target=work,args=(1,))
        b=threading.Thread(target=work,args=(2,))
        a.start();b.start();a.join(timeout=10);b.join(timeout=10)
        self.assertEqual(len(results),2)
        self.assertEqual(sorted(x[0] for x in results),["error","ok"])
        self.assertIn(("error","OUTDATED_PREVIEW"),results)
        self.assertEqual(get_game(g["id"],self.instance)["state_version"],g["state_version"]+1)

    def test_atomic_rollback_on_tampered_balance(self):
        g=self.game()
        g=self.land(g,1,2)
        conn=connect(self.instance)
        conn.execute("UPDATE accounts SET balance=balance+1 WHERE game_id=? AND kind='PLAYER'",
                     (g["id"],))
        conn.close()
        version=g["state_version"]
        with self.assertRaises(GameError):
            self.act(g,"BUY")
        self.assertEqual(get_game(g["id"],self.instance)["state_version"],version)
        self.assertIsNone(next(p for p in get_game(g["id"],self.instance)["properties"]
                             if p["position"]==3)["owner_id"])

    def test_snapshot_checksum_verification(self):
        g=self.game()
        conn=connect(self.instance)
        conn.execute("UPDATE games SET profile_sha256=? WHERE id=?",("0"*64,g["id"]))
        conn.close()
        with self.assertRaises(GameError):
            get_game(g["id"],self.instance)

    def test_pause_resume_and_abandon_preserves_history(self):
        g=self.game()
        g=self.act(g,"PAUSE")
        with self.assertRaises(GameError):
            self.act(g,"ROLL",die_a=1,die_b=2)
        g=self.act(g,"RESUME")
        g=self.act(g,"ABANDON",confirmation="ABANDONAR")
        self.assertEqual(g["status"],"ABANDONED")
        self.assertIsNone(current_game(self.instance))
        with self.assertRaises(GameError):
            self.act(g,"ROLL",die_a=1,die_b=2)
        self.assertIsNotNone(get_game(g["id"],self.instance))

    def test_consistent_online_backup(self):
        g=self.game()
        dest=backup_database(self.instance)
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.stat().st_mode & 0o077,0)
        conn=sqlite3.connect(dest)
        try:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM game_players").fetchone()[0],2)
        finally:
            conn.close()


if __name__=="__main__":
    unittest.main()
