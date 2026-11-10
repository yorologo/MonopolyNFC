"""Recuperación offline: staging antes de reemplazo, respaldo previo, fallo seguro."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from monopoly_nfc.db import (
    init_database, backup_database, restore_database, check_database,
    DatabaseError, connect,
)
from monopoly_nfc.engine import create_game, execute, get_game


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="monopoly-restore-test-")
        self.addCleanup(self.tmp.cleanup)
        self.instance=Path(self.tmp.name)/"instance"
        init_database(self.instance)
        self.game=create_game("DEMO_US_CLASSIC","restore-game-000000000001",self.instance)

    def register(self,key,name,icon):
        self.game=execute(self.game["id"],"JOIN",
            {"name":name,"icon":icon},key,self.game["state_version"],self.instance)

    def test_restore_existing_snapshot_is_verified_and_previous_preserved(self):
        self.register("restore-join-000000000001","Uno","🚗")
        original=get_game(self.game["id"],self.instance)["state_version"]
        backup=backup_database(self.instance)
        self.register("restore-join-000000000002","Dos","🐈")
        self.assertEqual(len(get_game(self.game["id"],self.instance)["players"]),2)
        report=restore_database(backup.name,self.instance)
        self.assertEqual(report["status"],"verified")
        self.assertTrue((self.instance/report["previous_backup"]).exists())
        after=get_game(self.game["id"],self.instance)
        self.assertEqual(after["state_version"],original)
        self.assertEqual(len(after["players"]),1)
        self.assertEqual(check_database(self.instance)["schema_version"],4)

    def test_corrupt_backup_does_not_replace_functional_database(self):
        self.register("restore-join-000000000001","Uno","🚗")
        backup=backup_database(self.instance)
        backup.write_bytes(b"not-a-sqlite-database")
        before=get_game(self.game["id"],self.instance)["state_version"]
        with self.assertRaises(Exception):
            restore_database(backup.name,self.instance)
        self.assertEqual(get_game(self.game["id"],self.instance)["state_version"],before)
        self.assertEqual(check_database(self.instance)["sqlite_integrity"],"ok")

    def test_failed_backup_leaves_no_published_or_temporary_file(self):
        from unittest.mock import patch
        from monopoly_nfc import db
        with patch.object(db, "connect", side_effect=DatabaseError("E/S simulada")):
            with self.assertRaises(DatabaseError):
                db._snapshot(self.instance)
        self.assertEqual(list(self.instance.glob("backup-*.sqlite3")), [])
        self.assertEqual(list(self.instance.glob("backup-staging-*")), [])
        self.assertEqual(check_database(self.instance)["sqlite_integrity"], "ok")

    def test_path_traversal_is_rejected(self):
        with self.assertRaises(DatabaseError):
            restore_database("../../not-allowed.sqlite3",self.instance)


if __name__=="__main__":
    unittest.main()
