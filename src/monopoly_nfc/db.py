"""Persistencia SQLite local: migraciones comprobables, backups y transacciones."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import stat
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
DATABASE_NAME = "monopoly.sqlite3"
MIGRATION_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")


class DatabaseError(RuntimeError):
    """La BD existente no cumple las garantías declaradas."""


def _default_instance() -> Path:
    configured = os.environ.get("MONOPOLY_NFC_INSTANCE")
    if configured is not None:
        path = Path(configured)
        if not path.is_absolute():
            raise DatabaseError("MONOPOLY_NFC_INSTANCE debe ser una ruta absoluta")
        return path
    # El checkout conserva su instancia; el wheel nunca escribe en site-packages.
    if Path(__file__).resolve().parent.parent.name == "src" and (PROJECT_ROOT / "pyproject.toml").is_file():
        return PROJECT_ROOT / "instance"
    return Path.home() / ".monopoly-nfc"


DEFAULT_INSTANCE = _default_instance()


def _migrations() -> list[tuple[int, str, str]]:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise DatabaseError("No se encontraron migraciones")
    result = []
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
    instance = Path(instance)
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


def connect(instance: Path = DEFAULT_INSTANCE, *, readonly: bool = False) -> sqlite3.Connection:
    path = _db_path(Path(instance))
    if not path.exists():
        raise DatabaseError("Base no inicializada; ejecuta init-db")
    uri = "file:" + quote(str(path), safe="/") + ("?mode=ro" if readonly else "?mode=rw")
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA trusted_schema=OFF")
        if not readonly:
            conn.execute("PRAGMA synchronous=FULL")
        if conn.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise DatabaseError("Foreign keys no disponibles")
        return conn
    except Exception:
        if "conn" in locals():
            conn.close()
        raise


def _check_history(conn: sqlite3.Connection, *, allow_prefix: bool) -> tuple[int, list[tuple[int, str, str]]]:
    if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise DatabaseError("Integridad SQLite no válida")
    if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise DatabaseError("Relaciones SQLite inválidas")
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone():
        raise DatabaseError("Historial de migraciones ausente")
    expected = _migrations()
    actual = [tuple(row) for row in conn.execute(
        "SELECT version, checksum FROM schema_migrations ORDER BY version"
    )]
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if (not actual or len(actual) != version or len(actual) > len(expected)
            or actual != [(v, sha) for v, sha, _ in expected[:len(actual)]]):
        raise DatabaseError("Historial de migraciones o checksums no coinciden")
    if not allow_prefix and version != len(expected):
        raise DatabaseError("Migraciones pendientes: ejecuta upgrade-db")
    if conn.execute("PRAGMA journal_mode").fetchone()[0].lower() != "wal":
        raise DatabaseError("SQLite no utiliza WAL")
    return version, expected


def check_database(instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    conn = connect(instance, readonly=True)
    try:
        version, expected = _check_history(conn, allow_prefix=False)
        return {"schema_version": version, "migration_count": len(expected), "sqlite_integrity": "ok"}
    except sqlite3.Error as exc:
        raise DatabaseError("No es posible validar SQLite") from exc
    finally:
        conn.close()


def _apply(conn: sqlite3.Connection, version: int, checksum: str, sql: str) -> None:
    stamp = datetime.now(timezone.utc).isoformat()
    # Archivos de migración confiables y versionados. Cada SQL + historial +
    # pragma user_version se aplican como unidad indivisible.
    script = (
        "BEGIN IMMEDIATE;\n" + sql + "\n"
        "INSERT INTO schema_migrations(version,checksum,applied_at) "
        f"VALUES({version},'{checksum}','{stamp}');\n"
        f"PRAGMA user_version={version};\nCOMMIT;"
    )
    try:
        conn.executescript(script)
    except sqlite3.Error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def init_database(instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    """Crear solamente si no existe; nunca borrar ni migrar implícitamente."""
    instance = Path(instance)
    if not instance.exists():
        instance.mkdir(mode=0o700, parents=False)
    path = _db_path(instance)
    if path.exists():
        return check_database(instance)
    flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    os.close(fd)
    conn = connect(instance)
    try:
        mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
        if mode.lower() != "wal":
            raise DatabaseError("No se pudo habilitar WAL")
        for version, checksum, sql in _migrations():
            _apply(conn, version, checksum, sql)
    except (sqlite3.Error, OSError) as exc:
        raise DatabaseError("No se pudo inicializar SQLite") from exc
    finally:
        conn.close()
    return check_database(instance)


def backup_database(instance: Path = DEFAULT_INSTANCE) -> Path:
    """Copia consistente WAL con la API de SQLite, archivo privado y verificado."""
    instance = Path(instance)
    check_database(instance)
    return _snapshot(instance)


def _snapshot(instance: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = instance / f"backup-{stamp}-{secrets.token_hex(4)}.sqlite3"
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    os.close(fd)
    src = connect(instance, readonly=True)
    target = sqlite3.connect(str(destination))
    try:
        src.backup(target)
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise DatabaseError("Backup no superó integridad SQLite")
        target.commit()
    finally:
        target.close()
        src.close()
    return destination


def upgrade_database(instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    """Migrar explícitamente desde un esquema histórico íntegro, con backup."""
    instance = Path(instance)
    if not _db_path(instance).exists():
        raise DatabaseError("Base no inicializada; ejecuta init-db")
    conn = connect(instance, readonly=True)
    try:
        version, migrations = _check_history(conn, allow_prefix=True)
    finally:
        conn.close()
    if version == len(migrations):
        return check_database(instance)
    # No reemplazar ni copiar el .sqlite3-WAL en vivo.
    backup_path = _snapshot(instance)
    conn = connect(instance)
    try:
        observed, _ = _check_history(conn, allow_prefix=True)
        if observed != version:
            raise DatabaseError("La base cambió mientras se respaldaba")
        for number, checksum, sql in migrations[version:]:
            _apply(conn, number, checksum, sql)
    except sqlite3.Error as exc:
        raise DatabaseError("Migración falló; el backup permanece intacto") from exc
    finally:
        conn.close()
    result = check_database(instance)
    result["backup_created"] = backup_path.name
    return result


def restore_database(backup_name: str, instance: Path = DEFAULT_INSTANCE) -> dict[str, object]:
    """Restauración OFFLINE exclusivamente: validar staging antes de reemplazar.

    El ejecutable administra el lock del servidor. No llamar desde una ruta
    HTTP activa. Las conexiones SQLite del servidor deben estar cerradas.
    """
    instance = Path(instance)
    path = _db_path(instance)
    if (not isinstance(backup_name, str)
            or not re.fullmatch(r"backup-[0-9TZ-]+-[0-9a-f]{8}\.sqlite3", backup_name)):
        raise DatabaseError("Nombre de backup no permitido")
    source = instance / backup_name
    if source.is_symlink() or not source.is_file():
        raise DatabaseError("Backup no disponible")
    if stat.S_IMODE(source.stat().st_mode) & 0o077:
        raise DatabaseError("Backup con permisos inseguros")
    current = check_database(instance)

    # Materializar una segunda copia en staging, nunca usar el origen como BD viva.
    staging = instance / ("restore-staging-" + secrets.token_hex(8) + ".sqlite3")
    fd = os.open(staging, os.O_EXCL | os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    try:
        original = sqlite3.connect("file:"+quote(str(source),safe="/")+"?mode=ro",uri=True)
        prepared = sqlite3.connect(str(staging))
        try:
            original.backup(prepared)
            prepared.commit()
        finally:
            prepared.close()
            original.close()
        check = sqlite3.connect(str(staging),isolation_level=None)
        check.row_factory=sqlite3.Row
        try:
            check.execute("PRAGMA foreign_keys=ON")
            version,_=_check_history(check,allow_prefix=False)
            if version != current["schema_version"]:
                raise DatabaseError("La copia usa un esquema diferente")
            from .engine import _check_invariants, _game
            for row in check.execute("SELECT id FROM games"):
                _check_invariants(check,_game(check,row["id"]))
        except Exception as exc:
            raise DatabaseError("Backup rechazado en staging: "+str(exc)) from exc
        finally:
            check.close()
        prior = _snapshot(instance)
        # Comprobar que no quedan escritores activos; el servicio mantiene
        # el file-lock externo durante su vida útil y debe estar parado.
        dbconn = connect(instance)
        try:
            checkpoint = dbconn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            if checkpoint[0] != 0:
                raise DatabaseError("SQLite ocupada: detén el servidor antes de restaurar")
        finally:
            dbconn.close()
        os.replace(staging,path)
        for suffix in ("-wal","-shm"):
            leftover=Path(str(path)+suffix)
            if leftover.exists():
                leftover.unlink()
        check_database(instance)
        return {"restored":backup_name, "previous_backup":prior.name,
                "schema_version":version, "status":"verified"}
    finally:
        if staging.exists():
            staging.unlink()
