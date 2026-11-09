"""Partidas completas por controles DOM de Chromium, con SQLite temporal.

Reutiliza la estrategia de audit_three_games; solo las lecturas de estado y
las comprobaciones finales acceden a HTTP/SQLite fuera del navegador.
Ejecutar: python tests/browser_table_games.py [--players 2 3 4 5 6]
NFC físico y piezas del tablero no se simulan como evidencia de hardware.
"""
from __future__ import annotations

import argparse
import base64
import collections
import json
import random
import time
from pathlib import Path

import requests

from audit_three_games import ThreeGameRunner, PROFILE, ICONS
from browser_e2e import run, eventually
from monopoly_nfc.engine import GameError, _game, _event, _transfer, get_game
from monopoly_nfc.db import connect, check_database


class BrowserTableGame(ThreeGameRunner):
    def __init__(self,n,seed,cdp,url,instance,output):
        self.n,self.seed,self.cdp,self.url,self.instance=n,seed,cdp,url,instance
        self.output=output
        self.rng=random.Random(seed)
        self.serial=0
        self.counts=collections.Counter()
        self.errors=[]
        self.rounds=0
        self.max_steps=3000
        self.cards={deck:collections.deque(self.rng.sample(
            [c['id'] for c in cards],len(cards))) for deck,cards in PROFILE['cards'].items()}
        self.card_effects={(deck,c['id']):c['effect']
                          for deck,cards in PROFILE['cards'].items() for c in cards}
        self.build_attempts=self.trades=self.auctioned=self.rolls=self.bankruptcies=self.rents=0
        self.blocked=None
        self.snapshots=set()
        self.latencies=[]
        cdp.eval('window.prompt=()=>"QUIEBRA";window.confirm=()=>true')
        # Observación de respuestas de error; no modifica solicitudes ni estado.
        cdp.eval('''window.__qaNativeFetch=window.fetch;
          window.fetch=async (...args)=>{
            const response=await window.__qaNativeFetch(...args);
            if(!response.ok)window.__qaError=await response.clone().json();
            return response;
          };''')
        if cdp.eval('Boolean(document.querySelector("[data-cmd=reset-game]"))'):
            cdp.click('[data-cmd=reset-game]')
        cdp.click('[data-cmd=new-game]')
        eventually(lambda:cdp.eval('Boolean(document.querySelector("#join-form"))'),'registro')
        self.g=self.read_game()
        for i in range(n):
            self.act('JOIN',name=f'Mesa {n} · Jugador {i+1}',icon=ICONS[i])
        self.act('START')
        cdp.eval('window.scrollTo({top:0,behavior:"instant"})')
        self.mobile_check('initial-roll')
        self.last_progress=self.g['state_version']

    def read_game(self):
        return requests.get(self.url+'/api/v1/games/current',timeout=5).json()['game']

    def mobile_check(self,label):
        sizes=self.cdp.eval('({inner:innerWidth,scroll:document.body.scrollWidth,screen:screen.width})')
        if label not in self.snapshots:
            shot=self.cdp.send('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})
            (self.output/f'{self.n}p-{label}.png').write_bytes(base64.b64decode(shot['data']))
            self.snapshots.add(label)
        assert sizes['scroll']<=sizes['screen']+1 and sizes['inner']<=sizes['screen']+1,(label,sizes)

    def act(self,action,**data):
        started=time.monotonic()
        before=self.g['state_version']
        self.cdp.eval('window.__qaError=null;window.prompt=()=>"QUIEBRA";window.confirm=()=>true')
        property_actions={'TRADE','BUY_BUILDING','SELL_BUILDING','LIQUIDATE_GROUP',
                          'MORTGAGE','UNMORTGAGE'}
        tab='properties' if action in property_actions else 'game'
        self.cdp.click(f'[data-tab={tab}]')
        if action=='JOIN':
            self.cdp.fill('#new-name',data['name'])
            self.cdp.fill('#new-icon',data['icon'])
            self.cdp.submit('#join-form')
        elif action in {'ROLL','JAIL_ROLL','RENT_DICE','CORRECT_ROLL'}:
            if action=='CORRECT_ROLL':self.cdp.click('#roll-correction summary')
            self.cdp.fill('#die-a',str(data['die_a']))
            self.cdp.fill('#die-b',str(data['die_b']))
            self.cdp.submit('#dice-form')
        elif action=='BID':
            self.cdp.fill('#bid-player',data['player_id'])
            self.cdp.fill('#bid-amount',str(data['amount']))
            self.cdp.submit('#bid-form')
        elif action=='TRADE':
            self.cdp.click(f'[data-cmd=trade][data-pos="{data["position"]}"]')
            self.cdp.submit_trade(data['buyer_id'],data['amount'])
        else:
            commands={'START':'start-game','CONFIRM_MOVE':'confirm-move',
                'END_TURN':'end-turn','BUY':'buy','OPEN_AUCTION':'open-auction',
                'CLOSE_AUCTION':'close-auction','CONFIRM_PHYSICAL':'physical',
                'BUY_BUILDING':'buy-building','SELL_BUILDING':'sell-building',
                'LIQUIDATE_GROUP':'liquidate-group','MORTGAGE':'mortgage',
                'UNMORTGAGE':'unmortgage','CLAIM_RENT':'claim','PAY_DEBT':'pay-debt',
                'BANKRUPTCY':'bankruptcy','CHOOSE_CARD':'choose-card',
                'CONTINUE_CARD':'continue-card','JAIL_PAY':'jail-pay','JAIL_CARD':'jail-card',
                'NEXT_BANK_AUCTION':'next-auction','BUILDING_REQUEST':'building-request',
                'WITHDRAW_BUILDING_REQUEST':'withdraw-building-request',
                'RESOLVE_BUILDING_SHORTAGE':'resolve-building-shortage',
                'CHOOSE_TAX':'choose-tax','PAUSE':'pause','RESUME':'resume'}
            selector=f'[data-cmd={commands[action]}]'
            for key,attr in (('position','pos'),('physical_id','id'),('claim_id','id'),
                             ('debt_id','id'),('player_id','player'),('card_id','card-id'),
                             ('choice','choice')):
                if key in data:selector+=f'[data-{attr}="{data[key]}"]'
            self.cdp.click(selector)
        def committed():
            error=self.cdp.eval('window.__qaError')
            if error:raise GameError(error['code'],error['message_es'])
            # La consulta por id también funciona cuando /current ya es null al finalizar.
            state=requests.get(self.url+'/api/v1/games/'+self.g['id'],timeout=5).json()['game']
            return state if state['state_version']>before else None
        self.g=eventually(committed,action,timeout=12)
        eventually(lambda:self.cdp.eval(
            '!document.querySelector("button[data-pending-disabled]")'),'UI sin solicitud pendiente')
        self.latencies.append(time.monotonic()-started)
        self.serial+=1
        self.counts[action]+=1
        if self.g['pending'] and self.g['pending']['kind']=='DEBT':
            self.mobile_check('debt')
        if action=='BUY_BUILDING':self.mobile_check('properties')
        if self.serial%100==0:
            self.mobile_check('game')
            print(f'BROWSER_PROGRESS players={self.n} actions={self.serial} turn={self.g["turn_number"]}',flush=True)
        if self.serial%175==0:
            self.cdp.send('Page.reload',{'ignoreCache':True})
            eventually(lambda:self.cdp.eval('Boolean(document.querySelector("[data-cmd=pause]"))'),'reapertura durante partida')
            self.cdp.eval('window.prompt=()=>"QUIEBRA";window.confirm=()=>true')
            assert self.read_game()['state_version']==self.g['state_version']
        return self.g


def check_interruptions(cdp,url,instance,output):
    """Fixtures explícitos solo para alcanzar estados raros; acciones por UI."""
    cdp.send('Emulation.setDeviceMetricsOverride',{
        'width':320,'height':844,'deviceScaleFactor':1,'mobile':True})
    game=BrowserTableGame(3,20261109,cdp,url,instance,output)
    debtor,creditor,_=[p['id'] for p in game.g['players']]
    conn=connect(instance)
    try:
        conn.execute('BEGIN IMMEDIATE')
        g=_game(conn,game.g['id'])
        ev=_event(conn,g,'QA_FIXTURE',debtor)
        _transfer(conn,g,ev,debtor,None,1500,'qa-fixture:'+ev,'qa-fixture-cash')
        conn.execute('UPDATE game_players SET name=? WHERE id=?',('A'*40,debtor))
        for pos,owner in ((3,creditor),(24,debtor)):
            conn.execute('UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=?',
                         (owner,g['id'],pos))
        conn.commit()
    finally:conn.close()
    game.g=get_game(game.g['id'],instance)
    cdp.send('Page.reload',{'ignoreCache':True})
    eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),'fixture renta tardía')
    game.act('ROLL',die_a=1,die_b=2)
    game.act('CONFIRM_MOVE')
    claim=game.g['claims'][0]
    game.act('END_TURN')
    game.act('CLAIM_RENT',claim_id=claim['id'],player_id=creditor)
    game.act('MORTGAGE',position=24)
    game.act('PAUSE')
    cdp.send('Page.reload',{'ignoreCache':True})
    eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=resume]"))'),'pausa persistente')
    game.act('RESUME')
    game.act('PAY_DEBT',debt_id=game.g['debts'][0]['id'])
    assert game.g['turn_order']==1 and game.g['turn_state']=='AWAITING_ROLL'
    assert cdp.eval('Boolean(document.querySelector("#dice-form"))')
    game.mobile_check('resumed-roll')
    # 31 casas con dos grupos capaces de competir por la última.
    conn=connect(instance)
    try:
        conn.execute('BEGIN IMMEDIATE')
        for pos,level in ((1,2),(3,2),(11,3),(13,3),(14,3),(16,3),(18,3),(19,3),(21,3),(23,3),(24,3)):
            conn.execute('UPDATE game_properties SET owner_id=?,level=?,mortgaged=0 WHERE game_id=? AND position=?',
                         (creditor,level,game.g['id'],pos))
        for pos in (6,8,9):
            conn.execute('UPDATE game_properties SET owner_id=? WHERE game_id=? AND position=?',
                         (game.g['players'][2]['id'],game.g['id'],pos))
        conn.execute('UPDATE games SET houses_bank=1 WHERE id=?',(game.g['id'],))
        conn.commit()
    finally:conn.close()
    game.g=get_game(game.g['id'],instance)
    cdp.send('Page.reload',{'ignoreCache':True})
    eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),'fixture escasez')
    game.act('BUY_BUILDING',position=1)
    game.act('WITHDRAW_BUILDING_REQUEST',player_id=creditor,position=1)
    assert game.g['turn_state']=='AWAITING_ROLL'
    game.act('BUY_BUILDING',position=1)
    game.act('RESOLVE_BUILDING_SHORTAGE',confirmation='SIN COMPETENCIA')
    game.act('CONFIRM_PHYSICAL',physical_id=game.g['physical_actions'][0]['id'])
    cdp.click('[data-tab=properties]')
    game.mobile_check('catalog')
    assert cdp.eval('getComputedStyle(document.querySelector(".color-swatch[data-property-group=BROWN]")).backgroundColor')=='rgb(156, 99, 74)'
    game.act('ROLL',die_a=1,die_b=2)
    assert game.g['pending']['player_id']==creditor
    check_database(instance)
    print('BROWSER_LATE_RENT_PAUSE_RELOAD_AND_BUILDING_INTERRUPTION=PASS',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--players',type=int,nargs='+',default=[2,3,4,5,6],choices=range(2,7))
    parser.add_argument('--output',type=Path,default=Path('instance/audits/iterative-20261109'))
    parser.add_argument('--only-interruptions',action='store_true')
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    if args.only_interruptions:
        run(lambda cdp,url,instance:check_interruptions(cdp,url,instance,args.output))
        return
    results=[]
    def scenario(cdp,url,instance):
        for n in args.players:
            cdp.send('Emulation.setDeviceMetricsOverride',{
                'width':320 if n==3 else 390,'height':844,'deviceScaleFactor':1,'mobile':True})
            game=BrowserTableGame(n,20261106+n,cdp,url,instance,args.output)
            result=game.run()
            result['actions_by_kind']=dict(game.counts)
            result['latency_p95_ms']=round(sorted(game.latencies)[int(.95*len(game.latencies))]*1000)
            results.append(result)
            (args.output/'browser-games.json').write_text(json.dumps(results,indent=2,ensure_ascii=False))
            assert result['blocked'] is None,result
            assert result['status']=='FINISHED',result
            assert result['remaining_players']==1,result
            assert result['bankrupt_players']==n-1,result
            assert result['sum_all_account_balances']==0,result
            assert result['financial_ledger_unbalanced_transactions']==0,result
            game.mobile_check('winner')
            print('BROWSER_COMPLETE_GAME='+json.dumps({k:result[k] for k in (
                'players','actions','rolls','status','trades','buildings_bought',
                'rents_claimed','latency_p95_ms')},ensure_ascii=False),flush=True)
            cdp.eval('window.fetch=window.__qaNativeFetch||window.fetch')
    run(scenario)


if __name__=='__main__':
    main()
