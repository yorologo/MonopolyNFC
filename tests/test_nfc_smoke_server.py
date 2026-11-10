"""Pruebas automatizadas del servidor HTTP local (sin NFC físico)."""
from __future__ import annotations

import http.client
import json
import sys
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from nfc_smoke_server import SmokeHandler  # noqa: E402


class SmokeServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), SmokeHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)

    def request(self, method, path, host=None):
        port = self.server.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        headers = {"Host": host or "localhost:" + str(port)}
        conn.request(method, path, headers=headers)
        response = conn.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        conn.close()
        return result

    def test_only_loopback_listening(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_health_is_honest_and_read_only(self):
        status, headers, data = self.request("GET", "/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        payload = json.loads(data)
        self.assertEqual(payload["status"], "ok")
        self.assertIs(payload["hardware_verified"], False)

    def test_page_and_modules_served_with_security_headers(self):
        for path in ("/", "/index.html", "/styles.css", "/nfc.mjs", "/app.mjs"):
            with self.subTest(path=path):
                status, headers, body = self.request("GET", path)
                self.assertEqual(status, 200)
                self.assertTrue(body)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
                self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_phase_label_and_backend_link_are_consistent(self):
        status, _, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        page = body.decode("utf-8")
        self.assertIn("Diagnóstico NFC independiente", page)
        self.assertIn('href="/api/v1/health"', page)
        self.assertIn("sin modificar partidas, saldos ni títulos", page)
        self.assertNotIn("localhost:8081", page)
        self.assertNotIn("las partidas todavía no están implementadas", page)

    def test_unknown_file_and_traversal_not_served(self):
        for path in ("/../.git/config", "/README.md", "/data.sqlite", "/missing"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_unexpected_hosts_are_rejected(self):
        for host in ("attacker.invalid", "attacker.invalid:8080", "localhost",
                     "127.0.0.1:123", "localhost:9999"):
            with self.subTest(host=host):
                self.assertEqual(self.request("GET", "/", host)[0], 403)

    def test_mutating_methods_are_not_available(self):
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            with self.subTest(method=method):
                self.assertEqual(self.request(method, "/health")[0], 405)

    def test_head_has_no_body(self):
        status, headers, data = self.request("HEAD", "/")
        self.assertEqual(status, 200)
        self.assertEqual(data, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)


if __name__ == "__main__":
    unittest.main()
