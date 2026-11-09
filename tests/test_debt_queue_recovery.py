"""Continuidad de cartas tras intereses heredados y subastas del banco."""
from __future__ import annotations

import json
import unittest
from contextlib import closing

import test_classic_regressions as fixtures
from monopoly_nfc.engine import get_game
from monopoly_nfc.db import connect


class DebtQueueRecoveryTests(unittest.TestCase):
    def new_case(self, players=3):
        case = fixtures.ClassicRegressionTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.start(players=players)
        return case

    def seed_debts(self, case, obligations, **context):
        with closing(connect(case.instance)) as conn, conn:
            for i, (debtor, creditor, amount, cause) in enumerate(obligations):
                conn.execute("""INSERT INTO debts
                    (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
                    VALUES(?,?,?,?,?,?,'OPEN',datetime('now'))""",
                    (f"legacy-debt-{i}", case.game["id"], debtor, creditor, amount, cause))
            pending = dict(kind="DEBT", debt_id="legacy-debt-0",
                           resume_turn_state="AWAITING_ROLL", **context)
            conn.execute("UPDATE games SET pending_json=?,turn_state='BLOCKED' WHERE id=?",
                         (json.dumps(pending), case.game["id"]))
        case.game = get_game(case.game["id"], case.instance)

    def test_paid_jail_fine_releases_player_before_other_debts_are_paid(self):
        case = self.new_case()
        debtor, creditor, _ = [p["id"] for p in case.game["players"]]
        with closing(connect(case.instance)) as conn:
            conn.execute("UPDATE game_players SET position=10,in_jail=1 WHERE id=?", (debtor,))
        self.seed_debts(case, [(debtor, None, 50, "jailpay:legacy"),
                               (debtor, creditor, 10, "legacy:other")])
        case.act("PAY_DEBT", debt_id="legacy-debt-0")
        self.assertFalse(case.game["players"][0]["in_jail"])
        self.assertEqual(case.game["turn_state"], "BLOCKED")
        case.act("PAY_DEBT", debt_id="legacy-debt-1")
        self.assertEqual(case.game["turn_state"], "AWAITING_ROLL")
        case.act("ROLL", die_a=1, die_b=2)

    def test_third_jail_roll_survives_other_debt_payment_in_either_order(self):
        for order in ((0, 1), (1, 0)):
            with self.subTest(order=order):
                case = self.new_case()
                debtor, creditor, _ = [p["id"] for p in case.game["players"]]
                with closing(connect(case.instance)) as conn:
                    conn.execute("UPDATE game_players SET position=10,in_jail=1,jail_attempts=2 WHERE id=?",
                                 (debtor,))
                self.seed_debts(case, [(debtor, None, 50, "jailthird:legacy"),
                                       (debtor, creditor, 10, "legacy:other")], jail_dice=[1, 2])
                case.act("PAY_DEBT", debt_id=f"legacy-debt-{order[0]}")
                case.game = get_game(case.game["id"], case.instance)
                case.act("PAY_DEBT", debt_id=f"legacy-debt-{order[1]}")
                self.assertFalse(case.game["players"][0]["in_jail"])
                self.assertEqual(case.game["pending"]["kind"], "MOVE_CONFIRM")
                self.assertEqual(case.game["pending"]["destination"], 13)
                case.act("CONFIRM_MOVE")
                self.assertEqual(case.game["players"][0]["position"], 13)
                case.act("OPEN_AUCTION")
                case.act("CLOSE_AUCTION")
                self.assertEqual(case.game["turn_state"], "READY_END")

    def test_third_jail_roll_without_verified_dice_stays_blocked(self):
        case = self.new_case()
        debtor = case.game["players"][0]["id"]
        self.seed_debts(case, [(debtor, None, 50, "jailthird:legacy")])
        balance = case.game["players"][0]["balance"]
        case.reject("JAIL_CONTEXT_UNVERIFIED", "PAY_DEBT", debt_id="legacy-debt-0")
        self.assertEqual(get_game(case.game["id"], case.instance)["players"][0]["balance"], balance)

    def test_bankruptcy_resumes_another_insolvent_debtors_existing_debt(self):
        case = self.new_case(players=4)
        first, second, creditor, _ = [p["id"] for p in case.game["players"]]
        case.fixture_spend(first, 0)
        case.fixture_spend(second, 0)
        self.seed_debts(case, [(first, creditor, 50, "legacy:first"),
                               (second, creditor, 50, "legacy:second")])
        case.act("BANKRUPTCY", player_id=first, confirmation="QUIEBRA")
        self.confirm_physical(case)
        self.assertIsNotNone(case.game["pending"])
        self.assertEqual(case.game["pending"]["debt_id"], "legacy-debt-1")
        case.act("BANKRUPTCY", player_id=second, confirmation="QUIEBRA")
        self.confirm_physical(case)
        self.assertEqual(case.game["debts"], [])
        case.act("END_TURN")
        self.assertEqual(case.game["turn_order"], 2)

    def test_bank_auction_completion_resumes_another_debtors_debt(self):
        case = self.new_case(players=4)
        first, second, creditor, _ = [p["id"] for p in case.game["players"]]
        case.fixture_owner(3, first)
        case.fixture_spend(first, 0)
        case.fixture_spend(second, 0)
        self.seed_debts(case, [(first, None, 50, "legacy:bank"),
                               (second, creditor, 50, "legacy:second")])
        case.act("BANKRUPTCY", player_id=first, confirmation="QUIEBRA")
        self.confirm_physical(case)
        case.act("NEXT_BANK_AUCTION")
        case.act("CLOSE_AUCTION")
        self.assertEqual(case.game["pending"]["debt_id"], "legacy-debt-1")
        case.act("BANKRUPTCY", player_id=second, confirmation="QUIEBRA")
        self.confirm_physical(case)
        case.act("END_TURN")
        self.assertEqual(case.game["turn_order"], 2)

    def test_multiple_creditors_can_be_paid_fully_after_mortgaging(self):
        case = self.new_case()
        debtor, first, second = [p["id"] for p in case.game["players"]]
        case.fixture_owner(3, debtor)
        case.fixture_spend(debtor, 0)
        self.seed_debts(case, [(debtor, first, 10, "legacy:first"),
                               (debtor, second, 20, "legacy:second")])
        case.act("MORTGAGE", position=3)
        case.act("PAY_DEBT", debt_id="legacy-debt-0")
        case.act("PAY_DEBT", debt_id="legacy-debt-1")
        self.assertEqual([p["balance"] for p in case.game["players"]], [0, 1510, 1520])
        self.assertEqual(case.game["debts"], [])
        self.assertIsNone(case.game["pending"])
        self.assertEqual(case.game["turn_state"], "AWAITING_ROLL")

    def test_card_queue_survives_chained_bankruptcies_and_bank_auctions(self):
        for with_bids in (False, True):
            with self.subTest(with_bids=with_bids):
                case = fixtures.ClassicRegressionTests()
                case.setUp()
                try:
                    game = case.start(players=4)
                    debtor, creditor, buyer, _ = [p["id"] for p in game["players"]]
                    for position in (1, 3):
                        case.fixture_owner(position, debtor)
                        case.act("MORTGAGE", position=position)
                    case.fixture_spend(debtor, 0)
                    case.fixture_spend(creditor, 0)
                    case.act("ROLL", die_a=3, die_b=4)
                    case.act("CONFIRM_MOVE")
                    case.act("CHOOSE_CARD", card_id="CH-11")
                    case.act("CONTINUE_CARD")
                    queued = case.game["pending"]["card_queue"]
                    self.assertEqual(len(queued), 2)
                    case.act("BANKRUPTCY", player_id=debtor, confirmation="QUIEBRA")
                    self.assertEqual(case.game["debts"][0]["amount"], 6)
                    self.confirm_physical(case)
                    case.act("BANKRUPTCY", player_id=creditor, confirmation="QUIEBRA")
                    self.assertEqual(case.game["pending"]["kind"], "BANK_AUCTION_QUEUE")
                    self.assertEqual(case.game["pending"].get("card_queue"), queued)
                    self.confirm_physical(case)
                    case.game = get_game(game["id"], case.instance)
                    case.act("NEXT_BANK_AUCTION")
                    for position in (1, 3):
                        case.game = get_game(game["id"], case.instance)
                        self.assertEqual(case.game["pending"]["position"], position)
                        self.assertEqual(case.game["pending"].get("card_queue"), queued)
                        if with_bids:
                            case.act("BID", player_id=buyer, amount=1)
                        case.act("CLOSE_AUCTION")
                        self.confirm_physical(case)
                    case.game = get_game(game["id"], case.instance)
                    self.assertEqual(case.game["pending"]["kind"], "CARD_QUEUE")
                    self.assertEqual(case.game["pending"]["queue"], queued)
                    case.act("CONTINUE_CARD")
                    case.act("CONTINUE_CARD")
                    self.assertIsNone(case.game["pending"])
                    self.assertEqual(sum(h["kind"] == "CARD_PAYMENT_SKIPPED"
                                         for h in case.game["history"]), 2)
                    self.assertEqual(case.game["debts"], [])
                    case.act("END_TURN")
                    self.assertEqual(case.game["turn_order"], 2)
                    self.assertEqual(case.game["turn_state"], "AWAITING_ROLL")
                finally:
                    case.doCleanups()

    @staticmethod
    def confirm_physical(case):
        for item in case.game["physical_actions"]:
            case.act("CONFIRM_PHYSICAL", physical_id=item["id"])


if __name__ == "__main__":
    unittest.main()
