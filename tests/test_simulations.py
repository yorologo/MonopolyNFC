"""Secuencias de juego reproducibles de dos, cuatro y seis jugadores."""
from __future__ import annotations

import random
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.db import init_database
from monopoly_nfc.engine import create_game,execute,GameError


class SimulatedPlayTests(unittest.TestCase):
    def _simulate(self,n,seed,limit=250):
        rnd=random.Random(seed)
        with tempfile.TemporaryDirectory(prefix="monopoly-sim-") as tmp:
            instance=Path(tmp)/"instance"
            init_database(instance)
            counter=0
            def key():
                nonlocal counter
                counter+=1
                return "sim-%02d-%06d-%012d"%(n,seed,counter)
            game=create_game("DEMO_US_CLASSIC",key(),instance)
            icons=["🚗","🎩","🐈","🚢","🐕","🧵"]
            def act(action,**data):
                nonlocal game
                game=execute(game["id"],action,data,key(),game["state_version"],instance)
            for i in range(n):
                act("JOIN",name="P"+str(i+1),icon=icons[i])
            act("START")
            for step in range(limit):
                if game["status"]=="FINISHED":
                    break
                physical=game["physical_actions"]
                if physical:
                    act("CONFIRM_PHYSICAL",physical_id=physical[0]["id"])
                    continue
                pending=game["pending"]
                if pending:
                    kind=pending["kind"]
                    if kind=="MOVE_CONFIRM": act("CONFIRM_MOVE")
                    elif kind=="PURCHASE_DECISION":
                        pos=pending["position"]
                        cost=next(p["price"] for p in game["properties"] if p["position"]==pos)
                        active=next(p for p in game["players"] if p["turn_order"]==game["turn_order"])
                        if active["balance"]>=cost and rnd.random()<.7: act("BUY")
                        else: act("OPEN_AUCTION")
                    elif kind=="AUCTION": act("CLOSE_AUCTION")
                    elif kind=="CARD_SELECT":
                        # Incluir cartas de distintos efectos, con semilla reproducible.
                        card=rnd.choice(game["cards"][pending["deck"]])
                        act("CHOOSE_CARD",card_id=card["id"])
                    elif kind=="CARD_QUEUE":act("CONTINUE_CARD")
                    elif kind=="TAX_CHOICE":act("CHOOSE_TAX",choice="FIXED")
                    elif kind=="RENT_DICE":
                        act("RENT_DICE",die_a=rnd.randint(1,6),die_b=rnd.randint(1,6))
                    elif kind=="BANK_AUCTION_QUEUE":act("NEXT_BANK_AUCTION")
                    elif kind=="DEBT":
                        debt=next(d for d in game["debts"] if d["id"]==pending["debt_id"])
                        person=next(p for p in game["players"] if p["id"]==debt["debtor_id"])
                        if person["balance"]>=debt["amount"]:
                            act("PAY_DEBT",debt_id=debt["id"])
                        else:
                            mortgage=next((p for p in game["properties"] if
                                p["owner_id"]==person["id"] and not p["mortgaged"] and
                                p["level"]==0),None)
                            if mortgage:
                                act("MORTGAGE",position=mortgage["position"])
                            else:
                                raise AssertionError("Deuda sin liquidez legal en simulador; "
                                                     "revisar bancarrota: "+str(game["debts"]))
                    elif kind=="ADMIN_REVIEW":
                        break # Fallo seguro sin nuevo efecto financiero.
                    else:
                        self.fail("Operación pendiente desconocida "+kind)
                elif game["turn_state"]=="READY_END":
                    act("END_TURN")
                elif game["turn_state"]=="AWAITING_ROLL":
                    current=next(p for p in game["players"] if p["turn_order"]==game["turn_order"])
                    if current["in_jail"]:
                        if current["balance"]>=50:act("JAIL_PAY")
                        else:act("JAIL_ROLL",die_a=rnd.randint(1,6),die_b=rnd.randint(1,6))
                    else:act("ROLL",die_a=rnd.randint(1,6),die_b=rnd.randint(1,6))
                else: self.fail("Estado de turno no previsto: "+game["turn_state"])
            self.assertGreater(game["state_version"],60)
            self.assertEqual(len(game["players"]),n)
            self.assertEqual(game["bank"]["houses"],32)
            self.assertEqual(game["bank"]["hotels"],12)
            return game

    def test_simulated_two_players(self):
        self._simulate(2,11)

    def test_simulated_four_players(self):
        self._simulate(4,42)

    def test_simulated_six_players(self):
        self._simulate(6,99)


if __name__=="__main__":unittest.main()
