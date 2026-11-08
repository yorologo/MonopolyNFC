"""Prueba migración v1→v2 contra copia histórica, sin pérdida ni sobrescritura."""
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
        self.assertEqual(result["schema_version"],2)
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
        self.assertEqual(check_database(self.instance)["schema_version"],2)
        self.assertNotIn("backup_created",upgrade_database(self.instance))
        current=sqlite3.connect(self.instance/"monopoly.sqlite3")
        try:
            original=current.execute("SELECT checksum FROM schema_migrations WHERE version=1").fetchone()[0]
            self.assertEqual(original,_migrations()[0][1])
            self.assertEqual(current.execute("SELECT COUNT(*) FROM games").fetchone()[0],0)
        finally:
            current.close()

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
