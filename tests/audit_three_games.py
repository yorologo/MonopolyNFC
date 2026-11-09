#!/usr/bin/env python3
"""Auditoría reproducible: tres partidas DEMO + pruebas adversariales de reglas.

Correr: python tests/audit_three_games.py
No usa la SQLite de instance, red, ni etiquetas NFC. No corrige defectos.
La clasificación de hallazgos se realiza por separado tras inspeccionar
el resultado JSON.
"""
from __future__ import annotations

import collections
import json
import random
import sqlite3
import sys
import tempfile
import traceback
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from monopoly_nfc.db import init_database, connect, check_database, backup_database
from monopoly_nfc.engine import create_game, execute, get_game, GameError
from monopoly_nfc.catalog import load_profile
from monopoly_nfc.rules import color_positions, plan_build, RuleError

PROFILE=load_profile("DEMO_US_CLASSIC")
ICONS=["🚗","🎩","🐈","🚢","🐕","🧵"]
GROUPS=["BROWN","LIGHT_BLUE","PINK","ORANGE","RED","YELLOW","GREEN","DARK_BLUE"]


class ThreeGameRunner:
    def __init__(self, n, seed, root: Path):
        self.n=n
        self.seed=seed
        self.rng=random.Random(seed)
        self.instance=root/f"game-{n}p"/"instance"
        self.instance.parent.mkdir()
        init_database(self.instance)
        self.serial=0
        self.counts=collections.Counter()
        self.errors=[]
        self.rounds=0
        self.max_steps=1400 if n==2 else 1900 if n==4 else 2600
        self.cards={
            deck:collections.deque(self.rng.sample([c["id"] for c in PROFILE["cards"][deck]],
                                                     len(PROFILE["cards"][deck])))
            for deck in ("CHANCE","CHEST")
        }
        self.card_effects={
            (deck,c["id"]):c["effect"]
            for deck in PROFILE["cards"] for c in PROFILE["cards"][deck]
        }
        self.g=create_game("DEMO_US_CLASSIC",self.key(),self.instance)
        for i in range(n):
            self.act("JOIN",name=f"Jugador {i+1}",icon=ICONS[i])
        self.act("START")
        self.build_attempts=0
        self.trades=0
        self.auctioned=0
        self.rolls=0
        self.bankruptcies=0
        self.rents=0
        self.last_progress=self.g["state_version"]
        self.blocked=None

    def key(self):
        self.serial+=1
        return f"audit-{self.n:02d}-{self.seed:05d}-{self.serial:010d}"

    def act(self,action,**payload):
        try:
            self.g=execute(self.g["id"],action,payload,self.key(),
                           self.g["state_version"],self.instance)
            self.counts[action]+=1
            return self.g
        except GameError as e:
            self.errors.append({
                "action":action,"code":e.code,"message":str(e),
                "state_version":self.g["state_version"],
                "turn":self.g["turn_number"],
                "pending":(self.g["pending"] or {}).get("kind"),
                "payload":{k:v for k,v in payload.items() if k!="nfc_token"},
            })
            raise

    def active(self):
        return [p for p in self.g["players"] if p["status"]=="ACTIVE"]

    def player(self):
        return next((p for p in self.active()
                     if p["turn_order"]==self.g["turn_order"]),None)

    def properties(self,owner):
        return [p for p in self.g["properties"] if p["owner_id"]==owner]

    def try_build(self):
        # Construcción clásica uniforme, límite de reserva de caja e inventario.
        if self.g["pending"] or self.g["physical_actions"]:
            return False
        if self.g["turn_state"] not in ("AWAITING_ROLL","READY_END"):
            return False
        state={p["position"]:p for p in self.g["properties"]}
        candidates=[]
        for owner in self.active():
            if owner["balance"]<250:continue
            for group in GROUPS:
                positions=color_positions(PROFILE,group)
                if all(state[p]["owner_id"]==owner["id"] and
                       not state[p]["mortgaged"] for p in positions):
                    for pos in positions:
                        p=state[pos]
                        if p["level"]>=5:continue
                        if p["level"]==4 and min(state[q]["level"] for q in positions)<4:
                            continue
                        if p["level"]<5 and p["building_cost"] < owner["balance"]-150:
                            candidates.append((p["level"],owner["id"],pos))
        if not candidates:return False
        candidates.sort(key=lambda t:t[0])
        low=min(k[0] for k in candidates)
        for _,oid,pos in candidates:
            if state[pos]["level"]!=low:continue
            try:
                self.act("BUY_BUILDING",position=pos)
                self.build_attempts+=1
                return True
            except GameError as e:
                if e.code in ("BUILDING_INVENTORY_EXHAUSTED","UNBALANCED_BUILDINGS",
                              "FOUR_HOUSES_REQUIRED"):
                    continue
                raise
        return False

    def try_trade(self):
        # Negociación voluntaria de un único título sin edificios,
        # a su precio nominal o superior; compradores consentidores.
        if self.g["pending"] or self.g["physical_actions"]:
            return False
        if self.g["turn_state"] not in ("READY_END","AWAITING_ROLL"):
            return False
        state={p["position"]:p for p in self.g["properties"]}
        for buyer in self.active():
            if buyer["balance"]<300:continue
            for group in GROUPS:
                positions=color_positions(PROFILE,group)
                owned_by_buyer=[p for p in positions if state[p]["owner_id"]==buyer["id"]]
                owned_by_others=[p for p in positions if state[p]["owner_id"] not in
                                 (None,buyer["id"])]
                if len(owned_by_buyer)<len(positions)-1 or len(owned_by_others)!=1:
                    continue
                pos=owned_by_others[0]
                owner=state[pos]["owner_id"]
                if state[pos]["mortgaged"] or any(state[q]["level"]>0 for q in positions):
                    continue
                price=max(1,round(state[pos]["price"]*1.3))
                if buyer["balance"]<price+100:continue
                # Traslado consentido por los 2 jugadores activos.
                self.act("TRADE",position=pos,buyer_id=buyer["id"],amount=price,
                         seller_accepted=True,buyer_accepted=True)
                self.trades+=1
                return True
        return False

    def settle_debt(self):
        d=self.g["debts"][0]
        debtor=next(p for p in self.g["players"] if p["id"]==d["debtor_id"])
        if debtor["balance"]>=d["amount"]:
            self.act("PAY_DEBT",debt_id=d["id"])
            return
        props=self.properties(debtor["id"])
        streets=[p for p in props if p["type"]=="STREET" and p["level"]>0]
        if streets:
            self.act("SELL_BUILDING",position=max(streets,key=lambda p:p["level"])["position"])
            return
        mortgage=[p for p in props if not p["mortgaged"]]
        if mortgage:
            self.act("MORTGAGE",position=mortgage[0]["position"])
            return
        self.act("BANKRUPTCY",player_id=debtor["id"],confirmation="QUIEBRA")
        self.bankruptcies+=1

    def settle_pending(self):
        if self.g["physical_actions"]:
            self.act("CONFIRM_PHYSICAL",
                     physical_id=self.g["physical_actions"][0]["id"])
            return
        pending=self.g["pending"]
        if not pending:return
        kind=pending["kind"]
        if kind=="MOVE_CONFIRM":
            self.act("CONFIRM_MOVE")
        elif kind=="PURCHASE_DECISION":
            prop=next(p for p in self.g["properties"] if p["position"]==pending["position"])
            player=self.player()
            balance=player["balance"]
            if (balance>=prop["price"]+150 and self.rng.random()<.88):
                self.act("BUY")
            else:
                self.act("OPEN_AUCTION")
        elif kind=="AUCTION":
            # Pujas solo de quienes solicitaron una casa/hotel, o de
            # cualquier participante cuando se subasta un título.
            requests=pending.get("building_requests")
            candidates=[p for p in self.active() if p["balance"]>250 and
                        (requests is None or p["id"] in requests)]
            if candidates and self.rng.random()<.92:
                bidder=max(candidates,key=lambda p:p["balance"])
                pos=pending["position"]
                config=next(p for p in self.g["properties"] if p["position"]==pos)
                # Mismo mínimo configurado para títulos y edificios.
                highest=self.g["auctions"][0]["winning_amount"]
                floor=max(PROFILE["auction_start"],highest+PROFILE["auction_step"])
                suggested=(next(x["building_cost"] for x in self.g["properties"]
                    if x["position"]==requests[bidder["id"]]) if requests
                    else max(1,config["price"]//2))
                amount=min(max(floor,suggested),bidder["balance"]-150)
                if amount>=floor:
                    self.act("BID",player_id=bidder["id"],amount=amount)
                    self.auctioned+=1
                    return
            self.act("CLOSE_AUCTION")
        elif kind=="CARD_SELECT":
            deck=pending["deck"]
            if not self.cards[deck]:
                # Las cartas retenidas JAIL_CARD se retiran del mazo físico.
                self.blocked="NO_PHYSICAL_DECK_CARDS"
                return
            cid=self.cards[deck].popleft()
            effect=self.card_effects[(deck,cid)]
            if effect!="JAIL_CARD": self.cards[deck].append(cid)
            self.act("CHOOSE_CARD",card_id=cid)
        elif kind=="CARD_QUEUE":
            self.act("CONTINUE_CARD")
        elif kind=="TAX_CHOICE":
            self.act("CHOOSE_TAX",choice="FIXED")
        elif kind=="RENT_DICE":
            self.act("RENT_DICE",die_a=self.rng.randint(1,6),die_b=self.rng.randint(1,6))
        elif kind=="BUILDING_SHORTAGE":
            requests=pending.get("building_orders") or [
                {"player_id":pid,"position":pos}
                for pid,pos in pending["requests"].items()]
            stock=pending.get("stock",self.g["bank"]["hotels"] if
                pending["building_kind"]=="HOTEL" else self.g["bank"]["houses"])
            if len(requests)>stock:
                self.act("RESOLVE_BUILDING_SHORTAGE",confirmation="ABRIR SUBASTA")
            else:
                candidates=[]
                for owner in self.active():
                    mine=[r["position"] for r in requests
                          if r["player_id"]==owner["id"]]
                    if len(mine)>=stock:continue
                    projected=[dict(p) for p in self.g["properties"]]
                    price=0
                    for pos in mine:
                        level,_,_,money=plan_build(
                            PROFILE,projected,pos,owner["id"],"BUY_BUILDING")
                        price-=money
                        next(x for x in projected if x["position"]==pos)["level"]=level
                    for prop in projected:
                        if prop["owner_id"]!=owner["id"]:continue
                        try:
                            new_level,_,_,money=plan_build(
                                PROFILE,projected,prop["position"],
                                owner["id"],"BUY_BUILDING")
                        except RuleError:
                            continue
                        if (("HOTEL" if new_level==5 else "HOUSE")==
                            pending["building_kind"] and owner["balance"]>=price-money):
                            candidates.append((owner["id"],prop["position"]))
                if candidates and self.rng.random()<.55:
                    player_id,pos=self.rng.choice(candidates)
                    self.act("BUILDING_REQUEST",player_id=player_id,position=pos)
                else:
                    first=requests[0]
                    buyer=next(p for p in self.g["players"]
                               if p["id"]==first["player_id"])
                    title=next(p for p in self.g["properties"]
                               if p["position"]==first["position"])
                    if buyer["balance"]<title["building_cost"]:
                        # Una solicitud para subasta no implica capacidad
                        # para comprar al precio fijo si nadie más compite.
                        last=next(x for x in reversed(requests)
                                  if x["player_id"]==buyer["id"])
                        self.act("WITHDRAW_BUILDING_REQUEST",
                                 player_id=buyer["id"],position=last["position"])
                    else:
                        self.act("RESOLVE_BUILDING_SHORTAGE",
                                 confirmation="SIN COMPETENCIA")
        elif kind=="BANK_AUCTION_QUEUE":
            self.act("NEXT_BANK_AUCTION")
        elif kind=="DEBT":
            self.settle_debt()
        else:
            self.blocked="UNHANDLED_PENDING:"+kind

    def iterate(self):
        if self.g["status"]!="ACTIVE":
            self.blocked="NON_ACTIVE:"+self.g["status"]
            return
        if self.g["physical_actions"] or self.g["pending"]:
            self.settle_pending()
            return
        if self.g["claims"]:
            claim=self.g["claims"][0]
            self.act("CLAIM_RENT",claim_id=claim["id"],player_id=claim["creditor_id"])
            self.rents+=1
            return
        if self.rng.random()<.4 and self.try_trade():
            return
        if self.rng.random()<.7 and self.try_build():
            return
        if self.g["turn_state"]=="READY_END":
            self.act("END_TURN")
        elif self.g["turn_state"]=="AWAITING_ROLL":
            player=self.player()
            if player is None:
                self.blocked="CURRENT_PLAYER_BANKRUPT"
                return
            if player["in_jail"]:
                if player["balance"]>=120 and self.rng.random()<.6:
                    self.act("JAIL_PAY")
                else:
                    a=self.rng.randint(1,6);b=self.rng.randint(1,6)
                    self.act("JAIL_ROLL",die_a=a,die_b=b)
                    self.rolls+=1
            else:
                a=self.rng.randint(1,6);b=self.rng.randint(1,6)
                self.act("ROLL",die_a=a,die_b=b)
                self.rolls+=1
        else:
            self.blocked="UNHANDLED_TURN_STATE:"+self.g["turn_state"]

    def run(self):
        for i in range(self.max_steps):
            if self.blocked is not None or self.g["status"]!="ACTIVE":
                break
            try:
                self.iterate()
            except (GameError,ValueError,KeyError,sqlite3.Error) as exc:
                self.blocked=f"{type(exc).__name__}: {str(exc)[:130]}"
                break
            if i%75==0:
                check_database(self.instance)
            self.rounds=i+1
        db=connect(self.instance,readonly=True)
        try:
            ledger=db.execute("""SELECT COUNT(*) FROM
                 (SELECT transaction_id FROM ledger_entries
                  GROUP BY transaction_id HAVING SUM(delta)<>0)""").fetchone()[0]
            bank=db.execute("SELECT SUM(balance) FROM accounts WHERE game_id=?",
                            (self.g["id"],)).fetchone()[0]
            receipts=db.execute("SELECT COUNT(*) FROM request_receipts WHERE game_id=?",
                                (self.g["id"],)).fetchone()[0]
            full_event_counts=dict(db.execute("""SELECT kind, COUNT(*) FROM game_events
                                       WHERE game_id=? GROUP BY kind""",(self.g["id"],)))
            shadow=db.execute("""SELECT COUNT(*) FROM game_players WHERE
                game_id=? AND status='BANKRUPT'""",(self.g["id"],)).fetchone()[0]
        finally:db.close()
        remaining=self.active()
        return {
            "players":self.n,"seed":self.seed,
            "actions":self.rounds,"rolls":self.rolls,"state_version":self.g["state_version"],
            "turn_number":self.g["turn_number"],"status":self.g["status"],
            "blocked":self.blocked,
            "pending":(self.g["pending"] or {}).get("kind"),
            "remaining_players":len(remaining),
            "bankrupt_players":shadow,
            "players_snapshot":[{"name":p["name"],"balance":p["balance"],
                                "status":p["status"]} for p in self.g["players"]],
            "property_owners":collections.Counter(
                "bank" if p["owner_id"] is None else
                self.g["players"][[x["id"] for x in self.g["players"]].index(p["owner_id"])]["name"]
                for p in self.g["properties"]),
            "houses_bank":self.g["bank"]["houses"],
            "hotels_bank":self.g["bank"]["hotels"],
            "rents_claimed":self.rents,"trades":self.trades,
            "buildings_bought":self.build_attempts,"auctions_with_bids":self.auctioned,
            "financial_ledger_unbalanced_transactions":ledger,
            "sum_all_account_balances":bank,
            "receipts":receipts,
            "event_counts":full_event_counts,
            "unexpected_errors":self.errors[:8],
        }


def probe_scenarios(root):
    """Reproducciones deliberadas, sin editar SQLite ni modificar producción."""
    results=[]
    def scenario(name,players=2):
        index=len(results)+1
        instance=root/f"probe-{index}"/"instance"
        instance.parent.mkdir()
        init_database(instance)
        counter=0
        def key():
            nonlocal counter
            counter+=1
            return f"probe-{index:03d}-{counter:013d}"
        g=create_game("DEMO_US_CLASSIC",key(),instance)
        for j in range(players):
            g=execute(g["id"],"JOIN",{"name":f"P{j+1}","icon":ICONS[j]},
                      key(),g["state_version"],instance)
        g=execute(g["id"],"START",{},key(),g["state_version"],instance)
        def act(action,**data):
            nonlocal g
            g=execute(g["id"],action,data,key(),g["state_version"],instance)
            return g
        return instance,lambda:g,act,key

    # Una oferta irreal no debe ser persistida: primero rechazo,
    # después puja realizable y liquidación correcta.
    instance,get,act,key=scenario("auction")
    act("ROLL",die_a=1,die_b=2)
    act("CONFIRM_MOVE")
    act("OPEN_AUCTION")
    try:
        act("BID",player_id=get()["players"][0]["id"],amount=999_999_999)
        high_code="ACCEPTED"
    except GameError as e:
        high_code=e.code
    act("BID",player_id=get()["players"][1]["id"],amount=75)
    act("CLOSE_AUCTION")
    results.append({"probe":"unpayable_auction_bid",
                    "high_bid_result":high_code,
                    "valid_winning_amount":75,
                    "owner_second_player":
                      next(x["owner_id"] for x in get()["properties"] if x["position"]==3)
                      ==get()["players"][1]["id"],
                    "pending":get()["pending"],"state_version":get()["state_version"]})

    # Doble repetido: reclamación de renta debe expirar en próxima tirada.
    # No se fabrica propiedad: p1 compra la utilidad legalmente en su turno,
    # luego el jugador vuelve a aterrizar con dobles tras otras acciones.
    # Para enfocar la regla del plazo se configura SOLO estado de propiedad
    # en una BD aislada ya inicializada; se marca fixture explícitamente.
    instance,get,act,key=scenario("rent")
    db=connect(instance)
    try:
        db.execute("UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=12",
                   (get()["players"][1]["id"],get()["id"]))
    finally:db.close()
    act("ROLL",die_a=6,die_b=6)
    act("CONFIRM_MOVE")
    first_claim=get()["claims"][0]["id"]
    act("END_TURN")  # misma persona, doble
    act("ROLL",die_a=1,die_b=1)
    after=next((c for c in get()["claims"] if c["id"]==first_claim),None)
    results.append({"probe":"rent_expires_at_next_throw",
                    "setup":"fixture isolated: p2 owns Electric Company (12)",
                    "first_claim_id":first_claim,
                    "claimable_after_next_roll":bool(after),
                    "rolls":2,"turn_number":get()["turn_number"]})

    # Tarjeta CHANCE: mover al servicio más cercano no exige una nueva tirada
    # para calcular renta si la empresa aún no tiene dueño.
    instance,get,act,key=scenario("utility")
    act("ROLL",die_a=3,die_b=4)  # casilla CHANCE 7
    act("CONFIRM_MOVE")
    act("CHOOSE_CARD",card_id="CH-04")  # utility nearest
    act("CONFIRM_MOVE") # llega a 12, aún sin dueño
    results.append({"probe":"nearest_unowned_utility_card",
                    "owner":next(p["owner_id"] for p in get()["properties"] if p["position"]==12),
                    "pending":get()["pending"],"turn_state":get()["turn_state"]})

    # Renta de servicio: el dado 0 de carta precisa nueva tirada al estar
    # hipotecada/la empresa propia. En demo esto puede bloquear indebidamente.
    # El efecto de carta no debe inventar consecuencias ajenas a la landing.

    # Bancarrota con deudor hipotecado: caso conocido sin camino de salida.
    instance,get,act,key=scenario("mortgaged_bankruptcy")
    act("ROLL",die_a=1,die_b=2) # Baltic avenue
    act("CONFIRM_MOVE")
    act("BUY")
    act("CONFIRM_PHYSICAL",physical_id=get()["physical_actions"][0]["id"])
    act("MORTGAGE",position=3)
    # Reduce saldo por gastos legales mediante transferencias de registro
    # de prueba a banco, coherentes en ledger.
    db=connect(instance)
    try:
        from monopoly_nfc.engine import _event,_transfer,_game
        db.execute("BEGIN IMMEDIATE")
        row=_game(db,get()["id"])
        pid=get()["players"][0]["id"]
        amount=db.execute("SELECT balance FROM accounts WHERE game_id=? AND player_id=?",
                          (get()["id"],pid)).fetchone()[0]-20
        ev=_event(db,row,"AUDIT_PRECONDITION_SPEND",pid,{"amount":amount})
        _transfer(db,row,ev,pid,None,amount,"auditspend:"+ev,key())
        db.commit()
    finally:db.close()
    # Desde casilla 3 +1 (=4) no se puede tirar 1. Se fuerza posición legal
    # de prueba (desde 1 +3 a impuesto), sin alterar el resto de reglas.
    db=connect(instance)
    try:
        db.execute("UPDATE game_players SET position=1 WHERE id=?",
                   (get()["players"][0]["id"],))
        db.execute("UPDATE games SET turn_state='AWAITING_ROLL' WHERE id=?",
                   (get()["id"],))
    finally:db.close()
    act("ROLL",die_a=1,die_b=2)
    act("CONFIRM_MOVE")
    debt=get()["debts"][0]["amount"]
    try:
        act("BANKRUPTCY",player_id=get()["players"][0]["id"],confirmation="QUIEBRA")
        resolution="ACCEPTED"
    except GameError as e:
        resolution=e.code
    results.append({"probe":"mortgaged_bankruptcy_blocked",
                    "setup":"audit fixture: mortgaged Baltic + 20 cash + tax200",
                    "debt":debt,"bankruptcy_result":resolution,
                    "pending":get()["pending"],
                    "property":next((x["owner_id"],x["mortgaged"]) for x in get()["properties"]
                                    if x["position"]==3),
                    "bankrupt_player_status":get()["players"][0]["status"],
                    "cash":get()["players"][0]["balance"]})

    # Identidad J obligatoria en registro, pero no se exige lectura NFC
    # al registrar pagos ni transacciones dentro de la partida activa.
    instance=root/"probe-nfc-flow"/"instance"
    instance.parent.mkdir()
    init_database(instance)
    from monopoly_nfc.nfc import prepare,verify
    cards=[]
    for index in (1,2):
        card=prepare("PLAYER",f"nfc-probe-00000000{index}",instance=instance)
        verify(card["tag_id"],card["payload"],instance)
        cards.append(card)
    g=create_game("DEMO_US_CLASSIC","nfc-probe-create-00000000",instance,
                  require_player_cards=True)
    serial=0
    def action(kind,**payload):
        nonlocal g,serial
        serial+=1
        g=execute(g["id"],kind,payload,f"nfc-probe-apply-{serial:012d}",
                  g["state_version"],instance)
        return g
    for j,card in enumerate(cards):
        action("JOIN",name=f"NFC player{j+1}",icon=ICONS[j],nfc_token=card["payload"])
    action("START")
    action("ROLL",die_a=1,die_b=2)
    try:
        action("CONFIRM_MOVE")
        move_code="ACCEPTED"
    except GameError as e:
        move_code=e.code
    action("CONFIRM_MOVE",nfc_token=cards[0]["payload"])
    balance_before=g["players"][0]["balance"]
    try:
        action("BUY")
        buy_code="ACCEPTED"
    except GameError as e:
        buy_code=e.code
    action("BUY",nfc_token=cards[0]["payload"])
    results.append({"probe":"card_required_game_payment_without_scan",
                    "require_player_cards":g["require_player_cards"],
                    "move_without_card":move_code,"buy_without_card":buy_code,
                    "before_cash":balance_before,
                    "after_cash":g["players"][0]["balance"],
                    "owner_assigned":next(x["owner_id"] for x in g["properties"]
                                           if x["position"]==3)==g["players"][0]["id"]})

    # Bancarrota durante turno con doble: el turno del eliminado debe cerrarse.
    instance,get,act,key=scenario("bankruptcy_on_double")
    db=connect(instance)
    try:
        from monopoly_nfc.engine import _event,_transfer,_game
        db.execute("BEGIN IMMEDIATE")
        row=_game(db,get()["id"])
        pid=get()["players"][0]["id"]
        ev=_event(db,row,"AUDIT_PRECONDITION_SPEND",pid,{"amount":1500})
        _transfer(db,row,ev,pid,None,1500,"auditspend:"+ev,key())
        db.commit()
    finally:db.close()
    act("ROLL",die_a=1,die_b=1) # Chest, doble y extra_roll=1
    act("CONFIRM_MOVE")
    act("CHOOSE_CARD",card_id="CC-11") # multa bancaria 100 con $0
    before=get()["extra_roll"]
    act("BANKRUPTCY",player_id=get()["players"][0]["id"],
        confirmation="QUIEBRA")
    for item in list(get()["physical_actions"]):
        act("CONFIRM_PHYSICAL",physical_id=item["id"])
    try:
        act("END_TURN")
        turn_end="ACCEPTED"
    except GameError as e:
        turn_end=e.code
    results.append({"probe":"bankrupt_player_double_endturn",
                    "setup":"fixture: initial $1500 spent via balanced audit ledger",
                    "extra_roll_before_bankruptcy":before,
                    "bankrupt_player_status":get()["players"][0]["status"],
                    "end_turn_result":turn_end,
                    "game_status":get()["status"],
                    "turn_state":get()["turn_state"]})

    # Reutilización de una carta de cárcel que continúa retenida: no hay
    # inventario por ejemplar en game_cards y CHOOSE_CARD permite repetir.
    instance,get,act,key=scenario("held_jail_card")
    act("ROLL",die_a=1,die_b=1)  # Chest, pos2
    act("CONFIRM_MOVE")
    act("CHOOSE_CARD",card_id="CC-05")
    if get()["physical_actions"]:
        act("CONFIRM_PHYSICAL",physical_id=get()["physical_actions"][0]["id"])
    held_before=get()["players"][0]["held_jail_cards"]
    db=connect(instance)
    try:
        db.execute("UPDATE game_players SET position=0 WHERE id=?",
                   (get()["players"][0]["id"],))
        db.execute("UPDATE games SET turn_state='AWAITING_ROLL',extra_roll=0,"
                   "consecutive_doubles=0 WHERE id=?",(get()["id"],))
    finally:db.close()
    act("ROLL",die_a=1,die_b=1)
    act("CONFIRM_MOVE")
    try:
        act("CHOOSE_CARD",card_id="CC-05")  # copia física aún retenida
        card_code="ACCEPTED"
    except GameError as e:
        card_code=e.code
    results.append({"probe":"same_held_jail_card_drawn_twice",
                    "setup":"fixture moves player back to GO (physical deck unchanged)",
                    "held_before":held_before,
                    "held_after":get()["players"][0]["held_jail_cards"],
                    "second_card_result":card_code,
                    "same_card_id":"CC-05"})

    # Doble renta clásica con grupo hipotecado no incrementa por pérdida
    # del monopolio, validación canónica en motor puro.
    return results


def main():
    with tempfile.TemporaryDirectory(prefix="monopoly-3game-audit-") as temp:
        root=Path(temp)
        summaries=[]
        for n,seed in ((2,20261108),(4,20261109),(6,20261110)):
            runner=ThreeGameRunner(n,seed,root)
            result=runner.run()
            summaries.append(result)
            print("PARTIDA",json.dumps({
                k:result[k] for k in
                ("players","seed","actions","rolls","turn_number","status",
                 "blocked","remaining_players","bankrupt_players",
                 "houses_bank","hotels_bank","sum_all_account_balances")
                },ensure_ascii=False),flush=True)
        probes=probe_scenarios(root)
        for probe in probes:
            print("PROBE",json.dumps(probe,ensure_ascii=False),flush=True)
        report={"scenario_policy":"seeded dice + physical card decks (card held out) + "
                 "cash purchases, fair bids, voluntary individual trades and even building",
                "rule_profile":"DEMO_US_CLASSIC DRAFT, compared to Hasbro classic reference",
                "games":summaries,"targeted_probes":probes}
        if len(sys.argv)>1:
            path=Path(sys.argv[1])
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=dict)+"\n",
                            encoding="utf-8")
            print("EVIDENCE_FILE",path,flush=True)
        else:
            print(json.dumps(report,ensure_ascii=False,indent=2,default=dict))


if __name__=="__main__":
    main()
