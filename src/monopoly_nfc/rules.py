"""Reglas puras de cálculo; no usan Flask ni SQLite."""
from __future__ import annotations

from typing import Any


class RuleError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def prop_by_position(profile: dict, pos: int) -> dict:
    for prop in profile["properties"]:
        if prop["position"] == pos:
            return prop
    raise RuleError("WRONG_PROPERTY", "La casilla no contiene un título")


def board_space(profile: dict, pos: int) -> dict:
    if type(pos) is not int or not 0 <= pos < 40:
        raise RuleError("INVALID_POSITION", "Posición de tablero inválida")
    return profile["board"][pos]


def color_positions(profile: dict, group: str) -> list[int]:
    return [p["position"] for p in profile["properties"] if p.get("group") == group]


def passing_go(origin: int, destination: int, *, direction: str = "FORWARD",
               collect_on_arrival: bool = False) -> bool:
    if direction == "BACKWARD" or direction == "DIRECT_JAIL":
        return False
    return bool((destination < origin or destination == 0 and origin != 0)
                or collect_on_arrival and destination == 0)


def nearest(profile: dict, pos: int, kind: str) -> int:
    for offset in range(1, 40):
        target = (pos + offset) % 40
        if board_space(profile, target)["type"] == kind:
            return target
    raise RuleError("RULE_NOT_VERIFIED", "No existe destino del tipo solicitado")


def compute_rent(profile: dict, properties: list[dict], position: int,
                 owner_id: str, dice_total: int, modifier: int = 1,
                 *, utility_multiplier: int | None = None) -> int:
    current = prop_by_position(profile, position)
    records = {p["position"]: p for p in properties}
    state = records[position]
    if state["owner_id"] != owner_id or state["mortgaged"]:
        return 0
    kind = current["type"]
    if kind == "STREET":
        level = state["level"]
        if level > 0:
            rent = current["rents"][level]
        else:
            group = color_positions(profile, current["group"])
            monopoly = all(records[p]["owner_id"] == owner_id for p in group)
            rent = current["rents"][0] * (2 if monopoly else 1)
    elif kind == "RAILROAD":
        count = sum(p["owner_id"] == owner_id for p in properties
                    if prop_by_position(profile, p["position"])["type"] == "RAILROAD")
        rent = current["rents"][count - 1]
    elif kind == "UTILITY":
        count = sum(p["owner_id"] == owner_id for p in properties
                    if prop_by_position(profile, p["position"])["type"] == "UTILITY")
        rate = utility_multiplier if utility_multiplier is not None else current["multipliers"][count - 1]
        rent = rate * dice_total
    else:
        raise RuleError("RULE_NOT_VERIFIED", "Tipo de propiedad sin renta definida")
    return rent * modifier


def building_stock(properties: list[dict]) -> tuple[int, int]:
    houses = sum(p["level"] for p in properties if p["level"] < 5)
    hotels = sum(p["level"] == 5 for p in properties)
    return 32 - houses, 12 - hotels


def validate_group_levels(profile: dict, properties: list[dict], group: str) -> None:
    records = {p["position"]: p for p in properties}
    levels = [records[pos]["level"] for pos in color_positions(profile, group)]
    if max(levels) - min(levels) > 1:
        raise RuleError("UNBALANCED_BUILDINGS", "Las construcciones deben distribuirse uniformemente")


def plan_build(profile: dict, properties: list[dict], position: int, player_id: str,
               operation: str) -> tuple[int, int, int, int]:
    """Retorna (nuevo_nivel, delta_casas_en_banco, delta_hoteles_en_banco, delta_efectivo_jugador).

    El dinero es positivo cuando el banco paga al jugador. Las casas absorbidas
    por un hotel vuelven al banco, no quedan ocupando tablero.
    """
    config = prop_by_position(profile, position)
    if config["type"] != "STREET":
        raise RuleError("INVALID_BUILD", "Solo se construye sobre calles")
    records = {p["position"]: p for p in properties}
    state = records[position]
    if state["owner_id"] != player_id:
        raise RuleError("NOT_OWNER", "No eres propietario de la calle")
    group = color_positions(profile, config["group"])
    cost = config["building_cost"]
    if operation == "BUY_BUILDING":
        if any(records[p]["owner_id"] != player_id for p in group):
            raise RuleError("MONOPOLY_REQUIRED", "Es necesario poseer todo el grupo")
        if any(records[p]["mortgaged"] for p in group):
            raise RuleError("GROUP_MORTGAGED", "No se construye con títulos hipotecados")
        if state["level"] == 5:
            raise RuleError("BUILDING_LIMIT", "Esta calle ya tiene hotel")
        new_level = state["level"] + 1
        if new_level == 5:
            if any(records[p]["level"] < 4 for p in group):
                raise RuleError("FOUR_HOUSES_REQUIRED", "Todas las calles requieren cuatro casas antes de adquirir un hotel")
            bank_houses_delta, bank_hotels_delta = 4, -1
        else:
            bank_houses_delta, bank_hotels_delta = -1, 0
        player_delta = -cost
    elif operation == "SELL_BUILDING":
        if state["level"] == 0:
            raise RuleError("BUILDING_LIMIT", "La calle no tiene construcciones")
        new_level = state["level"] - 1
        if state["level"] == 5:
            bank_houses_delta, bank_hotels_delta = -4, 1
        else:
            bank_houses_delta, bank_hotels_delta = 1, 0
        player_delta = cost // 2
    else:
        raise RuleError("INVALID_ACTION", "Operación de edificio desconocida")
    candidate = [dict(p, level=new_level) if p["position"] == position else p for p in properties]
    validate_group_levels(profile, candidate, config["group"])
    houses, hotels = building_stock(properties)
    if not 0 <= houses + bank_houses_delta <= 32 or not 0 <= hotels + bank_hotels_delta <= 12:
        raise RuleError("BUILDING_INVENTORY_EXHAUSTED", "No hay piezas suficientes para esta conversión")
    return new_level, bank_houses_delta, bank_hotels_delta, player_delta


def plan_group_liquidation(profile: dict, properties: list[dict],
                           position: int, player_id: str) -> tuple[list[int], int, int, int]:
    config = prop_by_position(profile, position)
    if config["type"] != "STREET":
        raise RuleError("INVALID_BUILD", "El grupo debe ser de calles")
    group = color_positions(profile, config["group"])
    records = {p["position"]: p for p in properties}
    if any(records[p]["owner_id"] != player_id for p in group):
        raise RuleError("NOT_OWNER", "Se requiere propiedad de todo el grupo")
    houses_returned = sum(records[p]["level"] for p in group if records[p]["level"] < 5)
    hotels_returned = sum(records[p]["level"] == 5 for p in group)
    refund = sum(
        (5 if records[p]["level"] == 5 else records[p]["level"])
        * prop_by_position(profile, p)["building_cost"] // 2
        for p in group
    )
    if not houses_returned and not hotels_returned:
        raise RuleError("BUILDING_LIMIT", "Este grupo no contiene edificios")
    return group, houses_returned, hotels_returned, refund
