"""Pruebas de migración histórica v1/v2→v3 sin pérdida de partidas ni tarjetas."""
from __future__ import annotations

import hashlib
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.db import (
    _migrations, check_database, upgrade_database, DatabaseError,
)


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="monopoly-legacy-test-")
        self.addCleanup(self.temp.cleanup)
        self.instance=Path(self.temp.name)/"instance"
        self.instance.mkdir(mode=0o700)
        path=self.instance/"monopoly.sqlite3"
        conn=sqlite3.connect(path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        version,sha,sql=_migrations()[0]
        conn.executescript("BEGIN IMMEDIATE;\n"+sql+"\n"+
            "INSERT INTO schema_migrations(version,checksum,applied_at) "+
            f"VALUES (1,'{sha}','2026-11-07T00:00:00+00:00');\n"+
            "PRAGMA user_version=1;\nCOMMIT;")
        conn.close()
        path.chmod(0o600)

    def test_existing_v1_requires_explicit_migration_and_backup(self):
        with self.assertRaisesRegex(DatabaseError,"Migraciones pendientes"):
            check_database(self.instance)
        result=upgrade_database(self.instance)
        self.assertEqual(result["schema_version"],4)
        backup=self.instance/result["backup_created"]
        self.assertTrue(backup.is_file())
        self.assertEqual(backup.stat().st_mode & 0o077,0)
        previous=sqlite3.connect(backup)
        try:
            self.assertEqual(previous.execute("PRAGMA user_version").fetchone()[0],1)
            self.assertIsNone(previous.execute(
                "SELECT 1 FROM sqlite_master WHERE name='games'").fetchone())
        finally:
            previous.close()
        self.assertEqual(check_database(self.instance)["schema_version"],4)
        self.assertNotIn("backup_created",upgrade_database(self.instance))
        current=sqlite3.connect(self.instance/"monopoly.sqlite3")
        try:
            original=current.execute("SELECT checksum FROM schema_migrations WHERE version=1").fetchone()[0]
            self.assertEqual(original,_migrations()[0][1])
            self.assertEqual(current.execute("SELECT COUNT(*) FROM games").fetchone()[0],0)
        finally:
            current.close()

    def test_v2_game_and_permanent_cards_survive_v3(self):
        from monopoly_nfc.catalog import load_profile, profile_digest
        from monopoly_nfc.engine import get_game
        from monopoly_nfc.nfc import list_player_cards
        path = self.instance / "monopoly.sqlite3"
        conn = sqlite3.connect(path)
        try:
            version, checksum, script = _migrations()[1]
            conn.executescript(
                "BEGIN IMMEDIATE;\n" + script + "\n" +
                "INSERT INTO schema_migrations(version,checksum,applied_at) " +
                f"VALUES (2,'{checksum}','2026-11-07T00:00:00+00:00');\n" +
                "PRAGMA user_version=2;\nCOMMIT;")
            profile = load_profile("DEMO_US_CLASSIC")
            raw, digest = profile_digest(profile)
            conn.execute("""INSERT INTO games
              (id,status,mode,edition_id,profile_json,profile_sha256,created_at)
              VALUES (?,'REGISTERING','DEMO',?,?,?,?)""",
              ("g-legacy", profile["id"], raw, digest,"2026-11-07T00:00:00Z"))
            conn.execute("""INSERT INTO accounts(id,game_id,kind,balance)
                VALUES ('bank-legacy','g-legacy','BANK',0)""")
            for title in profile["properties"]:
                conn.execute("INSERT INTO game_properties(game_id,position) VALUES (?,?)",
                             ("g-legacy",title["position"]))
            conn.execute("""INSERT INTO nfc_tags(id,token,kind,status,created_at)
                VALUES ('card-legacy',?,'PLAYER','ACTIVE',?)""",
                ("a"*32,"2026-11-07T00:00:00Z"))
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(DatabaseError,"Migraciones pendientes"):
            check_database(self.instance)
        result=upgrade_database(self.instance)
        self.assertEqual(result["schema_version"],4)
        backup=sqlite3.connect(self.instance / result["backup_created"])
        try:
            self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0],2)
        finally:
            backup.close()
        recovered=get_game("g-legacy",self.instance)
        self.assertFalse(recovered["require_player_cards"])
        self.assertEqual(recovered["status"],"REGISTERING")
        self.assertEqual(len(recovered["properties"]),28)
        cards=list_player_cards(self.instance)
        self.assertEqual(cards[0]["card_id"],"card-legacy")
        self.assertTrue(cards[0]["available"])

    def test_v3_card_held_without_identity_blocks_upgrade_safely(self):
        from monopoly_nfc.engine import create_game,execute
        # El fixture monta primero una partida válida y reproduce el problema
        # histórico de v3: contador de cartas sin identidad física.
        upgrade_database(self.instance)
        g=create_game("DEMO_US_CLASSIC","v3-held-game-00000001",self.instance)
        g=execute(g["id"],"JOIN",{"name":"Uno","icon":"🚗"},
                  "v3-held-join-0000001",g["state_version"],self.instance)
        db=self.instance/"monopoly.sqlite3"
        conn=sqlite3.connect(db)
        try:
            conn.execute("UPDATE game_players SET held_jail_cards=1 WHERE game_id=?",(g["id"],))
            conn.execute("DROP TABLE game_held_jail_cards")
            conn.execute("DELETE FROM schema_migrations WHERE version=4")
            conn.execute("PRAGMA user_version=3")
            conn.commit()
        finally:conn.close()
        with self.assertRaisesRegex(DatabaseError,"Migración falló"):
            upgrade_database(self.instance)
        conn=sqlite3.connect(db)
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],3)
            self.assertEqual(conn.execute("SELECT held_jail_cards FROM game_players").fetchone()[0],1)
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='game_held_jail_cards'").fetchone())
        finally:conn.close()
        self.assertTrue(list(self.instance.glob("backup-*.sqlite3")))

    def test_failing_later_migration_keeps_original_schema(self):
        from unittest.mock import patch
        from monopoly_nfc import db
        migrations = db._migrations()
        broken = [migrations[0], migrations[1],
                  (3, "0" * 64, "THIS IS INVALID SQL;"), migrations[3]]
        with patch.object(db, "_migrations", return_value=broken):
            with self.assertRaises(DatabaseError):
                upgrade_database(self.instance)
        conn = sqlite3.connect(self.instance / "monopoly.sqlite3")
        try:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM sqlite_master WHERE name='games'").fetchone())
        finally:
            conn.close()
        self.assertEqual(list(self.instance.glob("upgrade-staging-*")), [])
        self.assertEqual(len(list(self.instance.glob("backup-*.sqlite3"))), 1)
        self.assertEqual(upgrade_database(self.instance)["schema_version"], 4)

    def test_rollback_backup_requires_compatible_software(self):
        result = upgrade_database(self.instance)
        from monopoly_nfc.db import restore_database
        with self.assertRaisesRegex(DatabaseError, "Migraciones pendientes|esquema diferente"):
            restore_database(result["backup_created"], self.instance)
        self.assertEqual(check_database(self.instance)["schema_version"], 4)

    def test_tampered_legacy_checksum_never_migrates(self):
        path=self.instance/"monopoly.sqlite3"
        conn=sqlite3.connect(path)
        conn.execute("UPDATE schema_migrations SET checksum=? WHERE version=1",("f"*64,))
        conn.commit()
        conn.close()
        with self.assertRaises(DatabaseError):
            upgrade_database(self.instance)
        files=list(self.instance.glob("backup-*.sqlite3"))
        self.assertEqual(files,[])
        conn=sqlite3.connect(path)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0],1)
        conn.close()


if __name__=="__main__":
    unittest.main()
