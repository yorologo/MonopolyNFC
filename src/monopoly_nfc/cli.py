#!/usr/bin/env python3
"""Comandos explícitos para instalar, migrar, validar, respaldar y servir."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import stat
import sys

from . import create_app
from .db import (
    DEFAULT_INSTANCE, DatabaseError, backup_database, check_database,
    init_database, upgrade_database, restore_database, _db_path,
)


@contextlib.contextmanager
def exclusive_server_lock():
    """Un solo servidor o restauración por instancia local."""
    if not _db_path(DEFAULT_INSTANCE).is_file():
        raise DatabaseError("Base no inicializada; ejecuta init-db")
    lock_path = DEFAULT_INSTANCE / "server.lock"
    if lock_path.is_symlink():
        raise DatabaseError("Archivo de bloqueo inseguro")
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os,"O_NOFOLLOW",0), 0o600)
    except OSError as exc:
        raise DatabaseError("No se pudo abrir el bloqueo de la instancia") from exc
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or stat.S_IMODE(os.fstat(fd).st_mode) & 0o077:
            raise DatabaseError("Archivo de bloqueo con permisos inseguros")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise DatabaseError("Servidor local activo: detén la sesión antes de restaurar o migrar") from exc
        yield
    finally:
        os.close(fd)


def main() -> int:
    parser = argparse.ArgumentParser(description="MonopolyNFC: administración local")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Crear BD únicamente si no existe")
    commands.add_parser("upgrade-db", help="Migrar con backup SQLite consistente previo")
    commands.add_parser("check", help="Comprobar integridad, esquema y migraciones")
    commands.add_parser("backup", help="Crear respaldo consistente mediante SQLite")
    restore = commands.add_parser("restore-db", help="Restaurar SOLO offline desde respaldo validado")
    restore.add_argument("backup_file", help="Nombre exacto backup-*.sqlite3")
    restore.add_argument("--confirm", required=True, help="Escribe RESTAURAR para confirmar")
    serve = commands.add_parser("serve", help="Iniciar servidor local WSGI Waitress")
    serve.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    try:
        if args.command == "init-db":
            print(json.dumps(init_database(), ensure_ascii=False))
        elif args.command == "upgrade-db":
            with exclusive_server_lock():
                print(json.dumps(upgrade_database(), ensure_ascii=False))
        elif args.command == "check":
            print(json.dumps(check_database(), ensure_ascii=False))
        elif args.command == "backup":
            print(json.dumps({"backup":backup_database().name}, ensure_ascii=False))
        elif args.command == "restore-db":
            if args.confirm != "RESTAURAR":
                parser.error("Se requiere --confirm RESTAURAR")
            with exclusive_server_lock():
                print(json.dumps(restore_database(args.backup_file), ensure_ascii=False))
        elif args.command == "serve":
            if not 1024 <= args.port <= 65535:
                parser.error("Puerto fuera de rango 1024..65535")
            check_database()
            try:
                from waitress import serve as waitress_serve
            except ImportError as exc:
                raise DatabaseError("Waitress no instalado: usa el entorno virtual documentado") from exc
            with exclusive_server_lock():
                app = create_app()
                waitress_serve(app, host="127.0.0.1", port=args.port, threads=4,
                               connection_limit=100, channel_timeout=45)
        return 0
    except DatabaseError as exc:
        print("MonopolyNFC: "+str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
