import {
  TOKEN_PATTERN, generateTestToken, isExpectedToken,
  readTextRecord, describeNfcError, publicDiagnostic,
} from "./nfc.mjs";

const STORAGE_KEY = "monopolynfc.nfc-smoke.v1";
const element = (id) => document.getElementById(id);
const ui = Object.fromEntries([
  "secure-status", "api-status", "visibility-status", "consent",
  "write", "read", "stop", "reopened", "read-evidence",
  "restart-evidence", "status", "result", "export", "reset", "log",
].map((id) => [id, element(id)]));

function blankState() {
  return {
    token: "",
    startedAt: new Date().toISOString(),
    writeConfirmedAt: null,
    firstReadAt: null,
    afterRestartAt: null,
    restartDeclared: false,
    events: [],
  };
}

let record = blankState();
let storageReady = true;
let active = null;
let pendingMessage = "Esta prueba aún no ha leído ninguna etiqueta.";

function save() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(record));
    return true;
  } catch {
    storageReady = false;
    pendingMessage = "Almacenamiento local no disponible; no se puede conservar el token para verificar después de reiniciar.";
    return false;
  }
}

try {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (saved !== null) {
    const parsed = JSON.parse(saved);
    if (parsed && TOKEN_PATTERN.test(parsed.token) && Array.isArray(parsed.events)) {
      record = { ...blankState(), ...parsed };
    }
  }
  if (!save()) storageReady = false;
} catch {
  storageReady = false;
  pendingMessage = "No se puede recuperar el estado del navegador; prueba en una ventana normal de Chrome.";
}

function environment() {
  return {
    secure: window.isSecureContext,
    api: typeof window.NDEFReader === "function",
    visible: document.visibilityState === "visible",
    userAgent: navigator.userAgent,
    origin: location.origin,
  };
}

function allowed() {
  const env = environment();
  return storageReady && env.secure && env.api && env.visible;
}

function note(message) {
  record.events.push({ at: new Date().toISOString(), message });
  record.events = record.events.slice(-30);
  save();
  pendingMessage = message;
  render();
}

function stopActive() {
  if (active !== null) {
    const current = active;
    active = null;
    current.controller.abort();
  }
  render();
}

function render() {
  const env = environment();
  ui["secure-status"].textContent = env.secure ? "Sí" : "No";
  ui["api-status"].textContent = env.api ? "Disponible" : "No disponible";
  ui["visibility-status"].textContent = env.visible ? "En primer plano" : "En pausa";

  const enabled = allowed() && active === null;
  ui.write.disabled = !enabled || !ui.consent.checked || Boolean(record.writeConfirmedAt);
  ui.read.disabled = !enabled || !record.token;
  ui.stop.disabled = active === null;
  ui.reopened.disabled = !record.firstReadAt;
  ui["read-evidence"].textContent = record.firstReadAt
    ? "Primera lectura coincidente: " + record.firstReadAt
    : "Primera lectura física: pendiente.";
  ui["restart-evidence"].textContent = record.afterRestartAt
    ? "Relectura coincidente tras reinicio declarado: " + record.afterRestartAt
    : "Relectura después de reiniciar: pendiente.";
  ui.status.textContent = pendingMessage;

  const complete = record.writeConfirmedAt && record.firstReadAt &&
    record.afterRestartAt && record.restartDeclared;
  ui.result.textContent = complete
    ? "CHECKPOINTS REGISTRADOS — reinicio declarado, no verificación independiente"
    : "PRUEBA PENDIENTE — faltan verificaciones físicas";
  ui.log.replaceChildren();
  for (const item of record.events.slice().reverse()) {
    const li = document.createElement("li");
    li.textContent = item.at + " · " + item.message;
    ui.log.append(li);
  }
}

ui.consent.addEventListener("change", render);

ui.write.addEventListener("click", async () => {
  if (!allowed() || active || !ui.consent.checked || record.writeConfirmedAt) return;
  if (!record.token) {
    record.token = generateTestToken();
    if (!save()) { render(); return; }
  }
  const reader = new NDEFReader();
  const controller = new AbortController();
  const context = { controller };
  active = context;
  pendingMessage = "Esperando una etiqueta NFC VACÍA. Acércala al teléfono.";
  render();
  try {
    // Llamada directa desde el clic del usuario; nunca sobrescribir NDEF existente.
    await reader.write(
      { records: [{ recordType: "text", data: record.token, lang: "es-MX" }] },
      { overwrite: false, signal: controller.signal },
    );
    if (active !== context) return;
    record.writeConfirmedAt = new Date().toISOString();
    note("Chrome confirmó escritura NDEF. Retira y acerca de nuevo para leer.");
  } catch (error) {
    if (active !== context) return;
    note(describeNfcError(error));
  } finally {
    if (active === context) active = null;
    render();
  }
});

ui.read.addEventListener("click", async () => {
  if (!allowed() || active || !record.token) return;
  const reader = new NDEFReader();
  const controller = new AbortController();
  const context = { controller };
  active = context;
  pendingMessage = "Solicitando permiso para leer NFC…";
  reader.addEventListener("reading", (event) => {
    if (active !== context) return;
    const text = readTextRecord(event.message);
    if (text === null) {
      note("Etiqueta leída sin registro de texto NDEF compatible. Intenta otra etiqueta.");
      return;
    }
    if (!isExpectedToken(text, record.token)) {
      note("Etiqueta diferente: el texto NDEF no coincide con el token de esta prueba.");
      return;
    }
    const time = new Date().toISOString();
    if (!record.firstReadAt) {
      record.firstReadAt = time;
      note("Primera relectura física NDEF coincidente registrada.");
    } else if (ui.reopened.checked && !record.afterRestartAt) {
      record.afterRestartAt = time;
      record.restartDeclared = true;
      note("Relectura física coincidente tras el reinicio declarado manualmente.");
    } else {
      note("Otra lectura física NDEF coincidente registrada.");
    }
    stopActive();
  });
  reader.addEventListener("readingerror", () => {
    if (active === context) note("Chrome detectó una etiqueta NFC que no pudo leer.");
  });
  render();
  try {
    // scan() programa la escucha, no significa que se haya leído un tag.
    await reader.scan({ signal: controller.signal });
    if (active === context) {
      pendingMessage = "Escucha NFC activa. Acerca la etiqueta para verificar.";
    }
  } catch (error) {
    if (active === context) note(describeNfcError(error));
  } finally {
    // La escucha continúa después de resolver scan(): solo liberar si hubo fallo.
    if (active === context && controller.signal.aborted) active = null;
    render();
  }
});

ui.stop.addEventListener("click", () => {
  if (!active) return;
  stopActive();
  note("Escucha o escritura cancelada. Si hubo un resultado incierto, verifica por lectura.");
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden && active !== null) {
    stopActive();
    pendingMessage = "Chrome pasó a segundo plano; NFC cancelado. Reactiva manualmente al regresar.";
  }
  render();
});

ui.export.addEventListener("click", () => {
  const report = publicDiagnostic(record, environment());
  const blob = new Blob([JSON.stringify(report, null, 2) + "\n"], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "monopolynfc-nfc-diagnostico.json";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
});

ui.reset.addEventListener("click", () => {
  if (!window.confirm("¿Nueva prueba? El token anterior dejará de coincidir, y la etiqueta escrita conservará sus datos.")) return;
  stopActive();
  record = blankState();
  ui.consent.checked = false;
  ui.reopened.checked = false;
  save();
  note("Nueva prueba iniciada. Usa otra etiqueta NFC vacía; no se sobrescriben etiquetas previas.");
});

render();
