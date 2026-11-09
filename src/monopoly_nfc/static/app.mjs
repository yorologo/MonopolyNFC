// Interfaz Android sin framework, CDN ni estado económico en el navegador.
// El servidor decide importes, turnos, titulares e idempotencia.
const $ = (selector) => document.querySelector(selector);
const app = $("#app");
const notice = $("#notice");
const nav = $("#bottom-nav");
const icons = ["🚗","🎩","🐈","🚢","🐕","🧵","👢","🚂","🦆","🦖","🐎","🛞"];
const html = (value) => String(value ?? "").replace(/[&<>"']/g, ch => ({
  "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;",
})[ch]);
const money = (n) => "$" + Number(n || 0).toLocaleString("es-MX");
const choice = (options, selected) => options.map(([value,label]) =>
  '<option value="' + html(value) + '"' + (value === selected ? " selected" : "") +
  '>' + html(label) + "</option>").join("");
const server = {
  csrf:null, admin:false, adminConfigured:false, game:null,
  editions:[], playerCards:[], propertyCatalog:[], tab:"game", busy:false,
  connected:false,
};
let reserved = null;
try { reserved=JSON.parse(sessionStorage.getItem("monopolynfc.nfc.pending")||"null"); }
catch {reserved=null;}
let nfcKind = reserved?.kind || "PROPERTY";
let selectedPropertyPosition = Number.isInteger(reserved?.position)?reserved.position:null;
let nfcWriteController = null;
let scannedPlayerToken = null;
let themePreference = "system";
try {themePreference=localStorage.getItem("monopolynfc.theme")||"system";} catch {}
function applyTheme() {
  const systemDark=window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme=themePreference==="system"
    ? (systemDark?"dark":"light") : themePreference;
}
applyTheme();
window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change",applyTheme);
let readerSession = null;
let focusedPropertyPosition = null;
let focusedPlayerId = null;
let pendingTrade = null;
let pendingRecovery = null;
let propertyFilter = "ALL";
const dicePips = ["", "⚀", "⚁", "⚂", "⚃", "⚄", "⚅"];

function tell(message, error=false) {
  notice.textContent = message;
  notice.className = "notice" + (error ? " error" : "");
}
function clearNotice() {
  notice.className = "notice hidden";
  notice.textContent = "";
}
function setConnected(value) {
  server.connected=value;
  $("#connection").classList.toggle("online",value);
}
async function api(url, { method="GET", body=null, key=null }={}) {
  const headers = { Accept:"application/json" };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRF-Token"] = server.csrf;
    headers["Idempotency-Key"] = key || crypto.randomUUID();
  }
  let response;
  try {
    response = await fetch(url, {
      method, credentials:"same-origin", cache:"no-store",
      headers, body: body === null ? null : JSON.stringify(body),
    });
    setConnected(true);
  } catch {
    setConnected(false);
    throw new Error("No hay comunicación con la banca local. Consulta el último estado antes de reintentar.");
  }
  let result;
  try { result=await response.json(); } catch {
    throw new Error("El servidor no devolvió una respuesta JSON válida.");
  }
  if (!response.ok) {
    if(result.code==="ADMIN_AUTH_REQUIRED")server.admin=false;
    throw new Error(result.message_es || "Error " + response.status);
  }
  return result;
}
function setBusy(value) {
  server.busy = value;
  document.querySelectorAll("button").forEach(button => {
    if (value) {
      // Recordar solo controles habilitados antes de la solicitud.
      // No desbloquear los que siguen deshabilitados por reglas del juego.
      if (!button.disabled) button.dataset.pendingDisabled = "true";
      button.disabled = true;
    } else if (button.dataset.pendingDisabled === "true") {
      button.disabled = false;
      delete button.dataset.pendingDisabled;
    }
  });
}
async function mutate(url, data, callback) {
  if (server.busy) return;
  // La clave se genera una vez; el servidor guarda el recibo por intento.
  const key = crypto.randomUUID();
  setBusy(true);
  try {
    const result = await api(url,{method:"POST",body:data,key});
    clearNotice();
    if (callback) callback(result);
    render();
    return true;
  } catch(error) {
    tell(error.message,true);
    await refreshGame(false);
    return false;
  } finally {
    setBusy(false);
    render();
  }
}
let pendingAuthorization = null;
async function commitAction(action,data,expectedVersion) {
  const g=server.game;
  if (!g) return false;
  return await mutate("/api/v1/games/"+encodeURIComponent(g.id)+"/actions",
    {action,data,expected_version:expectedVersion}, result => {
      server.game=result.game;
      if(action==="REVERSE_OPERATION")server.tab="game";
      if (result.game.pending?.kind==="BUILDING_SHORTAGE" ||
          (result.game.pending?.kind==="AUCTION" &&
           result.game.pending.auction_mode==="BUILDING")) {
        server.tab="game";
      }
      if (result.game.status === "ABANDONED" || result.game.status === "FINISHED") {
        server.tab="game";
      }
    });
}
function cardActor(g,action,data) {
  const currentId=g.players.find(p=>p.turn_order===g.turn_order)?.id;
  if (["CONFIRM_MOVE","BUY","JAIL_PAY","JAIL_CARD","JAIL_ROLL",
       "CHOOSE_CARD","RENT_DICE","CHOOSE_TAX"].includes(action)) return currentId;
  if(["BID","CLAIM_RENT","BANKRUPTCY","BUILDING_REQUEST",
      "WITHDRAW_BUILDING_REQUEST"].includes(action)) return data.player_id;
  if(action==="RESOLVE_BUILDING_SHORTAGE" && g.pending?.kind==="BUILDING_SHORTAGE") {
    const requests=g.pending.building_orders??Object.entries(g.pending.requests||{})
      .map(([player_id,position])=>({player_id,position}));
    const stock=g.pending.stock??(g.pending.building_kind==="HOTEL"?g.bank.hotels:g.bank.houses);
    return requests.length<=stock ? requests[0]?.player_id : null;
  }
  if(action==="PAY_DEBT")return g.debts.find(d=>d.id===data.debt_id)?.debtor_id;
  if(action==="TRANSFER_JAIL_CARD")
    return g.held_cards?.find(c=>c.card_id===data.card_id)?.player_id;
  if(action==="CONTINUE_CARD"){
    const id=g.pending?.queue?.[0]?.payer;
    return g.players.find(p=>p.id===id && p.status==="ACTIVE")?.id??null;
  }
  if(action==="CLOSE_AUCTION") {
    const auction=g.auctions.find(a=>a.id===g.pending?.auction_id);
    const bidder=g.players.find(p=>p.id===auction?.winning_player_id);
    return bidder && bidder.status==="ACTIVE" && bidder.balance>=auction.winning_amount
      ? bidder.id : null;
  }
  if(["BUY_BUILDING","SELL_BUILDING","LIQUIDATE_GROUP","MORTGAGE",
      "UNMORTGAGE","TRADE"].includes(action)) {
    return g.properties.find(p=>p.position===data.position)?.owner_id;
  }
  return null;
}
function actionProperty(g,action,data,actor) {
  if(action==="BUY" || (action==="CLOSE_AUCTION" && actor)) {
    const pos=g.pending?.building_requests?.[actor]??g.pending?.position;
    return g.properties.find(p=>p.position===pos);
  }
  if(action==="RESOLVE_BUILDING_SHORTAGE" && actor) {
    const orders=g.pending?.building_orders;
    return g.properties.find(p=>p.position===(orders?.[0]?.position??
      g.pending?.requests?.[actor]));
  }
  if(["BUILDING_REQUEST","WITHDRAW_BUILDING_REQUEST"].includes(action)) {
    return g.properties.find(p=>p.position===data.position);
  }
  if(action==="CLAIM_RENT") {
    const claim=g.claims.find(c=>c.id===data.claim_id);
    return g.properties.find(p=>p.position===claim?.property_position);
  }
  if(["BUY_BUILDING","SELL_BUILDING","LIQUIDATE_GROUP","MORTGAGE",
      "UNMORTGAGE","TRADE"].includes(action)) {
    return g.properties.find(p=>p.position===data.position);
  }
  return null;
}
function requiredScans(g,action,data) {
  if(!g.require_player_cards)return [];
  const actor=cardActor(g,action,data);
  const scans=[];
  if(action==="REVERSE_OPERATION") {
    const recovery=g.recovery;
    if(!recovery?.eligible||recovery.id!==data.recovery_id)
      throw new Error("La corrección cambió; revisa otra vez el historial.");
    for(const id of recovery.player_ids)
      addParticipant(id,"Tarjeta de "+playerName(g,id),"player_nfc_tokens",id);
    for(const pos of recovery.property_positions) {
      const prop=g.properties.find(p=>p.position===pos);
      if(prop?.property_tag_id)scans.push({field:"property_nfc_tokens",index:String(pos),
        kind:"PROPERTY",tagId:prop.property_tag_id,label:"Etiqueta del título: "+prop.name});
    }
    return scans;
  }
  if(actor) {
    const participant=g.players.find(p=>p.id===actor);
    if(!participant?.card_id)throw new Error("El participante no tiene tarjeta NFC asignada.");
    scans.push({field:"nfc_token",kind:"PLAYER",tagId:participant.card_id,
      label:"Tarjeta de "+participant.name});
  }
  if(action==="PAY_DEBT") {
    const debt=g.debts.find(d=>d.id===data.debt_id);
    if(debt?.creditor_id)addParticipant(debt.creditor_id,
      "Tarjeta de "+playerName(g,debt.creditor_id)+" (acreedor)",
      "creditor_nfc_token");
  }
  if(["TRADE","TRANSFER_JAIL_CARD"].includes(action)) {
    const buyer=g.players.find(p=>p.id===data.buyer_id);
    if(!buyer?.card_id)throw new Error("El comprador no tiene tarjeta NFC asignada.");
    scans.push({field:"buyer_nfc_token",kind:"PLAYER",tagId:buyer.card_id,
      label:"Tarjeta de "+buyer.name+" (comprador)"});
  }
  function addParticipant(id,label,field,index=null) {
    const participant=g.players.find(p=>p.id===id);
    if(!participant?.card_id)throw new Error("Falta tarjeta NFC del participante "+label+".");
    scans.push({field,index,kind:"PLAYER",tagId:participant.card_id,label});
  }
  if(action==="CLAIM_RENT") {
    const claim=g.claims.find(c=>c.id===data.claim_id);
    if(claim)addParticipant(claim.debtor_id,
      "Tarjeta de "+playerName(g,claim.debtor_id)+" (pago de renta)",
      "debtor_nfc_token");
  }
  // El cobro multiparte se procesa un pago por acción; cada tarjeta se
  // solicita cuando corresponda, no todos los tokens por adelantado.
  if(action==="BANKRUPTCY") {
    const debt=g.debts.find(d=>d.id===g.pending?.debt_id);
    const titles=g.properties.filter(p=>p.owner_id===data.player_id);
    if(debt?.creditor_id) {
      addParticipant(debt.creditor_id,
        "Tarjeta de "+playerName(g,debt.creditor_id)+" (acreedor)",
        "creditor_nfc_token");
    }
    const creditors=[...new Set(g.debts.filter(d=>d.debtor_id===data.player_id)
      .map(d=>d.creditor_id))];
    if(creditors.length>1) {
      creditors.filter(id=>id && id!==debt?.creditor_id).forEach(id=>
        addParticipant(id,"Tarjeta de "+playerName(g,id)+" (otro acreedor)",
                       "creditor_nfc_tokens",id));
    }
    titles.filter(p=>p.property_tag_id).forEach(p=>
      scans.push({field:"property_nfc_tokens",index:String(p.position),
        kind:"PROPERTY",tagId:p.property_tag_id,
        label:"Etiqueta del título "+p.name}));
  }
  if(action==="LIQUIDATE_GROUP") {
    const selected=g.properties.find(p=>p.position===data.position);
    if(selected?.type==="STREET") {
      g.properties.filter(p=>p.type==="STREET" && p.group===selected.group &&
        p.position!==selected.position && p.property_tag_id).forEach(p=>
          scans.push({field:"property_nfc_tokens",index:String(p.position),
            kind:"PROPERTY",tagId:p.property_tag_id,
            label:"Etiqueta del título "+p.name}));
    }
  }
  const property=actionProperty(g,action,data,actor);
  if(property?.property_tag_id) {
    scans.push({field:"nfc_property_token",kind:"PROPERTY",
      tagId:property.property_tag_id,
      label:"Etiqueta del título: "+property.name});
  }
  return scans;
}
function authorizationPanel() {
  const pending=pendingAuthorization;
  if(!pending || pending.next>=pending.scans.length)return "";
  const scan=pending.scans[pending.next];
  return '<section class="card warn" aria-label="Autorización NFC pendiente">'+
    '<h2>Autorizar '+html(pending.action==="REVERSE_OPERATION"?"corrección":pending.action)+'</h2>'+
    '<p><strong>Paso '+(pending.next+1)+' de '+pending.scans.length+': '+
    html(scan.label)+'</strong></p>'+
    '<p>Acerca esa tarjeta al teléfono. Después, acerca la siguiente cuando aparezca. '+
    'El lector permanece activo durante toda la autorización.</p>'+
    '<p class="small muted">No se moverá dinero hasta verificar todas las tarjetas. '+
    'Si se detiene la lectura o acercas otra etiqueta, conserva esta operación y reintenta.</p>'+
    '<div class="button-row"><button class="secondary" data-cmd="auth-next">'+
    (readerSession?'Reiniciar lector NFC':'Reanudar lectura NFC')+'</button>'+
    '<button class="secondary" data-cmd="auth-cancel">Cancelar operación</button></div></section>';
}
function scanNextAuthorization() {
  const pending=pendingAuthorization;
  if(!pending || pending.next>=pending.scans.length)return;
  useNfc(async (text,session)=>{
    const scan=pending.scans[pending.next];
    if(pendingAuthorization!==pending || readerSession!==session || !scan)return;
    try {
      // Resolución del servidor por cada lectura y autorización definitiva
      // dentro de la transacción: escanear no significa aceptar un pago.
      const result=await api("/api/v1/nfc/resolve",{
        method:"POST",body:{payload:text},
      });
      if(pendingAuthorization!==pending || readerSession!==session)return;
      if(result.kind!==scan.kind || result.tag_id!==scan.tagId)
        throw new Error("Etiqueta incorrecta. Se espera "+scan.label+
          ". Acércala sin volver a iniciar el lector.");
      if(scan.index!==null && scan.index!==undefined) {
        const bag=pending.data[scan.field]||{};
        pending.data[scan.field]={...bag,[scan.index]:text};
      } else pending.data[scan.field]=text;
      pending.next++;
      if(pending.next===pending.scans.length) {
        stopNfc();
        pendingAuthorization=null;
        await commitAction(pending.action,pending.data,pending.expectedVersion);
      } else {
        render();
        tell("Verificada. Acerca ahora "+pending.scans[pending.next].label+
          " sin volver a pulsar ningún botón.");
      }
    } catch(error) {
      if(pendingAuthorization===pending && readerSession===session)
        tell(error.message,true);
    }
  },{continuous:true});
  render();
  tell("Acerca "+pending.scans[pending.next].label+
    ". El escáner seguirá activo para todas las tarjetas de esta operación.");
}
async function run(action,data={}) {
  const g=server.game;
  if (!g) return false;
  const scans=requiredScans(g,action,data);
  if(!scans.length)return await commitAction(action,data,g.state_version);
  pendingAuthorization={
    action,data:{...data},expectedVersion:g.state_version,
    scans,next:0,
  };
  scanNextAuthorization();
  return false;
}
async function refreshGame(draw=true) {
  try {
    const data = await api("/api/v1/games/current");
    server.game=data.game;
    if (draw) render();
  } catch(error) {
    tell(error.message,true);
  }
}
function playerName(g,id) {
  if (id === null || id === undefined) return "Banco";
  const p=g.players.find(x=>x.id===id);
  return p ? p.icon+" "+p.name : "Desconocido";
}
function current(g) {
  return g.players.find(p=>p.turn_order===g.turn_order&&p.status==="ACTIVE") ||
         g.players.find(p=>p.status==="ACTIVE");
}
function tagLine(g) {
  return '<span class="pill warn">DEMO · No verificado para la caja física</span>';
}
function top(g) {
  if (g.status === "ACTIVE" || g.status === "PAUSED") {
    return '<div class="section-heading game-meta-heading">'+
      '<span class="eyebrow">Partida · '+html(g.profile.id)+'</span>'+
      '<div class="row game-meta-pills">'+
        '<span class="pill neutral">Turno '+html(g.turn_number)+'</span>'+
        '<span class="pill neutral">v'+html(g.state_version)+'</span>'+
      '</div></div>';
  }
  return '<div class="eyebrow">Partida local · '+html(g.profile.id)+'</div>'+
    '<h1>Tu mesa, tu banca.</h1>'+
    '<p class="muted small">Juego físico asistido · Turno '+html(g.turn_number)+
    ' · Versión de estado '+html(g.state_version)+'</p>';
}
function playerStrip(g) {
  if (!g.players || g.players.length < 2) return "";
  return '<div class="players-carousel" aria-label="Resumen rápido de participantes">'+
    g.players.map(p =>
      '<div class="player-chip'+(g.status==="ACTIVE" && p.turn_order===g.turn_order ? " active" : "")+'">'+
        '<span class="player-chip-icon">'+html(p.icon)+'</span>'+
        '<div class="player-chip-info">'+
          '<span class="player-chip-name">'+html(p.name)+'</span>'+
          '<span class="player-chip-money">'+money(p.balance)+'</span>'+
        '</div>'+
      '</div>'
    ).join("")+
  '</div>';
}
function players(g) {
  return '<div class="list">'+g.players.map(p=>
    '<div class="player '+(g.status==="ACTIVE" && p.turn_order===g.turn_order?"active":"")+'">'+
      '<div class="player-info"><div class="player-icon">'+html(p.icon)+'</div>'+
      '<div><div class="player-name">'+html(p.name)+'</div>'+
      '<div class="player-meta">'+(p.status==="BANKRUPT"?"Eliminado":p.in_jail?"En cárcel":
      "Casilla "+p.position)+(p.card_id?" · 💳 Tarjeta NFC de esta partida":"")+'</div></div></div>'+
      '<div class="player-money">'+money(p.balance)+'</div></div>'
  ).join("")+'</div>';
}
function syncDiceUI() {
  const selA = $("#die-a");
  const selB = $("#die-b");
  if (!selA || !selB) return;
  const valA = Number(selA.value) || 1;
  const valB = Number(selB.value) || 1;
  const total = valA + valB;
  const isDoubles = valA === valB;

  document.querySelectorAll(".dice-touch-btn").forEach(btn => {
    const isA = btn.dataset.die === "a";
    const val = Number(btn.dataset.val);
    btn.classList.toggle("selected", (isA ? valA : valB) === val);
  });

  const totalEl = $("#dice-total-display");
  if (totalEl) {
    totalEl.className = "dice-total-pill" + (isDoubles ? " doubles" : "");
    totalEl.innerHTML = '<span>🎲 '+dicePips[valA]+' '+valA+' + '+dicePips[valB]+' '+valB+' = <strong>'+total+'</strong></span>'+
      (isDoubles ? ' <span class="pill warn">¡DOBLES! ⚡</span>' : '');
  }
}
function fieldsDice(label="Dados físicos",dice=[]) {
  const options=[1,2,3,4,5,6].map(i=>[String(i),String(i)]);
  const valA = Number(dice[0]) || 1;
  const valB = Number(dice[1]) || 1;
  const total = valA + valB;
  const isDoubles = valA === valB;

  const btnGroup = (die, currentVal) => [1,2,3,4,5,6].map(i =>
    '<button type="button" class="dice-touch-btn'+(i === currentVal ? " selected" : "")+'" data-die="'+die+'" data-val="'+i+'" aria-label="Dado '+die.toUpperCase()+': '+i+'">'+
    dicePips[i]+'<span class="die-num">'+i+'</span></button>'
  ).join("");

  return '<form id="dice-form"><strong>'+html(label)+'</strong>'+
    '<div class="dice-keypad-container">'+
      '<div id="dice-total-display" class="dice-total-pill'+(isDoubles ? " doubles" : "")+'">'+
        '<span>🎲 '+dicePips[valA]+' '+valA+' + '+dicePips[valB]+' '+valB+' = <strong>'+total+'</strong></span>'+
        (isDoubles ? ' <span class="pill warn">¡DOBLES! ⚡</span>' : '')+
      '</div>'+
      '<div class="dice-keypad-row">'+
        '<div class="dice-keypad-label"><span>Dado 1</span></div>'+
        '<div class="dice-button-group">'+btnGroup("a", valA)+'</div>'+
      '</div>'+
      '<div class="dice-keypad-row">'+
        '<div class="dice-keypad-label"><span>Dado 2</span></div>'+
        '<div class="dice-button-group">'+btnGroup("b", valB)+'</div>'+
      '</div>'+
    '</div>'+
    '<div class="field-row hidden">'+
      '<div><label for="die-a">Dado 1</label>'+
      '<select name="die_a" id="die-a">'+choice(options,String(valA))+'</select></div>'+
      '<div><label for="die-b">Dado 2</label>'+
      '<select name="die_b" id="die-b">'+choice(options,String(valB))+'</select></div>'+
    '</div>'+
    '<button class="primary full" type="submit">Registrar tirada</button></form>';
}
function pendingPanel(g) {
  const p=g.pending;
  const me=current(g);
  if (!p) {
    if (g.turn_state==="AWAITING_ROLL") {
      return '<div class="action-box">'+
        '<h2>'+(me?.in_jail?"Decisión de cárcel":"Turno de "+html(me?.name))+'</h2>'+
        '<p class="muted small">Los dados son físicos: registra únicamente el resultado real.</p>'+
        (me?.in_jail ?
          '<div class="button-row"><button class="secondary" data-cmd="jail-pay">Pagar multa</button>'+
          '<button class="secondary" data-cmd="jail-card">Usar carta libre</button></div>'+
          fieldsDice("Intentar dobles para salir") :
          fieldsDice())+'</div>';
    }
    if (g.turn_state==="READY_END") {
      return '<div class="action-box"><h2>Casilla resuelta</h2>'+
        '<p class="muted">No hay obligaciones bloqueantes de este aterrizaje.</p>'+
        '<button class="primary full" data-cmd="end-turn">'+
        (g.extra_roll?"Continuar con otra tirada (dobles)":"Terminar turno y continuar")+
        '</button></div>';
    }
    return '<div class="action-box"><p>En espera de tu siguiente acción.</p></div>';
  }
  if(p.kind==="MOVE_CONFIRM") {
    return '<div class="action-box"><h2>Confirma el movimiento físico</h2>'+
      '<p>Mueve la ficha de <strong>'+html(p.origin)+'</strong> a <strong>'+
      html(p.destination)+'</strong> y comprueba que coincide con el tablero.</p>'+
      (p.salary?'<p class="pill">SALIDA: se abonará al confirmar</p>':"")+
      (p.roll?'<p class="small">Dados registrados: '+p.roll.dice.join(' + ')+'.</p>':'')+
      '<button class="primary full" data-cmd="confirm-move">Ya moví la ficha</button>'+
      (p.roll?'<details id="roll-correction"><summary>Corregir dados antes de mover</summary>'+
        '<p class="small muted">Reemplaza la tirada si la capturaste mal. El dinero y la posición cambian al confirmar el movimiento.</p>'+
        fieldsDice('Resultado correcto de los dados físicos',p.roll.dice)+'</details>':'')+'</div>';
  }
  if(p.kind==="PURCHASE_DECISION") {
    const item=g.properties.find(x=>x.position===p.position);
    return '<div class="action-box"><h2>'+html(item?.name)+'</h2>'+
      '<p>Propiedad disponible · precio '+money(item?.price)+'. Si no compras, se subasta.</p>'+
      '<div class="button-row"><button class="primary" data-cmd="buy">Comprar</button>'+
      '<button class="secondary" data-cmd="open-auction">Subastar</button></div></div>';
  }
  if(p.kind==="AUCTION") {
    const auction=g.auctions.find(x=>x.id===p.auction_id);
    const highest=auction?.winning_player_id;
    const building=p.auction_mode==="BUILDING";
    const bidders=g.players.filter(x=>x.status==="ACTIVE"&&
      (!building||Object.prototype.hasOwnProperty.call(p.building_requests,x.id)));
    const minimumBid=Math.max(g.profile.auction_start,
      (auction?.winning_amount||0)+g.profile.auction_step);
    return '<div class="action-box"><h2>'+(building?
      'Subasta de '+(p.building_kind==="HOTEL"?"hotel":"casa")+' por escasez':
      'Subasta · casilla '+html(p.position))+'</h2>'+
      '<p>Puja líder: <strong>'+money(auction?.winning_amount)+'</strong> · '+
      html(highest?playerName(g,highest):"Sin ofertas")+'</p>'+
      '<form id="bid-form"><label for="bid-player">Postor</label>'+
      '<select id="bid-player" name="player_id">'+choice(bidders
          .map(x=>[x.id,x.icon+" "+x.name+(building?
          " · "+g.properties.find(prop=>prop.position===p.building_requests[x.id])?.name:"")]))+'</select>'+
      '<label for="bid-amount">Importe de oferta</label>'+
      '<input id="bid-amount" name="amount" type="number" min="'+minimumBid+
      '" step="1" required value="'+minimumBid+'">'+
      '<button class="primary full" type="submit">Registrar oferta</button></form>'+
      '<div class="button-row"><button class="secondary" data-cmd="close-auction">Cerrar y liquidar</button></div></div>';
  }
  if(p.kind==="TAX_CHOICE") {
    return '<div class="action-box"><h2>Impuesto sobre la renta</h2>'+
      '<p>Esta edición permite elegir antes de calcular el patrimonio. '+
      'La decisión no puede revertirse.</p>'+
      '<div class="button-row"><button class="primary" data-cmd="choose-tax" '+
      'data-choice="FIXED">Pagar impuesto fijo</button>'+
      '<button class="secondary" data-cmd="choose-tax" data-choice="PERCENT">'+
      'Pagar 10% del patrimonio</button></div></div>';
  }
  if(p.kind==="CARD_QUEUE") {
    const item=p.queue?.[0];
    const payer=g.players.find(x=>x.id===item?.payer);
    const creditor=g.players.find(x=>x.id===item?.receiver);
    const skipped=payer?.status!=="ACTIVE"||creditor?.status!=="ACTIVE";
    return '<div class="action-box"><h2>Siguiente pago de carta</h2>'+
      (skipped?'<p>Este pago no se realizará porque un participante está eliminado. Se registrará la omisión sin mover dinero.</p>':
      '<p>'+html(payer?.name||"Jugador eliminado")+' debe entregar '+
      money(item?.amount)+' a '+html(creditor?.name||"Jugador eliminado")+
      '. Se procesa un pago por vez; una deuda debe resolverse antes de continuar.</p>')+
      '<p class="small muted">Restan '+p.queue.length+' pagos por procesar (orden DEMO, no reglamento oficial).</p>'+
      '<button class="primary full" data-cmd="continue-card">'+
      (skipped?'Registrar pago omitido':'Continuar con el siguiente pago')+'</button></div>';
  }
  if(p.kind==="CARD_SELECT") {
    const cards=g.cards?.[p.deck]||[];
    return '<div class="action-box"><h2>Selecciona la carta física</h2>'+
      '<p class="muted small">Mazo '+html(p.deck)+
      '. Selecciona solo la carta que realmente robaste. Las descripciones son DEMO.</p>'+
      '<div class="list">'+cards.map(c=>
      '<button class="secondary" data-cmd="choose-card" data-card-id="'+html(c.id)+
      '">'+html(c.id)+' · '+html(c.label)+'</button>').join("")+'</div></div>';
  }
  if(p.kind==="DEBT") {
    return '<div class="action-box"><h2>Deuda exigible</h2>'+
      '<p>Antes de continuar, puedes vender títulos, liquidar edificios, hipotecar propiedades y pagar la deuda. Si no tienes activos suficientes, declara quiebra. El servidor verificará la insolvencia.</p>'+
      debtList(g)+'</div>';
  }
  if(p.kind==="RENT_DICE") {
    return '<div class="action-box"><h2>Dados exclusivos para renta</h2>'+
      '<p class="muted">Esta tirada no mueve la ficha ni cuenta como doble del turno.</p>'+
      fieldsDice("Calcular servicio público")+'</div>';
  }
  if(p.kind==="BUILDING_SHORTAGE") {
    const requests=p.requests||{};
    const orders=p.building_orders??(p.request_order??Object.keys(requests))
      .map(id=>({player_id:id,position:requests[id]}));
    const stock=p.stock??(p.building_kind==="HOTEL"?g.bank.hotels:g.bank.houses);
    const contested=orders.length>stock;
    const contenderOptions=[];
    for(const player of g.players.filter(x=>x.status==="ACTIVE")) {
      const projected=g.properties.map(x=>({...x}));
      const mine=orders.filter(x=>x.player_id===player.id);
      for(const request of mine){
        const title=projected.find(x=>x.position===request.position);
        if(title)title.level++;
      }
      if(mine.length>=stock)continue;
      for(const prop of projected.filter(x=>x.type==="STREET"&&
          x.owner_id===player.id&&x.level<5&&!x.mortgaged&&
          player.balance>=(mine.length+1)*g.profile.auction_start)) {
        const group=projected.filter(x=>x.type==="STREET"&&x.group===prop.group);
        const levels=group.map(x=>x.level+(x.position===prop.position?1:0));
        if(!group.every(x=>x.owner_id===player.id&&!x.mortgaged) ||
           Math.max(...levels)-Math.min(...levels)>1)continue;
        if((prop.level===4?"HOTEL":"HOUSE")!==p.building_kind)continue;
        if(prop.level===4&&group.some(x=>x.level<4))continue;
        contenderOptions.push('<button class="secondary" data-cmd="building-request" '+
          'data-player="'+html(player.id)+'" data-pos="'+prop.position+'">'+
          html(player.name)+' · '+html(prop.name)+
          (mine.length?' · pieza adicional':'')+'</button>');
      }
    }
    return '<div class="action-box"><h2>Escasez de '+
      (p.building_kind==="HOTEL"?"hoteles":"casas")+'</h2>'+
      '<p>Disponibles: '+stock+' · Unidades solicitadas: '+orders.length+
      '. Registra cada pieza solicitada, incluso varias por un mismo jugador. '+
      'Sin exceso de demanda se aplica el precio fijo; si no puedes pagarlo, retira la solicitud.</p>'+
      '<p class="small muted">Solicitudes: '+
      orders.map((item,i)=>html(playerName(g,item.player_id))+' · '+
        html(g.properties.find(prop=>prop.position===item.position)?.name)+
        (orders.slice(i+1).some(other=>other.player_id===item.player_id)?"":
          ' <button class="secondary" data-cmd="withdraw-building-request" data-player="'+
          html(item.player_id)+'" data-pos="'+item.position+'">Retirar solicitud</button>')).join("; ")+
      '</p>'+(contenderOptions.length?'<div class="list">'+contenderOptions.join("")+
        '</div>':'<p class="small muted">No hay más construcciones elegibles que solicitar.</p>')+
      '<button class="primary full" data-cmd="resolve-building-shortage">'+
        (contested?'Abrir subasta por demanda superior al inventario':
         'Confirmar que no hay más solicitudes')+'</button></div>';
  }
  if(p.kind==="BANK_AUCTION_QUEUE") {
    return '<div class="action-box"><h2>Subastas obligatorias tras quiebra</h2>'+
      '<p>Quedan '+html(p.positions.length)+' títulos pendientes.</p>'+
      '<button class="primary" data-cmd="next-auction">Abrir siguiente subasta</button></div>';
  }
  return '<div class="action-box"><h2>Revisión necesaria</h2>'+
    '<p>La partida está bloqueada de forma segura: '+html(p.reason||p.kind)+'</p></div>';
}
function debtList(g) {
  if(!g.debts.length)return '<p>No hay deudas pendientes.</p>';
  return '<div class="list">'+g.debts.map(d=>
    '<div class="player debt"><div><strong>'+html(playerName(g,d.debtor_id))+'</strong>'+
    '<div class="small muted">Debe a '+html(playerName(g,d.creditor_id))+'</div></div>'+
    '<div><strong>'+money(d.amount)+'</strong><br>'+
    '<button class="secondary" data-cmd="pay-debt" data-id="'+html(d.id)+'">Pagar</button>'+
    '<button class="danger" data-cmd="bankruptcy" data-player="'+html(d.debtor_id)+
    '">Declarar quiebra</button></div></div>'
  ).join("")+'</div>';
}
function claims(g) {
  if(!g.claims.length)return "";
  return '<section class="card warn"><h2>Rentas reclamables</h2>'+
    '<p class="small muted">No bloquean turnos; expiran según el perfil.</p>'+
    '<div class="list">'+g.claims.map(c=>
      '<div class="player"><div><strong>'+money(c.amount)+'</strong>'+
      '<div class="small muted">'+html(playerName(g,c.creditor_id))+
      ' reclama a '+html(playerName(g,c.debtor_id))+'</div></div>'+
      '<button class="secondary" data-cmd="claim" data-id="'+html(c.id)+
      '" data-player="'+html(c.creditor_id)+'">Reclamar</button></div>'
    ).join("")+'</div></section>';
}
function pendingPhysical(g) {
  if(!g.physical_actions.length)return "";
  return '<section class="card warn"><h2>Acciones físicas pendientes</h2>'+
    '<p class="small muted">La base ya registró estos cambios; confirma las piezas antes de continuar.</p>'+
    g.physical_actions.map(p=>'<div class="player"><span>'+html(p.instruction)+'</span>'+
      '<button class="secondary" data-cmd="physical" data-id="'+html(p.id)+'">Ya lo hice</button></div>').join("")+
    '</section>';
}
function miniBoard(g) {
  return '<details><summary>Ver referencia de 40 casillas</summary><div class="mini-board">'+
    g.board.map(s=>{
      const pieces=g.players.filter(p=>p.position===s.position&&p.status==="ACTIVE")
        .map(p=>html(p.icon)).join("");
      return '<div class="space '+(pieces?"occupied":"")+'"><span class="space-num">'+
        s.position+'</span><span class="name">'+html(s.name)+'</span>'+
        '<div class="board-pieces">'+pieces+'</div></div>';
    }).join("")+'</div></details>';
}
function renderGame() {
  const g=server.game;
  if(!g) {
    return '<section class="hero">'+
      '<p class="eyebrow">Fase de desarrollo · Modo DEMO</p>'+
      '<h1>Tu Monopoly físico. Ahora con banca virtual.</h1>'+
      '<p>Gestiona dinero ficticio, compras, alquileres, turnos, cartas y propiedades desde tu teléfono. No necesitas internet ni cuentas online.</p>'+
      '<span class="pill warn">Los datos de este tablero no están verificados para tu caja</span>'+
      '</section>'+
      '<section class="card"><h2>Comenzar una demostración</h2>'+
      '<p class="muted">La edición tradicional incluida es de referencia. No contiene datos oficiales de tu tablero.</p>'+
      '<button class="primary full" data-cmd="new-game">Crear partida DEMO sin NFC</button>'+
      '<div class="button-row"><button class="secondary full" data-cmd="new-game-nfc"'+
      (server.playerCards.filter(c=>c.status==="ACTIVE").length<2?" disabled":"")+
      '>Crear partida con tarjetas NFC</button></div>'+
      '<p class="small muted">Las tarjetas son reutilizables entre partidas. '+
      'Para jugar con NFC prepara y verifica primero al menos dos tarjetas. '+
      'Cada participante escaneará una tarjeta y elegirá su ficha del tablero.</p></section>'+
      '<section class="card"><h2>¿Quieres usar NFC?</h2>'+
      '<p class="muted">El lector físico sigue sujeto a prueba con una etiqueta NDEF real.</p>'+
      '<button class="secondary full" data-cmd="settings">Preparar etiquetas y diagnosticar</button></section>';
  }
  if(g.status==="ABANDONED"||g.status==="FINISHED")return top(g)+
    '<section class="card mint"><h2>'+ (g.status==="FINISHED"?"Partida terminada":"Partida abandonada")+
    '</h2><p>'+(g.status==="FINISHED"?
      "Ganador: "+html(g.players.find(p=>p.status==="ACTIVE")?.name||"Sin jugador activo")+". ":"")+
      'El histórico conserva los cambios. Ya puedes empezar otra partida.</p>'+
    players(g)+'<button class="primary full" data-cmd="reset-game">Volver al inicio</button></section>';
  if(g.status==="REGISTERING") {
    const used=new Set(g.players.map(p=>p.icon));
    return top(g)+'<section class="card">'+tagLine(g)+
      '<h2>Registrar participantes</h2><p class="small muted">De 2 a 6 participantes nuevos por partida, '+
      'cada uno con una ficha distinta. Cada participante recibe $1,500 ficticios al registrarse. '+
      'Decidan quién comienza con una tirada física y regístrense en ese orden.</p>'+
      (g.require_player_cards?'<p class="pill">Tarjeta NFC obligatoria para cada participante</p>':
         '<p class="pill neutral">Demostración sin tarjetas obligatorias</p>')+
      players(g)+
      (g.players.length<6 ? '<form id="join-form" data-game-id="'+html(g.id)+
        '" data-player-count="'+g.players.length+'"><label for="new-name">Nombre del jugador</label>'+
        '<input id="new-name" name="name" maxlength="40" autocomplete="off" placeholder="Ej. Gato" required>'+
        '<label for="new-icon">Ficha física</label><select id="new-icon" name="icon">'+
        choice(icons.filter(i=>!used.has(i)).map(i=>[i,i]))+
        '</select><div class="button-row"><button class="secondary" type="button" data-cmd="scan-player">'+
        (g.require_player_cards?"Escanear tarjeta NFC para esta partida":"Vincular tarjeta NFC (opcional)")+
        '</button></div>'+
        (scannedPlayerToken?'<span class="pill">Tarjeta NFC leída para el participante actual</span>':"")+
        '<button class="primary full" type="submit"'+
        (g.require_player_cards&&!scannedPlayerToken?' disabled':'')+
        '>Registrar participante</button></form>':"")+
      '<div class="button-row"><button class="primary" data-cmd="start-game"'+
      (g.players.length<2?" disabled":"")+'>Comenzar partida</button>'+
      '<button class="danger" data-cmd="abandon">Cancelar preparación</button></div></section>';
  }
  const me=current(g);
  const inspected=g.players.find(p=>p.id===focusedPlayerId);
  const inspectedTitles=inspected?
    g.properties.filter(p=>p.owner_id===inspected.id):[];
  const owned=inspectedTitles.length;
  return top(g)+
    (inspected?'<section class="card mint"><h2>💳 Tarjeta J reconocida</h2>'+
      '<p><strong>'+html(inspected.icon+' '+inspected.name)+'</strong> · '+
      money(inspected.balance)+' · '+owned+' título(s)</p>'+
      '<p class="muted small">Consulta NFC: no se han efectuado pagos ni transferencias.</p>'+
      (owned?'<div class="list">'+inspectedTitles.map(title=>
        '<button class="secondary" data-cmd="show-property" data-pos="'+
        title.position+'">'+html(title.name)+' · casilla '+title.position+'</button>'
      ).join("")+'</div>':"")+
      '<button class="secondary" data-cmd="clear-nfc-focus">Cerrar consulta</button></section>':"")+
    '<section class="card mint">'+
    '<div class="section-heading"><h2>Turno actual</h2>'+tagLine(g)+'</div>'+
    '<div class="row"><div class="player-icon">'+html(me?.icon)+'</div>'+
    '<div><strong>'+html(me?.name||"Sin jugador activo")+'</strong>'+
    '<div class="muted small">Casilla '+html(me?.position)+
    (g.board.find(s=>s.position===me?.position)?' · '+html(g.board.find(s=>s.position===me?.position)?.name):'')+
    (me?.in_jail?" · En cárcel":"")+'</div></div></div>'+
    '<div class="balance">'+money(me?.balance)+
    '<span class="money-unit"> Monopoly</span></div>'+
    '<p class="small muted">Banco: <strong>'+html(g.bank.houses)+'</strong> casas · <strong>'+
    html(g.bank.hotels)+'</strong> hoteles.</p></section>'+
    playerStrip(g)+
    pendingPhysical(g)+
    '<section class="card">'+
    (g.status==="PAUSED" ?
      '<div class="action-box"><h2>Partida en pausa</h2>'+
      '<button class="primary full" data-cmd="resume">Reanudar</button></div>':
      pendingPanel(g))+'</section>'+
    claims(g)+
    '<section class="card"><div class="section-heading"><h2>Participantes</h2>'+
    '<span class="pill neutral">'+g.players.length+'/6</span></div>'+players(g)+
    miniBoard(g)+'</section>'+
    '<div class="button-row">'+
    '<button class="secondary full" data-cmd="nfc-inspect">📱 Consultar jugador J o título P con NFC</button>'+
    '</div><div class="button-row">'+
    (g.status==="PAUSED"?"":'<button class="secondary" data-cmd="pause">Pausar partida</button>')+
    '<button class="secondary" data-cmd="properties-tab">Gestionar títulos</button></div>';
}
function renderProperties() {
  const g=server.game;
  if(!g)return '<section class="card">Crea una partida para consultar títulos.</section>';
  const groups={STREET:"CALLE",RAILROAD:"ESTACIÓN",UTILITY:"SERVICIO"};
  const blocked = g.status!=="ACTIVE";
  const focused=Number.isInteger(focusedPropertyPosition)?
    g.properties.find(p=>p.position===focusedPropertyPosition):null;
  const filters = [
    ["ALL", "Todos ("+g.properties.length+")"],
    ["FOR_SALE", "En venta"],
    ["OWNED", "Compradas"],
    ["MORTGAGED", "Hipotecadas"],
    ["STREET", "Calles"],
    ["RAILROAD", "Estaciones"],
    ["UTILITY", "Servicios"],
  ];
  const filterBar = focused ? "" : '<div class="prop-filter-bar" role="group" aria-label="Filtrar títulos">'+
    filters.map(([val, label]) =>
      '<button type="button" class="prop-filter-chip'+(propertyFilter===val ? " active" : "")+'" data-prop-filter="'+val+'">'+
      html(label)+'</button>'
    ).join("")+'</div>';
  const listToRender = focused ? [focused] : g.properties.filter(p => {
    if (propertyFilter === "FOR_SALE") return p.owner_id === null;
    if (propertyFilter === "OWNED") return p.owner_id !== null;
    if (propertyFilter === "MORTGAGED") return p.mortgaged;
    if (propertyFilter === "STREET") return p.type === "STREET";
    if (propertyFilter === "RAILROAD") return p.type === "RAILROAD";
    if (propertyFilter === "UTILITY") return p.type === "UTILITY";
    return true;
  });
  const props=listToRender.map(p=>{
    const owner=playerName(g,p.owner_id);
    const owned=p.owner_id!==null;
    const group=p.type==="STREET"?g.properties.filter(x=>x.group===p.group):[p];
    const buildingsPresent=group.some(x=>x.level>0);
    const ownerCash=g.players.find(x=>x.id===p.owner_id)?.balance||0;
    const mayAct=owned&&!blocked && !g.physical_actions.length && (!g.pending||g.pending.kind==="DEBT");
    const canBuild=mayAct && !g.pending && p.type==="STREET" && p.level<5 &&
      group.every(x=>x.owner_id===p.owner_id&&!x.mortgaged) &&
      p.level===Math.min(...group.map(x=>x.level)) && ownerCash>=p.building_cost &&
      (p.level===4?g.bank.hotels>0:g.bank.houses>0);
    const canSell=mayAct && p.level>0 && p.level===Math.max(...group.map(x=>x.level)) &&
      (p.level!==5||g.bank.houses>=4);
    const liftCost=p.mortgage+Math.ceil(p.mortgage*g.profile.mortgage_interest_percent/100);
    return '<div class="property"><div class="property-left">'+
      '<div class="color-swatch" data-property-group="'+html(p.group||p.type)+'"></div>'+
      '<div><div class="name">'+html(p.position)+'. '+html(p.name)+'</div>'+
      '<div class="desc">'+html(groups[p.type]||p.type)+
      ' · '+money(p.price)+' · '+html(owner)+'</div>'+
      '<div class="desc">'+(p.level===5?"Hotel":p.level+" casas")+
      (p.mortgaged?" · Hipotecada":"")+'</div>'+
      (mayAct?'<div class="prop-actions">'+
       (canBuild?'<button class="secondary" data-cmd="buy-building" data-pos="'+p.position+'">Construir '+
          (p.level===4?'hotel':'casa')+' −'+money(p.building_cost)+'</button>':"")+
       (p.level>0?(canSell?'<button class="secondary" data-cmd="sell-building" data-pos="'+p.position+'">Vender '+
          (p.level===5?'hotel':'casa')+' +'+money(p.building_cost/2)+'</button>':"")+
          '<button class="secondary" data-cmd="liquidate-group" data-pos="'+p.position+'">Liquidar grupo</button>':"")+
       (!p.mortgaged?(!buildingsPresent?'<button class="secondary" data-cmd="mortgage" data-pos="'+p.position+'">Hipotecar +'+money(p.mortgage)+'</button>':""):
          (!g.pending&&ownerCash>=liftCost?'<button class="secondary" data-cmd="unmortgage" data-pos="'+p.position+'">Levantar hipoteca −'+money(liftCost)+'</button>':""))+
       (!buildingsPresent&&(!g.pending||(g.pending.kind==="DEBT" &&
          g.debts.some(d=>d.id===g.pending.debt_id&&d.debtor_id===p.owner_id)))?
          '<button class="secondary" data-cmd="trade" data-pos="'+p.position+'">'+
          (p.mortgaged?"Negociar título hipotecado":"Vender / negociar")+'</button>':"")+
       '</div>':"")+'</div></div></div>';
  }).join("");
  return '<div class="eyebrow">Banca virtual · 28 títulos</div><h1>Propiedades</h1>'+
    '<p class="muted">Las operaciones se calculan en el servidor, conservando el inventario de 32 casas y 12 hoteles.</p>'+
    '<button class="secondary full" data-cmd="nfc-inspect">📱 Acercar etiqueta P para localizar su título</button>'+
    (focused?'<section class="card mint"><h2>🏠 Ficha del título: '+
      html(focused.name)+'</h2><p>Casilla '+focused.position+' · Titular: '+
      html(playerName(g,focused.owner_id))+' · '+(focused.mortgaged?'Hipotecada':
      focused.level===5?'Hotel':focused.level+' casas')+'</p>'+
      '<p class="muted small">La consulta NFC no modifica dinero ni títulos. '+
      'Selecciona una acción de la ficha para operar.</p>'+
      '<button class="secondary full" data-cmd="clear-nfc-focus">Ver los 28 títulos</button></section>':"")+
    pendingPhysical(g)+
    (g.debts.length?'<div class="card warn"><h2>Deudas pendientes</h2>'+debtList(g)+'</div>':"")+
    (g.held_cards?.length?'<section class="card"><h2>Cartas de cárcel retenidas</h2>'+
      '<p class="muted small">Una copia física de cada mazo puede negociarse '+
      'sin duplicarla; ambas partes deben aceptar.</p><div class="list">'+
      g.held_cards.map(c=>'<div class="property"><div><strong>'+
        html(c.card_id)+'</strong> · '+html(c.deck)+' · '+html(playerName(g,c.player_id))+
        ((g.status==="ACTIVE" && (!g.pending||g.pending.kind==="DEBT"))?
          '<div><button class="secondary" data-cmd="trade-jail-card" data-card-id="'+
          html(c.card_id)+'">Negociar esta carta</button></div>':"")+
        '</div></div>').join("")+'</div></section>':"")+
    '<section class="card"><h2>Catálogo de la partida</h2>'+filterBar+'<div class="list">'+props+'</div></section>';
}
const historyNames={
  OPERATION_REVERSED:"Operación corregida",
  GAME_CREATED:"Partida creada",GAME_STARTED:"Partida iniciada",
  GAME_PAUSE:"Partida pausada",GAME_RESUME:"Partida reanudada",
  GAME_FINISHED:"Partida terminada",TURN_STARTED:"Nuevo turno",
  EXTRA_ROLL_STARTED:"Tirada extra",INITIAL_FUNDS:"Saldo inicial",
  DICE_ROLLED:"Dados registrados",MOVEMENT_STARTED:"Movimiento iniciado",
  PHYSICAL_MOVE_CONFIRMED:"Ficha desplazada",LANDING:"Llegada a casilla",
  GO_CREDIT:"Cobro por SALIDA",PROPERTY_PURCHASED:"Propiedad comprada",
  AUCTION_OPENED:"Subasta abierta",AUCTION_BID:"Oferta de subasta",
  AUCTION_SETTLED:"Subasta adjudicada",AUCTION_NO_BIDS:"Subasta sin ofertas",
  AUCTION_BID_REVISED:"Oferta líder revisada",
  AUCTION_BID_INVALIDATED:"Oferta invalidada",
  BUILDING_SHORTAGE_STARTED:"Escasez de edificios",
  BUILDING_SHORTAGE_AUCTION:"Subasta de edificios",
  BUILDING_REQUESTED:"Edificio solicitado",
  BUILDING_REQUEST_WITHDRAWN:"Solicitud retirada",
  BUILDING_AUCTION_SETTLED:"Edificio adjudicado",
  BUY_BUILDING:"Edificio comprado",SELL_BUILDING:"Edificio vendido",
  GROUP_LIQUIDATED:"Construcciones liquidadas",
  PROPERTY_TRADED:"Propiedad negociada",
  MORTGAGE_CREATED:"Propiedad hipotecada",
  MORTGAGE_LIFTED:"Hipoteca levantada",
  RENT_CLAIMABLE:"Renta pendiente",RENT_CLAIMED:"Renta cobrada",
  RENT_EXPIRED:"Renta vencida",
  DEBT_CREATED:"Deuda registrada",DEBT_PAID:"Deuda pagada",
  DICE_CORRECTED:"Dados corregidos",
  BANKRUPTCY:"Bancarrota",BANKRUPTCY_UNPAID:"Deuda impagada",
  CARD_DRAWN:"Carta robada",JAIL_CARD_TRADED:"Carta de cárcel negociada",
  JAIL_CARD_RETURNED:"Carta de cárcel devuelta",
  JAILED:"Jugador encarcelado",JAILED_RELEASED:"Salida de cárcel",
  NFC_CARD_PRESENTED:"Tarjeta J verificada",
  NFC_PROPERTY_PRESENTED:"Etiqueta P verificada",
  PHYSICAL_CONFIRMED:"Material físico confirmado",
};
function historySummary(g,event) {
  const d=event.detail||{};
  const parts=[];
  if(event.kind==="OPERATION_REVERSED"&&d.label)parts.push(d.label);
  if(event.actor_id)parts.push(playerName(g,event.actor_id));
  if(Number.isInteger(d.position)){
    const space=g.board.find(p=>p.position===d.position);
    parts.push(space?.name||"Casilla "+d.position);
  }
  if(Number.isInteger(d.amount))parts.push(money(d.amount));
  else if(Number.isInteger(d.price))parts.push(money(d.price));
  else if(Number.isInteger(d.refund))parts.push("Reembolso "+money(d.refund));
  if(Array.isArray(d.dice))parts.push("Dados "+d.dice.join(" + "));
  if(typeof d.card_id==="string")parts.push("Carta "+d.card_id);
  if(Number.isInteger(d.level))parts.push(d.level===5?"Hotel":"Nivel "+d.level);
  if(typeof d.to==="string")parts.push("Destinatario: "+playerName(g,d.to));
  return parts.join(" · ")||"Movimiento registrado en la partida";
}
function openTradeDialog(kind,reference) {
  const g=server.game;
  const prop=kind==="TRADE"?g?.properties.find(p=>p.position===reference):null;
  const card=kind==="TRANSFER_JAIL_CARD"?g?.held_cards?.find(c=>c.card_id===reference):null;
  if(!prop && !card)throw new Error("El título o carta ya no está disponible.");
  const sellerId=prop?.owner_id??card?.player_id;
  const candidates=g.players.filter(p=>p.status==="ACTIVE"&&p.id!==sellerId);
  if(!sellerId || !candidates.length)
    throw new Error("No hay comprador activo disponible.");
  const minimum=kind==="TRADE"&&g.pending?.kind==="DEBT"?1:0;
  const mortgage=prop?.mortgaged?prop.mortgage:0;
  const interest=Math.ceil(mortgage*g.profile.mortgage_interest_percent/100);
  pendingTrade={kind,reference,gameId:g.id,stateVersion:g.state_version,
    sellerId,minimum,mortgage,interest};
  $("#trade-dialog-title").textContent=prop?"Negociar título":"Negociar carta de cárcel";
  $("#trade-dialog-description").textContent=
    (prop?prop.name+" (casilla "+prop.position+")":"Carta "+card.card_id)+
    " · vendedor: "+playerName(g,sellerId);
  $("#trade-buyer").innerHTML=choice(
    candidates.map(p=>[p.id,p.icon+" "+p.name]),candidates[0].id);
  $("#trade-amount").min=String(minimum);
  $("#trade-amount").value=String(minimum);
  $("#trade-seller-agree").checked=false;
  $("#trade-buyer-agree").checked=false;
  $("#trade-mortgage").classList.toggle("hidden",!mortgage);
  $("#trade-mortgage").innerHTML=mortgage?
    '<label class="inline-check"><input type="checkbox" id="trade-lift" '+
    'name="unmortgage_on_transfer"> Levantar hipoteca al recibir el título</label>'+
    '<p class="form-note">Interés obligatorio al banco: '+money(interest)+
    ' · Capital para levantar: '+money(mortgage)+'</p>':"";
  updateTradeCosts();
  $("#trade-dialog").showModal();
}
function updateTradeCosts() {
  if(!pendingTrade)return;
  const g=server.game;
  const buyer=g?.players.find(p=>p.id===$("#trade-buyer").value);
  const amount=Number($("#trade-amount").value);
  const lift=Boolean($("#trade-lift")?.checked);
  const due=amount+pendingTrade.interest+(lift?pendingTrade.mortgage:0);
  $("#trade-balance-note").textContent=
    (buyer?"Saldo disponible de "+buyer.name+": "+money(buyer.balance)+". ":"")+
    "Total a pagar: "+(Number.isSafeInteger(due)&&due>=0?money(due):"importe inválido")+
    (buyer&&Number.isSafeInteger(due)&&due>buyer.balance?
      ". El saldo es insuficiente; ajusta el trato.":"");
}

function renderHistory() {
  const g=server.game;
  if(!g)return '<div class="card">Todavía no hay una partida.</div>';
  return '<div class="eyebrow">Resumen de movimientos</div><h1>Historial</h1>'+
    '<p class="muted">Compras, cobros y autorizaciones ordenados del más reciente al más antiguo. '+
    'Los datos técnicos siguen disponibles y el libro mayor permanece en SQLite.</p>'+
    (g.recovery?'<section class="card"><h2>Corregir última operación</h2>'+
      '<p>'+html(g.recovery.label)+'</p>'+
      (g.recovery.eligible?'<p class="small muted">Revisa los importes antes de confirmar. Se requiere PIN de banquero.</p>':
        '<p class="small muted">'+html(g.recovery.reason)+'</p>')+
      '<button class="secondary full" data-cmd="recovery-preview"'+
      (g.recovery.eligible?'':' disabled')+'>Revisar corrección</button></section>':'')+
    '<div class="card"><div class="list">'+g.history.map(e=>
      '<div class="history-item"><strong>#'+html(e.ordinal)+' · '+
      html(historyNames[e.kind]||e.kind)+'</strong>'+
      '<span>'+html(historySummary(g,e))+'</span>'+
      '<details><summary>Ver datos técnicos</summary><pre class="history-json">'+
      html(JSON.stringify({kind:e.kind,actor_id:e.actor_id,detail:e.detail},null,2))+
      '</pre></details></div>').join("")+'</div></div>';
}
const nfcTypeNames = {STREET:"Calle",RAILROAD:"Estación",UTILITY:"Servicio"};
const nfcGroupNames = {
  BROWN:"Marrón",LIGHT_BLUE:"Celeste",PINK:"Rosa",ORANGE:"Naranja",
  RED:"Rojo",YELLOW:"Amarillo",GREEN:"Verde",DARK_BLUE:"Azul",
};
function canPrepareNfc() {
  return !server.game || ["REGISTERING","READY","FINISHED","ABANDONED"].includes(server.game.status);
}
function selectedNfcProperty() {
  return server.propertyCatalog.find(p=>p.position===selectedPropertyPosition);
}
function renderNfcRegistration() {
  const props=server.propertyCatalog;
  const selected=selectedNfcProperty();
  const canPrepare=canPrepareNfc();
  const active=props.filter(p=>p.status==="ACTIVE").length;
  const options=props.map(p=>{
    const chosen=selectedPropertyPosition===p.position;
    const state=p.status==="ACTIVE"?"✓ Registrado":
      p.status==="RESERVED"?"Pendiente":
      p.status==="UNREGISTERED"?"Sin etiqueta":"No disponible";
    const group=nfcGroupNames[p.group]||nfcTypeNames[p.type]||p.type;
    const disabled=!canPrepare||p.status!=="UNREGISTERED"||
      Boolean(reserved && (reserved.kind!=="PROPERTY"||reserved.position!==p.position));
    return '<button type="button" class="nfc-title-option'+(chosen?' selected':'')+
      '" data-cmd="nfc-select-title" data-pos="'+p.position+'" aria-pressed="'+chosen+
      '"'+(disabled?' disabled':'')+'>'+
      '<span class="nfc-title-color" data-property-group="'+html(p.group||p.type)+'"></span>'+
      '<span class="nfc-title-copy"><strong>'+html(p.name)+'</strong>'+
      '<small>Casilla '+p.position+' · '+html(group)+'</small></span>'+
      '<span class="nfc-title-state">'+state+'</span></button>';
  }).join("");
  const preparedTitle=reserved?.kind==="PROPERTY"
    ?props.find(p=>p.position===reserved.position)?.name||"Título seleccionado"
    :"Tarjeta de jugador";
  return '<section class="card"><h2>Identificación NFC</h2>'+
    '<p class="muted">Registra una vez las etiquetas físicas; sus asociaciones se conservan entre partidas. Ninguna lectura mueve dinero automáticamente.</p>'+
    '<div class="row"><span class="pill neutral">Web NFC: '+
    (window.isSecureContext&&"NDEFReader" in window?"Detectada":"No disponible")+
    '</span></div>'+
    (!canPrepare?'<p class="form-note">El alta de etiquetas está deshabilitada durante una partida activa o en pausa.</p>':"")+
    '<form id="prepare-form">'+
    '<div><label for="tag-kind">¿Qué vas a registrar?</label>'+
    '<select name="kind" id="tag-kind"'+(reserved?' disabled':'')+'>'+
    choice([["PROPERTY","Título de propiedad"],["PLAYER","Tarjeta NFC de jugador"]],nfcKind)+
    '</select></div>'+
    (nfcKind==="PROPERTY"?
      '<div><div class="section-heading"><label id="nfc-titles-label">Selecciona un título</label>'+
      '<span class="pill neutral">'+active+'/'+props.length+' registrados</span></div>'+
      '<div class="nfc-titles" role="group" aria-labelledby="nfc-titles-label">'+options+'</div>'+
      (selected?'<p class="form-note">Elegido: '+html(selected.name)+' · Casilla '+
        selected.position+'</p>':'<p class="form-note">Toca un título. La franja lateral indica su grupo de color.</p>')+
      '<input type="hidden" name="position" value="'+(selected?selected.position:"")+'"></div>':
      '<p class="form-note">La tarjeta servirá para administrar el efectivo y los títulos de cualquier participante durante una partida. No queda asociada a una persona permanente.</p>')+
    (!reserved?'<button class="secondary full" type="submit"'+
      (!canPrepare||(nfcKind==="PROPERTY"&&(!selected||selected.status!=="UNREGISTERED"))?' disabled':'')+
      '>Preparar '+(nfcKind==="PROPERTY"?"etiqueta de este título":"tarjeta de jugador")+'</button>':"")+
    '</form>'+
    (reserved?'<div class="nfc-ready"><strong>Lista para escribir: '+html(preparedTitle)+
      '</strong><p class="form-note">La etiqueta debe estar vacía. Al pulsar escribir, acerca la NFC al teléfono; después retírala y vuelve a acercarla para comprobar el contenido.</p>'+
      '<button class="primary full" data-cmd="nfc-write"'+
      (!canPrepare||nfcWriteController?' disabled':'')+
      '>'+(nfcWriteController?"Esperando etiqueta NFC…":"Escribir y verificar NFC")+'</button>'+
      '<button class="secondary full" data-cmd="nfc-verify"'+
      (nfcWriteController||!canPrepare?' disabled':'')+
      '>Reintentar lectura de verificación</button></div>':"")+
    '<div class="button-row"><button class="secondary" data-cmd="nfc-inspect">Consultar jugador o título acercando su NFC</button></div>'+
    '<a href="/diagnostics/nfc">Abrir diagnóstico NFC de la Fase 0</a>'+
    '<p class="form-note">No se sobrescriben etiquetas con datos. Necesitas Chrome Android, NFC activado y HTTPS o localhost.</p></section>';
}

function inspectNfc() {
  useNfc(async (payload,session)=>{
    try {
      const result=await api("/api/v1/nfc/resolve",{
        method:"POST",body:{payload},
      });
      // Si la persona detuvo el lector, cambió de sección o inició otro,
      // esta respuesta no puede volver a abrir una ficha antigua.
      if(readerSession!==session)return;
      const g=server.game;
      if(result.kind==="PROPERTY") {
        if(!g || result.edition_id!==g.profile.id ||
           !g.properties.some(p=>p.position===result.position)) {
          throw new Error("La etiqueta P está activa, pero no corresponde a los títulos de esta partida.");
        }
        focusedPropertyPosition=result.position;
        focusedPlayerId=null;
        stopNfc();
        server.tab="properties";
        render();
        const prop=g.properties.find(p=>p.position===result.position);
        tell("Etiqueta P verificada: "+prop.name+". Solo consulta; no se ha movido dinero.");
      } else if(result.kind==="PLAYER") {
        const player=g?.players.find(p=>p.card_id===result.tag_id);
        if(!player) {
          throw new Error("Tarjeta J registrada, pero sin jugador asignado en esta partida.");
        }
        focusedPlayerId=player.id;
        focusedPropertyPosition=null;
        stopNfc();
        server.tab="game";
        render();
        tell("Tarjeta J verificada: "+player.name+". Solo consulta; no se ha movido dinero.");
      } else throw new Error("Etiqueta NFC de tipo desconocido.");
    } catch(error) {
      if(readerSession===session)tell(error.message,true);
    }
  },{continuous:true});
  render();
  tell("Acerca una tarjeta J o etiqueta P. Si te equivocas, el lector seguirá activo.");
}

function renderSettings() {
  const cards = server.playerCards || [];
  return '<div class="eyebrow">Controles locales</div><h1>Configuración</h1>'+
    '<section class="card"><h2>Tarjetas NFC reutilizables</h2>'+
    '<p class="muted small">Las tarjetas forman parte del juego físico. No son cuentas ni perfiles permanentes de personas. Su saldo y sus propiedades cambian en cada partida.</p>'+
    '<p class="small">'+cards.filter(c=>c.status==="ACTIVE").length+
    ' tarjeta(s) activadas en el inventario general.</p>'+
    (cards.length?'<div class="list">'+cards.map((card,i)=>
      '<div class="player"><strong>💳 Tarjeta '+(i+1)+'</strong><span class="small muted">'+
      (card.status!=="ACTIVE"?"Sin activar / revocada":
        card.assigned_player_id?"Asignada en la partida actual":"Disponible para otra partida")+
      '</span></div>').join("")+'</div>':
      '<p class="muted small">No hay tarjetas preparadas. Regístralas una sola vez antes de crear una partida con NFC.</p>')+
    '</section>'+
    '<section class="card"><h2>Apariencia</h2><label for="theme-select">Tema</label>'+
    '<select id="theme-select">'+choice([["system","Automático (sistema)"],
      ["dark","Oscuro"],["light","Claro"]],themePreference)+'</select></section>'+
    renderNfcRegistration()+
    '<section class="card"><h2>Banquero y respaldos</h2>'+
    (server.adminConfigured?
      '<p class="small muted">PIN configurado. '+(server.admin?"Sesión autorizada durante diez minutos.":"Solicita autorización para acciones administrativas.")+'</p>'+
      (server.admin?'<button class="secondary" data-cmd="backup">Crear respaldo verificado</button>':
        '<form id="admin-login"><label for="bank-pin">PIN</label>'+
        '<input id="bank-pin" type="password" name="pin" inputmode="numeric" minlength="6" maxlength="32" required>'+
        '<button class="secondary">Autorizar banquero</button></form>'):
      '<p class="small muted">Configura un PIN para proteger respaldos y abandono de partidas activas.</p>'+
      '<form id="admin-setup"><label for="setup-pin">PIN (6–32 dígitos)</label>'+
      '<input id="setup-pin" type="password" name="pin" inputmode="numeric" minlength="6" maxlength="32" required>'+
      '<button class="primary">Configurar PIN</button></form>')+
    '</section><section class="card"><h2>Información técnica</h2>'+
    '<p class="muted">Modo DEMO. Los nombres y rentas de referencia no sustituyen los de tu caja.</p>'+
    '<p><a href="/api/v1/health">Comprobar API y SQLite</a></p>'+
    (server.game?'<button class="danger" data-cmd="abandon">Abandonar partida</button>':"")+
    '</section>';
}
function render() {
  const g=server.game;
  const registration=$("#join-form");
  const draft=registration && registration.dataset.gameId===g?.id &&
    Number(registration.dataset.playerCount)===g.players.length?
    {name:$("#new-name").value,icon:$("#new-icon").value}:null;
  const status=$("#connection");
  status.classList.toggle("online",server.connected);
  $("#phase").textContent=g ? (g.mode+" · "+g.status) : "Banca local · DEMO";
  nav.classList.remove("hidden");
  for (const b of nav.querySelectorAll("[data-tab]")) {
    b.setAttribute("aria-current",b.dataset.tab===server.tab?"page":"false");
  }
  let page;
  if(server.tab==="settings") page=renderSettings();
  else if(server.tab==="properties") page=renderProperties();
  else if(server.tab==="history") page=renderHistory();
  else page=renderGame();
  app.innerHTML=authorizationPanel()+
    (readerSession && !pendingAuthorization?
      '<section class="card mint"><h2>Lector NFC activo</h2>'+
      '<p class="muted small">Acerca la tarjeta indicada. Puedes detener la lectura sin cambiar la partida.</p>'+
      '<button class="secondary full" data-cmd="nfc-stop">Detener lector NFC</button></section>':"")+
    page;
  if(draft && $("#join-form")) {
    $("#new-name").value=draft.name;
    $("#new-icon").value=draft.icon;
  }
  if(server.busy)setBusy(true);
}
async function ensureAdmin() {
  if (server.admin) return true;
  const pin=window.prompt("Escribe el PIN del banquero para autorizar la operación:");
  if (!pin) return false;
  const result=await api("/api/v1/admin/login",{method:"POST",body:{pin}});
  server.admin=result.authenticated;
  server.adminConfigured=true;
  return server.admin;
}
function asNumber(form,name) {
  return Number(form.get(name));
}
function stopNfc() {
  if(nfcWriteController) {
    nfcWriteController.abort();
    nfcWriteController=null;
  }
  if(readerSession) {
    readerSession.abort();
    readerSession=null;
  }
}
function useNfc(onText,{continuous=false}={}) {
  if(!window.isSecureContext||typeof NDEFReader!=="function") {
    tell("Web NFC no está disponible en este navegador u origen.",true);
    return;
  }
  stopNfc();
  const controller=new AbortController();
  readerSession=controller;
  const reader=new NDEFReader();
  let processing=false;
  reader.addEventListener("reading",async event=>{
    if(readerSession!==controller || processing)return;
    for(const record of event.message.records) {
      if(record.recordType!=="text")continue;
      let text;
      try { text=new TextDecoder(record.encoding||"utf-8",{fatal:true}).decode(record.data); }
      catch {tell("No se pudo leer el texto de esta etiqueta.",true);return;}
      processing=true;
      if(!continuous)stopNfc();
      try {await onText(text,controller);}
      catch(error) {tell(error.message,true);}
      finally {processing=false;}
      return;
    }
    tell("Acerca una etiqueta con un registro de texto NDEF.",true);
  });
  reader.addEventListener("readingerror",()=>{
    if(readerSession===controller)
      tell("Error físico de lectura. El escáner sigue activo; reintenta con la etiqueta.",true);
  });
  reader.scan({signal:controller.signal}).then(()=>{
    if(readerSession===controller)
      tell("Lector NFC activo: acerca la etiqueta indicada.");
  }).catch(e=>{
    if(readerSession===controller) {
      stopNfc();
      tell("No se pudo activar NFC: "+e.name+
        ". Pulsa «Reanudar lectura NFC» para reintentar.",true);
      render();
    }
  });
}
async function verifyPreparedTag() {
  const entry=reserved;
  if(!entry) {
    tell("Primero prepara una etiqueta.",true);
    return;
  }
  useNfc(async text=>{
    try {
      if(reserved!==entry)throw new Error("Cambió la reserva NFC. Reinicia la verificación.");
      if(text!==entry.payload)throw new Error(
        "La etiqueta leída no contiene el identificador esperado. No se ha registrado.");
      const verified=await api("/api/v1/nfc/verify",{
        method:"POST",body:{tag_id:entry.tag_id,payload:text},
      });
      if(verified.status!=="ACTIVE")throw new Error(
        "El servidor no ha confirmado la activación de la etiqueta.");
      const title=entry.kind==="PROPERTY"?
        server.propertyCatalog.find(p=>p.position===entry.position)?.name||"Título de propiedad":
        "Tarjeta de jugador";
      reserved=null;
      try {sessionStorage.removeItem("monopolynfc.nfc.pending");}catch {}
      try {
        const edition=server.editions.find(e=>e.mode==="DEMO")?.id;
        if(edition)server.propertyCatalog=(
          await api("/api/v1/nfc/properties/"+encodeURIComponent(edition))).properties;
        server.playerCards=(await api("/api/v1/nfc/player-cards")).cards;
      } catch {
        tell("Etiqueta verificada; vuelve a cargar la página si no aparece en el catálogo.");
      }
      render();
      const modal=$("#nfc-result-modal");
      $("#nfc-result-title").textContent="Etiqueta NFC guardada";
      $("#nfc-result-description").textContent=entry.kind==="PROPERTY"?
        '«'+title+'» (casilla '+entry.position+') se escribió y verificó correctamente en la etiqueta NFC.':
        "Tarjeta de jugador escrita y verificada. Podrás reutilizarla en próximas partidas.";
      if(modal?.showModal)modal.showModal();
      else tell($("#nfc-result-description").textContent);
    } catch(error) {tell(error.message,true);}
  });
}
function writePreparedTag() {
  const entry=reserved;
  if(!entry||nfcWriteController) return;
  if(!canPrepareNfc()||!window.isSecureContext||typeof NDEFReader!=="function") {
    tell("No está permitido escribir ahora o Web NFC no está disponible.",true);
    return;
  }
  stopNfc();
  const controller=new AbortController();
  nfcWriteController=controller;
  let writing;
  try {
    // write() se invoca directamente desde el botón: Chrome Android
    // necesita activación del usuario. overwrite:false evita perder datos.
    writing=new NDEFReader().write(
      {records:[{recordType:"text",data:entry.payload,lang:"es-MX"}]},
      {overwrite:false,signal:controller.signal});
  }catch(error){
    nfcWriteController=null;
    tell("No se pudo iniciar la escritura NFC: "+error.name,true);
    return;
  }
  tell("Acerca una etiqueta NFC vacía al teléfono para escribirla.");
  render();
  Promise.resolve(writing).then(()=>{
    if(nfcWriteController!==controller)return;
    nfcWriteController=null;
    tell("Escritura completada. Retira la etiqueta y vuelve a acercarla para verificar.");
    render();
    verifyPreparedTag();
  }).catch(error=>{
    if(nfcWriteController!==controller)return;
    nfcWriteController=null;
    render();
    tell("No se ha confirmado la escritura NFC ("+error.name+
      "). Comprueba que la etiqueta esté vacía y reintenta.",true);
  });
}
document.addEventListener("visibilitychange",()=>{
  if(document.hidden && readerSession) {
    stopNfc();
    tell("Chrome pasó a segundo plano; vuelve a activar el escáner NFC.");
  }
});
document.addEventListener("click",async event=>{
  const tab=event.target.closest("[data-tab]");
  if(tab){
    stopNfc();
    pendingAuthorization=null;
    if(tab.dataset.tab==="properties") propertyFilter="ALL";
    server.tab=tab.dataset.tab;render();return;
  }
  const dieBtn = event.target.closest("[data-die]");
  if (dieBtn) {
    const die = dieBtn.dataset.die;
    const val = dieBtn.dataset.val;
    const sel = $(die === "a" ? "#die-a" : "#die-b");
    if (sel) {
      sel.value = val;
      sel.dispatchEvent(new Event("input", { bubbles: true }));
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }
    syncDiceUI();
    return;
  }
  const filterBtn = event.target.closest("[data-prop-filter]");
  if (filterBtn) {
    propertyFilter = filterBtn.dataset.propFilter;
    render();
    return;
  }
  const button=event.target.closest("[data-cmd]");
  if(!button||server.busy)return;
  const cmd=button.dataset.cmd;
  if(pendingAuthorization && !["auth-next","auth-cancel"].includes(cmd)) {
    tell("Termina la lectura NFC o cancela la autorización antes de otra operación.",true);
    return;
  }
  try {
    if(cmd==="recovery-preview") {
      const g=server.game, recovery=g?.recovery;
      if(!recovery?.eligible)throw new Error(recovery?.reason||"No hay una corrección disponible.");
      if(!server.adminConfigured)throw new Error("Configura el PIN de banquero en Más antes de corregir operaciones.");
      if(!await ensureAdmin())return;
      pendingRecovery={gameId:g.id,stateVersion:g.state_version,id:recovery.id};
      $("#recovery-description").textContent=recovery.label+". Este será el estado después de corregir:";
      const cash=recovery.cash_changes.map(c=>'<li>'+html(playerName(g,c.player_id))+': '+
        (c.delta>=0?'recupera ':'devuelve ')+money(Math.abs(c.delta))+'.</li>').join("");
      $("#recovery-effects").innerHTML=(cash?'<ul>'+cash+'</ul>':'<p>No cambia el efectivo.</p>')+
        (recovery.material.length?'<ul>'+recovery.material.map(t=>'<li>'+html(t)+'</li>').join("")+'</ul>':'');
      $("#recovery-accepted").checked=false;
      $("#recovery-dialog").showModal();
    } else if(cmd==="recovery-cancel") {
      $("#recovery-dialog").close();pendingRecovery=null;
    } else if(cmd==="new-game"||cmd==="new-game-nfc") {
      const id=server.editions.find(x=>x.mode==="DEMO")?.id;
      if(!id)throw new Error("No hay un perfil de demostración validado");
      await mutate("/api/v1/games",{profile_id:id,require_player_cards:cmd==="new-game-nfc"},result=>{
        server.game=result.game;server.tab="game";
      });
    } else if(cmd==="reset-game"){await refreshGame();server.tab="game";render();}
    else if(cmd==="settings"){server.tab="settings";render();}
    else if(cmd==="properties-tab"){server.tab="properties";render();}
    else if(cmd==="clear-nfc-focus"){
      focusedPlayerId=null;focusedPropertyPosition=null;render();
    }
    else if(cmd==="nfc-stop"){
      stopNfc();
      scannedPlayerToken=null;
      render();
      tell("Lectura NFC cancelada. No se modificó la partida.");
    }
    else if(cmd==="show-property"){
      const pos=Number(button.dataset.pos);
      if(!server.game?.properties.some(p=>p.position===pos))
        throw new Error("El título ya no está disponible.");
      focusedPropertyPosition=pos;
      focusedPlayerId=null;
      server.tab="properties";render();
    }
    else if(cmd==="start-game")await run("START");
    else if(cmd==="confirm-move")await run("CONFIRM_MOVE");
    else if(cmd==="end-turn")await run("END_TURN");
    else if(cmd==="buy")await run("BUY");
    else if(cmd==="open-auction")await run("OPEN_AUCTION");
    else if(cmd==="close-auction")await run("CLOSE_AUCTION");
    else if(cmd==="building-request")await run("BUILDING_REQUEST",{
      player_id:button.dataset.player,position:Number(button.dataset.pos)});
    else if(cmd==="withdraw-building-request")await run("WITHDRAW_BUILDING_REQUEST",{
      player_id:button.dataset.player,position:Number(button.dataset.pos)});
    else if(cmd==="resolve-building-shortage"){
      const pending=server.game?.pending;
      const requests=pending?.building_orders??Object.keys(pending?.requests||{});
      const stock=pending?.stock??(pending?.building_kind==="HOTEL"?
        server.game?.bank.hotels:server.game?.bank.houses);
      const contested=requests.length>stock;
      const confirmation=contested?"ABRIR SUBASTA":"SIN COMPETENCIA";
      if(!confirm(contested?"¿Abrir subasta por demanda superior al inventario?":
          "¿Confirmas que no existen más solicitudes para las piezas disponibles?"))return;
      await run("RESOLVE_BUILDING_SHORTAGE",{confirmation});
    }
    else if(cmd==="choose-card")await run("CHOOSE_CARD",{card_id:button.dataset.cardId});
    else if(cmd==="continue-card")await run("CONTINUE_CARD");
    else if(cmd==="choose-tax")await run("CHOOSE_TAX",{choice:button.dataset.choice});
    else if(cmd==="scan-player") {
      scannedPlayerToken=null;
      useNfc(async (text,session)=>{
        try {
          const result=await api("/api/v1/nfc/resolve",{method:"POST",body:{payload:text}});
          if(readerSession!==session)return;
          if(result.kind!=="PLAYER")throw new Error("La etiqueta NFC no es de jugador");
          if(server.game?.players.some(p=>p.card_id===result.tag_id)) {
            throw new Error("Esta tarjeta ya está asignada a otro participante en la partida.");
          }
          scannedPlayerToken=text;
          stopNfc();
          tell("Tarjeta asignable al próximo participante. El saldo y las propiedades pertenecerán a esta partida, no a la tarjeta.");
          render();
        }catch(error){
          if(readerSession===session)tell(error.message,true);
        }
      },{continuous:true});
      render();
    }
    else if(cmd==="claim")await run("CLAIM_RENT",{claim_id:button.dataset.id,
      player_id:button.dataset.player});
    else if(cmd==="pay-debt")await run("PAY_DEBT",{debt_id:button.dataset.id});
    else if(cmd==="bankruptcy") {
      const obligations=server.game.debts.filter(d=>d.debtor_id===button.dataset.player);
      const creditors=new Set(obligations.map(d=>d.creditor_id));
      let acknowledged=false;
      if(creditors.size>1){
        const hasCash=server.game.players.find(p=>p.id===button.dataset.player)?.balance>0;
        const ownsAssets=server.game.properties.some(p=>p.owner_id===button.dataset.player)||
          server.game.held_cards.some(c=>c.player_id===button.dataset.player);
        if(hasCash||ownsAssets)
          throw new Error("Hay activos y acreedores distintos: no existe un reparto reglamentario verificado.");
        acknowledged=confirm("No quedan bienes, efectivo ni cartas para distribuir. "+
          "¿Todos los acreedores reconocen que sus respectivas deudas quedarán registradas como impagadas?");
        if(!acknowledged)return;
      }
      if(window.prompt("La quiebra es irreversible. Escribe QUIEBRA para confirmar:")!=="QUIEBRA")return;
      await run("BANKRUPTCY",{player_id:button.dataset.player,confirmation:"QUIEBRA",
        multiple_creditors_acknowledged:acknowledged});
    }
    else if(cmd==="jail-pay")await run("JAIL_PAY");
    else if(cmd==="jail-card")await run("JAIL_CARD");
    else if(cmd==="next-auction")await run("NEXT_BANK_AUCTION");
    else if(cmd==="physical")await run("CONFIRM_PHYSICAL",{physical_id:button.dataset.id});
    else if(cmd==="pause")await run("PAUSE");
    else if(cmd==="resume")await run("RESUME");
    else if(cmd==="abandon") {
      if(!server.game)return;
      if(server.game.status==="ACTIVE"||server.game.status==="PAUSED") {
        if(!await ensureAdmin())return;
      }
      if(window.prompt("Para abandonar, escribe ABANDONAR")!=="ABANDONAR")return;
      await run("ABANDON",{confirmation:"ABANDONAR"});
    } else if(cmd==="buy-building"||cmd==="sell-building"||cmd==="liquidate-group"||
             cmd==="mortgage"||cmd==="unmortgage") {
      const position=Number(button.dataset.pos);
      const table={
        "buy-building":"BUY_BUILDING","sell-building":"SELL_BUILDING",
        "liquidate-group":"LIQUIDATE_GROUP",
        "mortgage":"MORTGAGE","unmortgage":"UNMORTGAGE",
      };
      if(cmd==="liquidate-group"&&!confirm("¿Vender TODOS los edificios de este grupo?"))return;
      await run(table[cmd],{position});
    } else if(cmd==="trade-jail-card") {
      openTradeDialog("TRANSFER_JAIL_CARD",button.dataset.cardId);
    } else if(cmd==="trade") {
      openTradeDialog("TRADE",Number(button.dataset.pos));
    } else if(cmd==="trade-cancel") {
      $("#trade-dialog").close();
      pendingTrade=null;
    } else if(cmd==="auth-next") {
      scanNextAuthorization();
    } else if(cmd==="auth-cancel") {
      pendingAuthorization=null;stopNfc();render();
    } else if(cmd==="nfc-select-title") {
      const pos=Number(button.dataset.pos);
      const selected=server.propertyCatalog.find(p=>p.position===pos);
      if(!selected||selected.status!=="UNREGISTERED")return;
      if(reserved)throw new Error("Finaliza primero la etiqueta NFC pendiente.");
      selectedPropertyPosition=pos;
      render();
    } else if(cmd==="nfc-write") {
      writePreparedTag();
    } else if(cmd==="nfc-verify") {
      verifyPreparedTag();
    } else if(cmd==="close-nfc-dialog") {
      $("#nfc-result-modal")?.close();
    } else if(cmd==="nfc-inspect") {
      inspectNfc();
    } else if(cmd==="backup") {
      if(!await ensureAdmin())return;
      await mutate("/api/v1/admin/backup",{},result=>{
        tell("Copia local guardada: "+result.backup_file+" · SHA-256 "+result.sha256);
      });
    }
  }catch(error){tell(error.message,true);}
});
document.addEventListener("change",event=>{
  if(["trade-buyer","trade-amount","trade-lift"].includes(event.target.id)) {
    updateTradeCosts();
    return;
  }
  if(event.target.id==="die-a"||event.target.id==="die-b") {
    syncDiceUI();
    return;
  }
  if(event.target.id==="tag-kind") {
    nfcKind=event.target.value;
    render();
    return;
  }
  if(event.target.id==="theme-select") {
    themePreference=event.target.value;
    try{localStorage.setItem("monopolynfc.theme",themePreference);}catch{}
    applyTheme();
  }
});
document.addEventListener("input",event=>{
  if(event.target.id==="die-a"||event.target.id==="die-b") syncDiceUI();
});
$("#trade-amount").addEventListener("input",updateTradeCosts);
$("#trade-dialog").addEventListener("close",()=>{pendingTrade=null;});
$("#recovery-dialog").addEventListener("close",()=>{pendingRecovery=null;});
document.addEventListener("submit",async event=>{
  const form=event.target;
  event.preventDefault();
  if(server.busy)return;
  if(pendingAuthorization) {
    tell("Termina o cancela la autorización NFC pendiente.",true);
    return;
  }
  const data=new FormData(form);
  if(form.id==="recovery-form") {
    const correction=pendingRecovery, g=server.game;
    if(!correction||!g||correction.gameId!==g.id||correction.stateVersion!==g.state_version||!data.has("accepted")) {
      tell("La partida cambió o falta aceptar la corrección. Revisa otra vez el historial.",true);
      return;
    }
    $("#recovery-dialog").close();pendingRecovery=null;
    await run("REVERSE_OPERATION",{recovery_id:correction.id,confirmation:"CORREGIR"});
  } else if(form.id==="trade-form") {
    const deal=pendingTrade;
    const g=server.game;
    if(!deal || !g || deal.gameId!==g.id || deal.stateVersion!==g.state_version) {
      $("#trade-dialog").close();
      tell("La partida cambió. Abre otra vez el intercambio para revisar el saldo.",true);
      return;
    }
    const buyerId=String(data.get("buyer_id")||"");
    const buyer=g.players.find(p=>p.id===buyerId&&p.status==="ACTIVE");
    const amount=Number(data.get("amount"));
    const lift=data.has("unmortgage_on_transfer");
    const due=amount+deal.interest+(lift?deal.mortgage:0);
    if(!buyer || buyer.id===deal.sellerId ||
       !Number.isSafeInteger(amount) || amount<deal.minimum ||
       !Number.isSafeInteger(due) || due>buyer.balance ||
       !data.has("seller_accepted") || !data.has("buyer_accepted")) {
      tell("Revisa comprador, precio, saldo y consentimiento de ambas partes.",true);
      return;
    }
    const action=deal.kind;
    const payload=action==="TRADE"?
      {position:deal.reference,buyer_id:buyerId,amount,
       unmortgage_on_transfer:lift,seller_accepted:true,buyer_accepted:true}:
      {card_id:deal.reference,buyer_id:buyerId,amount,
       seller_accepted:true,buyer_accepted:true};
    $("#trade-dialog").close();
    pendingTrade=null;
    await run(action,payload);
  } else if(form.id==="join-form") {
    if(server.game.require_player_cards&&!scannedPlayerToken) {
      tell("Escanea primero la tarjeta NFC elegida para este participante.",true);
      return;
    }
    const ok=await run("JOIN",{name:String(data.get("name")),icon:String(data.get("icon")),
      ...(scannedPlayerToken?{nfc_token:scannedPlayerToken}:{})});
    if(ok){scannedPlayerToken=null;render();}
  } else if(form.id==="dice-form") {
    const me=current(server.game);
    const p=server.game.pending;
    const action=p?.kind==="MOVE_CONFIRM"?"CORRECT_ROLL":
      p?.kind==="RENT_DICE"?"RENT_DICE":me?.in_jail?"JAIL_ROLL":"ROLL";
    await run(action,{die_a:asNumber(data,"die_a"),die_b:asNumber(data,"die_b")});
  } else if(form.id==="bid-form") {
    await run("BID",{player_id:String(data.get("player_id")),amount:asNumber(data,"amount")});
  } else if(form.id==="prepare-form") {
    if(reserved){tell("Termina primero la etiqueta pendiente.",true);return;}
    const kind=nfcKind;
    const payload={kind};
    if(kind==="PROPERTY") {
      const selected=selectedNfcProperty();
      if(!selected||selected.status!=="UNREGISTERED") {
        tell("Selecciona un título sin etiqueta registrada.",true);
        return;
      }
      payload.edition_id=server.editions.find(x=>x.mode==="DEMO")?.id;
      payload.position=selected.position;
    }
    await mutate("/api/v1/nfc/prepare",payload,result=>{
      reserved=result;
      nfcKind=result.kind;
      if(result.kind==="PROPERTY") {
        selectedPropertyPosition=result.position;
        const property=server.propertyCatalog.find(p=>p.position===result.position);
        if(property){property.status=result.status;property.tag_id=result.tag_id;}
      }
      try{sessionStorage.setItem("monopolynfc.nfc.pending",JSON.stringify(result));}catch{}
      tell("Identificador preparado. Pulsa «Escribir y verificar NFC» y acerca una etiqueta vacía.");
    });
  } else if(form.id==="admin-setup") {
    await mutate("/api/v1/admin/setup",{pin:String(data.get("pin"))},result=>{
      server.admin=result.authenticated;
      server.adminConfigured=true;
      tell("PIN del banquero configurado.");
    });
  } else if(form.id==="admin-login") {
    await mutate("/api/v1/admin/login",{pin:String(data.get("pin"))},result=>{
      server.admin=result.authenticated;
      tell("Banquero autorizado.");
    });
  }
});
async function init() {
  try {
    const sessionData=await api("/api/v1/session");
    server.csrf=sessionData.csrf_token;
    server.admin=sessionData.admin_authenticated;
    server.adminConfigured=sessionData.admin_configured;
    const [editions,current,cards] = await Promise.all([
      api("/api/v1/editions"),api("/api/v1/games/current"),
      api("/api/v1/nfc/player-cards"),
    ]);
    server.editions=editions.editions;
    server.game=current.game;
    server.playerCards=cards.cards;
    const editionId=server.editions.find(e=>e.mode==="DEMO")?.id;
    server.propertyCatalog=editionId?
      (await api("/api/v1/nfc/properties/"+encodeURIComponent(editionId))).properties:[];
    if(reserved?.kind==="PROPERTY" && !Number.isInteger(reserved.position)) {
      selectedPropertyPosition=server.propertyCatalog.find(p=>p.tag_id===reserved.tag_id)?.position??null;
    }
    render();
  }catch(error){
    app.innerHTML='<section class="card warn"><h1>Servidor local no disponible</h1>'+
      '<p>'+html(error.message)+'</p>'+
      '<p>Comprueba Termux, la base SQLite y vuelve a cargar la página.</p></section>';
    tell(error.message,true);
  }
}
init();
