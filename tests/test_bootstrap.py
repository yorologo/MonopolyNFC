"""Contratos de arranque seguro, SQLite y API local de solo lectura."""
from __future__ import annotations

import os
import sqlite3
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from monopoly_nfc import create_app  # noqa: E402
from monopoly_nfc.db import (  # noqa: E402
    DATABASE_NAME,
    DatabaseError,
    check_database,
    init_database,
)


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="monopoly-nfc-test-")
        self.addCleanup(self.temp.cleanup)
        self.instance = Path(self.temp.name) / "instance"

    def test_missing_database_fails_closed(self):
        with self.assertRaisesRegex(DatabaseError, "no inicializada"):
            check_database(self.instance)
        self.assertFalse(self.instance.exists())

    def test_explicit_initialization_and_permissions(self):
        info = init_database(self.instance)
        self.assertEqual(info["schema_version"], 4)
        self.assertEqual(info["migration_count"], 4)
        self.assertEqual(info["sqlite_integrity"], "ok")
        self.assertEqual(stat.S_IMODE(self.instance.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((self.instance / DATABASE_NAME).stat().st_mode), 0o600)

    def test_init_is_idempotent(self):
        first = init_database(self.instance)
        conn = sqlite3.connect(self.instance / DATABASE_NAME)
        try:
            applied_before = conn.execute("SELECT version, checksum, applied_at FROM schema_migrations").fetchall()
        finally:
            conn.close()
        second = init_database(self.instance)
        conn = sqlite3.connect(self.instance / DATABASE_NAME)
        try:
            applied_after = conn.execute("SELECT version, checksum, applied_at FROM schema_migrations").fetchall()
        finally:
            conn.close()
        self.assertEqual(first, second)
        self.assertEqual(applied_before, applied_after)
        self.assertEqual(len(applied_after), 4)

    def test_wal_and_foreign_keys_read_only(self):
        init_database(self.instance)
        uri = (self.instance / DATABASE_NAME).as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, isolation_level=None)
        try:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
            conn.execute("PRAGMA foreign_keys=ON")
            self.assertEqual(conn.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(conn.execute("PRAGMA quick_check").fetchone()[0], "ok")
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("CREATE TABLE should_not_exist (id INT)")
        finally:
            conn.close()

    def test_foreign_database_is_never_overwritten(self):
        self.instance.mkdir()
        path = self.instance / DATABASE_NAME
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE external_data (marker TEXT)")
        conn.execute("INSERT INTO external_data VALUES ('keep')")
        conn.commit()
        conn.close()
        with self.assertRaises(DatabaseError):
            init_database(self.instance)
        conn = sqlite3.connect(path)
        try:
            self.assertEqual(conn.execute("SELECT marker FROM external_data").fetchone(), ("keep",))
        finally:
            conn.close()

    def test_tampered_migration_checksum_rejected(self):
        init_database(self.instance)
        conn = sqlite3.connect(self.instance / DATABASE_NAME)
        conn.execute("UPDATE schema_migrations SET checksum = ?", ("0" * 64,))
        conn.commit()
        conn.close()
        with self.assertRaisesRegex(DatabaseError, "checksums"):
            check_database(self.instance)
        with self.assertRaisesRegex(DatabaseError, "checksums"):
            init_database(self.instance)

    def test_broad_permissions_fail_closed(self):
        init_database(self.instance)
        path = self.instance / DATABASE_NAME
        os.chmod(path, 0o644)
        with self.assertRaisesRegex(DatabaseError, "privados"):
            check_database(self.instance)

    def test_symlink_to_external_database_rejected(self):
        self.instance.mkdir()
        external = Path(self.temp.name) / "other.sqlite3"
        external.write_bytes(b"do not change")
        (self.instance / DATABASE_NAME).symlink_to(external)
        with self.assertRaisesRegex(DatabaseError, "Ruta SQLite"):
            init_database(self.instance)
        self.assertEqual(external.read_bytes(), b"do not change")

    def test_incomplete_schema_never_reports_ready(self):
        init_database(self.instance)
        conn = sqlite3.connect(self.instance / DATABASE_NAME)
        try:
            conn.execute("DROP TABLE audit_log")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(DatabaseError, "Estructura SQLite incompatible"):
            check_database(self.instance)
        app = create_app({"TESTING": True, "INSTANCE_PATH": self.instance})
        response = app.test_client().get("/api/v1/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["status"], "unavailable")

    def test_missing_index_never_reports_ready(self):
        init_database(self.instance)
        conn = sqlite3.connect(self.instance / DATABASE_NAME)
        try:
            conn.execute("DROP INDEX one_unfinished_game")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(DatabaseError, "Estructura SQLite incompatible"):
            check_database(self.instance)

    def test_failed_bootstrap_does_not_publish_partial_db(self):
        from unittest.mock import patch
        from monopoly_nfc import db
        migrations = db._migrations()
        broken = [migrations[0], (2, "0" * 64, "THIS IS INVALID SQL;")]
        with patch.object(db, "_migrations", return_value=broken):
            with self.assertRaises(DatabaseError):
                init_database(self.instance)
        self.assertFalse((self.instance / DATABASE_NAME).exists())
        self.assertEqual(list(self.instance.glob("init-staging-*")), [])
        self.assertEqual(init_database(self.instance)["schema_version"], 4)

    def test_api_read_only_and_health(self):
        init_database(self.instance)
        app = create_app({"TESTING": True, "INSTANCE_PATH": self.instance})
        client = app.test_client()
        response = client.get("/api/v1/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "ready")
        self.assertEqual(response.json["database"]["schema_version"], 4)
        self.assertIs(response.json["gameplay_available"], True)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
        self.assertEqual(client.get("/").status_code, 200)
        self.assertEqual(client.post("/api/v1/health").status_code, 403)
        self.assertEqual(client.post("/").status_code, 405)
        self.assertEqual(client.get("/api/v1/games").status_code, 405)

    def test_untrusted_hosts_rejected(self):
        init_database(self.instance)
        app = create_app({"TESTING": True, "INSTANCE_PATH": self.instance})
        client = app.test_client()
        self.assertEqual(client.get("/api/v1/health", headers={"Host": "evil.invalid"}).status_code, 400)
        self.assertEqual(client.get("/api/v1/health", headers={"Host": "localhost:8081"}).status_code, 200)

    def test_uninitialized_health_returns_503_without_creating_db(self):
        app = create_app({"TESTING": True, "INSTANCE_PATH": self.instance})
        response = app.test_client().get("/api/v1/health")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json["schema_ready"])
        self.assertFalse(self.instance.exists())


if __name__ == "__main__":
    unittest.main()
