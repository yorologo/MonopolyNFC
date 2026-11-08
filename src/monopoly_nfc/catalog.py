"""Catálogos de edición y reglas verificables sin ejecutar código del perfil."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

PROFILE_DIRECTORY = Path(__file__).resolve().parents[2] / "data" / "editions"
ID_RE = re.compile(r"^[A-Z0-9_]{3,64}$")
ALLOWED_EFFECTS = {
    "MOVE_TO", "MOVE_NEAREST", "MOVE_BACK", "GO_TO_JAIL",
    "BANK_CREDIT", "BANK_DEBIT", "COLLECT_EACH", "PAY_EACH",
    "REPAIRS", "JAIL_CARD",
}
PROPERTY_TYPES = {"STREET", "RAILROAD", "UTILITY"}
NON_PROPERTY_TYPES = {"GO", "JAIL", "GO_TO_JAIL", "FREE", "CHANCE", "CHEST", "TAX"}
COLORS = {"BROWN": 2, "LIGHT_BLUE": 3, "PINK": 3, "ORANGE": 3,
          "RED": 3, "YELLOW": 3, "GREEN": 3, "DARK_BLUE": 2}


class ProfileError(ValueError):
    """No iniciar partidas con catálogos incompletos o no documentados."""


def _integer(value: object, *, minimum: int = 0, maximum: int = 100_000) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ProfileError("Valor entero de catálogo fuera de rango")
    return value


def validate_profile(profile: dict) -> dict:
    if not isinstance(profile, dict) or not ID_RE.fullmatch(str(profile.get("id", ""))):
        raise ProfileError("ID de edición inválido")
    if profile.get("status") not in ("DRAFT", "REVIEWED", "VERIFIED"):
        raise ProfileError("Estado de edición inválido")
    if profile.get("mode") not in ("DEMO", "OFFICIAL_STRICT"):
        raise ProfileError("Modo de edición inválido")
    if profile["mode"] == "OFFICIAL_STRICT":
        if profile["status"] != "VERIFIED":
            raise ProfileError("El modo oficial requiere perfil VERIFIED")
        evidence = profile.get("verification", {})
        required = ("manual_sha256", "board_checked", "title_cards_checked", "decks_checked")
        if not isinstance(evidence, dict) or not all(evidence.get(k) for k in required):
            raise ProfileError("Falta evidencia física para modo oficial")
        if not re.fullmatch("[0-9a-f]{64}", str(evidence.get("manual_sha256"))):
            raise ProfileError("SHA-256 del manual inválido")
    else:
        if profile["status"] == "VERIFIED":
            raise ProfileError("Un perfil DEMO no puede ser etiquetado VERIFIED")

    board = profile.get("board")
    props = profile.get("properties")
    if not isinstance(board, list) or len(board) != 40:
        raise ProfileError("Se necesitan 40 casillas")
    if not isinstance(props, list) or len(props) != 28:
        raise ProfileError("Se necesitan 28 títulos")
    positions = set()
    types = {}
    for space in board:
        if not isinstance(space, dict):
            raise ProfileError("Casilla inválida")
        pos = _integer(space.get("position"), maximum=39)
        if pos in positions or not isinstance(space.get("name"), str) or not space["name"].strip():
            raise ProfileError("Casilla duplicada o sin nombre")
        positions.add(pos)
        kinds = NON_PROPERTY_TYPES | PROPERTY_TYPES
        if space.get("type") not in kinds:
            raise ProfileError("Tipo de casilla desconocido")
        types[pos] = space["type"]
    if positions != set(range(40)) or types[0] != "GO" or types[10] != "JAIL":
        raise ProfileError("Mapa clásico no válido")
    if [sum(types[p] == t for p in types) for t in ("STREET", "RAILROAD", "UTILITY")] != [22, 4, 2]:
        raise ProfileError("Recuento de títulos no válido")
    if [sum(types[p] == t for p in types) for t in ("CHANCE", "CHEST")] != [3, 3]:
        raise ProfileError("Mazos del tablero incompatibles")
    seen, groups = set(), {name: [] for name in COLORS}
    for prop in props:
        if not isinstance(prop, dict):
            raise ProfileError("Título inválido")
        pos = _integer(prop.get("position"), maximum=39)
        typ = prop.get("type")
        if pos in seen or typ != types[pos] or typ not in PROPERTY_TYPES:
            raise ProfileError("Título duplicado o casilla incompatible")
        if not isinstance(prop.get("name"), str) or not prop["name"].strip():
            raise ProfileError("Título sin nombre")
        seen.add(pos)
        price = _integer(prop.get("price"), minimum=1)
        _integer(prop.get("mortgage"), minimum=1)
        if prop["mortgage"] > price:
            raise ProfileError("Hipoteca mayor que el precio")
        if typ == "STREET":
            group = prop.get("group")
            if group not in groups:
                raise ProfileError("Grupo de color inválido")
            groups[group].append(pos)
            _integer(prop.get("building_cost"), minimum=1)
            if not isinstance(prop.get("rents"), list) or len(prop["rents"]) != 6:
                raise ProfileError("Rentas con 0–4 casas y hotel requeridas")
            for rent in prop["rents"]:
                _integer(rent, minimum=1)
        elif typ == "RAILROAD":
            if not isinstance(prop.get("rents"), list) or len(prop["rents"]) != 4:
                raise ProfileError("Cuatro rentas de estación requeridas")
            for rent in prop["rents"]:
                _integer(rent, minimum=1)
        else:
            if not isinstance(prop.get("multipliers"), list) or len(prop["multipliers"]) != 2:
                raise ProfileError("Tarifas de servicios requeridas")
            for n in prop["multipliers"]:
                _integer(n, minimum=1)
    if seen != {p for p in types if types[p] in PROPERTY_TYPES}:
        raise ProfileError("Títulos no corresponden a las 28 casillas")
    if any(len(groups[group]) != size for group, size in COLORS.items()):
        raise ProfileError("Cantidad incorrecta de calles por color")
    cards = profile.get("cards")
    if not isinstance(cards, dict) or set(cards) != {"CHANCE", "CHEST"}:
        raise ProfileError("Faltan los dos mazos")
    card_ids = set()
    for deck in ("CHANCE", "CHEST"):
        if not isinstance(cards[deck], list) or len(cards[deck]) != 16:
            raise ProfileError("Cada mazo debe tener 16 cartas verificadas")
        for card in cards[deck]:
            if not isinstance(card, dict) or not isinstance(card.get("label"), str):
                raise ProfileError("Carta inválida")
            cid = card.get("id")
            if not isinstance(cid, str) or cid in card_ids or not cid:
                raise ProfileError("ID de carta duplicado")
            card_ids.add(cid)
            if card.get("effect") not in ALLOWED_EFFECTS or not isinstance(card.get("params"), dict):
                raise ProfileError("Efecto de carta no estructurado")
            params = card["params"]
            if card["effect"] == "MOVE_TO":
                if _integer(params.get("position"), maximum=39) not in types:
                    raise ProfileError("Destino de carta inexistente")
            if card["effect"] == "MOVE_NEAREST" and params.get("type") not in ("RAILROAD","UTILITY"):
                raise ProfileError("Tipo de movimiento por carta inválido")
            if card["effect"] in ("BANK_CREDIT", "BANK_DEBIT", "COLLECT_EACH", "PAY_EACH"):
                _integer(params.get("amount"), minimum=1)
            if card["effect"] == "REPAIRS":
                _integer(params.get("house"), minimum=1)
                _integer(params.get("hotel"), minimum=1)
    for key in ("starting_cash","go_salary","jail_fine"):
        _integer(profile.get(key), minimum=1)
    if _integer(profile.get("max_players"), minimum=2, maximum=6) > 6:
        raise ProfileError("Límite de jugadores excedido")
    if profile.get("houses_supply") != 32 or profile.get("hotels_supply") != 12:
        raise ProfileError("Inventario clásico incompatible")
    if profile.get("rent_claim_expiry_rule") not in ("NEXT_ROLL", "SECOND_NEXT_PLAYER_ROLL"):
        raise ProfileError("Política de renta desconocida")
    for key in ("auction_start", "auction_step", "mortgage_interest_percent"):
        _integer(profile.get(key), minimum=1)
    if profile.get("building_shortage_policy","EXCESS_DEMAND") not in (
            "EXCESS_DEMAND","LAST_PIECE"):
        raise ProfileError("Política de escasez de edificios desconocida")
    if profile.get("card_payment_order","TURN_ORDER_DEMO")!="TURN_ORDER_DEMO":
        raise ProfileError("Orden de pagos de cartas no implementado")
    if profile.get("income_tax_policy","FIXED") not in (
            "FIXED","CHOICE_FIXED_OR_WORTH"):
        raise ProfileError("Política de impuestos desconocida")
    taxes = profile.get("taxes")
    if not isinstance(taxes, dict) or set(taxes) != {"4", "38"}:
        raise ProfileError("Impuestos del tablero incompletos")
    for amount in taxes.values():
        _integer(amount, minimum=1)
    return profile


def load_profile(profile_id: str) -> dict:
    if not isinstance(profile_id, str) or not ID_RE.fullmatch(profile_id):
        raise ProfileError("ID de perfil no válido")
    path = PROFILE_DIRECTORY / f"{profile_id.lower()}.json"
    # Los perfiles se importan revisando los datos físicos; no se exploran rutas arbitrarias.
    if not path.is_file() or path.is_symlink():
        matches = [p for p in PROFILE_DIRECTORY.glob("*.json") if p.stem.upper() == profile_id]
        if len(matches) != 1 or matches[0].is_symlink():
            raise ProfileError("Perfil no encontrado")
        path = matches[0]
    try:
        profile = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ProfileError("No se puede leer perfil de edición") from exc
    return validate_profile(profile)


def profile_digest(profile: dict) -> tuple[str, str]:
    payload = json.dumps(profile, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return payload, hashlib.sha256(payload.encode("utf-8")).hexdigest()


def list_profiles() -> list[dict]:
    result = []
    for path in sorted(PROFILE_DIRECTORY.glob("*.json")):
        try:
            profile = load_profile(path.stem.upper())
        except ProfileError:
            continue
        result.append({
            "id": profile["id"], "status": profile["status"],
            "mode": profile["mode"], "source": profile.get("source"),
            "max_players": profile["max_players"],
        })
    return result
