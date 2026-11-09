"""Validación focalizada del rediseño y la corrección económica en Chromium.

Usa SQLite temporal y NDEF simulado; no acredita NFC ni Android físicos.
"""
import argparse
import base64
import json
from pathlib import Path

import requests

from browser_e2e import run, eventually
from browser_table_games import BrowserTableGame
from monopoly_nfc.db import connect, check_database
from monopoly_nfc.engine import _game, _event, _transfer, get_game


def state(url):
    return requests.get(url+'/api/v1/games/current',timeout=5).json()['game']


def banker(cdp):
    cdp.click('[data-tab=settings]')
    cdp.fill('#setup-pin','345678')
    cdp.submit('#admin-setup')
    eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=backup]"))'),'PIN preparado')


def open_correction(cdp):
    cdp.click('[data-tab=history]')
    assert cdp.eval('Boolean(document.querySelector("[data-cmd=recovery-preview]"))'),'Falta una corrección económica revisable'
    cdp.click('[data-cmd=recovery-preview]')
    eventually(lambda:cdp.eval('document.querySelector("#recovery-dialog").open'),'vista previa de corrección')


def accept(cdp):
    cdp.eval('document.querySelector("#recovery-accepted").checked=true')
    cdp.submit('#recovery-form')


def tap(cdp,selector):
    point=cdp.eval('''(()=>{const b=document.querySelector('''+json.dumps(selector)+''');
      b.scrollIntoView({block:'center',behavior:'instant'});const r=b.getBoundingClientRect();
      return {x:r.x+r.width/2,y:r.y+r.height/2};})()''')
    cdp.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[dict(point,id=1)]})
    cdp.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})


def demo(cdp,url,instance,output):
    game=BrowserTableGame(2,20261109,cdp,url,instance,output)
    for width in (320,360,390,430):
        cdp.send('Emulation.setDeviceMetricsOverride',{'width':width,'height':844,'deviceScaleFactor':1,'mobile':True})
        tap(cdp,'[data-die=a][data-val="4"]');tap(cdp,'[data-die=b][data-val="2"]')
        assert cdp.eval('document.querySelector("#die-a").value')=='4'
        assert cdp.eval('document.querySelector("#die-b").value')=='2'
        assert cdp.eval('document.querySelector("#dice-total-display strong").innerText')=='6'
        assert cdp.eval('Array.from(document.querySelectorAll(".dice-touch-btn.selected"),b=>b.dataset.die+b.dataset.val).sort()')==['a4','b2']
        cdp.eval('Promise.all(document.getAnimations().filter(a=>a.effect.getTiming().iterations!==Infinity).map(a=>a.finished.catch(()=>{})))')
        game.mobile_check(f'dice-touch-{width}')
    game.act('ROLL',die_a=1,die_b=2);game.act('CONFIRM_MOVE');game.act('BUY')
    banker(cdp)
    before=state(url)
    open_correction(cdp)
    assert '$60' in cdp.eval('document.querySelector("#recovery-effects").innerText')
    assert 'Baltic Avenue' in cdp.eval('document.querySelector("#recovery-effects").innerText')
    cdp.click('[data-cmd=recovery-cancel]')
    assert state(url)==before,'Cancelar movió dinero o activos'
    # Cerrar la sesión en el servidor reproduce su caducidad con el cliente aún abierto.
    cdp.eval('''(async()=>{const session=await (await fetch('/api/v1/session')).json();
      const response=await fetch('/api/v1/admin/logout',{method:'POST',
        headers:{'Content-Type':'application/json','X-CSRF-Token':session.csrf_token},body:'{}'});
      if(!response.ok)throw new Error('No se cerró la sesión de prueba');})()''')
    open_correction(cdp);accept(cdp)
    eventually(lambda:cdp.eval('document.querySelector("#notice").innerText.includes("Autoriza la operación")'),'PIN caducado rechazado')
    assert state(url)==before
    cdp.eval('window.__pinCalls=0;window.prompt=()=>{window.__pinCalls++;return "345678";}')
    open_correction(cdp)
    assert cdp.eval('window.__pinCalls')==1,'No se volvió a solicitar el PIN'
    for width in (320,360,390,430):
        cdp.send('Emulation.setDeviceMetricsOverride',{'width':width,'height':844,'deviceScaleFactor':1,'mobile':True})
        rect=cdp.eval('({left:document.querySelector("#recovery-dialog").getBoundingClientRect().left,right:document.querySelector("#recovery-dialog").getBoundingClientRect().right,width:screen.width})')
        assert rect['left']>=0 and rect['right']<=rect['width'],rect
    shot=cdp.send('Page.captureScreenshot',{'format':'png'})
    (output/'correction-preview.png').write_bytes(base64.b64decode(shot['data']))
    accept(cdp)
    eventually(lambda:state(url)['players'][0]['balance']==1500,'compensación de compra')
    corrected=state(url)
    assert corrected['pending']['kind']=='PURCHASE_DECISION'
    assert next(p for p in corrected['properties'] if p['position']==3)['owner_id'] is None
    cdp.send('Page.reload',{'ignoreCache':True})
    eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=physical]"))'),'reconciliación persistente')
    assert state(url)==corrected
    cdp.click('[data-tab=history]')
    assert not cdp.eval('Boolean(document.querySelector("[data-cmd=recovery-preview]:not(:disabled)"))')
    assert cdp.eval('document.body.innerText.includes("Operación corregida")')
    game.g=state(url)
    for item in list(game.g['physical_actions']):game.act('CONFIRM_PHYSICAL',physical_id=item['id'])
    game.act('BUY')
    assert game.g['players'][0]['balance']==1440
    for item in list(game.g['physical_actions']):game.act('CONFIRM_PHYSICAL',physical_id=item['id'])
    game.act('END_TURN')
    cdp.click('[data-tab=history]')
    assert not cdp.eval('Boolean(document.querySelector("[data-cmd=recovery-preview]:not(:disabled)"))')
    check_database(instance)
    print('RECOVERY_DEMO_CANCEL_REFUND_RELOAD_REBUY_DEPENDENCY_AND_MOBILE=PASS',flush=True)


def nfc(cdp,url,instance,output):
    conn=connect(instance,readonly=True)
    try:
        cards=[dict(r) for r in conn.execute("SELECT id,token FROM nfc_tags WHERE kind='PLAYER' ORDER BY rowid")]
        title=dict(conn.execute("SELECT t.token FROM nfc_tags t JOIN property_tag_links l ON l.nfc_tag_id=t.id WHERE l.position=3").fetchone())
    finally:conn.close()
    tokens=['MNP:1:J:'+c['token'] for c in cards];p_token='MNP:1:P:'+title['token']
    cdp.eval('''window.NDEFReader=class {
      constructor(){this.listeners={};}
      addEventListener(k,fn){this.listeners[k]=fn;}
      async scan(opts){window.__reader={reader:this,signal:opts.signal};}
    };
    window.__emit=text=>{const s=window.__reader;if(!s||s.signal.aborted)return false;
      s.reader.listeners.reading({message:{records:[{recordType:'text',encoding:'utf-8',
        data:new TextEncoder().encode(text)}]}});return true;};''')
    cdp.click('[data-cmd=new-game-nfc]')
    eventually(lambda:cdp.eval('Boolean(document.querySelector("#join-form"))'),'registro NFC')
    for i,icon in enumerate(('🚗','🎩')):
        cdp.fill('#new-name',f'NFC {i+1}');cdp.fill('#new-icon',icon)
        cdp.click('[data-cmd=scan-player]');assert cdp.eval('window.__emit('+json.dumps(tokens[i])+')')
        eventually(lambda:cdp.eval('!document.querySelector("#join-form button[type=submit]").disabled'),'tarjeta registrada')
        cdp.submit('#join-form')
        eventually(lambda:len(state(url)['players'])==i+1,'participante NFC')
    cdp.click('[data-cmd=start-game]')
    eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),'partida NFC')
    cdp.fill('#die-a','1');cdp.fill('#die-b','2');cdp.submit('#dice-form')
    eventually(lambda:state(url)['pending'] and state(url)['pending']['kind']=='MOVE_CONFIRM','dados')
    def scan(sequence):
        version=state(url)['state_version']
        for i,token in enumerate(sequence):
            eventually(lambda i=i:cdp.eval('Boolean(document.querySelector(\'[aria-label="Autorización NFC pendiente"]\')?.innerText.includes('+json.dumps(f'Paso {i+1} de')+'))'),'paso NFC')
            assert cdp.eval('window.__emit('+json.dumps(token)+')')
        eventually(lambda:state(url)['state_version']>version,'operación NFC')
    cdp.click('[data-cmd=confirm-move]');scan([tokens[0]])
    cdp.click('[data-cmd=buy]');scan([tokens[0],p_token])
    banker(cdp);before=state(url)
    open_correction(cdp);accept(cdp)
    eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=auth-cancel]"))'),'autorización corrección')
    assert cdp.eval('window.__emit('+json.dumps(tokens[1])+')')
    eventually(lambda:cdp.eval('document.querySelector("#notice").classList.contains("error")'),'rechazo tarjeta equivocada')
    cdp.click('[data-cmd=auth-cancel]')
    assert state(url)==before
    open_correction(cdp);accept(cdp);scan([tokens[0],p_token])
    assert state(url)['players'][0]['balance']==1500
    assert next(p for p in state(url)['properties'] if p['position']==3)['owner_id'] is None
    check_database(instance)
    print('RECOVERY_NFC_J_P_WRONG_CARD_CANCEL_AND_COMPENSATE=PASS',flush=True)


def debt_chain(cdp,url,instance,output):
    game=BrowserTableGame(4,20261109,cdp,url,instance,output)
    p0,p1,_,_=[p['id'] for p in game.g['players']]
    # Fixture explícito para alcanzar una cadena infrecuente sin repetir partidas masivas.
    conn=connect(instance)
    try:
        conn.execute('BEGIN IMMEDIATE')
        g=_game(conn,game.g['id'])
        for pid in (p0,p1):
            ev=_event(conn,g,'QA_DEBT_FIXTURE',pid)
            _transfer(conn,g,ev,pid,None,1500,'qa-debt:'+ev,'qa-debt-fixture')
        for pos in (1,3):
            conn.execute('UPDATE game_properties SET owner_id=?,mortgaged=1 WHERE game_id=? AND position=?',(p0,g['id'],pos))
        conn.commit()
    finally:conn.close()
    cdp.send('Page.reload',{'ignoreCache':True})
    eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),'fixture de quiebras')
    game.g=get_game(game.g['id'],instance)
    game.act('ROLL',die_a=3,die_b=4);game.act('CONFIRM_MOVE');game.act('CHOOSE_CARD',card_id='CH-11')
    game.act('CONTINUE_CARD');game.act('BANKRUPTCY',player_id=p0,confirmation='QUIEBRA')
    for item in list(game.g['physical_actions']):game.act('CONFIRM_PHYSICAL',physical_id=item['id'])
    game.act('BANKRUPTCY',player_id=p1,confirmation='QUIEBRA')
    for item in list(game.g['physical_actions']):game.act('CONFIRM_PHYSICAL',physical_id=item['id'])
    game.act('NEXT_BANK_AUCTION');game.act('CLOSE_AUCTION');game.act('CLOSE_AUCTION')
    assert game.g['pending']['kind']=='CARD_QUEUE'
    notice=cdp.eval('document.querySelector(".action-box").innerText')
    assert 'sin mover dinero' in notice,'La interfaz presenta una deuda falsa tras la eliminación: '+notice
    game.act('CONTINUE_CARD');game.act('CONTINUE_CARD');game.act('END_TURN')
    assert game.g['turn_order']==2
    assert len([p for p in game.g['players'] if p['status']=='ACTIVE'])==2
    check_database(instance)
    print('CHAIN_BANKRUPTCIES_TWO_BANK_AUCTIONS_SKIPPED_PAYMENTS_AND_NEXT_TURN_UI=PASS',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=Path('instance/audits/stabilization-20261109/browser'))
    parser.add_argument('--only-debt',action='store_true')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    if not args.only_debt:
        run(lambda c,u,i:demo(c,u,i,args.output))
        run(lambda c,u,i:nfc(c,u,i,args.output))
    run(lambda c,u,i:debt_chain(c,u,i,args.output))
