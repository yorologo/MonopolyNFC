"""Casos de insolvencia, cárcel y subasta tras quiebra en partida DEMO."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.db import connect, init_database
from monopoly_nfc.engine import create_game,execute,_game,_event,_transfer,GameError


class DebtTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="monopoly-debts-")
        self.addCleanup(self.temp.cleanup)
        self.instance=Path(self.temp.name)/"instance"
        init_database(self.instance)
        self.seq=0
        self.g=create_game("DEMO_US_CLASSIC","debts-game-000000000001",self.instance)
        self.act("JOIN",name="Uno",icon="🚗")
        self.act("JOIN",name="Dos",icon="🐈")
        self.act("START")

    def key(self):
        self.seq+=1
        return "debt-action-%012d"%self.seq

    def act(self,action,**payload):
        self.g=execute(self.g["id"],action,payload,self.key(),self.g["state_version"],self.instance)
        return self.g

    def fixture_cash(self,retained):
        """Gasto de jugador a banco con ledger equilibrado para pruebas."""
        p=self.g["players"][0]
        conn=connect(self.instance)
        conn.execute("BEGIN IMMEDIATE")
        current=_game(conn,self.g["id"])
        ev=_event(conn,current,"TEST_SPEND",p["id"],{"amount":p["balance"]-retained})
        _transfer(conn,current,ev,p["id"],None,p["balance"]-retained,
                  "testspend:"+ev,self.key())
        conn.commit()
        conn.close()

    def fixture_position(self,pos):
        conn=connect(self.instance)
        conn.execute("UPDATE game_players SET position=? WHERE id=?",(pos,self.g["players"][0]["id"]))
        conn.close()

    def fixture_owner(self,pos):
        conn=connect(self.instance)
        conn.execute("UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=?",
                     (self.g["players"][0]["id"],self.g["id"],pos))
        conn.close()

    def test_tax_insolvency_mortgage_then_pay_entire_debt(self):
        self.fixture_cash(100)
        self.fixture_position(1)
        self.fixture_owner(24) # 120 hipotecarios
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE") # casilla 4, impuesto 200
        self.assertEqual(self.g["pending"]["kind"],"DEBT")
        self.assertEqual(self.g["debts"][0]["amount"],200)
        with self.assertRaises(GameError):
            self.act("PAY_DEBT",debt_id=self.g["debts"][0]["id"])
        self.act("MORTGAGE",position=24)
        self.assertEqual(self.g["players"][0]["balance"],220)
        self.act("PAY_DEBT",debt_id=self.g["debts"][0]["id"])
        self.assertEqual(self.g["players"][0]["balance"],20)
        self.assertEqual(self.g["debts"],[])
        self.assertIsNone(self.g["pending"])
        self.act("END_TURN")
        self.assertEqual(self.g["turn_order"],1)

    def test_bankruptcy_liquidation_queues_bank_auction_and_finishes(self):
        self.fixture_cash(0)
        self.fixture_position(1)
        self.fixture_owner(1) # valor hipotecario 30, inferior a impuesto 200
        self.act("ROLL",die_a=1,die_b=2)
        self.act("CONFIRM_MOVE")
        self.assertEqual(self.g["pending"]["kind"],"DEBT")
        self.act("BANKRUPTCY",player_id=self.g["players"][0]["id"],confirmation="QUIEBRA")
        self.assertEqual(self.g["players"][0]["status"],"BANKRUPT")
        self.assertEqual(self.g["pending"]["kind"],"BANK_AUCTION_QUEUE")
        for item in self.g["physical_actions"]:
            self.act("CONFIRM_PHYSICAL",physical_id=item["id"])
        self.act("NEXT_BANK_AUCTION")
        self.assertEqual(self.g["pending"]["kind"],"AUCTION")
        self.act("CLOSE_AUCTION")
        self.assertIsNone(self.g["pending"])
        self.act("END_TURN")
        self.assertEqual(self.g["status"],"FINISHED")

    def test_jail_fine_after_insufficient_cash_then_mortgage_unblocks_roll(self):
        self.fixture_cash(10)
        self.fixture_owner(24)
        conn=connect(self.instance)
        conn.execute("UPDATE game_players SET in_jail=1 WHERE id=?",
                     (self.g["players"][0]["id"],))
        conn.close()
        self.act("JAIL_PAY")
        self.assertEqual(self.g["pending"]["kind"],"DEBT")
        self.act("MORTGAGE",position=24)
        self.act("PAY_DEBT",debt_id=self.g["debts"][0]["id"])
        self.assertFalse(self.g["players"][0]["in_jail"])
        self.assertEqual(self.g["turn_state"],"AWAITING_ROLL")
        self.act("ROLL",die_a=1,die_b=2)
        self.assertEqual(self.g["pending"]["kind"],"MOVE_CONFIRM")


if __name__=="__main__":
    unittest.main()
