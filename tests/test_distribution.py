"""El wheel instalado funciona fuera del checkout, sin PYTHONPATH ni datos reales."""
from __future__ import annotations

import http.cookiejar
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DistributionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="monopoly-wheel-test-")
        cls.addClassCleanup(cls.temp.cleanup)
        cls.work = Path(cls.temp.name)
        source = cls.work / "source"
        source.mkdir()
        shutil.copy2(ROOT / "pyproject.toml", source / "pyproject.toml")
        shutil.copytree(ROOT / "src", source / "src",
                        ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
        cls.environment = os.environ.copy()
        cls.environment.pop("PYTHONPATH", None)
        cls.environment.pop("MONOPOLY_NFC_INSTANCE", None)
        cls.environment["PYTHONNOUSERSITE"] = "1"
        cls.run_command([sys.executable, "-m", "pip", "wheel", "--no-build-isolation",
                         str(source), "--wheel-dir", str(cls.work / "wheels")])
        cls.wheel = next((cls.work / "wheels").glob("monopoly_nfc-*.whl"))
        venv.EnvBuilder(with_pip=True).create(cls.work / "venv")
        cls.python = cls.work / "venv" / "bin" / "python"
        cls.cli = cls.work / "venv" / "bin" / "monopoly-nfc"
        cls.run_command([str(cls.python), "-m", "pip", "install", "--no-index",
                         "--find-links", str(cls.work / "wheels"), str(cls.wheel)])

    @classmethod
    def run_command(cls, command, *, environment=None, expected=0):
        result = subprocess.run(command, cwd=cls.work, env=environment or cls.environment,
                                capture_output=True, text=True, timeout=90)
        if result.returncode != expected:
            raise AssertionError(f"{command}: {result.returncode}\n{result.stdout}\n{result.stderr}")
        return result.stdout

    def test_wheel_contains_all_runtime_resources_and_original_migration_bytes(self):
        with zipfile.ZipFile(self.wheel) as wheel:
            for relative in ("templates/index.html", "static/app.css", "static/app.mjs",
                             "diagnostic/index.html", "diagnostic/nfc.mjs",
                             "editions/demo_us_classic.json"):
                self.assertIn("monopoly_nfc/" + relative, wheel.namelist())
                self.assertTrue(wheel.read("monopoly_nfc/" + relative), relative)
            for migration in (ROOT / "src/monopoly_nfc/migrations").glob("*.sql"):
                self.assertEqual(wheel.read("monopoly_nfc/migrations/" + migration.name),
                                 migration.read_bytes())

    def test_installed_cli_initializes_private_instance_and_serves_persistent_game(self):
        self.assertTrue(self.cli.is_file(), "El wheel necesita el comando monopoly-nfc")
        environment = self.environment | {"MONOPOLY_NFC_INSTANCE": str(self.work / "instance")}
        self.run_command([str(self.cli), "check"], environment=environment, expected=1)
        self.assertFalse((self.work / "instance").exists())
        self.assertEqual(json.loads(self.run_command([str(self.cli), "init-db"], environment=environment))["schema_version"], 4)
        self.run_command([str(self.cli), "upgrade-db"], environment=environment)
        self.assertEqual((self.work / "instance").stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.work / "instance/monopoly.sqlite3").stat().st_mode & 0o777, 0o600)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        serial = 0

        def request(path, payload=None, csrf=None):
            nonlocal serial
            serial += 1
            headers = {"Origin": base}
            if payload is not None:
                headers.update({"Content-Type": "application/json", "X-CSRF-Token": csrf or "",
                                "Idempotency-Key": f"wheel-operation-{serial:012d}"})
            req = urllib.request.Request(base + path, headers=headers,
                data=None if payload is None else json.dumps(payload).encode())
            with client.open(req, timeout=3) as response:
                return response.read()

        def start():
            server = subprocess.Popen([str(self.cli), "serve", "--port", str(port)],
                cwd=self.work, env=environment, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            self.addCleanup(stop, server)
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    self.fail(server.stderr.read().decode())
                try:
                    request("/api/v1/health")
                    return server
                except (OSError, urllib.error.URLError):
                    time.sleep(0.05)
            self.fail("El servidor instalado no respondió")

        def stop(server):
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=5)
            if server.stderr:
                server.stderr.close()

        server = start()
        for path in ("/", "/static/app.css", "/static/app.mjs", "/diagnostics/nfc",
                     "/styles.css", "/app.mjs", "/nfc.mjs"):
            self.assertTrue(request(path), path)
        editions = json.loads(request("/api/v1/editions"))["editions"]
        self.assertEqual(editions[0]["id"], "DEMO_US_CLASSIC")
        csrf = json.loads(request("/api/v1/session"))["csrf_token"]
        game = json.loads(request("/api/v1/games", {"profile_id": "DEMO_US_CLASSIC"}, csrf))["game"]
        for action, data in (
            ('JOIN',{'name':'Uno','icon':'🚗'}),('JOIN',{'name':'Dos','icon':'🎩'}),
            ('START',{}),('ROLL',{'die_a':1,'die_b':2}),('CONFIRM_MOVE',{}),('BUY',{}),
        ):
            game=json.loads(request('/api/v1/games/'+game['id']+'/actions',
                {'action':action,'data':data,'expected_version':game['state_version']},csrf))['game']
        request('/api/v1/admin/setup',{'pin':'345678'},csrf)
        with self.assertRaises(urllib.error.HTTPError) as rejected:
            request("/api/v1/games", {"profile_id": "DEMO_US_CLASSIC"})
        self.assertEqual(rejected.exception.code, 403)
        rejected.exception.close()
        stop(server)
        server = start()
        restored = json.loads(request("/api/v1/games/current"))["game"]
        self.assertEqual(restored["id"], game["id"])
        self.assertEqual(restored, game)
        corrected=json.loads(request('/api/v1/games/'+game['id']+'/actions',
            {'action':'REVERSE_OPERATION','expected_version':game['state_version'],
             'data':{'recovery_id':game['recovery']['id'],'confirmation':'CORREGIR'}},csrf))['game']
        self.assertEqual(corrected['players'][0]['balance'],1500)
        self.assertIsNone(next(p for p in corrected['properties'] if p['position']==3)['owner_id'])
        self.assertEqual(corrected['pending']['kind'],'PURCHASE_DECISION')
        stop(server)
        self.run_command([str(self.cli), "check"], environment=environment)

    def test_installed_upgrade_preserves_legacy_data_and_creates_private_backup(self):
        environment = self.environment | {"MONOPOLY_NFC_INSTANCE": str(self.work / "legacy")}
        self.run_command([str(self.python), "-c", """
import sqlite3
from monopoly_nfc.db import DEFAULT_INSTANCE, _migrations
DEFAULT_INSTANCE.mkdir(mode=0o700)
path = DEFAULT_INSTANCE / 'monopoly.sqlite3'
conn = sqlite3.connect(path)
conn.execute('PRAGMA journal_mode=WAL')
version, checksum, sql = _migrations()[0]
conn.executescript(sql)
conn.execute('INSERT INTO schema_migrations VALUES (1, ?, ?)', (checksum, 'legacy'))
conn.execute('PRAGMA user_version=1')
conn.execute('CREATE TABLE distribution_marker (value TEXT)')
conn.execute("INSERT INTO distribution_marker VALUES ('preserve-me')")
conn.commit()
conn.close()
path.chmod(0o600)
"""], environment=environment)
        self.run_command([str(self.cli), "check"], environment=environment, expected=1)
        result = json.loads(self.run_command([str(self.cli), "upgrade-db"], environment=environment))
        self.assertEqual(result["schema_version"], 4)
        backup = self.work / "legacy" / result["backup_created"]
        self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
        self.run_command([str(self.python), "-c", """
import sqlite3
from monopoly_nfc.db import DEFAULT_INSTANCE
conn = sqlite3.connect(DEFAULT_INSTANCE / 'monopoly.sqlite3')
assert conn.execute('SELECT value FROM distribution_marker').fetchone()[0] == 'preserve-me'
assert conn.execute('PRAGMA user_version').fetchone()[0] == 4
conn.close()
backup = next(DEFAULT_INSTANCE.glob('backup-*.sqlite3'))
conn = sqlite3.connect(backup)
assert conn.execute('PRAGMA user_version').fetchone()[0] == 1
assert conn.execute('SELECT value FROM distribution_marker').fetchone()[0] == 'preserve-me'
conn.close()
"""], environment=environment)
        self.run_command([str(self.cli), "check"], environment=environment)

    def test_default_installed_instance_is_writable_and_override_must_be_absolute(self):
        output = self.run_command([str(self.python), "-c",
            "from monopoly_nfc.db import DEFAULT_INSTANCE; from pathlib import Path; "
            "assert DEFAULT_INSTANCE == Path.home()/'.monopoly-nfc'; print(DEFAULT_INSTANCE)"])
        self.assertTrue(output.strip())
        environment = self.environment | {"MONOPOLY_NFC_INSTANCE": "relative-instance"}
        self.run_command([str(self.python), "-c", "import monopoly_nfc"],
                         environment=environment, expected=1)
        self.assertFalse((self.work / "relative-instance").exists())

    def test_maintenance_rejects_missing_or_symlink_instance_before_creating_lock(self):
        missing=self.work/'missing-upgrade'
        result=subprocess.run([str(self.cli),'upgrade-db'],cwd=self.work,
            env=self.environment|{'MONOPOLY_NFC_INSTANCE':str(missing)},capture_output=True,text=True)
        self.assertEqual(result.returncode,1)
        self.assertNotIn('Traceback',result.stderr)
        self.assertFalse(missing.exists())
        target=self.work/'outside-instance';target.mkdir(mode=0o700)
        link=self.work/'symlink-instance';link.symlink_to(target,target_is_directory=True)
        result=subprocess.run([str(self.cli),'upgrade-db'],cwd=self.work,
            env=self.environment|{'MONOPOLY_NFC_INSTANCE':str(link)},capture_output=True,text=True)
        self.assertEqual(result.returncode,1)
        self.assertFalse((target/'server.lock').exists(),'La ruta rechazada recibió un archivo antes de validarse')


if __name__ == "__main__":
    unittest.main()
