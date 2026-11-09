"""Motor transaccional de MonopolyNFC.

Esta versión permite partidas DEMO; no certifica las reglas de ninguna caja física.
Cada acción se serializa con BEGIN IMMEDIATE y lleva idempotencia y versión.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone
from typing import Any

from .catalog import ProfileError, load_profile, profile_digest, validate_profile
from .db import DEFAULT_INSTANCE, DatabaseError, connect
from .rules import (
    RuleError, board_space, building_stock, color_positions, compute_rent,
    nearest, passing_go, plan_build, plan_group_liquidation, prop_by_position,
    validate_group_levels,
)

ICONS = ["🚗","🎩","🐈","🚢","🐕","🧵","👢","🚂","🦆","🦖","🐎","🛞"]
VALID_ACTIONS = {
    "JOIN", "START", "ROLL", "CORRECT_ROLL", "CONFIRM_MOVE", "END_TURN", "BUY", "REVERSE_OPERATION",
    "OPEN_AUCTION", "BID", "CLOSE_AUCTION", "CLAIM_RENT",
    "PAY_DEBT", "BUY_BUILDING", "SELL_BUILDING", "LIQUIDATE_GROUP",
    "MORTGAGE", "UNMORTGAGE", "TRADE", "CHOOSE_CARD",
    "JAIL_PAY", "JAIL_CARD", "JAIL_ROLL", "BANKRUPTCY",
    "PAUSE", "RESUME", "ABANDON", "CONFIRM_PHYSICAL",
    "BUILDING_REQUEST", "WITHDRAW_BUILDING_REQUEST",
    "RESOLVE_BUILDING_SHORTAGE", "CONTINUE_CARD",
    "CHOOSE_TAX", "TRANSFER_JAIL_CARD",
}
TIME_MAX = 999_999_999


class GameError(Exception):
    def __init__(self, code: str, message: str, status: int = 409):
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return prefix + secrets.token_hex(12)


def _json(value: object) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def _strict_int(data: dict, name: str, minimum: int = 0, maximum: int = TIME_MAX) -> int:
    value = data.get(name)
    if type(value) is not int or not minimum <= value <= maximum:
        raise GameError("INVALID_INPUT", f"{name} debe ser entero entre {minimum} y {maximum}", 422)
    return value


def _text(data: dict, name: str, limit: int = 60) -> str:
    value = data.get(name)
    if not isinstance(value, str) or not (1 <= len(value.strip()) <= limit):
        raise GameError("INVALID_INPUT", f"{name} es obligatorio (1 a {limit} caracteres)", 422)
    return value.strip()


def _row(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict:
    item = conn.execute(sql, args).fetchone()
    if item is None:
        raise GameError("NOT_FOUND", "Elemento solicitado no encontrado", 404)
    return dict(item)


def _game(conn: sqlite3.Connection, game_id: str) -> dict:
    return _row(conn, "SELECT * FROM games WHERE id=?", (game_id,))


def _profile(game: dict) -> dict:
    raw = game["profile_json"]
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != game["profile_sha256"]:
        raise GameError("PROFILE_INTEGRITY", "El perfil de la partida no coincide con su SHA-256", 503)
    return json.loads(raw)


def _player(conn: sqlite3.Connection, game_id: str, player_id: str) -> dict:
    player = _row(conn, "SELECT * FROM game_players WHERE game_id=? AND id=?", (game_id, player_id))
    if player["status"] == "BANKRUPT":
        raise GameError("PLAYER_BANKRUPT", "Este jugador ya está eliminado")
    return player


def _current(conn: sqlite3.Connection, g: dict) -> dict:
    return _row(conn, """SELECT * FROM game_players
        WHERE game_id=? AND turn_order=? AND status='ACTIVE'""",
        (g["id"], g["turn_order"]))


def _properties(conn: sqlite3.Connection, g: dict) -> list[dict]:
    return [dict(row) for row in conn.execute(
        "SELECT * FROM game_properties WHERE game_id=? ORDER BY position", (g["id"],))]


def _account(conn: sqlite3.Connection, game_id: str, player_id: str | None) -> dict:
    return _row(conn, "SELECT * FROM accounts WHERE game_id=? AND player_id IS ?",
                (game_id, player_id))


def _event(conn: sqlite3.Connection, g: dict, kind: str,
           actor: str | None = None, detail: dict | None = None) -> str:
    eid = _id("ev-")
    ordinal = conn.execute(
        "SELECT COALESCE(MAX(ordinal),0)+1 FROM game_events WHERE game_id=?",
        (g["id"],)).fetchone()[0]
    conn.execute("""INSERT INTO game_events
      (id,game_id,ordinal,kind,actor_id,payload_json,created_at)
      VALUES (?,?,?,?,?,?,?)""",
      (eid, g["id"], ordinal, kind, actor, _json(detail or {}), _now()))
    return eid


def _physical(conn: sqlite3.Connection, g: dict, event_id: str, instruction: str) -> None:
    conn.execute("""INSERT INTO physical_actions(id,game_id,event_id,instruction,status,created_at)
                    VALUES (?,?,?,?,'PENDING',?)""",
                 (_id("phys-"), g["id"], event_id, instruction, _now()))


def _transfer(conn: sqlite3.Connection, g: dict, event_id: str,
              from_id: str | None, to_id: str | None, amount: int,
              cause: str, request_key: str) -> None:
    if type(amount) is not int or amount <= 0:
        raise GameError("INVALID_AMOUNT", "El importe debe ser positivo", 422)
    if from_id == to_id:
        raise GameError("INVALID_PAYMENT", "No se permite pagar a uno mismo", 422)
    if amount > TIME_MAX:
        raise GameError("INVALID_AMOUNT", "Importe demasiado alto", 422)
    origin, destination = (_account(conn, g["id"], from_id),
                           _account(conn, g["id"], to_id))
    if origin["kind"] == "PLAYER" and origin["balance"] < amount:
        raise GameError("INSUFFICIENT_FUNDS", "Fondos insuficientes", 422)
    original_cause = cause
    seen = set()
    while previous := conn.execute('SELECT id FROM transactions WHERE game_id=? AND cause=?',
                                  (g['id'],cause)).fetchone():
        if previous['id'] in seen:
            raise GameError('LEDGER_INTEGRITY','Cadena de correcciones inválida',503)
        seen.add(previous['id'])
        compensated = conn.execute('SELECT 1 FROM transactions WHERE game_id=? AND cause=?',
                                   (g['id'],'reverse:'+previous['id'])).fetchone()
        if not compensated:
            raise GameError('DATA_CONFLICT','Esta obligación ya tiene un pago vigente')
        # Reabrir una obligación exige compensación explícita de cada pago anterior.
        cause = original_cause + ':after-reversal:' + previous['id']
    tid = _id("tx-")
    conn.execute("""INSERT INTO transactions
      (id,game_id,event_id,kind,cause,idempotency_key,created_at)
      VALUES (?,?,?,?,?,?,?)""",
      (tid, g["id"], event_id, "TRANSFER", cause, request_key + ":" + cause, _now()))
    for acc, delta in ((origin, -amount), (destination, amount)):
        if conn.execute("""UPDATE accounts SET balance=balance+?
          WHERE id=? AND game_id=? AND (kind='BANK' OR balance+?>=0)""",
          (delta, acc["id"], g["id"], delta)).rowcount != 1:
            raise GameError("INSUFFICIENT_FUNDS", "Fondos insuficientes", 422)
        conn.execute("""INSERT INTO ledger_entries(id,game_id,transaction_id,account_id,delta)
            VALUES (?,?,?,?,?)""",
            (_id("le-"), g["id"], tid, acc["id"], delta))


def _pending(conn: sqlite3.Connection, g: dict, value: dict | None, state: str = "READY_END") -> None:
    previous = json.loads(g["pending_json"]) if g["pending_json"] else None
    resume = (previous or {}).get("resume_turn_state")
    if value and value["kind"] == "MOVE_CONFIRM":
        resume = None
    if (not previous and value and value["kind"] in {"DEBT", "BUILDING_SHORTAGE"}
            and g["turn_state"] in {"AWAITING_ROLL", "READY_END"}):
        resume = g["turn_state"]
    if resume:
        if value is not None:
            value = dict(value, resume_turn_state=resume)
        elif state == "READY_END":
            # Una interrupción no consume la tirada de un jugador que sigue activo.
            active = conn.execute("""SELECT turn_order FROM game_players
                WHERE game_id=? AND status='ACTIVE'""", (g["id"],)).fetchall()
            if len(active)>1 and any(p["turn_order"]==g["turn_order"] for p in active):
                state = resume
    conn.execute("UPDATE games SET pending_json=?, turn_state=? WHERE id=?",
                 (_json(value) if value is not None else None, state, g["id"]))


def _get_pending(g: dict, kind: str | None = None) -> dict:
    pending = json.loads(g["pending_json"]) if g["pending_json"] else None
    if pending is None or kind is not None and pending.get("kind") != kind:
        raise GameError("GAME_LOCKED", "Debes resolver primero la operación pendiente")
    return pending


def _no_pending(g: dict) -> None:
    if g["pending_json"]:
        raise GameError("GAME_LOCKED", "Resuelve la operación pendiente antes de continuar")


def _open_debt(conn: sqlite3.Connection, g: dict, player: str, creditor: str | None,
               amount: int, cause: str, source: str) -> None:
    debt_id = _id("debt-")
    conn.execute("""INSERT INTO debts
      (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
      VALUES (?,?,?,?,?,?,'OPEN',?)""",
      (debt_id, g["id"], player, creditor, amount, cause, _now()))
    _pending(conn, g, {"kind": "DEBT", "debt_id": debt_id}, state="BLOCKED")
    _event(conn, g, "DEBT_CREATED", player,
           {"debt_id": debt_id, "amount": amount, "source": source})


def _charge(conn: sqlite3.Connection, g: dict, payer: str, receiver: str | None,
            amount: int, cause: str, req: str, source: str) -> bool:
    if amount == 0:
        return True
    if _account(conn, g["id"], payer)["balance"] < amount:
        _open_debt(conn, g, payer, receiver, amount, cause, source)
        return False
    event = _event(conn, g, source, payer, {"amount": amount, "to": receiver})
    _transfer(conn, g, event, payer, receiver, amount, cause, req)
    return True


def _continue_obligations(conn: sqlite3.Connection, g: dict, context: dict) -> None:
    remaining=conn.execute("""SELECT id FROM debts WHERE game_id=?
        AND status='OPEN' ORDER BY rowid LIMIT 1""",(g["id"],)).fetchone()
    queue=context.get("card_queue",[])
    jail_move=context.get("jail_move")
    if remaining:
        value={"kind":"DEBT","debt_id":remaining["id"],"card_queue":queue}
        if jail_move:
            value["jail_move"]=jail_move
        _pending(conn,g,value,"BLOCKED")
    elif jail_move:
        debt=_row(conn,"SELECT debtor_id,status FROM debts WHERE game_id=? AND id=?",
                  (g["id"],jail_move["debt_id"]))
        player=_row(conn,"SELECT * FROM game_players WHERE game_id=? AND id=?",
                    (g["id"],debt["debtor_id"]))
        if debt["status"]=="PAID" and player["status"]=="ACTIVE":
            conn.execute("UPDATE game_players SET in_jail=0,jail_attempts=0 WHERE id=?",
                         (player["id"],))
            dice=jail_move["dice"]
            dest=(player["position"]+sum(dice))%40
            _move(conn,g,player,dest,salary=passing_go(player["position"],dest),
                  dice_total=sum(dice),reason="JAIL_THIRD_ROLL_AFTER_DEBT")
        else:
            _pending(conn,g,{"kind":"CARD_QUEUE","queue":queue} if queue else None,
                     "BLOCKED" if queue else "READY_END")
    else:
        _pending(conn,g,{"kind":"CARD_QUEUE","queue":queue} if queue else None,
                 "BLOCKED" if queue else "READY_END")


def _advance_card_queue(conn: sqlite3.Connection, g: dict, queue: list[dict],
                        req: str) -> None:
    """Un pago de carta por acción; el DEMO usa orden de turno documentado.

    No se generan deudas simultáneas con varios acreedores: una deuda se
    resuelve antes de ofrecer el siguiente pago. Esto NO certifica un orden
    de prelación oficial para ninguna edición física.
    """
    if not queue:
        _pending(conn,g,None)
        return
    item,rest=queue[0],queue[1:]
    active={p["id"] for p in conn.execute("""SELECT id FROM game_players
        WHERE game_id=? AND status='ACTIVE'""",(g["id"],))}
    if item["payer"] not in active or item["receiver"] not in active:
        _event(conn,g,"CARD_PAYMENT_SKIPPED",detail={
            "payer":item["payer"],"receiver":item["receiver"],
            "reason":"PLAYER_BANKRUPT"})
        _pending(conn,g,{"kind":"CARD_QUEUE","queue":rest},"BLOCKED") if rest else _pending(conn,g,None)
        return
    if _charge(conn,g,item["payer"],item["receiver"],item["amount"],
               item["cause"],req,"CARD_PAYMENT"):
        _pending(conn,g,{"kind":"CARD_QUEUE","queue":rest},"BLOCKED") if rest else _pending(conn,g,None)
    else:
        debt=_row(conn,"SELECT id FROM debts WHERE game_id=? AND cause=? AND status='OPEN'",
                  (g["id"],item["cause"]))
        _pending(conn,g,{"kind":"DEBT","debt_id":debt["id"],
                         "card_queue":rest},"BLOCKED")


def _check_invariants(conn: sqlite3.Connection, g: dict) -> None:
    """Verificaciones posteriores a cada operación, todavía dentro del commit."""
    bad = conn.execute("""SELECT COUNT(*) FROM (
      SELECT transaction_id FROM ledger_entries WHERE game_id=?
      GROUP BY transaction_id HAVING SUM(delta)<>0
    )""", (g["id"],)).fetchone()[0]
    if bad:
        raise GameError("LEDGER_INTEGRITY", "Hay transferencias que no cuadran", 503)
    balances = conn.execute("""SELECT a.id FROM accounts a LEFT JOIN
      (SELECT account_id,SUM(delta) AS total FROM ledger_entries
       WHERE game_id=? GROUP BY account_id) l ON l.account_id=a.id
       WHERE a.game_id=? AND a.balance<>COALESCE(l.total,0)""",
       (g["id"], g["id"])).fetchall()
    if balances:
        raise GameError("LEDGER_INTEGRITY", "Los saldos no coinciden con el libro mayor", 503)
    if conn.execute("""SELECT COUNT(*) FROM game_properties WHERE game_id=?""",
                    (g["id"],)).fetchone()[0] != 28:
        raise GameError("PROPERTY_INTEGRITY", "Catálogo de títulos del juego incompleto", 503)
    game = _game(conn, g["id"])
    props = _properties(conn, game)
    houses, hotels = building_stock(props)
    if houses != game["houses_bank"] or hotels != game["hotels_bank"]:
        raise GameError("BUILDING_INTEGRITY", "Inventario de casas/hoteles no cuadra", 503)
    for group in ("BROWN","LIGHT_BLUE","PINK","ORANGE","RED","YELLOW","GREEN","DARK_BLUE"):
        validate_group_levels(_profile(game), props, group)
    if conn.execute("""SELECT 1 FROM accounts WHERE game_id=? AND kind='PLAYER' AND balance<0""",
                    (g["id"],)).fetchone():
        raise GameError("LEDGER_INTEGRITY", "Saldo de jugador negativo", 503)
    if conn.execute("""SELECT 1 FROM game_players p WHERE p.game_id=? AND
        p.held_jail_cards <> (SELECT COUNT(*) FROM game_held_jail_cards h
            WHERE h.game_id=p.game_id AND h.player_id=p.id)""", (g["id"],)).fetchone():
        raise GameError("CARD_INTEGRITY", "El inventario de cartas no cuadra", 503)


def _state(conn: sqlite3.Connection, g: dict) -> dict:
    from .recovery import preview
    game = _game(conn, g["id"])
    profile = _profile(game)
    players = [dict(row) for row in conn.execute("""SELECT p.id,p.name,p.icon,p.turn_order,p.position,
        p.in_jail,p.jail_attempts,p.held_jail_cards,p.status,a.balance,
        p.nfc_tag_id AS card_id
        FROM game_players p JOIN accounts a ON a.player_id=p.id AND a.game_id=p.game_id
        WHERE p.game_id=? ORDER BY p.turn_order""", (g["id"],))]
    props = _properties(conn, game)
    titles = {p["position"]: p for p in profile["properties"]}
    linked_tags = {r["position"]:r["nfc_tag_id"] for r in conn.execute(
        """SELECT position,nfc_tag_id FROM property_tag_links WHERE
           edition_id=? AND active=1""", (game["edition_id"],))}
    enriched = [
        dict(p, property_tag_id=linked_tags.get(p["position"]),
             name=titles[p["position"]]["name"], type=titles[p["position"]]["type"],
             price=titles[p["position"]]["price"],
             mortgage=titles[p["position"]]["mortgage"],
             group=titles[p["position"]].get("group"),
             building_cost=titles[p["position"]].get("building_cost"))
        for p in props
    ]
    pending = json.loads(game["pending_json"]) if game["pending_json"] else None
    claims = [dict(row) for row in conn.execute("""SELECT * FROM rent_claims
        WHERE game_id=? AND status='CLAIMABLE' ORDER BY rowid""", (g["id"],))]
    debts = [dict(row) for row in conn.execute("""SELECT * FROM debts
        WHERE game_id=? AND status='OPEN' ORDER BY rowid""", (g["id"],))]
    auctions = [dict(row) for row in conn.execute(
        "SELECT * FROM auctions WHERE game_id=? AND status='OPEN'", (g["id"],))]
    physical = [dict(row) for row in conn.execute("""SELECT id,instruction,status FROM physical_actions
        WHERE game_id=? AND status='PENDING' ORDER BY rowid""", (g["id"],))]
    history = [{
        "ordinal": row["ordinal"], "kind": row["kind"],
        "actor_id": row["actor_id"],
        "detail": json.loads(row["payload_json"]), "created_at": row["created_at"],
    } for row in conn.execute("""SELECT * FROM game_events WHERE game_id=?
        ORDER BY ordinal DESC LIMIT 40""", (g["id"],))]
    held_cards=[dict(r) for r in conn.execute("""SELECT deck,card_id,player_id
        FROM game_held_jail_cards WHERE game_id=? ORDER BY deck""",(g["id"],))]
    unavailable_cards = {r["card_id"] for r in held_cards}
    return {
        "id": g["id"], "status": game["status"], "mode": game["mode"],
        "require_player_cards": bool(game["require_player_cards"]),
        "profile": {"id": profile["id"], "status": profile["status"],
                    "source": profile.get("source"),
                    "mortgage_interest_percent": profile["mortgage_interest_percent"],
                    "auction_start": profile["auction_start"],
                    "auction_step": profile["auction_step"]},
        "state_version": game["state_version"], "turn_order": game["turn_order"],
        "turn_number": game["turn_number"], "turn_state": game["turn_state"],
        "extra_roll": bool(game["extra_roll"]),
        "consecutive_doubles": game["consecutive_doubles"],
        "pending": pending,
        "players": players, "properties": enriched,
        "board": profile["board"], "cards": {
            deck: [c for c in cards if c["id"] not in unavailable_cards]
            for deck, cards in profile["cards"].items()
        } if pending and pending["kind"] == "CARD_SELECT" else None,
        "bank": {"houses": game["houses_bank"], "hotels": game["hotels_bank"]},
        "claims": claims, "debts": debts, "auctions": auctions,
        "held_cards":held_cards,
        "physical_actions": physical, "history": history,
        "recovery": preview(conn,game),
    }


def get_game(game_id: str, instance=DEFAULT_INSTANCE) -> dict:
    conn = connect(instance, readonly=True)
    try:
        return _state(conn, _game(conn, game_id))
    finally:
        conn.close()


def current_game(instance=DEFAULT_INSTANCE) -> dict | None:
    conn = connect(instance, readonly=True)
    try:
        row = conn.execute("""SELECT id FROM games WHERE status IN
         ('REGISTERING','READY','ACTIVE','PAUSED') LIMIT 1""").fetchone()
        return _state(conn, _game(conn, row["id"])) if row else None
    finally:
        conn.close()


def create_game(profile_id: str, key: str, instance=DEFAULT_INSTANCE,
                *, require_player_cards: bool = False) -> dict:
    if type(require_player_cards) is not bool:
        raise GameError("INVALID_INPUT", "require_player_cards debe ser booleano", 422)
    profile = load_profile(profile_id)
    # Un tablero en DRAFT o sin prueba física nunca puede presentarse como oficial.
    if profile["mode"] != "DEMO":
        raise GameError("RULE_NOT_VERIFIED", "Modo oficial aún no habilitado: requiere certificación física", 422)
    if not isinstance(key, str) or not 12 <= len(key) <= 128:
        raise GameError("IDEMPOTENCY_KEY_REQUIRED", "Clave de idempotencia inválida", 400)
    game_id = "g-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    raw, digest = profile_digest(profile)
    conn = connect(instance)
    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT * FROM games WHERE id=?", (game_id,)).fetchone()
        if existing:
            g = dict(existing)
            if (g["edition_id"] != profile_id
                    or bool(g["require_player_cards"]) != require_player_cards):
                raise GameError("IDEMPOTENCY_CONFLICT", "Clave reutilizada con otra configuración")
            result = _state(conn, g)
            conn.commit()
            return result
        active = conn.execute("""SELECT id FROM games WHERE status IN
          ('REGISTERING','READY','ACTIVE','PAUSED') LIMIT 1""").fetchone()
        if active:
            raise GameError("GAME_ALREADY_OPEN", "Ya existe una partida sin cerrar")
        if require_player_cards:
            available = conn.execute("""SELECT COUNT(*) FROM nfc_tags
                WHERE kind='PLAYER' AND status='ACTIVE'""").fetchone()[0]
            if available < 2:
                raise GameError("PLAYER_CARDS_REQUIRED",
                    "Prepara y verifica al menos dos tarjetas NFC antes de crear una partida con tarjetas", 422)
        conn.execute("""INSERT INTO games
          (id,status,mode,edition_id,profile_json,profile_sha256,require_player_cards,created_at)
          VALUES (?,'REGISTERING','DEMO',?,?,?,?,?)""",
          (game_id, profile_id, raw, digest, int(require_player_cards), _now()))
        conn.execute("""INSERT INTO accounts(id,game_id,kind,balance)
          VALUES (?,?,'BANK',0)""", (_id("acc-"), game_id))
        for p in profile["properties"]:
            conn.execute("INSERT INTO game_properties(game_id,position) VALUES (?,?)",
                         (game_id, p["position"]))
        g = _game(conn, game_id)
        _event(conn, g, "GAME_CREATED", detail={
            "edition": profile_id, "mode": "DEMO",
            "require_player_cards": require_player_cards})
        _check_invariants(conn, g)
        result = _state(conn, g)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _active_game(g: dict) -> None:
    if g["status"] != "ACTIVE":
        raise GameError("GAME_LOCKED", "Esta acción requiere una partida activa")


def _expired_rents(conn: sqlite3.Connection, g: dict, current_id: str) -> None:
    # Antes de registrar la nueva tirada. Una doble es otra tirada, aunque
    # no cambie turn_number ni cambie la persona que tira.
    policy = _profile(g)["rent_claim_expiry_rule"]
    if policy == "NEXT_ROLL":
        claims = conn.execute("""SELECT id FROM rent_claims WHERE game_id=?
            AND status='CLAIMABLE'""", (g["id"],)).fetchall()
    else:
        # Variante histórica: hasta la segunda persona siguiente. Se cuenta
        # el inicio de turnos, no el número de dobles del mismo jugador.
        limit = g["turn_number"] - 2
        claims = conn.execute("""SELECT id FROM rent_claims WHERE game_id=?
           AND status='CLAIMABLE' AND roll_number<=?""",
           (g["id"], limit)).fetchall()
    for claim in claims:
        conn.execute("UPDATE rent_claims SET status='EXPIRED' WHERE id=?", (claim["id"],))
        _event(conn, g, "RENT_EXPIRED", detail={"claim_id": claim["id"]})


def _move(conn: sqlite3.Connection, g: dict, player: dict, destination: int,
          *, origin: int | None = None, salary: bool = False,
          direct_jail: bool = False, dice_total: int = 0,
          modifier: int = 1, utility_multiplier: int | None = None,
          depth: int = 0, reason: str = "DICE", roll: dict | None = None) -> None:
    start = player["position"] if origin is None else origin
    pending = {
        "kind": "MOVE_CONFIRM", "player_id": player["id"],
        "origin": start, "destination": destination,
        "salary": salary, "direct_jail": direct_jail,
        "dice_total": dice_total, "modifier": modifier,
        "utility_multiplier": utility_multiplier,
        "depth": depth, "reason": reason,
    }
    if roll is not None:
        pending["roll"] = roll
    _pending(conn, g, pending, "MOVE_CONFIRM")
    _event(conn, g, "MOVEMENT_STARTED", player["id"], pending)


def _resolve_landing(conn: sqlite3.Connection, g: dict, player: dict,
                     pos: int, *, dice_total: int, modifier: int = 1,
                     utility_multiplier: int | None = None, depth: int = 0,
                     req: str = "") -> None:
    profile = _profile(g)
    kind = board_space(profile, pos)["type"]
    _pending(conn, g, None)
    landing_id = _event(conn, g, "LANDING", player["id"], {"position": pos, "type": kind})
    if kind in ("STREET", "RAILROAD", "UTILITY"):
        prop_state = _row(conn, "SELECT * FROM game_properties WHERE game_id=? AND position=?",
                          (g["id"], pos))
        if prop_state["owner_id"] is None:
            _pending(conn, g, {"kind": "PURCHASE_DECISION", "position": pos},
                     "BLOCKED")
        elif prop_state["owner_id"] != player["id"] and not prop_state["mortgaged"]:
            rent = compute_rent(profile, _properties(conn, g), pos,
                                prop_state["owner_id"], dice_total,
                                modifier=modifier, utility_multiplier=utility_multiplier)
            if rent > 0:
                claim = _id("rent-")
                conn.execute("""INSERT INTO rent_claims
                  (id,game_id,event_id,property_position,debtor_id,creditor_id,amount,roll_number,status)
                  VALUES (?,?,?,?,?,?,?,?,'CLAIMABLE')""",
                  (claim, g["id"], landing_id, pos, player["id"],
                   prop_state["owner_id"], rent, g["turn_number"]))
                _event(conn, g, "RENT_CLAIMABLE", player["id"],
                       {"claim_id": claim, "position": pos, "amount": rent,
                        "creditor": prop_state["owner_id"]})
    elif kind in ("CHANCE", "CHEST"):
        if depth > 6:
            _pending(conn, g, {"kind": "ADMIN_REVIEW", "reason": "Carta encadenada demasiado profunda"},
                     "BLOCKED")
        else:
            _pending(conn, g, {"kind": "CARD_SELECT", "deck": kind,
                               "depth": depth, "dice_total": dice_total}, "BLOCKED")
    elif kind == "TAX":
        policy=profile.get("income_tax_policy","FIXED")
        if policy=="CHOICE_FIXED_OR_WORTH" and pos==4:
            _pending(conn,g,{"kind":"TAX_CHOICE","position":pos,
                             "landing_id":landing_id,
                             "player_id":player["id"]},"BLOCKED")
        elif policy=="FIXED" or pos==38:
            _charge(conn,g,player["id"],None,profile["taxes"][str(pos)],
                    f"tax:{landing_id}",req,"TAX_PAID")
        else:
            raise GameError("RULE_NOT_VERIFIED","Política de impuestos no configurada")
    elif kind == "GO_TO_JAIL":
        _move(conn, g, player, 10, direct_jail=True, depth=depth,
              reason="BOARD_GO_TO_JAIL")
    # Las esquinas sin efectos no mueven dinero por estar allí.


def _finish_move(conn: sqlite3.Connection, g: dict, pending: dict, req: str) -> None:
    player = _player(conn, g["id"], pending["player_id"])
    new_pos = pending["destination"]
    conn.execute("UPDATE game_players SET position=? WHERE id=?", (new_pos, player["id"]))
    event = _event(conn, g, "PHYSICAL_MOVE_CONFIRMED", player["id"],
                   {"from": pending["origin"], "to": new_pos, "reason": pending["reason"]})
    _physical(conn, g, event, "Comprueba que la ficha física está en " + str(new_pos))
    # La confirmación del movimiento ya la da este botón, no dejar físico pendiente.
    conn.execute("UPDATE physical_actions SET status='CONFIRMED',confirmed_at=? WHERE event_id=?",
                 (_now(), event))
    if pending["direct_jail"]:
        conn.execute("""UPDATE game_players SET in_jail=1,jail_attempts=0
            WHERE id=?""", (player["id"],))
        conn.execute("UPDATE games SET extra_roll=0,consecutive_doubles=0 WHERE id=?", (g["id"],))
        _pending(conn, g, None)
        _event(conn, g, "JAILED", player["id"])
        return
    if pending["salary"]:
        salary = _profile(g)["go_salary"]
        event = _event(conn, g, "GO_CREDIT", player["id"], {"amount": salary})
        _transfer(conn, g, event, None, player["id"], salary,
                  "salary:" + event, req)
    if (pending.get("utility_multiplier") and pending.get("dice_total", 0) == 0
            and (owner := _row(conn, """SELECT owner_id,mortgaged FROM game_properties
                WHERE game_id=? AND position=?""", (g["id"], new_pos)))["owner_id"]
            not in (None, player["id"]) and not owner["mortgaged"]):
        _pending(conn, g, {"kind": "RENT_DICE", "player_id": player["id"],
                            "position": new_pos, "multiplier": pending["utility_multiplier"],
                            "depth": pending.get("depth", 0)}, "BLOCKED")
    else:
        _resolve_landing(conn, g, player, new_pos,
                         dice_total=pending.get("dice_total", 0),
                         modifier=pending.get("modifier", 1),
                         utility_multiplier=pending.get("utility_multiplier"),
                         depth=pending.get("depth", 0), req=req)


def _open_auction(conn: sqlite3.Connection, g: dict, pos: int) -> str:
    aid = _id("auction-")
    conn.execute("""INSERT INTO auctions(id,game_id,property_position,status)
                    VALUES (?,?,?,'OPEN')""", (aid, g["id"], pos))
    _pending(conn, g, {"kind": "AUCTION", "auction_id": aid,
                        "position": pos}, "BLOCKED")
    _event(conn, g, "AUCTION_OPENED", detail={"auction_id": aid, "position": pos})
    return aid


def _buy_building(conn: sqlite3.Connection, g: dict, profile: dict,
                  position: int, owner_id: str, req: str,
                  bid_price: int | None = None) -> None:
    """Mismo flujo y libro mayor para compra normal y edificio subastado."""
    level,dh,dt,money=plan_build(profile,_properties(conn,g),position,owner_id,
                                 "BUY_BUILDING")
    price=-money if bid_price is None else bid_price
    if _account(conn,g["id"],owner_id)["balance"] < price:
        raise GameError("INSUFFICIENT_FUNDS","Saldo insuficiente para el edificio",422)
    ev=_event(conn,g,"BUILDING_AUCTION_SETTLED" if bid_price is not None
              else "BUY_BUILDING",owner_id,
              {"position":position,"level":level,"price":price})
    _transfer(conn,g,ev,owner_id,None,price,"building:"+ev,req)
    conn.execute("UPDATE game_properties SET level=? WHERE game_id=? AND position=?",
                 (level,g["id"],position))
    conn.execute("""UPDATE games SET houses_bank=houses_bank+?,
               hotels_bank=hotels_bank+? WHERE id=?""",(dh,dt,g["id"]))
    _physical(conn,g,ev,"Coloca el edificio adjudicado sobre el título físico")


def _building_orders(pending: dict) -> list[dict]:
    """Solicitudes individuales, con recuperación de estados 0.7.0 en curso."""
    if "building_orders" in pending:
        return pending["building_orders"]
    positions=pending.get("building_requests",pending.get("requests",{}))
    ids=pending.get("building_order",pending.get("request_order",list(positions)))
    return [{"player_id":pid,"position":positions[pid]} for pid in ids]


def _building_order_state(kind: str, orders: list[dict], stock: int,
                          *, auction_id: str | None = None) -> dict:
    # Los mapas antiguos siguen exponiendo la primera casilla de cada jugador.
    first={}
    for item in orders:
        first.setdefault(item["player_id"],item["position"])
    ids=list(first)
    if auction_id is None:
        return {"kind":"BUILDING_SHORTAGE","building_kind":kind,
                "building_orders":orders,"requests":first,
                "request_order":ids,"stock":stock}
    return {"kind":"AUCTION","auction_mode":"BUILDING","auction_id":auction_id,
            "position":orders[0]["position"],"building_kind":kind,
            "building_orders":orders,"building_requests":first,
            "building_order":ids,"building_stock":stock}


def _building_units_available(profile: dict, props: list[dict],
                              player_id: str, kind: str,
                              cash: int, limit: int) -> int:
    """Capacidad potencial: viviendas legales y pagables, no interés real."""
    simulated=[dict(p) for p in props]
    count=0
    for _ in range(limit):
        candidate=None
        for title in simulated:
            if title["owner_id"]!=player_id:
                continue
            try:
                level,_,_,cost=plan_build(profile,simulated,title["position"],
                                          player_id,"BUY_BUILDING")
            except RuleError:
                continue
            if ("HOTEL" if level==5 else "HOUSE")==kind and cash>=profile["auction_start"]:
                candidate=(title["position"],level)
                break
        if candidate is None:
            break
        position,level=candidate
        for title in simulated:
            if title["position"]==position:
                title["level"]=level
                break
        # Una solicitud a subasta compromete como mínimo la puja inicial,
        # no el precio fijo de compra. La puja real se valida en BID.
        cash-=profile["auction_start"]
        count+=1
    return count


def _validate_building_order(profile: dict, props: list[dict],
                             player_id: str, positions: list[int],
                             kind: str, cash: int) -> None:
    simulated=[dict(p) for p in props]
    for position in positions:
        level,_,_,_=plan_build(profile,simulated,position,player_id,
                              "BUY_BUILDING")
        if ("HOTEL" if level==5 else "HOUSE")!=kind:
            raise GameError("WRONG_BUILDING_TYPE","La solicitud corresponde a otra pieza",422)
        for title in simulated:
            if title["position"]==position:
                title["level"]=level
                break
    if cash<len(positions)*profile["auction_start"]:
        raise GameError("INSUFFICIENT_FUNDS",
                        "Saldo insuficiente para ofertar por las piezas solicitadas",422)


def _require_player_id(conn: sqlite3.Connection, g: dict, payload: dict,
                       field: str = "player_id") -> dict:
    return _player(conn, g["id"], _text(payload, field, 80))


def _verify_game_card(conn: sqlite3.Connection, g: dict, actor_id: str,
                      token: object, action: str, role: str) -> None:
    """Autoriza por tarjeta J asignada en ESTA partida (NDEF es clonable)."""
    import re
    if not isinstance(token,str) or not re.fullmatch(r"MNP:1:J:[0-9a-f]{32}",token):
        raise GameError("NFC_CARD_REQUIRED",
                        "Escanea la tarjeta NFC del participante autorizado",422)
    row=conn.execute("""SELECT p.id,p.nfc_tag_id,t.token
        FROM game_players p JOIN nfc_tags t ON t.id=p.nfc_tag_id
        WHERE p.game_id=? AND p.id=? AND p.status='ACTIVE'
        AND t.kind='PLAYER' AND t.status='ACTIVE'""",
        (g["id"],actor_id)).fetchone()
    if row is None or not secrets.compare_digest(
            token,"MNP:1:J:"+row["token"]):
        raise GameError("NFC_CARD_MISMATCH",
                        "Tarjeta NFC distinta de la asignada a este participante",403)
    _event(conn,g,"NFC_CARD_PRESENTED",actor_id,
           {"tag_id":row["nfc_tag_id"],"action":action,"role":role})


def _verify_property_card(conn: sqlite3.Connection, g: dict,
                          position: int, token: object, action: str) -> None:
    import re
    row=conn.execute("""SELECT l.nfc_tag_id,t.token,t.kind,t.status
        FROM property_tag_links l JOIN nfc_tags t ON t.id=l.nfc_tag_id
        WHERE l.edition_id=? AND l.position=? AND l.active=1""",
        (g["edition_id"],position)).fetchone()
    if row is None:
        return  # Etiqueta P no vinculada todavía: modo NFC de jugadores.
    if row["kind"]!="PROPERTY" or row["status"]!="ACTIVE":
        raise GameError("PROPERTY_TAG_UNAVAILABLE",
                        "La tarjeta de este título no está activa",409)
    if (not isinstance(token,str)
            or not re.fullmatch(r"MNP:1:P:[0-9a-f]{32}",token)):
        raise GameError("NFC_PROPERTY_REQUIRED",
                        "Escanea la etiqueta NFC de este título",422)
    if not secrets.compare_digest(token,"MNP:1:P:"+row["token"]):
        raise GameError("NFC_PROPERTY_MISMATCH",
                        "La etiqueta NFC no corresponde a esta propiedad",403)
    _event(conn,g,"NFC_PROPERTY_PRESENTED",detail={
        "tag_id":row["nfc_tag_id"],"position":position,"action":action})


def _authorize_action(conn: sqlite3.Connection, g: dict, action: str,
                      data: dict) -> None:
    """La elección del participante sale del estado de juego, no del cliente."""
    if not g["require_player_cards"]:
        return
    current_actions={
        "CONFIRM_MOVE","BUY","JAIL_PAY","JAIL_CARD","JAIL_ROLL",
        "CHOOSE_CARD","RENT_DICE","CHOOSE_TAX",
    }
    if action in current_actions:
        actor=_current(conn,g)["id"]
    elif action in {"BID","CLAIM_RENT","BANKRUPTCY",
                    "BUILDING_REQUEST","WITHDRAW_BUILDING_REQUEST"}:
        actor=_text(data,"player_id",80)
        _player(conn,g["id"],actor)
        if action=="CLAIM_RENT":
            claim=_row(conn,"SELECT creditor_id FROM rent_claims WHERE game_id=? AND id=?",
                       (g["id"],_text(data,"claim_id",80)))
            if claim["creditor_id"]!=actor:
                raise GameError("WRONG_PLAYER","Solo el acreedor puede reclamar")
        if action=="BANKRUPTCY":
            debt_id=_get_pending(g,"DEBT")["debt_id"]
            debt=_row(conn,"SELECT debtor_id FROM debts WHERE game_id=? AND id=?",
                      (g["id"],debt_id))
            if debt["debtor_id"]!=actor:
                raise GameError("WRONG_PLAYER","El deudor debe autorizar su quiebra")
    elif action=="TRANSFER_JAIL_CARD":
        held=_row(conn,"""SELECT player_id FROM game_held_jail_cards
            WHERE game_id=? AND card_id=?""",
            (g["id"],_text(data,"card_id",20)))
        actor=held["player_id"]
    elif action=="CONTINUE_CARD":
        queue=_get_pending(g,"CARD_QUEUE")["queue"]
        if not queue:
            raise GameError("GAME_LOCKED","No hay más pagos de esta carta")
        next_payer=queue[0]["payer"]
        live=conn.execute("""SELECT 1 FROM game_players WHERE game_id=? AND id=?
            AND status='ACTIVE'""",(g["id"],next_payer)).fetchone()
        actor=next_payer if live else None
    elif action=="PAY_DEBT":
        debt=_row(conn,"SELECT debtor_id FROM debts WHERE game_id=? AND id=?",
                  (g["id"],_text(data,"debt_id",80)))
        actor=debt["debtor_id"]
    elif action in {"BUY_BUILDING","SELL_BUILDING","LIQUIDATE_GROUP",
                    "MORTGAGE","UNMORTGAGE","TRADE"}:
        owner=_row(conn,"SELECT owner_id FROM game_properties WHERE game_id=? AND position=?",
                   (g["id"],_strict_int(data,"position",0,39)))
        actor=owner["owner_id"]
        if actor is None:
            raise GameError("NOT_OWNER","Este título pertenece al banco")
    elif action=="RESOLVE_BUILDING_SHORTAGE":
        p=_get_pending(g,"BUILDING_SHORTAGE")
        houses,hotels=building_stock(_properties(conn,g))
        stock=p.get("stock",hotels if p["building_kind"]=="HOTEL" else houses)
        orders=_building_orders(p)
        actor=orders[0]["player_id"] if len(orders)<=stock else None
    elif action=="CLOSE_AUCTION":
        p=_get_pending(g,"AUCTION")
        auction=_row(conn,"SELECT winning_player_id,winning_amount FROM auctions WHERE game_id=? AND id=?",
                     (g["id"],p["auction_id"]))
        actor=auction["winning_player_id"]
        if actor is not None and _account(conn,g["id"],actor)["balance"]<auction["winning_amount"]:
            # Una puja insostenible se invalida sin tarjeta. La siguiente
            # adjudicación requiere otro commit con la tarjeta del nuevo líder.
            return
    else:
        return
    if actor is not None:
        _verify_game_card(conn,g,actor,data.get("nfc_token"),action,"ACTOR")
    if action in ("TRADE","TRANSFER_JAIL_CARD"):
        buyer_id=_text(data,"buyer_id",80)
        _player(conn,g["id"],buyer_id)
        _verify_game_card(conn,g,buyer_id,data.get("buyer_nfc_token"),action,"BUYER")
    if action in {"BUY","CLOSE_AUCTION","CLAIM_RENT","BUILDING_REQUEST",
                  "WITHDRAW_BUILDING_REQUEST","RESOLVE_BUILDING_SHORTAGE",
                  "BUY_BUILDING","SELL_BUILDING","LIQUIDATE_GROUP",
                  "MORTGAGE","UNMORTGAGE","TRADE"} and not (
                      action in {"CLOSE_AUCTION","RESOLVE_BUILDING_SHORTAGE"}
                      and actor is None):
        if action in {"BUY","CLOSE_AUCTION"}:
            p=_get_pending(g)
            pos=p.get("building_requests",{}).get(actor,p["position"])
        elif action=="RESOLVE_BUILDING_SHORTAGE":
            p=_get_pending(g,"BUILDING_SHORTAGE")
            pos=_building_orders(p)[0]["position"]
        elif action in {"BUILDING_REQUEST","WITHDRAW_BUILDING_REQUEST"}:
            pos=_strict_int(data,"position",0,39)
        elif action=="CLAIM_RENT":
            claim=_row(conn,"SELECT property_position FROM rent_claims WHERE game_id=? AND id=?",
                       (g["id"],_text(data,"claim_id",80)))
            pos=claim["property_position"]
        else:
            pos=_strict_int(data,"position",0,39)
        _verify_property_card(conn,g,pos,data.get("nfc_property_token"),action)
    if action=="LIQUIDATE_GROUP":
        pos=_strict_int(data,"position",0,39)
        prop=prop_by_position(_profile(g),pos)
        if prop["type"]!="STREET":
            raise GameError("NOT_STREET","Solo se liquidan grupos de calles",422)
        supplied=data.get("property_nfc_tokens",{})
        if not isinstance(supplied,dict):
            raise GameError("INVALID_INPUT","property_nfc_tokens inválidos",422)
        for other in color_positions(_profile(g),prop["group"]):
            if other!=pos:
                _verify_property_card(conn,g,other,
                    supplied.get(str(other)),action)
    if action=="PAY_DEBT":
        debt=_row(conn,"SELECT creditor_id FROM debts WHERE game_id=? AND id=?",
                  (g["id"],_text(data,"debt_id",80)))
        if debt["creditor_id"] is not None:
            _verify_game_card(conn,g,debt["creditor_id"],
                data.get("creditor_nfc_token"),action,"CREDITOR")
    if action=="CLAIM_RENT":
        claim=_row(conn,"SELECT debtor_id FROM rent_claims WHERE game_id=? AND id=?",
                   (g["id"],_text(data,"claim_id",80)))
        _verify_game_card(conn,g,claim["debtor_id"],
                          data.get("debtor_nfc_token"),action,"DEBTOR")
    if action=="BANKRUPTCY":
        debt_id=_get_pending(g,"DEBT")["debt_id"]
        debt=_row(conn,"SELECT debtor_id,creditor_id FROM debts WHERE game_id=? AND id=?",
                  (g["id"],debt_id))
        properties=[dict(p) for p in conn.execute("""SELECT gp.position,gp.mortgaged,
            l.nfc_tag_id FROM game_properties gp
            LEFT JOIN property_tag_links l ON l.edition_id=? AND
              l.position=gp.position AND l.active=1
            WHERE gp.game_id=? AND gp.owner_id=? ORDER BY gp.position""",
            (g["edition_id"],g["id"],debt["debtor_id"]))]
        if debt["creditor_id"] is not None:
            _verify_game_card(conn,g,debt["creditor_id"],
                              data.get("creditor_nfc_token"),action,"CREDITOR")
        creditors={d["creditor_id"] for d in conn.execute("""SELECT creditor_id
            FROM debts WHERE game_id=? AND debtor_id=? AND status='OPEN'""",
            (g["id"],debt["debtor_id"]))}
        if len(creditors)>1:
            supplied=data.get("creditor_nfc_tokens")
            if not isinstance(supplied,dict):
                raise GameError("NFC_CARD_REQUIRED",
                                "Los demás acreedores deben presentar su tarjeta",422)
            for creditor in sorted(x for x in creditors
                                   if x is not None and x!=debt["creditor_id"]):
                _verify_game_card(conn,g,creditor,supplied.get(creditor),
                                  action,"OTHER_CREDITOR")
        linked=[p for p in properties if p["nfc_tag_id"]]
        if linked:
            supplied=data.get("property_nfc_tokens")
            if not isinstance(supplied,dict):
                raise GameError("NFC_PROPERTY_REQUIRED",
                                "Presenta las etiquetas de los títulos transferidos",422)
            for prop in linked:
                _verify_property_card(conn,g,prop["position"],
                    supplied.get(str(prop["position"])),action)


def _execute(conn: sqlite3.Connection, g: dict, action: str,
             data: dict, req: str) -> None:
    if action == 'REVERSE_OPERATION':
        from .recovery import reverse
        _active_game(g)
        reverse(conn,g,data,req)
        return
    profile = _profile(g)
    if g["status"] == "PAUSED" and action not in ("RESUME", "ABANDON"):
        raise GameError("GAME_LOCKED", "La partida está en pausa")
    if g["status"] in ("FINISHED", "ABANDONED"):
        raise GameError("GAME_LOCKED", "La partida ha terminado")

    if action == "JOIN":
        if g["status"] != "REGISTERING":
            raise GameError("GAME_LOCKED", "El registro ya ha terminado")
        name = _text(data, "name", 40)
        icon = _text(data, "icon", 40)
        if icon not in ICONS:
            raise GameError("INVALID_ICON", "Selecciona una ficha disponible", 422)
        count = conn.execute("SELECT COUNT(*) FROM game_players WHERE game_id=?", (g["id"],)).fetchone()[0]
        if count >= profile["max_players"]:
            raise GameError("PLAYER_LIMIT", "Máximo seis jugadores")
        if conn.execute("""SELECT 1 FROM game_players WHERE game_id=? AND
             (lower(name)=lower(?) OR icon=?)""", (g["id"], name, icon)).fetchone():
            raise GameError("PLAYER_IN_USE", "Nombre o ficha ya registrados")
        nfc_id = None
        token = data.get("nfc_token")
        if g["require_player_cards"] and token is None:
            raise GameError("PLAYER_CARD_REQUIRED",
                            "Cada jugador debe escanear una tarjeta NFC al registrarse", 422)
        if token is not None:
            import re
            match = re.fullmatch(r"MNP:1:J:([0-9a-f]{32})",token) if isinstance(token,str) else None
            if match is None:
                raise GameError("WRONG_CARD_TYPE","Se requiere una tarjeta de jugador NDEF activa",422)
            tag=conn.execute("SELECT id,status,kind,token FROM nfc_tags WHERE token=?",
                             (match.group(1),)).fetchone()
            if not tag or tag["status"]!="ACTIVE" or tag["kind"]!="PLAYER":
                raise GameError("UNKNOWN_NFC_TOKEN","La tarjeta no está verificada",422)
            nfc_id=tag["id"]
            if conn.execute("SELECT 1 FROM game_players WHERE game_id=? AND nfc_tag_id=?",
                            (g["id"],nfc_id)).fetchone():
                raise GameError("PLAYER_CARD_IN_USE","La tarjeta ya está asignada en esta partida")
        pid = _id("p-")
        conn.execute("""INSERT INTO game_players(id,game_id,name,icon,turn_order,nfc_tag_id)
                        VALUES(?,?,?,?,?,?)""", (pid, g["id"], name, icon, count,nfc_id))
        conn.execute("""INSERT INTO accounts(id,game_id,player_id,kind,balance)
                        VALUES(?,?,?,'PLAYER',0)""", (_id("acc-"), g["id"], pid))
        ev = _event(conn, g, "INITIAL_FUNDS", pid, {"amount": profile["starting_cash"]})
        _transfer(conn, g, ev, None, pid, profile["starting_cash"],
                  "initial:" + pid, req)
        return

    if action == "START":
        if g["status"] != "REGISTERING":
            raise GameError("GAME_LOCKED", "Partida ya iniciada")
        count = conn.execute("SELECT COUNT(*) FROM game_players WHERE game_id=?", (g["id"],)).fetchone()[0]
        if not 2 <= count <= profile["max_players"]:
            raise GameError("PLAYERS_REQUIRED", "Se requieren 2 a 6 participantes")
        if g["require_player_cards"]:
            linked = conn.execute("""SELECT COUNT(*) FROM game_players p
                JOIN nfc_tags t ON p.nfc_tag_id=t.id AND t.kind='PLAYER' AND t.status='ACTIVE'
                WHERE p.game_id=?""", (g["id"],)).fetchone()[0]
            if linked != count:
                raise GameError("PLAYER_CARDS_REQUIRED",
                                "Cada ficha debe tener una tarjeta NFC activa y exclusiva")
        conn.execute("""UPDATE games SET status='ACTIVE',turn_order=0,turn_number=1,
             turn_state='AWAITING_ROLL' WHERE id=?""", (g["id"],))
        _event(conn, g, "GAME_STARTED", detail={"players": count})
        return

    if action in ("PAUSE", "RESUME", "ABANDON"):
        if action == "PAUSE":
            _active_game(g)
            conn.execute("UPDATE games SET status='PAUSED' WHERE id=?", (g["id"],))
        elif action == "RESUME":
            if g["status"] != "PAUSED":
                raise GameError("GAME_LOCKED", "La partida no está en pausa")
            conn.execute("UPDATE games SET status='ACTIVE' WHERE id=?", (g["id"],))
        else:
            if g["status"] not in ("REGISTERING", "READY", "ACTIVE", "PAUSED"):
                raise GameError("GAME_LOCKED", "La partida no se puede abandonar")
            if _text(data, "confirmation") != "ABANDONAR":
                raise GameError("CONFIRMATION_REQUIRED", "Escribe ABANDONAR", 422)
            conn.execute("UPDATE games SET status='ABANDONED',closed_at=? WHERE id=?",
                         (_now(), g["id"]))
        _event(conn, g, "GAME_" + action)
        return

    _active_game(g)
    # El modo de tarjeta exige una presentación nueva para cada operación.
    # El escaneo NFC no ejecuta nunca un movimiento de dinero por sí solo.
    if action != "CONFIRM_PHYSICAL":
        _authorize_action(conn,g,action,data)
    if action != "CONFIRM_PHYSICAL" and conn.execute("""SELECT 1 FROM physical_actions
       WHERE game_id=? AND status='PENDING' LIMIT 1""", (g["id"],)).fetchone():
        raise GameError("PHYSICAL_RECONCILIATION_REQUIRED",
                        "Confirma primero los cambios físicos pendientes")
    pending = json.loads(g["pending_json"]) if g["pending_json"] else None

    if action in ("ROLL", "CORRECT_ROLL"):
        if action == "CORRECT_ROLL":
            preview = _get_pending(g, "MOVE_CONFIRM")
            if preview["reason"] not in {"DICE", "THIRD_DOUBLE"} or "roll" not in preview:
                raise GameError("ROLL_CORRECTION_UNAVAILABLE",
                    "Solo se corrigen dados registrados en esta versión antes de confirmar el movimiento")
            previous_doubles = preview["roll"]["previous_doubles"]
        else:
            _no_pending(g)
            if g["turn_state"] != "AWAITING_ROLL":
                raise GameError("GAME_LOCKED", "Termina/resuelve el turno antes de lanzar")
            previous_doubles = g["consecutive_doubles"]
        current = _current(conn, g)
        if current["in_jail"]:
            raise GameError("JAIL_DECISION", "Elige cómo salir de la cárcel")
        a, b = _strict_int(data, "die_a", 1, 6), _strict_int(data, "die_b", 1, 6)
        if action == "ROLL":
            _expired_rents(conn, g, current["id"])
        if conn.execute("SELECT 1 FROM debts WHERE game_id=? AND status='OPEN'", (g["id"],)).fetchone():
            raise GameError("DEBT_DUE", "Existen deudas exigibles sin resolver")
        double = a == b
        roll = {"dice": [a, b], "previous_doubles": previous_doubles}
        if action == "CORRECT_ROLL":
            _event(conn, g, "DICE_CORRECTED", current["id"],
                   {"dice": [a, b], "previous_dice": preview["roll"]["dice"]})
        if double and previous_doubles == 2:
            conn.execute("UPDATE games SET consecutive_doubles=2,extra_roll=0 WHERE id=?",
                         (g["id"],))
            _event(conn, g, "THIRD_DOUBLE_JAIL", current["id"], {"dice": [a, b]})
            _move(conn, g, current, 10, direct_jail=True, reason="THIRD_DOUBLE", roll=roll)
        else:
            conn.execute("""UPDATE games SET consecutive_doubles=?,extra_roll=?
                            WHERE id=?""",
                         (previous_doubles+1 if double else 0,
                          int(double), g["id"]))
            _event(conn, g, "DICE_ROLLED", current["id"], {"dice": [a, b]})
            dest = (current["position"] + a + b) % 40
            _move(conn, g, current, dest, salary=passing_go(current["position"], dest),
                  dice_total=a+b, reason="DICE", roll=roll)
        return

    if action == "JAIL_PAY" or action == "JAIL_CARD":
        _no_pending(g)
        current = _current(conn, g)
        if not current["in_jail"] or g["turn_state"] != "AWAITING_ROLL":
            raise GameError("GAME_LOCKED", "No existe decisión de cárcel en este turno")
        if action == "JAIL_PAY":
            if not _charge(conn, g, current["id"], None, profile["jail_fine"],
                           "jailpay:"+_id("c-"), req, "JAIL_FINE"):
                return
        else:
            if current["held_jail_cards"] < 1:
                raise GameError("NO_JAIL_CARD", "No tienes tarjeta de salida")
            held = conn.execute("""SELECT deck,card_id FROM game_held_jail_cards
                WHERE game_id=? AND player_id=? ORDER BY deck LIMIT 1""",
                (g["id"],current["id"])).fetchone()
            if held is None:
                raise GameError("CARD_STATE_UNVERIFIED",
                    "No se puede identificar la carta física retenida")
            conn.execute("DELETE FROM game_held_jail_cards WHERE game_id=? AND card_id=?",
                         (g["id"],held["card_id"]))
            conn.execute("""UPDATE game_players SET held_jail_cards=held_jail_cards-1
                            WHERE id=?""", (current["id"],))
            ev=_event(conn,g,"JAIL_CARD_RETURNED",current["id"],
                      {"deck":held["deck"],"card_id":held["card_id"]})
            _physical(conn,g,ev,"Devuelve la carta "+held["card_id"]+
                      " al fondo del mazo "+held["deck"])
        conn.execute("UPDATE game_players SET in_jail=0,jail_attempts=0 WHERE id=?", (current["id"],))
        _event(conn, g, "JAILED_RELEASED", current["id"], {"method": action})
        return

    if action == "JAIL_ROLL":
        _no_pending(g)
        current = _current(conn, g)
        if not current["in_jail"] or g["turn_state"] != "AWAITING_ROLL":
            raise GameError("GAME_LOCKED", "No es un intento de salida de cárcel")
        a, b = _strict_int(data, "die_a", 1, 6), _strict_int(data, "die_b", 1, 6)
        _expired_rents(conn,g,current["id"])
        attempts = current["jail_attempts"]+1
        _event(conn, g, "JAIL_DICE", current["id"], {"dice":[a,b],"attempt":attempts})
        if a == b or attempts == 3:
            if attempts == 3 and a != b and not _charge(
                conn, g, current["id"], None, profile["jail_fine"],
                "jailthird:"+_id("c-"), req, "JAIL_FINE"
            ):
                debt_pending=_get_pending(_game(conn,g["id"]),"DEBT")
                debt_pending["jail_dice"]=[a,b]
                _pending(conn,g,debt_pending,"BLOCKED")
                return
            conn.execute("UPDATE game_players SET in_jail=0,jail_attempts=0 WHERE id=?",
                         (current["id"],))
            conn.execute("UPDATE games SET extra_roll=0,consecutive_doubles=0 WHERE id=?",
                         (g["id"],))
            dest = (current["position"]+a+b)%40
            _move(conn, g, current, dest,
                  salary=passing_go(current["position"],dest),
                  dice_total=a+b, reason="JAIL_RELEASE_ROLL")
        else:
            conn.execute("UPDATE game_players SET jail_attempts=? WHERE id=?", (attempts,current["id"]))
            _pending(conn, g, None, "READY_END")
        return

    if action == "CONFIRM_MOVE":
        details = _get_pending(g, "MOVE_CONFIRM")
        _finish_move(conn, g, details, req)
        return

    if action == "END_TURN":
        _no_pending(g)
        if g["turn_state"] != "READY_END":
            raise GameError("GAME_LOCKED", "Debes resolver la casilla actual")
        if conn.execute("SELECT 1 FROM debts WHERE game_id=? AND status='OPEN'", (g["id"],)).fetchone():
            raise GameError("DEBT_DUE", "Hay deudas que deben resolverse")
        active_now = conn.execute("""SELECT id FROM game_players WHERE game_id=?
             AND turn_order=? AND status='ACTIVE'""",(g["id"],g["turn_order"])).fetchone()
        # El jugador eliminado no puede conservar el derecho a otra tirada.
        orders = [p["turn_order"] for p in conn.execute(
            "SELECT turn_order FROM game_players WHERE game_id=? AND status='ACTIVE' ORDER BY turn_order",
            (g["id"],))]
        if len(orders) <= 1:
            winner=conn.execute("""SELECT id FROM game_players WHERE game_id=?
                  AND status='ACTIVE' LIMIT 1""",(g["id"],)).fetchone()
            conn.execute("""UPDATE games SET status='FINISHED',closed_at=?,extra_roll=0,
                          consecutive_doubles=0 WHERE id=?""",(_now(),g["id"]))
            _event(conn, g, "GAME_FINISHED",detail={
                "winner_id":winner["id"] if winner else None})
            return
        if g["extra_roll"] and active_now:
            conn.execute("UPDATE games SET extra_roll=0,turn_state='AWAITING_ROLL' WHERE id=?",
                         (g["id"],))
            _event(conn, g, "EXTRA_ROLL_STARTED", active_now["id"])
            return
        next_orders = [order for order in orders if order > g["turn_order"]]
        next_order = min(next_orders) if next_orders else min(orders)
        conn.execute("""UPDATE games SET turn_order=?,turn_number=turn_number+1,
           consecutive_doubles=0,turn_state='AWAITING_ROLL' WHERE id=?""",
          (next_order, g["id"]))
        _event(conn, g, "TURN_STARTED", detail={"turn_order":next_order})
        return

    if action == "BUILDING_REQUEST":
        p=_get_pending(g,"BUILDING_SHORTAGE")
        player=_require_player_id(conn,g,data)
        position=_strict_int(data,"position",0,39)
        orders=_building_orders(p)
        props=_properties(conn,g)
        stock=(building_stock(props)[1] if p["building_kind"]=="HOTEL"
               else building_stock(props)[0])
        mine=[r["position"] for r in orders if r["player_id"]==player["id"]]
        if len(mine)>=stock:
            raise GameError("BUILDING_REQUEST_LIMIT",
                            "No se pueden solicitar más unidades que las disponibles",422)
        _validate_building_order(profile,props,player["id"],mine+[position],
                                 p["building_kind"],
                                 _account(conn,g["id"],player["id"])["balance"])
        orders=orders+[{"player_id":player["id"],"position":position}]
        _pending(conn,g,_building_order_state(p["building_kind"],orders,stock),"BLOCKED")
        _event(conn,g,"BUILDING_REQUESTED",player["id"],{"position":position,
                                                       "units":len(mine)+1})
        return

    if action == "WITHDRAW_BUILDING_REQUEST":
        p=_get_pending(g,"BUILDING_SHORTAGE")
        player=_require_player_id(conn,g,data)
        position=_strict_int(data,"position",0,39)
        orders=_building_orders(p)
        last=next((i for i in range(len(orders)-1,-1,-1)
                   if orders[i]["player_id"]==player["id"]),None)
        if last is None or orders[last]["position"]!=position:
            raise GameError("BUILDING_REQUEST_REQUIRED",
                            "Solo puedes retirar tu última unidad solicitada",422)
        remaining=orders[:last]+orders[last+1:]
        _pending(conn,g,_building_order_state(p["building_kind"],remaining,
                 p["stock"]) if remaining else None,
                 "BLOCKED" if remaining else "READY_END")
        _event(conn,g,"BUILDING_REQUEST_WITHDRAWN",player["id"],
               {"position":position})
        return

    if action == "RESOLVE_BUILDING_SHORTAGE":
        p=_get_pending(g,"BUILDING_SHORTAGE")
        orders=_building_orders(p)
        houses,hotels=building_stock(_properties(conn,g))
        stock=hotels if p["building_kind"]=="HOTEL" else houses
        if stock<=0:
            raise GameError("BUILDING_INVENTORY_EXHAUSTED","No quedan piezas",422)
        if len(orders)<=stock:
            if data.get("confirmation")!="SIN COMPETENCIA":
                raise GameError("CONFIRMATION_REQUIRED",
                    "El banquero debe confirmar que no hay solicitudes adicionales",422)
            first=orders[0]
            _buy_building(conn,g,profile,first["position"],first["player_id"],req)
            left=orders[1:]
            _pending(conn,g,_building_order_state(p["building_kind"],left,stock-1)
                     if left else None,"BLOCKED" if left else "READY_END")
        else:
            if data.get("confirmation")!="ABRIR SUBASTA":
                raise GameError("CONFIRMATION_REQUIRED","Confirma la subasta",422)
            aid=_open_auction(conn,g,orders[0]["position"])
            _pending(conn,g,_building_order_state(p["building_kind"],orders,stock,
                                                 auction_id=aid),"BLOCKED")
            _event(conn,g,"BUILDING_SHORTAGE_AUCTION",detail={
                "kind":p["building_kind"],"orders":orders,"stock":stock})
        return

    if action == "BUY":
        p = _get_pending(g, "PURCHASE_DECISION")
        current = _current(conn,g)
        config = prop_by_position(profile, p["position"])
        price = config["price"]
        if _account(conn,g["id"],current["id"])["balance"] < price:
            raise GameError("INSUFFICIENT_FUNDS", "No puedes comprar: debes subastar", 422)
        event = _event(conn,g,"PROPERTY_PURCHASED",current["id"],
                       {"position":p["position"],"price":price})
        _transfer(conn,g,event,current["id"],None,price,
                  "buy:"+event,req)
        conn.execute("""UPDATE game_properties SET owner_id=? WHERE game_id=?
          AND position=? AND owner_id IS NULL""",
          (current["id"],g["id"],p["position"]))
        _physical(conn,g,event,"Entrega el título físico al jugador propietario")
        _pending(conn,g,None)
        return

    if action == "OPEN_AUCTION":
        p=_get_pending(g,"PURCHASE_DECISION")
        _open_auction(conn,g,p["position"])
        return

    if action == "BID":
        p=_get_pending(g,"AUCTION")
        player=_require_player_id(conn,g,data)
        amount=_strict_int(data,"amount",1)
        if p.get("auction_mode")=="BUILDING" and player["id"] not in p["building_requests"]:
            raise GameError("BUILDING_REQUEST_REQUIRED","No solicitaste este edificio",422)
        auc=_row(conn,"SELECT * FROM auctions WHERE id=? AND game_id=?",
                 (p["auction_id"],g["id"]))
        if amount < profile["auction_start"] or amount < auc["winning_amount"] + profile["auction_step"]:
            raise GameError("LOW_BID","La puja no supera el mínimo permitido",422)
        if _account(conn,g["id"],player["id"])["balance"] < amount:
            raise GameError("INSUFFICIENT_FUNDS", "No puedes ofrecer más efectivo del que tienes", 422)
        # La puja es una oferta, no adjudica el título ni genera deuda.
        conn.execute("""INSERT INTO auction_bids(id,auction_id,player_id,amount,created_at)
                 VALUES (?,?,?,?,?)""",
                 (_id("bid-"),auc["id"],player["id"],amount,_now()))
        conn.execute("UPDATE auctions SET winning_player_id=?,winning_amount=? WHERE id=?",
                     (player["id"],amount,auc["id"]))
        _event(conn,g,"AUCTION_BID",player["id"],{"auction":auc["id"],"amount":amount})
        return

    if action == "CLOSE_AUCTION":
        p=_get_pending(g,"AUCTION")
        auc=_row(conn,"SELECT * FROM auctions WHERE id=? AND game_id=?",
                 (p["auction_id"],g["id"]))
        # El mejor postor puede haber tenido que pagar obligaciones después de
        # pujar. No congelar la subasta: invalidar ofertas impagables y usar la
        # mejor oferta aún solvente (nunca fabricar crédito privado).
        winning = None
        for bid in conn.execute("""SELECT b.player_id,b.amount FROM auction_bids b
            JOIN game_players gp ON gp.id=b.player_id
            WHERE b.auction_id=? AND gp.game_id=? AND gp.status='ACTIVE'
            ORDER BY b.amount DESC, b.rowid ASC""", (auc["id"],g["id"])):
            if _account(conn,g["id"],bid["player_id"])["balance"] >= bid["amount"]:
                winning = dict(bid)
                break
            _event(conn,g,"AUCTION_BID_INVALIDATED",bid["player_id"],
                   {"auction":auc["id"],"amount":bid["amount"],"reason":"INSUFFICIENT_FUNDS"})
        if winning is not None and (
            winning["player_id"] != auc["winning_player_id"]
            or winning["amount"] != auc["winning_amount"]
        ):
            # Registrar y presentar el siguiente postor solvente, para que
            # él mismo autorice la adjudicación con su tarjeta NFC.
            conn.execute("""UPDATE auctions SET winning_player_id=?,winning_amount=?
                WHERE id=?""",(winning["player_id"],winning["amount"],auc["id"]))
            _event(conn,g,"AUCTION_BID_REVISED",winning["player_id"],
                   {"auction":auc["id"],"amount":winning["amount"]})
            return
        if winning is None:
            conn.execute("""UPDATE auctions SET status='NO_BIDS',winning_player_id=NULL,
                         winning_amount=0 WHERE id=?""", (auc["id"],))
            _event(conn,g,"AUCTION_NO_BIDS",detail={"position":p["position"]})
        else:
            winner=_player(conn,g["id"],winning["player_id"])
            winning_amount=winning["amount"]
            conn.execute("UPDATE auctions SET winning_player_id=?,winning_amount=? WHERE id=?",
                         (winner["id"],winning_amount,auc["id"]))
            if p.get("auction_mode")=="BUILDING":
                winner_pos=p["building_requests"].get(winner["id"])
                if winner_pos is None:
                    raise GameError("BUILDING_REQUEST_REQUIRED","Postor sin solicitud",422)
                _buy_building(conn,g,profile,winner_pos,winner["id"],req,
                              bid_price=winning_amount)
            else:
                ev=_event(conn,g,"AUCTION_SETTLED",winner["id"],
                          {"position":p["position"],"amount":winning_amount})
                _transfer(conn,g,ev,winner["id"],None,winning_amount,
                          "auction:"+auc["id"],req)
                conn.execute("""UPDATE game_properties SET owner_id=?
                  WHERE game_id=? AND position=? AND owner_id IS NULL""",
                  (winner["id"],g["id"],p["position"]))
                _physical(conn,g,ev,"Entrega el título físico al ganador de la subasta")
            conn.execute("UPDATE auctions SET status='SETTLED' WHERE id=?",(auc["id"],))
        if p.get("auction_mode")=="BUILDING":
            if winning is None:
                # Sin pujas no se consume la reserva ni se adjudica gratuitamente.
                _pending(conn,g,None)
            else:
                orders=_building_orders(p)
                winner_id=winning["player_id"]
                first=next(i for i,item in enumerate(orders)
                           if item["player_id"]==winner_id)
                remaining=orders[:first]+orders[first+1:]
                houses,hotels=building_stock(_properties(conn,g))
                stock=hotels if p["building_kind"]=="HOTEL" else houses
                if stock and remaining:
                    if len(remaining)>stock:
                        aid=_open_auction(conn,g,remaining[0]["position"])
                        _pending(conn,g,_building_order_state(
                            p["building_kind"],remaining,stock,auction_id=aid),"BLOCKED")
                    else:
                        _pending(conn,g,_building_order_state(
                            p["building_kind"],remaining,stock),"BLOCKED")
                else:
                    _pending(conn,g,None)
        else:
            queue=p.get("queue_rest",[])
            if queue:
                next_pos=queue[0]
                aid=_open_auction(conn,g,next_pos)
                _pending(conn,g,{"kind":"AUCTION","auction_id":aid,
                                 "position":next_pos,"queue_rest":queue[1:],
                                 "card_queue":p.get("card_queue",[]),
                                 "jail_move":p.get("jail_move")},"BLOCKED")
            else:
                _continue_obligations(conn,g,p)
        return

    if action == "CLAIM_RENT":
        claim_id=_text(data,"claim_id",80)
        claimant=_text(data,"player_id",80)
        claim=_row(conn,"SELECT * FROM rent_claims WHERE game_id=? AND id=?",
                   (g["id"],claim_id))
        if claim["status"]!="CLAIMABLE":
            raise GameError("RENT_CLAIM_EXPIRED","La renta ya no se puede reclamar")
        if claim["creditor_id"]!=claimant:
            raise GameError("WRONG_PLAYER","Solo el propietario al aterrizaje puede reclamar")
        if pending:
            raise GameError("GAME_LOCKED","Resuelve primero la operación pendiente")
        conn.execute("UPDATE rent_claims SET status='CLAIMED' WHERE id=?",(claim_id,))
        _event(conn,g,"RENT_CLAIMED",claimant,{"claim_id":claim_id,
                  "amount":claim["amount"]})
        if _charge(conn,g,claim["debtor_id"],claimant,claim["amount"],
                   "rent:"+claim_id,req,"RENT_PAID"):
            conn.execute("UPDATE rent_claims SET status='PAID' WHERE id=?",(claim_id,))
        return

    if action == "PAY_DEBT":
        debt_id=_text(data,"debt_id",80)
        debt=_row(conn,"SELECT * FROM debts WHERE game_id=? AND id=?",
                  (g["id"],debt_id))
        if debt["status"]!="OPEN":
            raise GameError("DEBT_ALREADY_RESOLVED","La obligación ya fue resuelta")
        context=dict(pending or {})
        jail_move=context.get("jail_move")
        if not jail_move and context.get("jail_dice"):
            jail_move={"debt_id":context.get("debt_id"),"dice":context["jail_dice"]}
        if jail_move:
            if not isinstance(jail_move,dict):
                raise GameError("JAIL_CONTEXT_UNVERIFIED","Contexto de cárcel no verificable")
            jail_debt=conn.execute("SELECT * FROM debts WHERE game_id=? AND id=?",
                                   (g["id"],jail_move.get("debt_id"))).fetchone()
            dice=jail_move.get("dice")
            if (jail_debt is None or not jail_debt["cause"].startswith("jailthird:")
                    or jail_debt["status"] not in {"OPEN","PAID"}
                    or context.get("card_queue")
                    or not isinstance(dice,list) or len(dice)!=2
                    or any(type(d) is not int or not 1<=d<=6 for d in dice)):
                raise GameError("JAIL_CONTEXT_UNVERIFIED",
                                "No se puede verificar la tirada de salida de cárcel")
            context["jail_move"]=jail_move
        if debt["cause"].startswith("jailthird:") and (
                not jail_move or jail_move["debt_id"]!=debt_id):
            raise GameError("JAIL_CONTEXT_UNVERIFIED",
                            "Faltan los dados verificados del tercer intento de cárcel")
        if _account(conn,g["id"],debt["debtor_id"])["balance"] < debt["amount"]:
            raise GameError("INSUFFICIENT_FUNDS","Vende edificios o hipoteca antes de pagar",422)
        event=_event(conn,g,"DEBT_PAID",debt["debtor_id"],
                     {"debt_id":debt_id,"amount":debt["amount"]})
        _transfer(conn,g,event,debt["debtor_id"],debt["creditor_id"],
                  debt["amount"],"debtpay:"+debt_id,req)
        conn.execute("UPDATE debts SET status='PAID' WHERE id=?",(debt_id,))
        if debt["cause"].startswith("rent:"):
            conn.execute("""UPDATE rent_claims SET status='PAID'
               WHERE game_id=? AND id=? AND status='CLAIMED'""",
               (g["id"],debt["cause"].split(":",1)[1]))
        if debt["cause"].startswith("jailpay:"):
            conn.execute("UPDATE game_players SET in_jail=0,jail_attempts=0 WHERE id=?",
                         (debt["debtor_id"],))
            _event(conn,g,"JAILED_RELEASED",debt["debtor_id"],{"method":"DEBT_SETTLED"})
        _continue_obligations(conn,g,context)
        if debt["cause"].startswith("jailpay:") and not _game(conn,g["id"])["pending_json"]:
            conn.execute("UPDATE games SET turn_state='AWAITING_ROLL' WHERE id=?",(g["id"],))
        return

    if action in ("BUY_BUILDING","SELL_BUILDING","LIQUIDATE_GROUP",
                  "MORTGAGE","UNMORTGAGE","TRADE"):
        pos=_strict_int(data,"position",0,39)
        config=prop_by_position(profile,pos)
        state=_row(conn,"SELECT * FROM game_properties WHERE game_id=? AND position=?",
                   (g["id"],pos))
        owner_id=state["owner_id"]
        if owner_id is None:
            raise GameError("NOT_OWNER","El título aún pertenece al banco")
        owner=_player(conn,g["id"],owner_id)
        if pending and pending["kind"]!="DEBT":
            raise GameError("GAME_LOCKED","Termina primero la operación pendiente")
        if pending and action in ("BUY_BUILDING","UNMORTGAGE"):
            raise GameError("DEBT_DUE","No se permiten gastos voluntarios durante una deuda")
        if pending and action=="TRADE":
            debt=_row(conn,"SELECT debtor_id FROM debts WHERE game_id=? AND id=? AND status='OPEN'",
                      (g["id"],pending["debt_id"]))
            if owner_id!=debt["debtor_id"]:
                raise GameError("DEBT_DUE","Solo el deudor puede vender un título para obtener liquidez")
        props=_properties(conn,g)
        if action=="BUY_BUILDING":
            new_level,_,_,cost=plan_build(profile,props,pos,owner_id,action)
            if _account(conn,g["id"],owner_id)["balance"] < -cost:
                raise GameError("INSUFFICIENT_FUNDS","Saldo insuficiente para construir",422)
            houses,hotels=building_stock(props)
            kind="HOTEL" if new_level==5 else "HOUSE"
            bank_count=hotels if kind=="HOTEL" else houses
            potential={p["id"]:_building_units_available(
                profile,props,p["id"],kind,
                _account(conn,g["id"],p["id"])["balance"],bank_count+1)
                for p in conn.execute("SELECT id FROM game_players WHERE game_id=? AND status='ACTIVE'",
                                      (g["id"],))}
            rivals=any(units>0 for player_id,units in potential.items()
                       if player_id!=owner_id)
            total_demand=sum(potential.values())
            policy=profile.get("building_shortage_policy","EXCESS_DEMAND")
            if policy not in ("EXCESS_DEMAND","LAST_PIECE"):
                raise GameError("RULE_NOT_VERIFIED","Política de escasez desconocida")
            shortage=(rivals>0 and
                      (bank_count==1 if policy=="LAST_PIECE"
                       else total_demand>bank_count))
            if shortage:
                orders=[{"player_id":owner_id,"position":pos}]
                _pending(conn,g,_building_order_state(kind,orders,bank_count),"BLOCKED")
                _event(conn,g,"BUILDING_SHORTAGE_STARTED",owner_id,
                       {"position":pos,"kind":kind,"potential_units":total_demand,
                        "stock":bank_count})
                return
            _buy_building(conn,g,profile,pos,owner_id,req)
            return
        if action == "SELL_BUILDING":
            new_level,dh,dt,money=plan_build(profile,props,pos,owner_id,action)
            if money<0:
                if _account(conn,g["id"],owner_id)["balance"] < -money:
                    raise GameError("INSUFFICIENT_FUNDS","Saldo insuficiente para construir",422)
            ev=_event(conn,g,action,owner_id,{"position":pos,"level":new_level})
            _transfer(conn,g,ev,owner_id if money<0 else None,
                      None if money<0 else owner_id,abs(money),
                      action+":"+ev,req)
            conn.execute("UPDATE game_properties SET level=? WHERE game_id=? AND position=?",
                         (new_level,g["id"],pos))
            conn.execute("""UPDATE games SET houses_bank=houses_bank+?,
                      hotels_bank=hotels_bank+? WHERE id=?""",(dh,dt,g["id"]))
            _physical(conn,g,ev,"Ajusta las piezas físicas sobre la calle y el inventario del banco")
            return
        if action == "LIQUIDATE_GROUP":
            group,houses,hotels,refund=plan_group_liquidation(profile,props,pos,owner_id)
            ev=_event(conn,g,"GROUP_LIQUIDATED",owner_id,
                      {"group":config["group"],"refund":refund})
            if refund:
                _transfer(conn,g,ev,None,owner_id,refund,"liquidation:"+ev,req)
            for position in group:
                conn.execute("UPDATE game_properties SET level=0 WHERE game_id=? AND position=?",
                             (g["id"],position))
            conn.execute("UPDATE games SET houses_bank=houses_bank+?,hotels_bank=hotels_bank+? WHERE id=?",
                         (houses,hotels,g["id"]))
            _physical(conn,g,ev,"Retira todas las construcciones del grupo; devuelve casas y hoteles al banco")
            return
        if action == "MORTGAGE":
            if state["mortgaged"]:
                raise GameError("ALREADY_MORTGAGED","El título ya está hipotecado")
            if config["type"] == "STREET":
                group=color_positions(profile,config["group"])
                if any(p["level"] for p in props if p["position"] in group):
                    raise GameError("BUILDINGS_PRESENT","Vende primero todas las construcciones del grupo")
            ev=_event(conn,g,"MORTGAGE_CREATED",owner_id,{"position":pos})
            _transfer(conn,g,ev,None,owner_id,config["mortgage"],"mortgage:"+ev,req)
            conn.execute("UPDATE game_properties SET mortgaged=1 WHERE game_id=? AND position=?",
                         (g["id"],pos))
            return
        if action == "UNMORTGAGE":
            if not state["mortgaged"]:
                raise GameError("NOT_MORTGAGED","El título no está hipotecado")
            interest=(config["mortgage"]*profile["mortgage_interest_percent"]+99)//100
            amount=config["mortgage"]+interest
            if _account(conn,g["id"],owner_id)["balance"]<amount:
                raise GameError("INSUFFICIENT_FUNDS","Saldo insuficiente para levantar hipoteca",422)
            ev=_event(conn,g,"MORTGAGE_LIFTED",owner_id,{"position":pos,"amount":amount})
            _transfer(conn,g,ev,owner_id,None,amount,"unmortgage:"+ev,req)
            conn.execute("UPDATE game_properties SET mortgaged=0 WHERE game_id=? AND position=?",
                         (g["id"],pos))
            return
        if action == "TRADE":
            buyer=_require_player_id(conn,g,data,"buyer_id")
            amount=_strict_int(data,"amount",1 if pending else 0)
            if buyer["id"]==owner_id:
                raise GameError("WRONG_PLAYER","No puedes venderte a ti mismo")
            if config["type"]=="STREET":
                group=color_positions(profile,config["group"])
                if any(p["level"] for p in props if p["position"] in group):
                    raise GameError("BUILDINGS_PRESENT","Vende construcciones del grupo antes de negociar")
            lift=data.get("unmortgage_on_transfer",False)
            if type(lift) is not bool or (lift and not state["mortgaged"]):
                raise GameError("INVALID_INPUT","Opción de hipoteca inválida",422)
            principal=config["mortgage"] if state["mortgaged"] else 0
            interest=(principal*profile["mortgage_interest_percent"]+99)//100 if principal else 0
            bank_due=(principal if lift else 0)+interest
            if _account(conn,g["id"],buyer["id"])["balance"]<amount+bank_due:
                raise GameError("INSUFFICIENT_FUNDS",
                                "El comprador no puede pagar el precio más las obligaciones de hipoteca",422)
            if data.get("seller_accepted") is not True or data.get("buyer_accepted") is not True:
                raise GameError("CONSENT_REQUIRED","Ambas partes deben aceptar en pantalla",422)
            ev=_event(conn,g,"PROPERTY_TRADED",owner_id,
                      {"position":pos,"buyer":buyer["id"],"amount":amount,
                       "mortgage":principal,"bank_due":bank_due,
                       "unmortgage_on_transfer":lift})
            if amount:
                _transfer(conn,g,ev,buyer["id"],owner_id,amount,"trade:"+ev,req)
            if bank_due:
                _transfer(conn,g,ev,buyer["id"],None,bank_due,"tradebank:"+ev,req)
            conn.execute("""UPDATE game_properties SET owner_id=?,mortgaged=?
                         WHERE game_id=? AND position=?""",
                         (buyer["id"],int(bool(state["mortgaged"] and not lift)),g["id"],pos))
            _physical(conn,g,ev,"Entrega el título físico al comprador"+
                      (" con hipoteca vigente" if state["mortgaged"] and not lift else ""))
            return

    if action == "TRANSFER_JAIL_CARD":
        card_id=_text(data,"card_id",20)
        buyer=_require_player_id(conn,g,data,"buyer_id")
        held=_row(conn,"""SELECT player_id,deck FROM game_held_jail_cards
            WHERE game_id=? AND card_id=?""",(g["id"],card_id))
        seller=_player(conn,g["id"],held["player_id"])
        if seller["id"]==buyer["id"]:
            raise GameError("WRONG_PLAYER","No se puede entregar la carta a su dueño",422)
        if pending and pending["kind"]!="DEBT":
            raise GameError("GAME_LOCKED","Resuelve la operación pendiente",409)
        if pending:
            debt=_row(conn,"SELECT debtor_id FROM debts WHERE game_id=? AND id=?",
                      (g["id"],pending["debt_id"]))
            if seller["id"]!=debt["debtor_id"]:
                raise GameError("DEBT_DUE","Solo el deudor puede vender su carta",422)
        amount=_strict_int(data,"amount",0)
        if data.get("seller_accepted") is not True or data.get("buyer_accepted") is not True:
            raise GameError("CONSENT_REQUIRED","Ambas partes deben confirmar el intercambio",422)
        if _account(conn,g["id"],buyer["id"])["balance"]<amount:
            raise GameError("INSUFFICIENT_FUNDS","Comprador sin fondos",422)
        ev=_event(conn,g,"JAIL_CARD_TRADED",seller["id"],{
            "card_id":card_id,"deck":held["deck"],
            "buyer":buyer["id"],"amount":amount})
        if amount:
            _transfer(conn,g,ev,buyer["id"],seller["id"],amount,"jailcard:"+ev,req)
        conn.execute("""UPDATE game_held_jail_cards SET player_id=?
            WHERE game_id=? AND card_id=?""",(buyer["id"],g["id"],card_id))
        conn.execute("UPDATE game_players SET held_jail_cards=held_jail_cards-1 WHERE id=?",
                     (seller["id"],))
        conn.execute("UPDATE game_players SET held_jail_cards=held_jail_cards+1 WHERE id=?",
                     (buyer["id"],))
        _physical(conn,g,ev,"Entrega físicamente la carta "+card_id+" al comprador")
        return

    if action == "CHOOSE_CARD":
        p=_get_pending(g,"CARD_SELECT")
        card_id=_text(data,"card_id",20)
        cards=profile["cards"][p["deck"]]
        card=next((c for c in cards if c["id"]==card_id),None)
        if card is None:
            raise GameError("INVALID_CARD","Carta desconocida para ese mazo",422)
        player=_current(conn,g)
        ev=_event(conn,g,"CARD_DRAWN",player["id"],{"deck":p["deck"],"card_id":card_id})
        _pending(conn,g,None)
        effect,params=card["effect"],card["params"]
        if effect=="JAIL_CARD":
            if conn.execute("""SELECT 1 FROM game_held_jail_cards
                WHERE game_id=? AND deck=?""",(g["id"],p["deck"])).fetchone():
                raise GameError("CARD_ALREADY_HELD",
                                "Esta carta física sigue retenida por un jugador")
            conn.execute("""INSERT INTO game_held_jail_cards(game_id,deck,card_id,player_id)
                VALUES(?,?,?,?)""", (g["id"],p["deck"],card_id,player["id"]))
            conn.execute("UPDATE game_players SET held_jail_cards=held_jail_cards+1 WHERE id=?",
                         (player["id"],))
            _physical(conn,g,ev,"Conserva la carta física "+card_id+" de "+p["deck"])
        elif effect=="GO_TO_JAIL":
            _move(conn,g,player,10,direct_jail=True,reason="CARD_JAIL",
                  depth=p["depth"]+1)
        elif effect in ("MOVE_TO","MOVE_BACK","MOVE_NEAREST"):
            origin=player["position"]
            if effect=="MOVE_TO":
                destination=params["position"]
                salary=bool(params.get("salary")) and passing_go(origin,destination,collect_on_arrival=True)
            elif effect=="MOVE_BACK":
                destination=(origin-params["spaces"])%40
                salary=False
            else:
                destination=nearest(profile,origin,params["type"])
                salary=passing_go(origin,destination)
            _move(conn,g,player,destination,salary=salary,
                  dice_total=0 if params.get("fresh_dice") else p["dice_total"],
                  modifier=params.get("multiplier",1) if effect=="MOVE_NEAREST" and
                    params.get("type")=="RAILROAD" else 1,
                  utility_multiplier=params.get("multiplier") if
                    effect=="MOVE_NEAREST" and params.get("type")=="UTILITY" else None,
                  depth=p["depth"]+1,reason="CARD_MOVE")
        elif effect=="BANK_CREDIT":
            _transfer(conn,g,ev,None,player["id"],params["amount"],
                      "card:"+ev,req)
        elif effect in ("BANK_DEBIT","REPAIRS"):
            amount=params.get("amount",0)
            if effect=="REPAIRS":
                owned=[s for s in _properties(conn,g) if s["owner_id"]==player["id"]]
                amount=sum(params["house"]*s["level"] if s["level"]<5 else
                           params["hotel"] for s in owned)
            if amount:
                _charge(conn,g,player["id"],None,amount,"card:"+ev,req,"CARD_PAYMENT")
        elif effect in ("COLLECT_EACH","PAY_EACH"):
            policy=profile.get("card_payment_order","TURN_ORDER_DEMO")
            if policy!="TURN_ORDER_DEMO":
                raise GameError("RULE_NOT_VERIFIED","Orden de pagos de carta no verificado")
            others=[dict(row) for row in conn.execute("""SELECT id FROM game_players
                WHERE game_id=? AND id<>? AND status='ACTIVE' ORDER BY turn_order""",
                (g["id"],player["id"]))]
            queue=[{"payer":other["id"] if effect=="COLLECT_EACH" else player["id"],
                    "receiver":player["id"] if effect=="COLLECT_EACH" else other["id"],
                    "amount":params["amount"],
                    "cause":"card:"+ev+":"+other["id"]}
                   for other in others]
            _event(conn,g,"CARD_PAYMENT_ORDER",player["id"],{
                "policy":policy,"payees":[r["receiver"] for r in queue],
                "payers":[r["payer"] for r in queue]})
            _pending(conn,g,{"kind":"CARD_QUEUE","queue":queue},"BLOCKED")
        return

    if action == "CHOOSE_TAX":
        p=_get_pending(g,"TAX_CHOICE")
        if profile.get("income_tax_policy","FIXED")!="CHOICE_FIXED_OR_WORTH":
            raise GameError("RULE_NOT_VERIFIED","Esta edición no permite elegir impuesto")
        player=_player(conn,g["id"],p["player_id"])
        mode=_text(data,"choice",16)
        if mode not in ("FIXED","PERCENT"):
            raise GameError("INVALID_INPUT","Selecciona FIJO o PORCENTAJE",422)
        if mode=="FIXED":
            amount=profile["taxes"]["4"]
            worth=None
        else:
            worth=_account(conn,g["id"],player["id"])["balance"]
            for title in _properties(conn,g):
                if title["owner_id"]==player["id"]:
                    deed=prop_by_position(profile,title["position"])
                    worth+=deed["price"]
                    if deed["type"]=="STREET":
                        worth+=(5 if title["level"]==5 else title["level"])*deed["building_cost"]
            # El manual no especifica redondeo de centavos: no inventarlo.
            if worth%10:
                raise GameError("TAX_ROUNDING_UNVERIFIED",
                    "El 10% del patrimonio no es entero; elige el impuesto fijo",422)
            amount=worth//10
        _event(conn,g,"INCOME_TAX_CHOSEN",player["id"],
               {"choice":mode,"worth":worth,"amount":amount})
        _pending(conn,g,None)
        _charge(conn,g,player["id"],None,amount,
                "tax:"+p["landing_id"],req,"TAX_PAID")
        return

    if action == "CONTINUE_CARD":
        p=_get_pending(g,"CARD_QUEUE")
        _advance_card_queue(conn,g,p["queue"],req)
        return

    if action == "RENT_DICE":
        p=_get_pending(g,"RENT_DICE")
        a,b=_strict_int(data,"die_a",1,6),_strict_int(data,"die_b",1,6)
        player=_player(conn,g["id"],p["player_id"])
        _event(conn,g,"RENT_ONLY_DICE",player["id"],{"dice":[a,b]})
        _resolve_landing(conn,g,player,p["position"],dice_total=a+b,
                         utility_multiplier=p["multiplier"],depth=p["depth"],req=req)
        return

    if action == "CONFIRM_PHYSICAL":
        item=_row(conn,"SELECT * FROM physical_actions WHERE game_id=? AND id=?",
                  (g["id"],_text(data,"physical_id",80)))
        if item["status"]!="PENDING":
            raise GameError("ALREADY_CONFIRMED","La acción física ya está confirmada")
        conn.execute("UPDATE physical_actions SET status='CONFIRMED',confirmed_at=? WHERE id=?",
                     (_now(),item["id"]))
        _event(conn,g,"PHYSICAL_CONFIRMED",detail={"physical_id":item["id"]})
        return

    if action == "BANKRUPTCY":
        p=_get_pending(g,"DEBT")
        debtor=_require_player_id(conn,g,data)
        debt=_row(conn,"SELECT * FROM debts WHERE game_id=? AND id=? AND status='OPEN'",
                  (g["id"],p["debt_id"]))
        if debtor["id"]!=debt["debtor_id"]:
            raise GameError("WRONG_PLAYER","Solo puede liquidarse al deudor")
        if _text(data,"confirmation")!="QUIEBRA":
            raise GameError("CONFIRMATION_REQUIRED","Escribe QUIEBRA para continuar",422)
        obligations=conn.execute("""SELECT id,creditor_id,amount FROM debts
            WHERE game_id=? AND debtor_id=? AND status='OPEN'""",
            (g["id"],debtor["id"])).fetchall()
        # Solo con patrimonio literalmente nulo no existe un conflicto de
        # adjudicación. En cualquier otro caso se mantiene fail-closed.
        if any(d["creditor_id"]!=debt["creditor_id"] for d in obligations):
            owned=conn.execute("""SELECT 1 FROM game_properties
                WHERE game_id=? AND owner_id=? LIMIT 1""",
                (g["id"],debtor["id"])).fetchone()
            cash=_account(conn,g["id"],debtor["id"])["balance"]
            if owned or cash or debtor["held_jail_cards"]:
                raise GameError("MULTIPLE_CREDITORS_UNRESOLVED",
                    "Hay bienes o efectivo y acreedores diferentes: "
                    "se requiere una política de reparto verificada",409)
            if data.get("multiple_creditors_acknowledged") is not True:
                raise GameError("CONFIRMATION_REQUIRED",
                    "Los acreedores deben confirmar que no hay bienes que distribuir",422)
            for due in obligations:
                _event(conn,g,"BANKRUPTCY_UNPAID",debtor["id"],{
                    "debt_id":due["id"],"creditor":due["creditor_id"],
                    "unpaid_amount":due["amount"],"reason":"NO_ASSETS"})
            conn.execute("""UPDATE debts SET status='BANKRUPTCY_RESOLVED'
                WHERE game_id=? AND debtor_id=? AND status='OPEN'""",
                (g["id"],debtor["id"]))
            conn.execute("""UPDATE game_players SET status='BANKRUPT'
                WHERE id=?""",(debtor["id"],))
            conn.execute("""UPDATE rent_claims SET status='EXPIRED' WHERE game_id=?
                AND creditor_id=? AND status='CLAIMABLE'""",(g["id"],debtor["id"]))
            if debtor["turn_order"]==g["turn_order"]:
                conn.execute("""UPDATE games SET extra_roll=0,
                    consecutive_doubles=0 WHERE id=?""",(g["id"],))
            ev=_event(conn,g,"BANKRUPTCY",debtor["id"],{
                "creditor":None,"unpaid_creditors":len(obligations),
                "properties":[],"reason":"NO_ASSETS_MULTIPLE_CREDITORS"})
            _physical(conn,g,ev,"Retira la ficha insolvente. No se repartieron "
                      "bienes; todas las obligaciones impagadas quedan registradas.")
            queued=p.get("card_queue",[])
            alive=conn.execute("""SELECT COUNT(*) FROM game_players
                WHERE game_id=? AND status='ACTIVE'""",(g["id"],)).fetchone()[0]
            _continue_obligations(conn,g,dict(p,card_queue=queued if alive>1 else []))
            return
        total_due=sum(d["amount"] for d in obligations)
        props=_properties(conn,g)
        owned=[s for s in props if s["owner_id"]==debtor["id"]]
        refund=sum((5 if s["level"]==5 else s["level"])
                   * prop_by_position(profile,s["position"]).get("building_cost",0)//2
                   for s in owned)
        cash=_account(conn,g["id"],debtor["id"])["balance"]
        available=cash+refund+sum(prop_by_position(profile,s["position"])["mortgage"]
              for s in owned if not s["mortgaged"])
        if available>=total_due:
            raise GameError("LIQUIDATION_REQUIRED",
                            "Aún puedes pagar la deuda vendiendo construcciones o hipotecando")
        cards=[dict(row) for row in conn.execute("""SELECT * FROM game_held_jail_cards
                WHERE game_id=? AND player_id=?""",(g["id"],debtor["id"]))]
        if len(cards)!=debtor["held_jail_cards"]:
            raise GameError("CARD_STATE_UNVERIFIED",
                            "Hay cartas antiguas sin mazo verificado: solicita revisión")

        creditor_id=debt["creditor_id"]
        mortgaged=[s for s in owned if s["mortgaged"]]
        # El acreedor que conserva una hipoteca debe pagar inmediatamente
        # 10% al banco. También puede levantarla en este mismo commit.
        # Por defecto se conserva la hipoteca: menor desembolso legal.
        lift_raw=data.get("unmortgage_positions",[])
        if not isinstance(lift_raw,list) or any(type(x) is not int for x in lift_raw):
            raise GameError("INVALID_INPUT","unmortgage_positions debe ser una lista de casillas",422)
        lift=set(lift_raw)
        if len(lift)!=len(lift_raw) or lift-{s["position"] for s in mortgaged}:
            raise GameError("INVALID_INPUT","Solo puedes levantar títulos hipotecados recibidos",422)
        if creditor_id is None and lift:
            raise GameError("INVALID_INPUT","El banco cancela todas las hipotecas",422)
        transfer_fee=sum(
            (prop_by_position(profile,s["position"])["mortgage"] if s["position"] in lift else 0)
            + (prop_by_position(profile,s["position"])["mortgage"]
               *profile["mortgage_interest_percent"]+99)//100
            for s in mortgaged
        ) if creditor_id is not None else 0
        if creditor_id is not None:
            _player(conn,g["id"],creditor_id)  # Acreedor activo.
            creditor_cash=_account(conn,g["id"],creditor_id)["balance"]
            if lift and creditor_cash+cash+refund<transfer_fee:
                raise GameError("MORTGAGE_INTEREST_REQUIRED",
                    "El acreedor no tiene fondos para levantar estas hipotecas; "
                    "puede conservarlas pagando solo el interés obligatorio")

        # Sólo después de validar todas las precondiciones se aplican las
        # transferencias. BEGIN IMMEDIATE y los invariantes protegen el commit.
        if refund:
            ev=_event(conn,g,"BANKRUPTCY_BUILDINGS_SOLD",debtor["id"],{"refund":refund})
            _transfer(conn,g,ev,None,debtor["id"],refund,"bankruptbuild:"+ev,req)
        houses,hotels=building_stock([
            dict(s,level=0) if s["owner_id"]==debtor["id"] else s for s in props
        ])
        conn.execute("UPDATE games SET houses_bank=?,hotels_bank=? WHERE id=?",
                     (houses,hotels,g["id"]))
        for s in owned:
            conn.execute("UPDATE game_properties SET level=0 WHERE game_id=? AND position=?",
                         (g["id"],s["position"]))
        cash=_account(conn,g["id"],debtor["id"])["balance"]
        if cash:
            ev=_event(conn,g,"BANKRUPTCY_CASH",debtor["id"],
                      {"amount":cash,"creditor":creditor_id})
            _transfer(conn,g,ev,debtor["id"],creditor_id,cash,
                      "bankruptcash:"+ev,req)
        for s in owned:
            conn.execute("""UPDATE game_properties SET owner_id=?,mortgaged=?
                WHERE game_id=? AND position=?""",
                (creditor_id,int(bool(creditor_id is not None and s["mortgaged"]
                                      and s["position"] not in lift)),g["id"],s["position"]))
        interest_debt=None
        if creditor_id is not None and transfer_fee:
            ev=_event(conn,g,"BANKRUPTCY_MORTGAGE_INTEREST",creditor_id,
                     {"amount":transfer_fee,"unmortgage_positions":sorted(lift)})
            cause="inheritedmortgage:"+ev
            if not _charge(conn,g,creditor_id,None,transfer_fee,cause,req,
                           "INHERITED_MORTGAGE_INTEREST"):
                interest_debt=_row(conn,"SELECT id FROM debts WHERE game_id=? AND cause=?",
                                   (g["id"],cause))["id"]
        for card in cards:
            if creditor_id is None:
                conn.execute("DELETE FROM game_held_jail_cards WHERE game_id=? AND card_id=?",
                             (g["id"],card["card_id"]))
            else:
                conn.execute("""UPDATE game_held_jail_cards SET player_id=?
                    WHERE game_id=? AND card_id=?""",
                    (creditor_id,g["id"],card["card_id"]))
        if cards and creditor_id is not None:
            conn.execute("""UPDATE game_players SET held_jail_cards=held_jail_cards+?
                            WHERE id=?""",(len(cards),creditor_id))
        conn.execute("""UPDATE game_players SET status='BANKRUPT',held_jail_cards=0
                         WHERE id=?""",(debtor["id"],))
        conn.execute("""UPDATE debts SET status='BANKRUPTCY_RESOLVED'
            WHERE game_id=? AND debtor_id=? AND status='OPEN'""",
            (g["id"],debtor["id"]))
        conn.execute("""UPDATE rent_claims SET status='EXPIRED' WHERE game_id=?
            AND creditor_id=? AND status='CLAIMABLE'""",(g["id"],debtor["id"]))
        if debtor["turn_order"]==g["turn_order"]:
            conn.execute("UPDATE games SET extra_roll=0,consecutive_doubles=0 WHERE id=?",
                         (g["id"],))
        ev=_event(conn,g,"BANKRUPTCY",debtor["id"],{
            "creditor":creditor_id,"properties":[s["position"] for s in owned],
            "mortgaged":[s["position"] for s in mortgaged],
            "mortgage_fee":transfer_fee,"jail_cards":[c["card_id"] for c in cards]})
        _physical(conn,g,ev,("Devuelve todos los títulos al banco, cancela las hipotecas "
                          "y devuelve las cartas de cárcel a sus mazos" if creditor_id is None
                          else "Entrega títulos (incluidas hipotecas) y cartas retenidas "
                               "al acreedor; ajusta las piezas físicas"))
        alive=conn.execute("""SELECT COUNT(*) FROM game_players
            WHERE game_id=? AND status='ACTIVE'""",(g["id"],)).fetchone()[0]
        queued=p.get("card_queue",[])
        if interest_debt:
            # Mantener la cola tras pagar los intereses hipotecarios.
            _pending(conn,g,{"kind":"DEBT","debt_id":interest_debt,
                             "card_queue":queued,"jail_move":p.get("jail_move")},"BLOCKED")
        elif creditor_id is None and owned and alive>1:
            # Todas las propiedades devueltas se subastan sin hipotecas.
            _pending(conn,g,{"kind":"BANK_AUCTION_QUEUE",
                             "positions":[s["position"] for s in owned],
                             "card_queue":queued,"jail_move":p.get("jail_move")},"BLOCKED")
        else:
            _continue_obligations(conn,g,dict(p,card_queue=queued if alive>1 else []))
        return

    if action == "NEXT_BANK_AUCTION":
        p=_get_pending(g,"BANK_AUCTION_QUEUE")
        if not p["positions"]:
            _continue_obligations(conn,g,p)
            return
        positions=p["positions"]
        auction_id=_open_auction(conn,g,positions[0])
        _pending(conn,g,{"kind":"AUCTION","auction_id":auction_id,
                        "position":positions[0],"queue_rest":positions[1:],
                        "card_queue":p.get("card_queue",[]),
                        "jail_move":p.get("jail_move")},"BLOCKED")
        return

    raise GameError("INVALID_ACTION", "La acción no existe o no está disponible", 404)


def execute(game_id: str, action: str, data: dict, key: str,
            expected_version: int, instance=DEFAULT_INSTANCE) -> dict:
    from .recovery import RECOVERABLE_ACTIONS, capture, record
    if action not in VALID_ACTIONS | {"RENT_DICE","NEXT_BANK_AUCTION"}:
        raise GameError("INVALID_ACTION","Acción desconocida",404)
    if not isinstance(key,str) or not 12 <= len(key) <= 128:
        raise GameError("IDEMPOTENCY_KEY_REQUIRED","Clave de idempotencia inválida",400)
    if not isinstance(data,dict):
        raise GameError("INVALID_INPUT","El cuerpo JSON debe ser un objeto",422)
    if type(expected_version) is not int or expected_version < 0:
        raise GameError("INVALID_INPUT","Versión esperada inválida",422)
    request_hash=hashlib.sha256(_json([action,data]).encode("utf-8")).hexdigest()
    conn=connect(instance)
    try:
        conn.execute("BEGIN IMMEDIATE")
        previous=conn.execute("""SELECT request_hash,response_json FROM request_receipts
                      WHERE game_id=? AND idempotency_key=?""",(game_id,key)).fetchone()
        if previous:
            if previous["request_hash"]!=request_hash:
                raise GameError("IDEMPOTENCY_CONFLICT","Clave utilizada para una solicitud distinta")
            response=json.loads(previous["response_json"])
            conn.commit()
            return response
        g=_game(conn,game_id)
        if g["state_version"]!=expected_version:
            raise GameError("OUTDATED_PREVIEW","La partida cambió; actualiza la pantalla")
        checkpoint=capture(conn,g) if action in RECOVERABLE_ACTIONS else None
        _execute(conn,g,action,data,key)
        if checkpoint is not None:
            record(conn,g,action,checkpoint)
        conn.execute("UPDATE games SET state_version=state_version+1 WHERE id=?",
                     (game_id,))
        _check_invariants(conn,g)
        response=_state(conn,g)
        conn.execute("""INSERT INTO request_receipts
            (game_id,idempotency_key,request_hash,response_json,created_at)
            VALUES (?,?,?,?,?)""",(game_id,key,request_hash,_json(response),_now()))
        conn.commit()
        return response
    except (RuleError, ProfileError) as exc:
        conn.rollback()
        raise GameError(getattr(exc,"code","RULE_NOT_VERIFIED"),str(exc),422) from exc
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise GameError("DATA_CONFLICT","Conflicto de integridad; operación revertida") from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
