"""Relación correcta: tarjetas NFC permanentes y jugadores efímeros por partida."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from sys import path as syspath

syspath.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from monopoly_nfc.db import init_database, connect
from monopoly_nfc.engine import create_game, execute, GameError
from monopoly_nfc.nfc import prepare, verify, resolve, list_player_cards


class GameCardBindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="monopoly-nfc-card-scope-")
        self.addCleanup(self.temp.cleanup)
        self.instance = Path(self.temp.name) / "instance"
        init_database(self.instance)
        self.number = 0

    def key(self):
        self.number += 1
        return f"card-scope-00000000-{self.number:04d}"

    def add_card(self, kind="PLAYER", *, position=None):
        result = prepare(kind, self.key(),
                         "DEMO_US_CLASSIC" if kind=="PROPERTY" else None,
                         position, self.instance)
        verify(result["tag_id"], result["payload"], self.instance)
        return result

    def move(self, game, action, data=None):
        return execute(game["id"], action, data or {}, self.key(),
                       game["state_version"], self.instance)

    def test_cards_reusable_by_different_people_and_icons_on_next_game(self):
        first_card = self.add_card()
        second_card = self.add_card()
        property_card = self.add_card("PROPERTY", position=3)
        all_cards = list_player_cards(self.instance)
        self.assertEqual(len(all_cards), 2)
        self.assertTrue(all(c["available"] for c in all_cards))
        self.assertNotIn(first_card["payload"], str(all_cards))
        self.assertNotIn("name", str(all_cards))

        game_a = create_game("DEMO_US_CLASSIC", self.key(), self.instance,
                             require_player_cards=True)
        self.assertTrue(game_a["require_player_cards"])
        with self.assertRaises(GameError) as error:
            self.move(game_a, "JOIN", {"name":"Ana","icon":"🚗"})
        self.assertEqual(error.exception.code, "PLAYER_CARD_REQUIRED")

        game_a = self.move(game_a, "JOIN", {
            "name":"Ana","icon":"🚗","nfc_token":first_card["payload"]})
        self.assertEqual(game_a["players"][0]["card_id"], first_card["tag_id"])
        self.assertEqual(game_a["players"][0]["balance"], 1500)

        with self.assertRaises(GameError) as error:
            self.move(game_a, "JOIN", {
                "name":"Beto","icon":"🎩","nfc_token":first_card["payload"]})
        self.assertEqual(error.exception.code, "PLAYER_CARD_IN_USE")

        cards_during = list_player_cards(self.instance)
        self.assertFalse(next(c for c in cards_during if c["card_id"] == first_card["tag_id"])["available"])
        self.assertTrue(next(c for c in cards_during if c["card_id"] == second_card["tag_id"])["available"])

        game_a = self.move(game_a, "JOIN", {
            "name":"Beto","icon":"🎩","nfc_token":second_card["payload"]})
        game_a = self.move(game_a, "START")
        self.assertEqual(game_a["status"],"ACTIVE")
        game_a = self.move(game_a,"ABANDON",{"confirmation":"ABANDONAR"})
        self.assertEqual(game_a["status"],"ABANDONED")
        self.assertTrue(all(c["available"] for c in list_player_cards(self.instance)))

        game_b = create_game("DEMO_US_CLASSIC", self.key(), self.instance,
                             require_player_cards=True)
        self.assertEqual(game_b["players"], [])
        self.assertEqual({p["owner_id"] for p in game_b["properties"]},{None})
        game_b = self.move(game_b, "JOIN", {
            "name":"Visitante 1","icon":"🐈","nfc_token":second_card["payload"]})
        game_b = self.move(game_b, "JOIN", {
            "name":"Visitante 2","icon":"🚢","nfc_token":first_card["payload"]})
        self.assertEqual([p["name"] for p in game_b["players"]],["Visitante 1","Visitante 2"])
        self.assertEqual([p["balance"] for p in game_b["players"]],[1500,1500])
        self.assertEqual([p["card_id"] for p in game_b["players"]],
                         [second_card["tag_id"],first_card["tag_id"]])
        self.assertEqual(resolve(property_card["payload"],self.instance)["position"],3)
        conn=connect(self.instance,readonly=True)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM nfc_tags").fetchone()[0],3)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM games").fetchone()[0],2)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM game_players").fetchone()[0],4)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM game_properties").fetchone()[0],56)
        finally:
            conn.close()

    def test_nfc_game_requires_two_verified_cards_before_creating_game(self):
        self.add_card()
        with self.assertRaises(GameError) as err:
            create_game("DEMO_US_CLASSIC", self.key(), self.instance,
                        require_player_cards=True)
        self.assertEqual(err.exception.code,"PLAYER_CARDS_REQUIRED")
        conn=connect(self.instance,readonly=True)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM games").fetchone()[0],0)
        finally:
            conn.close()

    def test_demo_without_tags_still_available_and_does_not_inherit_person(self):
        game = create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        self.assertFalse(game["require_player_cards"])
        game = self.move(game,"JOIN",{"name":"Invitado","icon":"🚗"})
        self.assertIsNone(game["players"][0]["card_id"])
        self.assertEqual(game["players"][0]["balance"],1500)

    def test_creation_key_cannot_switch_game_card_mode(self):
        self.add_card()
        self.add_card()
        key=self.key()
        original=create_game("DEMO_US_CLASSIC",key,self.instance,require_player_cards=True)
        repeated=create_game("DEMO_US_CLASSIC",key,self.instance,require_player_cards=True)
        self.assertEqual(original,repeated)
        with self.assertRaises(GameError) as err:
            create_game("DEMO_US_CLASSIC",key,self.instance,require_player_cards=False)
        self.assertEqual(err.exception.code,"IDEMPOTENCY_CONFLICT")

    def test_sqlite_rejects_invalid_card_assignment_even_without_api(self):
        import sqlite3
        self.add_card()
        wrong_card=self.add_card("PROPERTY",position=1)
        g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        conn=connect(self.instance)
        try:
            for invalid in (wrong_card["tag_id"],"tag-not-created"):
                with self.subTest(card=invalid):
                    with self.assertRaises(sqlite3.IntegrityError):
                        conn.execute("""INSERT INTO game_players
                          (id,game_id,name,icon,turn_order,nfc_tag_id)
                          VALUES (?,?,?,?,?,?)""",
                          ("invalid-test",g["id"],"Persona","🚗",0,invalid))
                    conn.rollback()
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM game_players WHERE game_id=?",
                (g["id"],)).fetchone()[0],0)
        finally:
            conn.close()

    def test_create_rejects_non_boolean_card_requirement(self):
        for value in ("true",1,None,[],{}):
            with self.subTest(value=value):
                with self.assertRaises(GameError):
                    create_game("DEMO_US_CLASSIC",self.key(),self.instance,
                                require_player_cards=value)


if __name__ == "__main__":
    unittest.main()
