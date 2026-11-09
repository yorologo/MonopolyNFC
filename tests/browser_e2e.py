"""Prueba end-to-end con Chromium headless + Waitress sobre SQLite TEMPORAL.

Ejecutar explícitamente: python tests/browser_e2e.py
No afecta instance/monopoly.sqlite3 ni usa tarjetas NFC físicas.
Dependencias de diagnóstico: chromium-browser, requests, websockets.
"""
from __future__ import annotations

import contextlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
from websockets.sync.client import connect

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from monopoly_nfc.db import init_database, check_database, connect as db_connect  # noqa: E402
from monopoly_nfc.nfc import prepare, verify  # noqa: E402


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]


def eventually(fn, label, timeout=12):
    limit=time.monotonic()+timeout
    last=None
    while time.monotonic()<limit:
        try:
            value=fn()
            if value:return value
        except (OSError, KeyError, IndexError, requests.RequestException) as exc:
            last=exc
        time.sleep(.12)
    raise AssertionError(f"Esperando {label}. Último error: {last}")


class CDP:
    def __init__(self, ws_url):
        self.ws=connect(ws_url,origin="http://localhost",open_timeout=5)
        self.count=0
        self.exceptions=[]

    def send(self,method,params=None):
        self.count+=1
        request_id=self.count
        self.ws.send(json.dumps({"id":request_id,"method":method,"params":params or {}}))
        deadline=time.monotonic()+9
        while time.monotonic()<deadline:
            msg=json.loads(self.ws.recv(timeout=max(.1,deadline-time.monotonic())))
            if msg.get("method")=="Runtime.exceptionThrown":
                self.exceptions.append(msg.get("params",{}))
            if msg.get("id")==request_id:
                if "error" in msg:raise AssertionError(f"CDP {method}: {msg['error']}")
                return msg.get("result",{})
        raise AssertionError(f"Timeout CDP {method}")

    def eval(self,code):
        result=self.send("Runtime.evaluate",{
            "expression":code,"returnByValue":True,"awaitPromise":True,
            "userGesture":True})
        if "exceptionDetails" in result:
            raise AssertionError("JS: "+str(result["exceptionDetails"]))
        if result["result"].get("type")=="undefined":return None
        return result["result"].get("value")

    def click(self,selector):
        eventually(lambda:self.eval(f"""(()=>{{const b=document.querySelector({json.dumps(selector)});
            return Boolean(b && !b.disabled && b.getClientRects().length);}})()"""),"botón listo "+selector)
        result=self.eval(f"""(()=>{{const b=document.querySelector({json.dumps(selector)});
            if(!b) return "not_found";
            if(b.disabled)return "disabled";
            b.scrollIntoView({{block:"center",inline:"nearest",behavior:"instant"}});
            const r=b.getBoundingClientRect();
            return {{x:r.x+r.width/2,y:r.y+r.height/2}};}})()""")
        assert isinstance(result,dict),(selector,result)
        self.send('Input.dispatchMouseEvent',dict(type='mousePressed',button='left',clickCount=1,**result))
        self.send('Input.dispatchMouseEvent',dict(type='mouseReleased',button='left',clickCount=1,**result))

    def fill(self,selector,value):
        result=self.eval(f"""(()=>{{const e=document.querySelector({json.dumps(selector)});
            if(!e)return false;e.value={json.dumps(value)};e.dispatchEvent(
            new Event("input",{{bubbles:true}}));e.dispatchEvent(
            new Event("change",{{bubbles:true}}));return true;}})()""")
        assert result,(selector,value)

    def submit(self,selector):
        result=self.eval(f"""(()=>{{const form=document.querySelector({json.dumps(selector)});
            if(!form)return false;form.requestSubmit();return true;}})()""")
        assert result,selector

    def submit_trade(self,buyer_id,amount,lift=False):
        eventually(lambda:self.eval('document.querySelector("#trade-dialog").open'),
                   "formulario nativo de negociación")
        self.fill("#trade-buyer",buyer_id)
        self.fill("#trade-amount",str(amount))
        if lift:
            assert self.eval('Boolean(document.querySelector("#trade-lift"))')
            self.eval('document.querySelector("#trade-lift").checked=true')
        self.eval('document.querySelector("#trade-seller-agree").checked=true;'+
                  'document.querySelector("#trade-buyer-agree").checked=true')
        self.submit("#trade-form")

    def close(self):
        self.ws.close()


def run(scenario=None):
    with tempfile.TemporaryDirectory(prefix="monopolynfc-e2e-") as temp:
        base=Path(temp)
        instance=base/"instance"
        init_database(instance)
        # Las tarjetas son equipamiento permanente; sus tokens de prueba no
        # salen del directorio temporal ni corresponden a hardware real.
        physical_cards=[]
        for idx in (1,2):
            card=prepare("PLAYER",f"chromium-card-test-{idx:012d}",instance=instance)
            verify(card["tag_id"],card["payload"],instance)
            physical_cards.append(card)
        title_card=prepare("PROPERTY","chromium-title-test-0001",
                           "DEMO_US_CLASSIC",3,instance)
        verify(title_card["tag_id"],title_card["payload"],instance)
        port=free_port()
        url=f"http://localhost:{port}"
        env=os.environ.copy()
        env["PYTHONPATH"]=str(ROOT/"src")
        server_code=(
            "from pathlib import Path;from waitress import serve;"
            "from monopoly_nfc import create_app;"
            f"serve(create_app({{'INSTANCE_PATH':Path({str(instance)!r})}}),"
            f"host='127.0.0.1',port={port},threads=4)"
        )
        server_python=ROOT/".venv"/"bin"/"python"
        server=subprocess.Popen(
            [str(server_python) if server_python.exists() else sys.executable,"-c",server_code],cwd=ROOT,env=env,
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        browser=None
        cdp=None
        try:
            eventually(lambda:requests.get(url+"/api/v1/health",timeout=1).ok,
                       "servidor aislado")
            chrome_data=base/"chromium"
            chrome_data.mkdir()
            browser=subprocess.Popen(
                ["chromium-browser","--headless","--no-sandbox",
                 "--disable-gpu","--disable-dev-shm-usage",
                 "--disable-background-networking","--disable-extensions",
                 "--no-first-run","--no-default-browser-check",
                 "--remote-debugging-address=127.0.0.1",
                 "--remote-debugging-port=0",
                 "--remote-allow-origins=http://localhost",
                 "--window-size=390,844",
                 f"--user-data-dir={chrome_data}",url],
                cwd=ROOT,stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL)
            portfile=chrome_data/"DevToolsActivePort"
            debug_port=int(eventually(lambda:
                 portfile.read_text().splitlines()[0] if portfile.exists() else None,
                 "depuración Chromium",timeout=15))
            pages=eventually(lambda:requests.get(
                f"http://127.0.0.1:{debug_port}/json/list",
                timeout=2).json(),"página de Chromium")
            page=next((p for p in pages if p.get("type")=="page" and
                      p.get("url","").startswith(url)),None)
            if page is None:raise AssertionError("No se encontró página Chromium")
            cdp=CDP(page["webSocketDebuggerUrl"])
            cdp.send("Runtime.enable")
            cdp.send("Page.enable")
            cdp.send("Emulation.setDeviceMetricsOverride",{
                "width":390,"height":844,"deviceScaleFactor":2,"mobile":True})
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=new-game]"))'),
                       "portada y botón crear partida")
            assert cdp.eval('document.title')=="Monopoly NFC · Banca virtual"
            print("BROWSER_BOOT=PASS title="+cdp.eval("document.title"))
            width=cdp.eval('({inner:window.innerWidth,scroll:document.body.scrollWidth})')
            assert width["scroll"]<=width["inner"]+3,width
            print("MOBILE_WIDTH=PASS",width)
            if scenario is not None:
                scenario(cdp,url,instance)
                assert not cdp.exceptions,cdp.exceptions
                return

            # Selección por nombre/color, escritura NFC automática al acercar
            # la etiqueta y verificación de relectura. El hardware se SIMULA.
            cdp.eval("""window.NDEFReader=class {
              constructor(){this.listeners={};}
              addEventListener(kind,callback){this.listeners[kind]=callback;}
              async write(message,options){
                window.__testNfcWritten=message.records[0].data;
                window.__testNfcOverwrite=options.overwrite;
              }
              async scan(options){
                setTimeout(()=>{
                  if(!options.signal.aborted && this.listeners.reading){
                    this.listeners.reading({message:{records:[{
                      recordType:'text',encoding:'utf-8',
                      data:new TextEncoder().encode(window.__testNfcCorruptRead?
                        'MNP:1:P:00000000000000000000000000000000':
                        window.__testNfcWritten)
                    }]}});
                  }
                },80);
              }
            };""")
            cdp.click('[data-tab=settings]')
            eventually(lambda:cdp.eval('document.querySelectorAll(".nfc-title-option").length===28'),
                       "catálogo de los 28 títulos")
            assert cdp.eval('Boolean(document.querySelector(\'[data-cmd=nfc-select-title][data-pos="1"] .nfc-title-color\'))')
            assert cdp.eval('!Boolean(document.querySelector("#tag-position"))')
            assert cdp.eval('getComputedStyle(document.querySelector(\'[data-cmd=nfc-select-title][data-pos="1"] .nfc-title-color\')).backgroundColor')=='rgb(156, 99, 74)', 'La franja marrón no se pinta con la política CSP real'
            mobile=cdp.eval('({inner:window.innerWidth,scroll:document.body.scrollWidth})')
            assert mobile["scroll"]<=mobile["inner"]+3,("NFC catalog overflow",mobile)
            cdp.click('[data-cmd=nfc-select-title][data-pos="1"]')
            eventually(lambda:cdp.eval('document.body.innerText.includes("Mediterranean Avenue · Casilla 1")'),
                       "nombre de propiedad seleccionada")
            cdp.submit('#prepare-form')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=nfc-write]"))'),
                       "etiqueta NFC reservada")
            cdp.eval("window.__testNfcCorruptRead=true")
            cdp.click('[data-cmd=nfc-write]')
            eventually(lambda:cdp.eval('document.querySelector("#notice").innerText.includes("no contiene el identificador esperado")'),
                       "rechazo de lectura NFC equivocada")
            assert not cdp.eval('document.querySelector("#nfc-result-modal").open')
            pending=requests.get(url+'/api/v1/nfc/properties/DEMO_US_CLASSIC',timeout=3).json()['properties']
            assert next(p for p in pending if p['position']==1)['status']=='RESERVED'
            print("PROPERTY_WRONG_TAG_NO_FALSE_SUCCESS=PASS")
            cdp.eval("window.__testNfcCorruptRead=false")
            cdp.click('[data-cmd=nfc-verify]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#nfc-result-modal[open]"))'),
                       "modal tras relectura verificada")
            assert 'Mediterranean Avenue' in cdp.eval('document.querySelector("#nfc-result-description").innerText')
            title_one_payload=cdp.eval('window.__testNfcWritten')
            assert cdp.eval('window.__testNfcOverwrite') is False
            catalog=requests.get(url+'/api/v1/nfc/properties/DEMO_US_CLASSIC',timeout=3).json()['properties']
            assert len(catalog)==28 and next(p for p in catalog if p['position']==1)['status']=='ACTIVE'
            assert all('payload' not in p and 'token' not in p for p in catalog)
            cdp.click('[data-cmd=close-nfc-dialog]')
            assert not cdp.eval('document.querySelector("#nfc-result-modal").open')
            assert cdp.eval('document.querySelector(\'[data-cmd=nfc-select-title][data-pos="1"]\').disabled')
            print('PROPERTY_CATALOG_COLOR_WRITE_VERIFY_MODAL=PASS')
            cdp.click('[data-tab=game]')

            cdp.click('[data-cmd=new-game]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#join-form"))'),
                       "registro de jugadores")
            print("CREATE_GAME=PASS")
            cdp.fill("#new-name","Jugador Alfa")
            cdp.fill("#new-icon","🚗")
            cdp.submit("#join-form")
            eventually(lambda:cdp.eval('document.querySelectorAll(".player").length===1'),
                       "primer jugador")
            cdp.fill("#new-name","Jugador Beta")
            cdp.fill("#new-icon","🐈")
            cdp.submit("#join-form")
            eventually(lambda:cdp.eval('document.querySelectorAll(".player").length===2'),
                       "segundo jugador")
            assert cdp.eval('document.body.innerText.includes("$1,500")')
            print("REGISTER_TWO_PLAYERS=PASS")

            cdp.click('[data-cmd=start-game]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),
                       "partida iniciada")
            print("START_GAME=PASS")
            for viewport_width in (320,390):
                cdp.send('Emulation.setDeviceMetricsOverride',{
                    'width':viewport_width,'height':844,'deviceScaleFactor':2,'mobile':True})
                cdp.eval('window.scrollTo({top:0,behavior:"instant"})')
                initial_action=cdp.eval('({action:document.querySelector("#dice-form button").getBoundingClientRect().bottom,nav:document.querySelector("#bottom-nav").getBoundingClientRect().top})')
                assert initial_action['action']<=initial_action['nav'],('La tirada requiere desplazar la pantalla inicial',viewport_width,initial_action)
            print('PRIMARY_ROLL_VISIBLE_AT_320_AND_390=PASS')
            cdp.fill("#die-a","6")
            cdp.fill("#die-b","6")
            cdp.submit("#dice-form")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=confirm-move]"))'),
                       "confirmación movimiento")
            assert cdp.eval('Boolean(document.querySelector("#roll-correction"))'), 'No se puede corregir una tirada antes de mover'
            cdp.click('#roll-correction summary')
            cdp.fill('#die-a','1')
            cdp.fill('#die-b','2')
            cdp.submit('#dice-form')
            eventually(lambda:requests.get(url+'/api/v1/games/current',timeout=3)
                       .json()['game']['pending']['destination']==3,'tirada corregida')
            preview=requests.get(url+'/api/v1/games/current',timeout=3).json()['game']
            assert preview['players'][0]['position']==0
            assert preview['players'][0]['balance']==1500
            assert not preview['extra_roll']
            print('CORRECT_DICE_BEFORE_MOVE_NO_MONEY_OR_POSITION_CHANGE=PASS')
            cdp.click("[data-cmd=confirm-move]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=buy]"))'),
                       "decisión compra")
            cdp.click("[data-cmd=buy]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=physical]"))'),
                       "confirmación física")
            cdp.click("[data-cmd=physical]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=end-turn]") && '
                                      '!document.querySelector("[data-cmd=end-turn]").disabled)'),
                       "fin del turno habilitado")
            cdp.click("[data-cmd=end-turn]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),
                       "turno siguiente")
            print("DICE_MOVE_BUY_PHYSICAL_ENDTURN=PASS")

            cdp.click('[data-tab=properties]')
            eventually(lambda:cdp.eval('document.querySelectorAll(".property").length===28'),
                       "28 títulos")
            assert cdp.eval('getComputedStyle(document.querySelector(".color-swatch[data-property-group=BROWN]")).backgroundColor')=='rgb(156, 99, 74)'
            assert not cdp.eval('Boolean(document.querySelector(\'[data-cmd=buy-building][data-pos="3"]\'))'), 'Ofrece construir sin tener el grupo'
            assert '$30' in cdp.eval('document.querySelector(\'[data-cmd=mortgage][data-pos="3"]\').innerText')
            width=cdp.eval('({inner:window.innerWidth,scroll:document.body.scrollWidth})')
            assert width["scroll"]<=width["inner"]+3,("properties overflow",width)
            # Hipotecar y levantar en la interfaz; ninguna operación debe
            # dejar los botones de navegación permanentemente bloqueados.
            cdp.click('[data-cmd=mortgage][data-pos="3"]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector(\'[data-cmd=unmortgage][data-pos="3"]\'))'),
                       "hipoteca de propiedad")
            before_trade=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            cdp.click('[data-cmd=trade][data-pos="3"]')
            eventually(lambda:cdp.eval('document.querySelector("#trade-dialog").open'),
                       "negociar hipoteca sin prompts")
            cdp.fill('#trade-amount','40')
            assert cdp.eval('Boolean(document.querySelector("#trade-lift"))')
            cdp.eval('document.querySelector("#trade-lift").click()')
            assert cdp.eval('document.querySelector("#trade-balance-note").innerText.includes("$73")')
            assert cdp.eval('document.body.scrollWidth<=window.innerWidth+3')
            cdp.click('[data-cmd=trade-cancel]')
            assert not cdp.eval('document.querySelector("#trade-dialog").open')
            after_cancel=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert [p["balance"] for p in before_trade["players"]]==[
                p["balance"] for p in after_cancel["players"]]
            assert next(p["mortgaged"] for p in after_cancel["properties"]
                        if p["position"]==3)
            print("MORTGAGE_TRADE_PRICE_PREVIEW_NO_MUTATION=PASS")
            cdp.click('[data-cmd=unmortgage][data-pos="3"]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector(\'[data-cmd=mortgage][data-pos="3"]\'))'),
                       "levantamiento hipoteca")
            print("MORTGAGE_UNMORTGAGE_UI=PASS")
            cdp.click('[data-tab=history]')
            eventually(lambda:cdp.eval('document.querySelectorAll(".history-item").length>=7'),
                       "auditoría visible")
            assert cdp.eval('document.body.innerText.includes("Propiedad comprada")')
            assert cdp.eval('document.body.innerText.includes("Jugador Alfa")')
            assert not cdp.eval('document.querySelector(".history-item details").open')
            cdp.eval('document.querySelector(".history-item summary").click()')
            assert cdp.eval('document.querySelector(".history-item details").open')
            assert cdp.eval('document.querySelector(".history-item .history-json").innerText.includes("kind")')
            assert cdp.eval('document.querySelector(".history-item summary").getBoundingClientRect().height>=24')
            assert cdp.eval('document.body.scrollWidth<=window.innerWidth+3')
            print("HISTORY_PLAIN_LANGUAGE_WITH_TECHNICAL_DETAILS=PASS")
            cdp.click('[data-tab=settings]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#theme-select"))'),
                       "panel configuración")
            cdp.fill("#theme-select","light")
            assert cdp.eval('document.documentElement.dataset.theme')=="light"
            print("PROPERTIES_HISTORY_THEME=PASS")

            # El PIN se configura desde la interfaz, y el respaldo usa
            # sesión con CSRF; no contiene información en la ruta pública.
            cdp.fill("#setup-pin","345678")
            cdp.submit("#admin-setup")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=backup]"))'),
                       "PIN configurado y acceso a respaldo")
            cdp.click("[data-cmd=backup]")
            eventually(lambda:cdp.eval('document.querySelector("#notice").innerText.includes("Copia local guardada")'),
                       "respaldo solicitado desde Chrome")
            assert list(instance.glob("backup-*.sqlite3")),"No se creó respaldo WSGI"
            print("BANKER_PIN_AND_BACKUP_UI=PASS")

            # El alta NFC se debe rechazar mientras hay una partida activa.
            cdp.fill("#tag-kind","PLAYER")
            cdp.submit("#prepare-form")
            eventually(lambda:cdp.eval('document.querySelector("#notice").innerText.includes("bloqueada durante una partida")'),
                       "bloqueo de alta NFC durante partida")
            print("NFC_SETUP_FAIL_CLOSED=PASS")

            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#theme-select"))'
                                      ' || Boolean(document.querySelector("#dice-form"))'),
                       "recarga del DOM")
            # La pestaña reinicia en Partida y recupera el juego desde SQLite.
            eventually(lambda:cdp.eval('document.body.innerText.includes("Jugador Beta")'),
                       "partida tras recarga")
            # La preferencia claro persiste localmente.
            assert cdp.eval('document.documentElement.dataset.theme')=="light"
            print("RELOAD_RECOVERY=PASS")

            check_database(instance)
            test_game=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert test_game["players"][0]["balance"]==1437,test_game["players"]
            assert test_game["players"][1]["balance"]==1500,test_game["players"]
            assert test_game["players"][0]["position"]==3,test_game["players"]
            assert test_game["turn_order"]==1
            assert not test_game["physical_actions"]
            print("SQLITE_STATE=PASS turn="+str(test_game["turn_number"]))

            # Reiniciar el servidor WSGI sobre la misma BD temporal y
            # recuperar la misma partida desde el navegador persistente.
            server.terminate()
            server.wait(timeout=5)
            server=subprocess.Popen(
                [str(server_python) if server_python.exists() else sys.executable,"-c",server_code],
                cwd=ROOT,env=env,stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            eventually(lambda:requests.get(url+"/api/v1/health",timeout=1).ok,
                       "reinicio del servicio aislado")
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval('document.body.innerText.includes("Jugador Beta")'),
                       "recuperación tras reiniciar Waitress")
            assert requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]["id"]==test_game["id"]
            print("SERVER_RESTART_RECOVERY=PASS")

            # Terminar la primera DEMO y comenzar otra donde tarjetas NFC
            # sean obligatorias. Solo se simula el lector; el motor/API son reales.
            cdp.click('[data-tab=settings]')
            cdp.eval('window.prompt=()=> "ABANDONAR"')
            cdp.click('[data-cmd=abandon]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=reset-game]"))'),
                       "partida anterior archivada")
            cdp.click('[data-cmd=reset-game]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=new-game-nfc]"))'),
                       "inicio nueva partida con NFC")
            cdp.click('[data-cmd=new-game-nfc]')
            eventually(lambda:cdp.eval('document.body.innerText.includes("Tarjeta NFC obligatoria")'),
                       "modo con tarjetas elegido")
            print("NFC_GAME_MODE_UI=PASS")

            # Simulación de eventos de escaneo NDEF; no sustituye leer
            # etiquetas físicas en Chrome Android.
            fake_reader = """window.__testNfcScanCalls=0;
            window.__activeTestNfc=null;
            window.__emitNfc=(text)=>{
              const entry=window.__activeTestNfc;
              if(!entry || entry.signal.aborted || !entry.reader.listeners.reading)
                return false;
              entry.reader.listeners.reading({message:{records:[{
                recordType:'text',encoding:'utf-8',
                data:new TextEncoder().encode(text)
              }]}});
              return true;
            };
            window.NDEFReader=class {
              constructor(){this.listeners={};}
              addEventListener(kind,callback){this.listeners[kind]=callback;}
              async scan(options){
                window.__activeTestNfc={reader:this,signal:options.signal};
                window.__testNfcScanCalls++;
                setTimeout(()=>{
                  if(window.__activeTestNfc?.reader===this)
                    window.__emitNfc(window.__testCardText);
                },80);
              }
            };"""
            cdp.eval(fake_reader)
            # Se retiene solo la próxima resolución NFC para probar la
            # cancelación cuando la petición HTTP ya está en vuelo.
            cdp.eval("""window.__holdNextNfc=()=>{
              const normalFetch=window.fetch.bind(window);
              window.__heldNfcPending=false;
              window.__heldNfcRelease=null;
              window.fetch=(url,opts)=>{
                if(String(url).includes("/api/v1/nfc/resolve")){
                  window.fetch=normalFetch;
                  return new Promise(resolve=>{
                    window.__heldNfcPending=true;
                    window.__heldNfcRelease=()=>{
                      normalFetch(url,opts).then(response=>{
                        window.__heldNfcPending=false;resolve(response);
                      });
                    };
                  });
                }
                return normalFetch(url,opts);
              };
            };""")
            cdp.eval('window.__holdNextNfc()')
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.fill('#new-name','Nombre antes de escanear')
            cdp.fill('#new-icon','🚢')
            cdp.click('[data-cmd=scan-player]')
            assert cdp.eval('document.querySelector("#new-name").value')=='Nombre antes de escanear'
            assert cdp.eval('document.querySelector("#new-icon").value')=='🚢'
            eventually(lambda:cdp.eval('window.__heldNfcPending'),
                       "tarjeta J leída, resolución pendiente")
            assert cdp.eval('Boolean(document.querySelector("[data-cmd=nfc-stop]"))')
            cdp.click('[data-cmd=nfc-stop]')
            cdp.eval('window.__heldNfcRelease()')
            eventually(lambda:cdp.eval('!window.__heldNfcPending'),
                       "respuesta de J cancelada liberada")
            cdp.eval('new Promise(resolve=>setTimeout(resolve,150))')
            assert not cdp.eval('document.body.innerText.includes("Tarjeta NFC leída para el participante actual")')
            assert cdp.eval('document.querySelector("#join-form button[type=submit]").disabled')
            assert not cdp.eval('Boolean(document.querySelector("[data-cmd=nfc-stop]"))')
            assert cdp.eval('document.querySelector("#new-name").value')=='Nombre antes de escanear'
            print("NFC_REGISTRATION_CANCELLED_HTTP_RESPONSE_IGNORED=PASS")
            for i,(label,icon) in enumerate((("Nueva persona 1","🚢"),("Nueva persona 2","🐕"))):
                cdp.fill("#new-name",label)
                cdp.fill("#new-icon",icon)
                if i==0:
                    cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
                    before=cdp.eval("window.__testNfcScanCalls")
                    cdp.click('[data-cmd=scan-player]')
                    eventually(lambda:cdp.eval(
                        'document.querySelector("#notice").innerText.includes("no es de jugador")'),
                        "lectura P durante alta de jugador rechazada")
                    assert cdp.eval("window.__testNfcScanCalls")==before+1
                    cdp.eval("window.__testCardText="+json.dumps(physical_cards[i]["payload"]))
                    assert cdp.eval("window.__emitNfc(window.__testCardText)")
                else:
                    cdp.eval("window.__testCardText="+json.dumps(physical_cards[i]["payload"]))
                    cdp.click('[data-cmd=scan-player]')
                eventually(lambda:cdp.eval(
                    'document.body.innerText.includes("Tarjeta NFC leída para el participante actual")'),
                    "lectura NFC simulada "+str(i+1))
                assert cdp.eval('document.querySelector("#new-name").value')==label
                assert cdp.eval('document.querySelector("#new-icon").value')==icon
                cdp.submit("#join-form")
                eventually(lambda i=i:cdp.eval(
                    f'document.querySelectorAll(".player").length==={i+1}'),
                    "alta con tarjeta "+str(i+1))
                assert cdp.eval('document.querySelector("#new-name").value')==''
            print('NFC_REGISTRATION_DRAFT_PRESERVED_AND_RESET=PASS')
            cdp.click('[data-cmd=start-game]')
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),
                       "juego NFC iniciado")
            new_game=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert new_game["require_player_cards"] is True
            assert new_game["id"]!=test_game["id"]
            assert [p["name"] for p in new_game["players"]]==[
                "Nueva persona 1","Nueva persona 2"]
            assert [p["card_id"] for p in new_game["players"]]==[
                c["tag_id"] for c in physical_cards]
            assert [p["balance"] for p in new_game["players"]]==[1500,1500]
            assert all(p["card_id"] for p in new_game["players"])
            assert not any(c["payload"] in str(new_game) for c in physical_cards)
            print("CARD_REUSE_PER_GAME_UI_SIMULATION=PASS")

            # Transacción: la J no basta cuando la propiedad tiene P vinculada.
            cdp.fill("#die-a","1")
            cdp.fill("#die-b","2")
            cdp.submit("#dice-form")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=confirm-move]"))'),
                       "nueva tirada en partida NFC")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click("[data-cmd=confirm-move]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=buy]"))'),
                       "confirmación de movimiento con J")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click("[data-cmd=buy]")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "etiqueta de propiedad obligatoria")
            pre_purchase=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert pre_purchase["players"][0]["balance"]==1500
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=physical]"))'),
                       "compra confirmada con J y P")
            after_purchase=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert after_purchase["players"][0]["balance"]==1440
            assert next(p for p in after_purchase["properties"] if p["position"]==3)["owner_id"]==new_game["players"][0]["id"]
            cdp.click("[data-cmd=physical]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-cmd=end-turn]"))'),
                       "actualización de material físico")
            cdp.click("[data-cmd=end-turn]")
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),
                       "turno dos")
            print("NFC_J_PLUS_PROPERTY_P_PURCHASE=PASS")

            # Venta: NFC del vendedor, luego comprador, luego título P.
            cdp.click('[data-tab=properties]')
            cdp.eval('window.confirm=()=>true')
            cdp.click('[data-cmd=trade][data-pos="3"]')
            eventually(lambda:cdp.eval('document.querySelector("#trade-dialog").open'),
                       "negociación nativa sin escribir nombre")
            assert cdp.eval('document.querySelector("#trade-buyer").options.length')==1
            assert not cdp.eval('document.querySelector("#trade-form").checkValidity()')
            assert not cdp.eval('Boolean(document.querySelector("[data-cmd=auth-next]"))')
            cdp.click('[data-cmd=trade-cancel]')
            assert not cdp.eval('document.querySelector("#trade-dialog").open')
            assert [p["balance"] for p in requests.get(url+"/api/v1/games/current",
                timeout=3).json()["game"]["players"]]==[1440,1500]
            print("TRADE_NATIVE_DIALOG_CANCEL_NO_MUTATION=PASS")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.eval("window.__holdNextNfc()")
            cdp.click('[data-cmd=trade][data-pos="3"]')
            cdp.submit_trade(new_game["players"][1]["id"],100)
            eventually(lambda:cdp.eval('window.__heldNfcPending'),
                       "autorización con tarjeta J pendiente de resolver")
            assert cdp.eval('Boolean(document.querySelector("[data-cmd=auth-cancel]"))')
            cdp.click('[data-cmd=auth-cancel]')
            cdp.eval('window.__heldNfcRelease()')
            eventually(lambda:cdp.eval('!window.__heldNfcPending'),
                       "autorización J cancelada, respuesta liberada")
            cdp.eval('new Promise(resolve=>setTimeout(resolve,150))')
            assert not cdp.eval('Boolean(document.querySelector("[data-cmd=auth-next]"))')
            assert [p["balance"] for p in requests.get(url+"/api/v1/games/current",
                timeout=3).json()["game"]["players"]]==[1440,1500]
            print("NFC_AUTH_CANCELLED_HTTP_RESPONSE_IGNORED=PASS")

            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            scans_before=cdp.eval("window.__testNfcScanCalls")
            cdp.click('[data-cmd=trade][data-pos="3"]')
            cdp.submit_trade(new_game["players"][1]["id"],100)
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Tarjeta de Nueva persona 2")'),
                "validación de la tarjeta compradora")
            # La etiqueta equivocada no debe cancelar la escucha ni cobrar.
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.querySelector("#notice").innerText.includes("Etiqueta incorrecta")'),
                "etiqueta J equivocada: sigue esperando la correcta")
            assert cdp.eval("window.__testNfcScanCalls")==scans_before+1
            assert requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]["pending"] is None
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "validación de etiqueta P del trato")
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=physical]"))'),
                "venta autorizada con J vendedor J comprador y P")
            assert cdp.eval("window.__testNfcScanCalls")==scans_before+1
            transfer=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert [p["balance"] for p in transfer["players"]]==[1540,1400],transfer["players"]
            assert next(p for p in transfer["properties"] if p["position"]==3)["owner_id"]==new_game["players"][1]["id"]
            print("NFC_TWO_PLAYERS_PLUS_PROPERTY_TRADE=PASS")

            # La etiqueta P localiza directamente el título sin mutar SQLite.
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            cdp.click('[data-cmd=nfc-inspect]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Ficha del título: Baltic Avenue")'),
                "etiqueta P abre la ficha concreta")
            assert cdp.eval('document.querySelectorAll(".property").length')==1
            assert cdp.eval('document.body.innerText.includes("Nueva persona 2")')
            assert [p["balance"] for p in requests.get(
                url+"/api/v1/games/current",timeout=3).json()["game"]["players"]]==[1540,1400]
            cdp.click('[data-cmd=clear-nfc-focus]')
            eventually(lambda:cdp.eval(
                'document.querySelectorAll(".property").length===28'),
                "volver a los 28 títulos sin perder selección general")
            cdp.eval("window.__testCardText='MNP:1:P:00000000000000000000000000000000'")
            cdp.click('[data-cmd=nfc-inspect]')
            eventually(lambda:cdp.eval(
                'document.querySelector("#notice").innerText.includes("Etiqueta no registrada")'),
                "etiqueta P desconocida rechazada sin navegación")
            assert cdp.eval('document.querySelectorAll(".property").length')==28
            assert [p["balance"] for p in requests.get(
                url+"/api/v1/games/current",timeout=3).json()["game"]["players"]]==[1540,1400]
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Ficha del título: Baltic Avenue")'),
                "la etiqueta P correcta reintenta sin reiniciar lector")
            cdp.click('[data-cmd=clear-nfc-focus]')

            # Una J registrada pero ajena a la partida no revela cuentas;
            # una J asignada muestra saldo y títulos, sin autorizar pagos.
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            cdp.click('[data-cmd=nfc-inspect]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Tarjeta J reconocida")'),
                "tarjeta J abre consulta de su participante")
            assert cdp.eval('document.body.innerText.includes("$1,400")')
            assert cdp.eval('document.body.innerText.includes("Consulta NFC: no se han efectuado pagos")')
            assert [p["balance"] for p in requests.get(
                url+"/api/v1/games/current",timeout=3).json()["game"]["players"]]==[1540,1400]
            cdp.click('[data-cmd=show-property][data-pos="3"]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Ficha del título: Baltic Avenue")'),
                "abrir título propio desde tarjeta J sin segundo escaneo")
            assert cdp.eval('document.querySelectorAll(".property").length')==1
            cdp.click('[data-cmd=clear-nfc-focus]')
            cdp.click('[data-tab=game]')
            print("NFC_J_P_READ_ONLY_DIRECT_LOOKUP=PASS")

            # Adversarial: usuario cancela una consulta J/P después de leer
            # la etiqueta, mientras la respuesta de /resolve sigue en vuelo.
            # Nunca debe reaparecer la ficha tras cambiar de sección.
            cdp.eval("""window.__nativeFetch=window.fetch.bind(window);
              window.__staleNfcPending=false;
              window.__releaseStaleNfc=null;
              window.fetch=(url,opts)=>{
                if(String(url).includes("/api/v1/nfc/resolve"))return new Promise(resolve=>{
                  window.__staleNfcPending=true;
                  window.__releaseStaleNfc=()=>{
                    window.__nativeFetch(url,opts).then(response=>{
                      window.__staleNfcPending=false;resolve(response);
                    });
                  };
                });
                return window.__nativeFetch(url,opts);
              };""")
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            cdp.click('[data-cmd=nfc-inspect]')
            eventually(lambda:cdp.eval('window.__staleNfcPending'),
                       "consulta NFC con respuesta retenida")
            cdp.click('[data-tab=history]')
            assert cdp.eval('document.querySelector("[data-tab=history]").getAttribute("aria-current")')=="page"
            cdp.eval('window.__releaseStaleNfc()')
            eventually(lambda:cdp.eval('!window.__staleNfcPending'),
                       "respuesta NFC retenida liberada")
            cdp.eval('new Promise(resolve=>setTimeout(resolve,180))')
            assert cdp.eval('document.querySelector("[data-tab=history]").getAttribute("aria-current")')=="page", "NFC cancelada reabrió la ficha"
            assert not cdp.eval('document.body.innerText.includes("Ficha del título: Baltic Avenue")')
            cdp.eval('window.fetch=window.__nativeFetch')
            cdp.click('[data-tab=game]')
            print("NFC_CANCELLED_IN_FLIGHT_RESPONSE_IGNORED=PASS")

            # Escasez real: 2 jugadores, 3 unidades solicitadas,
            # solo 2 casas en banco. El mismo participante pide 2 piezas.
            cdp.click("[data-cmd=physical]")
            eventually(lambda:not requests.get(url+'/api/v1/games/current',timeout=3)
                       .json()['game']['physical_actions'],'material confirmado antes del fixture')
            fixture=db_connect(instance)
            try:
                fixture.execute("BEGIN IMMEDIATE")
                gid=new_game["id"]
                p1=new_game["players"][0]["id"]
                p2=new_game["players"][1]["id"]
                for pos,level in ((1,1),(3,2)):
                    fixture.execute("""UPDATE game_properties SET owner_id=?,level=?
                        WHERE game_id=? AND position=?""",(p1,level,gid,pos))
                for pos in (6,8,9,11,13,14,16,18,19):
                    fixture.execute("""UPDATE game_properties SET owner_id=?,level=3
                        WHERE game_id=? AND position=?""",(p2,gid,pos))
                fixture.execute("UPDATE games SET houses_bank=2 WHERE id=?",(gid,))
                fixture.commit()
            finally:
                fixture.close()
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-tab=properties]"))'),
                "UI actualizada tras fixture de escasez")
            cdp.eval(fake_reader)
            cdp.eval('window.confirm=()=>true')
            cdp.click('[data-tab=properties]')
            assert '$50' in cdp.eval('document.querySelector(\'[data-cmd=buy-building][data-pos="1"]\').innerText')
            assert not cdp.eval('Boolean(document.querySelector(\'[data-cmd=buy-building][data-pos="3"]\'))')
            assert not cdp.eval('Boolean(document.querySelector(\'[data-cmd=mortgage][data-pos="1"]\'))')
            assert not cdp.eval('Boolean(document.querySelector(\'[data-cmd=trade][data-pos="1"]\'))')
            assert not cdp.eval('Boolean(document.querySelector(\'[data-cmd=sell-building][data-pos="1"]\'))')
            assert cdp.eval('Boolean(document.querySelector(\'[data-cmd=sell-building][data-pos="3"]\'))')
            print('PROPERTY_ACTIONS_RESPECT_GROUP_LEVELS_AND_SHOW_COSTS=PASS')
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=buy-building][data-pos="1"]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "autorización de título con escasez")
            cdp.eval("window.__testCardText="+json.dumps(title_one_payload))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Escasez de casas")'),
                "solicitud antes de vender cualquiera de las dos casas")
            assert requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]["bank"]["houses"]==2
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=building-request][data-pos="3"]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "título de segunda unidad del mismo jugador")
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Unidades solicitadas: 2")'),
                "dos solicitudes del mismo jugador")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            cdp.click('[data-cmd=building-request][data-pos="6"]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=resolve-building-shortage]"))'
                ' && document.body.innerText.includes("Unidades solicitadas: 3")'),
                "tres solicitudes para dos casas")
            cdp.click('[data-cmd=resolve-building-shortage]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Subasta de casa por escasez")'),
                "primera subasta de edificio")
            eventually(lambda:cdp.eval(
                'document.querySelector("#bid-amount")?.min==="1"'
                ' && document.querySelector("#bid-amount")?.value==="1"'),
                "mínimo de subasta recibido del perfil DEMO, no costo impreso")
            cdp.fill('#bid-player',p2)
            cdp.fill('#bid-amount','80')
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            cdp.submit("#bid-form")
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["auctions"][0]["winning_amount"]==80,
                "primera oferta verificada")
            eventually(lambda:cdp.eval(
                'document.querySelector("#bid-amount")?.min==="81"'
                ' && document.querySelector("#bid-amount")?.value==="81"'),
                "incremento de subasta calculado desde el perfil")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            cdp.click('[data-cmd=close-auction]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=physical]"))'),
                "primera casa adjudicada")
            intermediate=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert intermediate["bank"]["houses"]==1
            assert intermediate["pending"]["kind"]=="AUCTION"
            assert len(intermediate["pending"]["building_orders"])==2
            cdp.click("[data-cmd=physical]")
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("#bid-form button:not(:disabled)"))'),
                "segunda subasta lista")
            cdp.fill('#bid-player',p1)
            cdp.fill('#bid-amount','70')
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.submit("#bid-form")
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["auctions"][0]["winning_amount"]==70,
                "segunda oferta verificada")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=close-auction]')
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "lectura NFC de la propiedad ganadora")
            cdp.eval("window.__testCardText="+json.dumps(title_one_payload))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=physical]"))'),
                "segunda casa adjudicada")
            awarded=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert awarded["bank"]["houses"]==0
            assert [next(p["level"] for p in awarded["properties"] if p["position"]==pos)
                    for pos in (1,3,6)]==[2,2,4]
            assert [p["balance"] for p in awarded["players"]]==[1470,1320]
            assert awarded["pending"] is None
            print("BUILDING_SHORTAGE_MULTIUNIT_AUCTION_BROWSER_NFC=PASS")

            # Una carta de cárcel se negocia como ejemplar único sin
            # crear un título adicional ni saltarse el consentimiento NFC.
            cdp.click('[data-cmd=physical]')
            fixture=db_connect(instance)
            try:
                fixture.execute("BEGIN IMMEDIATE")
                fixture.execute("""INSERT INTO game_held_jail_cards
                  (game_id,deck,card_id,player_id) VALUES (?,?,?,?)""",
                  (gid,"CHEST","CC-05",p1))
                fixture.execute("""UPDATE game_players SET held_jail_cards=held_jail_cards+1
                  WHERE id=?""",(p1,))
                fixture.commit()
            finally: fixture.close()
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval('Boolean(document.querySelector("[data-tab=properties]"))'),
                       "UI carta única en propiedades")
            cdp.eval(fake_reader)
            cdp.eval('window.confirm=()=>true')
            cdp.click('[data-tab=properties]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=trade-jail-card]"))'),
                "opción de negociar carta de cárcel")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=trade-jail-card][data-card-id="CC-05"]')
            cdp.submit_trade(p2,50)
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Tarjeta de Nueva persona 2")'),
                "NFC comprador de carta")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["held_cards"][0]["player_id"]==p2,
                "transferencia de ejemplar único")
            held=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert len(held["held_cards"])==1
            assert [p["held_jail_cards"] for p in held["players"]]==[0,1]
            assert [p["balance"] for p in held["players"]]==[1520,1270]
            print("NFC_JAIL_CARD_TRADE_SINGLE_COPY=PASS")
            cdp.click('[data-cmd=physical]')

            # Política opcional por edición: el DEMO principal sigue fijo.
            # El fixture cambia únicamente su snapshot de partida temporal.
            import hashlib
            fixture=db_connect(instance)
            try:
                fixture.execute("BEGIN IMMEDIATE")
                raw=fixture.execute("SELECT profile_json FROM games WHERE id=?",
                                    (gid,)).fetchone()["profile_json"]
                profile=json.loads(raw)
                profile["income_tax_policy"]="CHOICE_FIXED_OR_WORTH"
                raw=json.dumps(profile,sort_keys=True,separators=(",",":"),
                               ensure_ascii=False)
                digest=hashlib.sha256(raw.encode()).hexdigest()
                fixture.execute("""UPDATE games SET profile_json=?,profile_sha256=?,
                     turn_order=0,turn_state='AWAITING_ROLL',extra_roll=0,
                     consecutive_doubles=0 WHERE id=?""",(raw,digest,gid))
                fixture.execute("UPDATE game_players SET position=0 WHERE id=?",(p1,))
                fixture.commit()
            finally: fixture.close()
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval('Boolean(document.querySelector("#dice-form"))'),
                       "impuesto por política aislada")
            cdp.eval(fake_reader)
            cdp.fill('#die-a','1')
            cdp.fill('#die-b','3')
            cdp.submit('#dice-form')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=confirm-move]"))'),
                "casilla impuesto")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=confirm-move]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=choose-tax]"))'),
                "elección de impuesto por edición")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=choose-tax][data-choice=FIXED]')
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["players"][0]["balance"]==1320,
                "cargo de impuesto fijo correctamente autorizado")
            print("EDITION_SCOPED_TAX_CHOICE_BROWSER_NFC=PASS")

            # Rescate durante deuda: se registra el gasto como transacción
            # real y la deuda como fixture, no se modifica la BD principal.
            from monopoly_nfc.engine import _game,_event,_transfer
            fixture=db_connect(instance)
            try:
                fixture.execute("BEGIN IMMEDIATE")
                row=_game(fixture,gid)
                balance=fixture.execute("""SELECT balance FROM accounts WHERE
                    game_id=? AND player_id=?""",(gid,p1)).fetchone()["balance"]
                if balance:
                    ev=_event(fixture,row,"BROWSER_AUDIT_SPEND",p1,{"amount":balance})
                    _transfer(fixture,row,ev,p1,None,balance,
                              "browser-debt:"+ev,"browser-debt-spend")
                fixture.execute("""UPDATE game_properties SET level=0
                    WHERE game_id=? AND position IN (1,3)""",(gid,))
                occupied=fixture.execute("""SELECT SUM(CASE WHEN level<5
                    THEN level ELSE 0 END) AS houses,
                    SUM(level=5) AS hotels FROM game_properties
                    WHERE game_id=?""",(gid,)).fetchone()
                fixture.execute("""UPDATE games SET houses_bank=?,hotels_bank=?,
                    pending_json=?,turn_state='BLOCKED' WHERE id=?""",(
                    32-occupied["houses"],12-occupied["hotels"],
                    json.dumps({"kind":"DEBT","debt_id":"browser-debt-200"}),gid))
                fixture.execute("""INSERT INTO debts
                    (id,game_id,debtor_id,creditor_id,amount,cause,status,created_at)
                    VALUES (?,?,?,NULL,200,'audit:browser','OPEN',
                    '2026-11-08T00:00:00Z')""",("browser-debt-200",gid,p1))
                fixture.commit()
            finally:
                fixture.close()
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Deuda exigible")'),
                "deuda exigible restaurada")
            cdp.eval(fake_reader)
            cdp.eval('window.confirm=()=>true')
            cdp.click('[data-tab=properties]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=trade][data-pos=\\"3\\"]"))'),
                "venta privada de título para pagar impuesto")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=trade][data-pos="3"]')
            assert cdp.eval('document.querySelector("#trade-amount").min')=="1"
            cdp.submit_trade(p2,200)
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Tarjeta de Nueva persona 2")'),
                "compraventa de liquidez comprador NFC")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[1]["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:cdp.eval(
                'document.body.innerText.includes("Etiqueta del título:")'),
                "título vendido para resolver deuda")
            cdp.eval("window.__testCardText="+json.dumps(title_card["payload"]))
            assert cdp.eval("window.__emitNfc(window.__testCardText)")
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["players"][0]["balance"]==200,
                "venta aprobada y abonada al deudor")
            after_deal=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert after_deal["pending"]["kind"]=="DEBT"
            assert next(x["owner_id"] for x in after_deal["properties"]
                        if x["position"]==3)==p2
            cdp.click('[data-cmd=physical]')
            cdp.click('[data-tab=game]')
            eventually(lambda:cdp.eval(
                'Boolean(document.querySelector("[data-cmd=pay-debt]:not(:disabled)"))'),
                "pago de deuda con fondos de la venta")
            cdp.eval("window.__testCardText="+json.dumps(physical_cards[0]["payload"]))
            cdp.click('[data-cmd=pay-debt]')
            eventually(lambda:requests.get(url+"/api/v1/games/current",timeout=3)
                .json()["game"]["debts"]==[],
                "deuda pagada y jugador todavía activo")
            paid=requests.get(url+"/api/v1/games/current",timeout=3).json()["game"]
            assert paid["players"][0]["status"]=="ACTIVE"
            assert paid["pending"] is None
            print("NFC_DEBT_RESCUE_PRIVATE_TITLE_SALE=PASS")

            # La conexión no debe figurar como verde cuando se pierde la red
            # aunque persista el token CSRF de una sesión anterior.
            cdp.eval('window.__savedFetch=window.fetch;window.fetch=()=>Promise.reject(new Error("offline"))')
            cdp.click('[data-cmd=pause]')
            eventually(lambda:cdp.eval(
                '!document.querySelector("#connection").classList.contains("online")'
                ' && document.querySelector("#notice").innerText.includes("No hay comunicación")'),
                "indicador de conexión apagado ante error de red")
            cdp.eval('window.fetch=window.__savedFetch')
            cdp.send("Page.reload",{"ignoreCache":True})
            eventually(lambda:cdp.eval(
                'document.querySelector("#connection").classList.contains("online")'),
                "estado de conexión restaurado solo tras comunicación válida")
            print("NO_FALSE_ONLINE_AFTER_NETWORK_FAILURE=PASS")
            if cdp.exceptions:
                raise AssertionError("Excepciones JS de Chrome: "+repr(cdp.exceptions))
            print("CHROME_JAVASCRIPT_EXCEPTIONS=0")
        finally:
            if cdp is not None:
                # Chromium debe cerrar sus procesos y vaciar el perfil antes
                # de que TemporaryDirectory intente eliminarlo.
                try:
                    cdp.send("Browser.close")
                    if browser is not None:browser.wait(timeout=4)
                except Exception:pass
                try:cdp.close()
                except Exception:pass
            for child in (browser,server):
                if child is not None and child.poll() is None:
                    child.terminate()
                    try:child.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=4)


if __name__=="__main__":
    run()
