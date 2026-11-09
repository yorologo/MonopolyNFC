"""Corrección acotada: diferencias de estado y asientos compensatorios.

No reconstruye partidas mediante replay ni modifica el historial original.
"""
from __future__ import annotations

import hashlib
import json

from .engine import (GameError, _event, _id, _json, _now, _physical, _profile,
                     _transfer, _verify_game_card, _verify_property_card)

RECOVERABLE_ACTIONS = {
    'BUY', 'TRADE', 'BUY_BUILDING', 'SELL_BUILDING', 'LIQUIDATE_GROUP',
    'MORTGAGE', 'UNMORTGAGE', 'CLAIM_RENT', 'PAY_DEBT', 'CONFIRM_MOVE',
    'CHOOSE_CARD', 'CONTINUE_CARD', 'CHOOSE_TAX', 'JAIL_PAY', 'JAIL_CARD', 'JAIL_ROLL',
    'TRANSFER_JAIL_CARD', 'RENT_DICE', 'RESOLVE_BUILDING_SHORTAGE', 'CLOSE_AUCTION',
}
LABELS = {
    'BUY':'Compra de título', 'TRADE':'Negociación de título',
    'BUY_BUILDING':'Compra de edificio', 'SELL_BUILDING':'Venta de edificio',
    'LIQUIDATE_GROUP':'Liquidación de edificios', 'MORTGAGE':'Hipoteca',
    'UNMORTGAGE':'Levantamiento de hipoteca', 'CLAIM_RENT':'Cobro de renta',
    'PAY_DEBT':'Pago de deuda', 'CONFIRM_MOVE':'Movimiento confirmado',
    'CHOOSE_CARD':'Carta aplicada', 'CONTINUE_CARD':'Pago de carta',
    'CHOOSE_TAX':'Pago de impuesto', 'JAIL_PAY':'Multa de cárcel',
    'JAIL_ROLL':'Intento de salida de cárcel',
    'JAIL_CARD':'Carta de salida de cárcel', 'TRANSFER_JAIL_CARD':'Traspaso de carta',
    'RENT_DICE':'Cálculo de renta', 'RESOLVE_BUILDING_SHORTAGE':'Adjudicación de edificio',
    'CLOSE_AUCTION':'Liquidación de subasta',
}
# Identificadores y columnas son constantes internas, nunca texto del cliente.
TABLES = {
    'games': (('id',), 'id,turn_order,turn_number,turn_state,consecutive_doubles,extra_roll,pending_json,houses_bank,hotels_bank'),
    'game_players': (('id',), 'id,position,in_jail,jail_attempts,held_jail_cards,status'),
    'game_properties': (('position',), '*'),
    'accounts': (('id',), '*'),
    'rent_claims': (('id',), '*'),
    'debts': (('id',), '*'),
    'auctions': (('id',), '*'),
    'game_held_jail_cards': (('card_id',), '*'),
}
ALLOWED_LATER_EVENTS = {'PHYSICAL_CONFIRMED', 'GAME_PAUSE', 'GAME_RESUME'}


def _view(conn, game_id):
    view = {}
    for table, (keys, columns) in TABLES.items():
        scope = 'id' if table == 'games' else 'game_id'
        rows = [dict(r) for r in conn.execute(
            f'SELECT {columns} FROM {table} WHERE {scope}=?', (game_id,))]
        view[table] = {_json([r[k] for k in keys]): r for r in rows}
    return view


def _digest(view):
    return hashlib.sha256(_json(view).encode()).hexdigest()


def capture(conn, g):
    ordinal = conn.execute('SELECT COALESCE(MAX(ordinal),0) FROM game_events WHERE game_id=?',
                           (g['id'],)).fetchone()[0]
    return {'view': _view(conn,g['id']), 'ordinal': ordinal}


def record(conn, g, action, before):
    after = _view(conn,g['id'])
    changes = []
    for table in TABLES:
        for key in sorted(before['view'][table].keys() | after[table].keys()):
            old, new = before['view'][table].get(key), after[table].get(key)
            if old != new:
                changes.append({'table':table,'before':old,'after':new})
    if not changes:
        return
    transactions = [r['id'] for r in conn.execute('''SELECT t.id FROM transactions t
        JOIN game_events e ON e.id=t.event_id AND e.game_id=t.game_id
        WHERE t.game_id=? AND e.ordinal>? ORDER BY t.rowid DESC''', (g['id'],before['ordinal']))]
    physical = [r['id'] for r in conn.execute('''SELECT p.id FROM physical_actions p
        JOIN game_events e ON e.id=p.event_id AND e.game_id=p.game_id
        WHERE p.game_id=? AND e.ordinal>?''', (g['id'],before['ordinal']))]
    last = conn.execute('SELECT MAX(ordinal) FROM game_events WHERE game_id=?', (g['id'],)).fetchone()[0]
    authorizations = [dict(r) for r in conn.execute('''SELECT kind,actor_id,payload_json
        FROM game_events WHERE game_id=? AND ordinal>? AND
        kind IN ('NFC_CARD_PRESENTED','NFC_PROPERTY_PRESENTED')''', (g['id'],before['ordinal']))]
    actors = sorted({r['actor_id'] for r in authorizations if r['actor_id']})
    property_positions = sorted({json.loads(r['payload_json'])['position'] for r in authorizations
                                if r['kind']=='NFC_PROPERTY_PRESENTED'})
    detail = {'action':action,'changes':changes,'transactions':transactions,
              'actors':actors,'property_positions':property_positions,
              'physical_ids':physical,'last_ordinal':last,'after_digest':_digest(after)}
    conn.execute('INSERT INTO audit_log(id,game_id,kind,detail_json,created_at) VALUES (?,?,?,?,?)',
                 (_id('recovery-'),g['id'],'ECONOMIC_RECOVERY_POINT',_json(detail),_now()))


def _latest(conn, g):
    row = conn.execute('''SELECT id,detail_json FROM audit_log WHERE game_id=?
        AND kind='ECONOMIC_RECOVERY_POINT' ORDER BY rowid DESC LIMIT 1''', (g['id'],)).fetchone()
    return (row['id'],json.loads(row['detail_json'])) if row else (None,None)


def _reason(conn, g, rid, point):
    if conn.execute('''SELECT 1 FROM audit_log WHERE game_id=? AND kind='ECONOMIC_REVERSAL'
        AND json_extract(detail_json,'$.recovery_id')=?''', (g['id'],rid)).fetchone():
        return 'ALREADY_REVERSED', 'Esta operación ya fue corregida.'
    if g['status'] != 'ACTIVE':
        return 'GAME_LOCKED', 'Reanuda la partida para corregir una operación.'
    later = conn.execute('SELECT kind FROM game_events WHERE game_id=? AND ordinal>?',
                         (g['id'],point['last_ordinal']))
    if any(row['kind'] not in ALLOWED_LATER_EVENTS for row in later):
        return 'RECOVERY_DEPENDENCIES', 'Hay acciones posteriores que pueden depender de esta operación.'
    if _digest(_view(conn,g['id'])) != point['after_digest']:
        return 'RECOVERY_STATE_CHANGED', 'El estado ya no coincide con la operación original.'
    return None,None


def preview(conn, g):
    rid, point = _latest(conn,g)
    if point is None:
        return None
    code, reason = _reason(conn,g,rid,point)
    players, positions, cash, titles, material = set(point.get('actors',[])), set(point.get('property_positions',[])), [], [], []
    names = {r['id']:r['name'] for r in conn.execute('SELECT id,name FROM game_players WHERE game_id=?', (g['id'],))}
    deeds = {p['position']:p for p in _profile(g)['properties']}
    for change in point['changes']:
        table, old, new = change['table'],change['before'],change['after']
        for row in (old,new):
            if row:
                for field in ('owner_id','player_id','debtor_id','creditor_id'):
                    if row.get(field):players.add(row[field])
                if table == 'game_players':players.add(row['id'])
        if table == 'accounts' and old and new and old['player_id']:
            cash.append({'player_id':old['player_id'],'delta':old['balance']-new['balance']})
        elif table == 'game_properties' and old:
            pos=old['position'];positions.add(pos)
            owner=names.get(old['owner_id'],'Banco')
            level='hotel' if old['level']==5 else str(old['level'])+' casas'
            text=f"{deeds[pos]['name']}: {owner}, {level}"+(', hipotecada' if old['mortgaged'] else ', sin hipoteca')
            titles.append(text);material.append(text)
        elif table == 'game_players' and old and new and (
                old['position']!=new['position'] or old['in_jail']!=new['in_jail']):
            material.append(f"{names[old['id']]}: casilla {old['position']}"+(' en cárcel' if old['in_jail'] else ''))
        elif table == 'game_held_jail_cards':
            row=old or new
            material.append(f"Carta {row['card_id']}: "+(names[old['player_id']] if old else 'devuelta al mazo '+row['deck']))
    return {'id':rid,'action':point['action'],'label':LABELS[point['action']],
            'eligible':code is None,'reason_code':code,'reason':reason,
            'player_ids':sorted(players),'property_positions':sorted(positions),
            'cash_changes':cash,'titles':titles,'material':material}


def reverse(conn, g, data, req):
    rid, point = _latest(conn,g)
    if point is None or data.get('recovery_id') != rid:
        raise GameError('RECOVERY_UNAVAILABLE','No existe una corrección verificable para esa operación')
    code, reason = _reason(conn,g,rid,point)
    if code:
        raise GameError(code,reason)
    if data.get('confirmation') != 'CORREGIR':
        raise GameError('CONFIRMATION_REQUIRED','Confirma la corrección antes de continuar',422)
    info=preview(conn,g)
    if g['require_player_cards']:
        tokens, property_tokens = data.get('player_nfc_tokens',{}),data.get('property_nfc_tokens',{})
        if not isinstance(tokens,dict) or not isinstance(property_tokens,dict):
            raise GameError('INVALID_INPUT','Las tarjetas de corrección deben ser mapas',422)
        for pid in info['player_ids']:
            _verify_game_card(conn,g,pid,tokens.get(pid),'REVERSE_OPERATION','CORRECTION')
        for pos in info['property_positions']:
            _verify_property_card(conn,g,pos,property_tokens.get(str(pos)),'REVERSE_OPERATION')
    ev=_event(conn,g,'OPERATION_REVERSED',detail={'recovery_id':rid,'action':point['action'],'label':LABELS[point['action']],
                                               'original_transactions':point['transactions']})
    for tid in point['transactions']:
        entries=[dict(r) for r in conn.execute('''SELECT l.delta,a.player_id FROM ledger_entries l
            JOIN accounts a ON a.id=l.account_id AND a.game_id=l.game_id
            WHERE l.game_id=? AND l.transaction_id=?''',(g['id'],tid))]
        if len(entries)!=2 or sum(e['delta'] for e in entries)!=0:
            raise GameError('LEDGER_INTEGRITY','La transferencia original no se puede compensar',503)
        debit=next(e for e in entries if e['delta']<0)
        credit=next(e for e in entries if e['delta']>0)
        _transfer(conn,g,ev,credit['player_id'],debit['player_id'],credit['delta'],'reverse:'+tid,req)
    for change in reversed(point['changes']):
        table, old, new = change['table'],change['before'],change['after']
        if table == 'accounts':
            continue  # El saldo se restaura exclusivamente mediante el libro mayor.
        keys, _ = TABLES[table]
        row = new or old
        scope='id' if table=='games' else 'game_id'
        where=f'{scope}=?'+''.join(f' AND {k}=?' for k in keys if k!=scope)
        args=[g['id']]+[row[k] for k in keys if k!=scope]
        if old is None:
            conn.execute(f'DELETE FROM {table} WHERE {where}',args)
        elif new is None:
            columns=list(old)
            conn.execute(f'INSERT INTO {table} ({",".join(columns)}) VALUES ({",".join("?" for _ in columns)})',list(old.values()))
        else:
            columns=[k for k in old if k not in (*keys,'game_id')]
            conn.execute(f'UPDATE {table} SET '+','.join(k+'=?' for k in columns)+f' WHERE {where}',
                         [old[k] for k in columns]+args)
    for physical_id in point['physical_ids']:
        conn.execute("UPDATE physical_actions SET status='DISPUTED' WHERE game_id=? AND id=? AND status='PENDING'",(g['id'],physical_id))
    if info['material']:
        _physical(conn,g,ev,'Corrección: verifica el material antes de continuar. '+'; '.join(info['material']))
    conn.execute('INSERT INTO audit_log(id,game_id,kind,detail_json,created_at) VALUES (?,?,?,?,?)',
                 (_id('correction-'),g['id'],'ECONOMIC_REVERSAL',_json({'recovery_id':rid,'event_id':ev}),_now()))
