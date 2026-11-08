#!/usr/bin/env python3
"""Administración explícita de la base y servicio de desarrollo de solo lectura."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Permite ejecutar desde un clon sin instalar paquetes globales.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from monopoly_nfc import create_app  # noqa: E402
from monopoly_nfc.db import DatabaseError, check_database, init_database  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="MonopolyNFC — base del proyecto")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="crear SQLite si no existe; no sobrescribe")
    commands.add_parser("check", help="comprobar SQLite sin modificarla")
    serve = commands.add_parser("serve", help="HTTP local, solo para desarrollo")
    serve.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    try:
        if args.command == "init-db":
            print(json.dumps(init_database(), ensure_ascii=False))
        elif args.command == "check":
            print(json.dumps(check_database(), ensure_ascii=False))
        elif args.command == "serve":
            if not 1024 <= args.port <= 65535:
                parser.error("Puerto fuera de rango 1024..65535")
            check_database()
            app = create_app()
            # Nunca vincular a 0.0.0.0 ni activar debug.
            app.run(host="127.0.0.1", port=args.port, debug=False, use_reloader=False)
        return 0
    except DatabaseError as exc:
        print("MonopolyNFC: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
