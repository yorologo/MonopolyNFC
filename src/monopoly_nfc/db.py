"""SQLite local: migraciones explícitas, integridad y lectura sin mutaciones.

No contiene todavía tablas de partidas ni operaciones económicas.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INSTANCE = PROJECT_ROOT / "instance"
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"
DATABASE_NAME = "monopoly.sqlite3"
MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class DatabaseError(RuntimeError):
    """Database does not meet the application's declared guarantees."""


def _migrations() -> list[tuple[int, str, str]]:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise DatabaseError("No se encontraron migraciones")
    result: list[tuple[int, str, str]] = []
    for index, file in enumerate(files, start=1):
        match = MIGRATION_NAME.fullmatch(file.name)
        if match is None or int(match.group(1)) != index or file.is_symlink():
            raise DatabaseError("Migración no válida o secuencia incompleta")
        raw = file.read_bytes()
        sql = raw.decode("utf-8")
        if "\x00" in sql:
            raise DatabaseError("Migración contiene datos binarios")
        result.append((index, hashlib.sha256(raw).hexdigest(), sql))
    return result


def _db_path(instance: Path) -> Path:
    if instance.is_symlink() or (instance.exists() and not instance.is_dir()):
        raise DatabaseError("Directorio de instancia no válido")
    if instance.exists() and stat.S_IMODE(instance.stat().st_mode) & 0o077:
        raise DatabaseError("Directorio de instancia con permisos demasiado amplios")
    path = instance / DATABASE_NAME
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise DatabaseError("Ruta SQLite no válida")
    if path.exists() and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise DatabaseError("SQLite debe tener permisos privados (0600)")
    return path


def _open_ro(path: Path) -> sqlite3.Connection:
    # Requiere archivo existente. Nunca crea/actualiza la base desde un GET.
    uri = "file:" + quote(str(path), safe="/") + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        conn.close()
        raise DatabaseError("Foreign keys no disponibles")
    return conn


def check_database(instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    """Comprobación de solo lectura. Rechaza esquemas no reconocidos."""
    path = _db_path(Path(instance))
    if not path.exists():
        raise DatabaseError("Base no inicializada; ejecuta init-db")
    conn = _open_ro(path)
    try:
        if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise DatabaseError("Integridad SQLite no válida")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise DatabaseError("Relaciones SQLite inválidas")
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone():
            raise DatabaseError("Historial de migraciones ausente")
        expected = _migrations()
        actual = conn.execute(
            "SELECT version, checksum FROM schema_migrations ORDER BY version"
        ).fetchall()
        if [(version, checksum) for version, checksum, _ in expected] != actual:
            raise DatabaseError("Historial de migraciones o checksums no coinciden")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version != len(expected):
            raise DatabaseError("Versión de esquema no coincide")
        if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
            raise DatabaseError("SQLite no utiliza WAL")
        return {
            "schema_version": version,
            "migration_count": len(actual),
            "sqlite_integrity": "ok",
        }
    except sqlite3.Error as exc:
        raise DatabaseError("No es posible validar SQLite") from exc
    finally:
        conn.close()


def init_database(instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    """Inicialización explícita, reversible en SQLite, no destructiva."""
    instance = Path(instance)
    if not instance.exists():
        instance.mkdir(mode=0o700, parents=False)
    path = _db_path(instance)
    if path.exists():
        # No modificar un archivo existente ni corregirlo silenciosamente.
        return check_database(instance)

    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    os.close(fd)

    conn = sqlite3.connect(str(path), timeout=5, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA synchronous=FULL")
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if mode.lower() != "wal":
            raise DatabaseError("No se pudo habilitar WAL")
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise DatabaseError("Foreign keys no disponibles")
        for version, checksum, sql in _migrations():
            stamp = datetime.now(timezone.utc).isoformat()
            # Los archivos versionados son de confianza; BEGIN..COMMIT engloba
            # SQL, registro de migración y versión en un solo commit.
            script = (
                "BEGIN IMMEDIATE;\n" + sql + "\n"
                "INSERT INTO schema_migrations(version, checksum, applied_at) "
                f"VALUES ({version}, '{checksum}', '{stamp}');\n"
                f"PRAGMA user_version={version};\nCOMMIT;"
            )
            try:
                conn.executescript(script)
            except sqlite3.Error:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
    except (sqlite3.Error, OSError) as exc:
        raise DatabaseError("No se pudo inicializar SQLite") from exc
    finally:
        conn.close()
    return check_database(instance)
