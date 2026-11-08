"""Aceptación obligatoria: partidas completas de 2, 4 y 6 participantes.

No basta con superar N movimientos: exige WINNER/FINISHED, liquidez,
invariantes contables e inventario físico, sin bloqueos inesperados.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from audit_three_games import ThreeGameRunner


class CompleteClassicGamesTests(unittest.TestCase):
    def test_three_game_sizes_reach_one_winner(self):
        with tempfile.TemporaryDirectory(prefix="monopoly-acceptance-") as t:
            for n,seed in ((2,20261108),(4,20261109),(6,20261110)):
                with self.subTest(players=n,seed=seed):
                    runner=ThreeGameRunner(n,seed,Path(t))
                    result=runner.run()
                    self.assertIsNone(result["blocked"],result)
                    self.assertEqual(result["status"],"FINISHED",result)
                    self.assertEqual(result["remaining_players"],1,result)
                    self.assertEqual(result["bankrupt_players"],n-1,result)
                    self.assertEqual(result["financial_ledger_unbalanced_transactions"],0,result)
                    self.assertEqual(result["sum_all_account_balances"],0,result)
                    self.assertGreater(result["rolls"],50)
                    self.assertGreater(result["actions"],200)
                    self.assertFalse(result["unexpected_errors"],result)
                    self.assertTrue(0<=result["houses_bank"]<=32)
                    self.assertTrue(0<=result["hotels_bank"]<=12)
                    print("COMPLETE_GAME_PASS",
                          f"players={n} seed={seed} actions={result['actions']} "
                          f"turns={result['turn_number']} rolls={result['rolls']}",
                          flush=True)


if __name__=="__main__":
    unittest.main()
