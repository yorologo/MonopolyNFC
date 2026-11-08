"""Vinculación permanente de etiquetas NDEF genéricas (no autenticación)."""
from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
from datetime import datetime, timezone

from .catalog import load_profile
from .rules import prop_by_position
from .db import DEFAULT_INSTANCE, connect
from .engine import GameError

TOKEN_RE = re.compile(r"^MNP:1:([JP]):([0-9a-f]{32})$")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _can_prepare(conn):
    if conn.execute("""SELECT 1 FROM games WHERE status IN
        ('ACTIVE','PAUSED') LIMIT 1""").fetchone():
        raise GameError("GAME_LOCKED", "La preparación NFC está bloqueada durante una partida activa")


def list_property_catalog(edition_id: str, instance=DEFAULT_INSTANCE) -> dict:
    """Los 28 títulos del perfil, con estado NFC; nunca devuelve tokens NDEF."""
    profile = load_profile(edition_id)
    conn = connect(instance, readonly=True)
    try:
        linked = {row["position"]: dict(row) for row in conn.execute("""
            SELECT l.position, t.id AS tag_id, t.status
            FROM property_tag_links l JOIN nfc_tags t ON t.id=l.nfc_tag_id
            WHERE l.edition_id=? AND l.active=1""", (edition_id,))}
    finally:
        conn.close()
    properties = []
    for prop in sorted(profile["properties"], key=lambda p: p["position"]):
        tag = linked.get(prop["position"])
        properties.append({
            "position": prop["position"], "name": prop["name"],
            "type": prop["type"], "group": prop.get("group"),
            "status": tag["status"] if tag else "UNREGISTERED",
            "tag_id": tag["tag_id"] if tag else None,
        })
    return {"edition_id": edition_id, "properties": properties}


def prepare(kind: str, request_key: str, edition_id: str | None = None,
            position: int | None = None, instance=DEFAULT_INSTANCE) -> dict:
    if kind not in ("PLAYER", "PROPERTY"):
        raise GameError("WRONG_CARD_TYPE", "Solo PLAYER o PROPERTY", 422)
    if not isinstance(request_key,str) or not 12 <= len(request_key) <= 128:
        raise GameError("IDEMPOTENCY_KEY_REQUIRED","Clave inválida",400)
    if kind == "PROPERTY":
        if not isinstance(edition_id,str) or type(position) is not int:
            raise GameError("WRONG_PROPERTY", "Selecciona edición y posición", 422)
        prop_by_position(load_profile(edition_id),position)
    else:
        edition_id, position = None, None
    tag_id = "tag-" + hashlib.sha256(request_key.encode()).hexdigest()[:24]
    conn = connect(instance)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _can_prepare(conn)
        existing=conn.execute("SELECT * FROM nfc_tags WHERE id=?", (tag_id,)).fetchone()
        if existing:
            record=dict(existing)
            if (kind != record["kind"] or record["status"]=="REVOKED"):
                raise GameError("IDEMPOTENCY_CONFLICT","Clave reservada para otra operación")
            link=conn.execute("SELECT edition_id,position FROM property_tag_links WHERE nfc_tag_id=?",
                              (tag_id,)).fetchone()
            if kind == "PROPERTY" and (not link or link["edition_id"]!=edition_id
                                       or link["position"]!=position):
                raise GameError("IDEMPOTENCY_CONFLICT","Esta reserva pertenece a otro título")
            value="MNP:1:"+("J" if kind=="PLAYER" else "P")+":"+record["token"]
            conn.commit()
            return {"tag_id":tag_id,"payload":value,"status":record["status"],
                    "kind":kind,"edition_id":edition_id,"position":position}
        if kind == "PROPERTY" and conn.execute("""SELECT 1 FROM property_tag_links
            WHERE edition_id=? AND position=? AND active=1""",(edition_id,position)).fetchone():
            raise GameError("PROPERTY_TAG_IN_USE","Este título ya posee una etiqueta activa")
        token=secrets.token_hex(16)
        conn.execute("""INSERT INTO nfc_tags(id,token,kind,status,created_at)
            VALUES(?,?,?,'RESERVED',?)""",(tag_id,token,kind,_now()))
        if kind=="PROPERTY":
            conn.execute("""INSERT INTO property_tag_links
                (id,edition_id,position,nfc_tag_id,active) VALUES(?,?,?,?,1)""",
                ("link-"+secrets.token_hex(10),edition_id,position,tag_id))
        conn.commit()
        return {"tag_id":tag_id,"payload":"MNP:1:"+("J" if kind=="PLAYER" else "P")+":"+token,
                "status":"RESERVED","kind":kind,
                "edition_id":edition_id,"position":position}
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise GameError("TAG_ALREADY_LINKED","Etiqueta o título duplicado") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def verify(tag_id: str, payload: str, instance=DEFAULT_INSTANCE) -> dict:
    match=TOKEN_RE.fullmatch(payload or "") if isinstance(payload,str) else None
    if match is None:
        raise GameError("INVALID_TAG","Identificador NDEF inválido",422)
    conn=connect(instance)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _can_prepare(conn)
        row=conn.execute("SELECT * FROM nfc_tags WHERE id=?", (tag_id,)).fetchone()
        if not row:
            raise GameError("UNKNOWN_TAG","Reserva NFC no encontrada",404)
        tag=dict(row)
        kind="PLAYER" if match.group(1)=="J" else "PROPERTY"
        if tag["kind"]!=kind or not secrets.compare_digest(tag["token"],match.group(2)):
            raise GameError("WRONG_CARD_TYPE","La etiqueta no corresponde a la reserva")
        if tag["status"]=="REVOKED":
            raise GameError("REVOKED_TAG","Etiqueta revocada")
        conn.execute("""UPDATE nfc_tags SET status='ACTIVE',verified_at=?
            WHERE id=?""",(_now(),tag_id))
        conn.commit()
        return {"tag_id":tag_id,"status":"ACTIVE","kind":kind}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resolve(payload: str, instance=DEFAULT_INSTANCE) -> dict:
    match=TOKEN_RE.fullmatch(payload or "") if isinstance(payload,str) else None
    if match is None:
        raise GameError("INVALID_TAG","Formato NDEF no reconocido",422)
    conn=connect(instance,readonly=True)
    try:
        row=conn.execute("SELECT id,kind,status,token FROM nfc_tags WHERE token=?",
                         (match.group(2),)).fetchone()
        if not row:
            raise GameError("UNKNOWN_TAG","Etiqueta no registrada",404)
        record=dict(row)
        if record["status"] != "ACTIVE":
            raise GameError("REVOKED_TAG" if record["status"]=="REVOKED" else
                            "TAG_NOT_VERIFIED","Etiqueta no disponible")
        if record["kind"] != ("PLAYER" if match.group(1)=="J" else "PROPERTY"):
            raise GameError("WRONG_CARD_TYPE","El tipo del token no coincide")
        reply={"tag_id":record["id"],"kind":record["kind"],"status":"ACTIVE"}
        if record["kind"]=="PROPERTY":
            link=conn.execute("""SELECT edition_id,position FROM property_tag_links
                    WHERE nfc_tag_id=? AND active=1""",(record["id"],)).fetchone()
            if link:
                reply.update({"edition_id":link["edition_id"],"position":link["position"]})
        return reply
    finally:
        conn.close()


def list_player_cards(instance=DEFAULT_INSTANCE) -> list[dict]:
    """Inventario permanente, con asignación únicamente para la partida abierta.

    Las etiquetas no tienen propietario permanente ni saldo. Tampoco se
    devuelve el texto NDEF que permitiría clonar una tarjeta.
    """
    conn = connect(instance, readonly=True)
    try:
        rows = conn.execute("""SELECT t.id, t.status,
            (SELECT p.id FROM game_players p
             JOIN games g ON p.game_id=g.id
             WHERE p.nfc_tag_id=t.id AND
                   g.status IN ('REGISTERING','READY','ACTIVE','PAUSED')
             LIMIT 1) AS assigned_player_id
            FROM nfc_tags t WHERE t.kind='PLAYER'
            ORDER BY t.created_at, t.id""")
        return [
            {"card_id": row["id"], "status": row["status"],
             "assigned_player_id": row["assigned_player_id"],
             "available": row["status"]=="ACTIVE" and row["assigned_player_id"] is None}
            for row in rows
        ]
    finally:
        conn.close()
