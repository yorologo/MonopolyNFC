"""PIN de banquero: hash con salt, sesión limitada y bloqueos persistentes."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import stat
import time
from pathlib import Path

from .db import DEFAULT_INSTANCE, DatabaseError


class AdminError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def _pin_path(instance: Path = DEFAULT_INSTANCE) -> Path:
    path = Path(instance)
    if path.is_symlink() or not path.is_dir():
        raise AdminError("ADMIN_UNAVAILABLE", "La base todavía no está inicializada")
    return path / "banker_pin.json"


def _read(instance: Path = DEFAULT_INSTANCE) -> dict | None:
    path = _pin_path(instance)
    if not path.exists():
        return None
    if path.is_symlink() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise AdminError("ADMIN_UNAVAILABLE", "Archivo de PIN inseguro")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or len(bytes.fromhex(data["salt"])) != 16:
            raise ValueError("Formato incorrecto")
        if len(bytes.fromhex(data["hash"])) != 32:
            raise ValueError("Hash incorrecto")
        return data
    except (OSError, ValueError, KeyError) as exc:
        raise AdminError("ADMIN_UNAVAILABLE", "PIN almacenado inválido") from exc


def _write(instance: Path, data: dict) -> None:
    path = _pin_path(instance)
    if path.is_symlink():
        raise AdminError("ADMIN_UNAVAILABLE", "Archivo PIN inesperado")
    tmp = path.with_name("banker_pin." + secrets.token_hex(8) + ".tmp")
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def configured(instance: Path = DEFAULT_INSTANCE) -> bool:
    return _read(instance) is not None


def setup_pin(pin: str, instance: Path = DEFAULT_INSTANCE) -> None:
    if _read(instance) is not None:
        raise AdminError("ADMIN_ALREADY_CONFIGURED", "PIN ya configurado")
    if not isinstance(pin, str) or not (6 <= len(pin) <= 32) or not pin.isascii() or not pin.isdigit():
        raise AdminError("INVALID_PIN", "Usa entre 6 y 32 dígitos")
    salt = secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 350_000)
    # create exclusivo: evita sobrescribir PIN si otro proceso lo creó.
    path = _pin_path(instance)
    payload = {"salt":salt.hex(),"hash":hashed.hex(),
               "failed":0,"locked_until":0}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as stream:
        json.dump(payload,stream)
        stream.flush()
        os.fsync(stream.fileno())


def verify_pin(pin: str, instance: Path = DEFAULT_INSTANCE) -> bool:
    data = _read(instance)
    if data is None:
        raise AdminError("ADMIN_PIN_REQUIRED", "Configura primero el PIN del banquero")
    if time.time() < float(data.get("locked_until",0)):
        raise AdminError("ADMIN_LOCKED", "Acceso suspendido por intentos fallidos")
    if not isinstance(pin,str) or len(pin)>32:
        return False
    candidate=hashlib.pbkdf2_hmac("sha256",pin.encode(),bytes.fromhex(data["salt"]),350_000)
    correct=hmac.compare_digest(candidate,bytes.fromhex(data["hash"]))
    if correct:
        data["failed"]=0
        data["locked_until"]=0
    else:
        data["failed"]=int(data.get("failed",0))+1
        if data["failed"]>=5:
            data["locked_until"]=time.time()+10*60
            data["failed"]=0
    _write(Path(instance),data)
    return correct


def session_active(session: dict) -> bool:
    return time.time()<float(session.get("admin_until",0))
