"""Servidor HTTP local y de solo lectura para la prueba de viabilidad Web NFC.

No es la banca del juego ni un servicio de producción.
"""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "src" / "monopoly_nfc" / "diagnostic"
ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/nfc.mjs": ("nfc.mjs", "text/javascript; charset=utf-8"),
    "/app.mjs": ("app.mjs", "text/javascript; charset=utf-8"),
}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; img-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


class SmokeHandler(BaseHTTPRequestHandler):
    """Responde únicamente a recursos conocidos desde loopback."""

    def _headers(self, status: int, content_type: str, size: int) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()

    def _reply(self, head_only: bool = False) -> None:
        hosts = self.headers.get_all("Host", [])
        port = self.server.server_port
        if len(hosts) != 1 or hosts[0] not in (
            "localhost:" + str(port), "127.0.0.1:" + str(port)
        ):
            self._send(403, b"Host no autorizado\n", head_only)
            return

        path = self.path.split("?", 1)[0]
        if path == "/health":
            body = json.dumps({
                "status": "ok",
                "purpose": "web-nfc-smoke-test",
                "hardware_verified": False,
            }).encode("utf-8")
            self._send(200, body, head_only, "application/json; charset=utf-8")
            return
        item = ROUTES.get(path)
        if item is None:
            self._send(404, b"No encontrado\n", head_only)
            return
        filename, content_type = item
        body = (BASE / filename).read_bytes()
        self._send(200, body, head_only, content_type)

    def _send(
        self, status: int, body: bytes, head_only: bool,
        content_type: str = "text/plain; charset=utf-8",
    ) -> None:
        self._headers(status, content_type, len(body))
        if not head_only:
            self.wfile.write(body)

    def do_GET(self) -> None:
        self._reply()

    def do_HEAD(self) -> None:
        self._reply(head_only=True)

    def do_POST(self) -> None:
        self._send(405, b"Solo lectura\n", False)

    do_PUT = do_POST
    do_PATCH = do_POST
    do_DELETE = do_POST
    do_OPTIONS = do_POST


def main() -> None:
    parser = argparse.ArgumentParser(description="Web NFC: prueba local de viabilidad")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not (1024 <= args.port <= 65535):
        parser.error("El puerto debe estar entre 1024 y 65535")
    # No existe argumento para exponer el servicio a la red local.
    server = ThreadingHTTPServer(("127.0.0.1", args.port), SmokeHandler)
    print("NFC Smoke Test disponible en http://localhost:" + str(args.port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
