// Utilidades puras para la prueba NFC; no representan credenciales de juego.
export const TOKEN_PATTERN = /^MNPTEST:1:[0-9a-f]{32}$/;

export function generateTestToken(fill = (bytes) => crypto.getRandomValues(bytes)) {
  const bytes = new Uint8Array(16);
  fill(bytes);
  return "MNPTEST:1:" + Array.from(bytes, (byte) =>
    byte.toString(16).padStart(2, "0")).join("");
}

export function isExpectedToken(text, expected) {
  return TOKEN_PATTERN.test(expected) && text === expected;
}

export function readTextRecord(message, Decoder = TextDecoder) {
  if (!message || !message.records) return null;
  for (const record of message.records) {
    if (record.recordType !== "text") continue;
    try {
      return new Decoder(record.encoding || "utf-8", { fatal: true })
        .decode(record.data);
    } catch {
      return null;
    }
  }
  return null;
}

const ERRORS = {
  AbortError: "Operación cancelada. Si se estaba escribiendo, verifica por lectura antes de reintentar.",
  NotAllowedError: "Permiso NFC denegado o etiqueta con datos previos (sobrescritura bloqueada).",
  NotSupportedError: "NFC no compatible con el dispositivo, navegador o etiqueta.",
  InvalidStateError: "NFC no disponible. Comprueba que esté activado y Chrome en primer plano.",
  NotReadableError: "No se pudo acceder al lector NFC.",
  NetworkError: "La etiqueta se retiró antes de terminar. Comprueba por lectura.",
  SecurityError: "Esta página no dispone de un contexto seguro para Web NFC.",
};

export function describeNfcError(error) {
  return ERRORS[error?.name] || "Error NFC no clasificado: revisa permisos y compatibilidad.";
}

export function publicDiagnostic(state, environment) {
  return {
    schema: "monopolynfc-nfc-smoke/1",
    created_at: state.startedAt,
    exported_at: new Date().toISOString(),
    environment: {
      secure_context: Boolean(environment.secure),
      web_nfc_api: Boolean(environment.api),
      page_visible: Boolean(environment.visible),
      user_agent: String(environment.userAgent || ""),
      url_origin: String(environment.origin || ""),
    },
    evidence: {
      write_promise_resolved_at: state.writeConfirmedAt || null,
      first_matching_physical_read_at: state.firstReadAt || null,
      matching_read_after_declared_restart_at: state.afterRestartAt || null,
      restart_manually_declared: Boolean(state.restartDeclared),
      all_checkpoints_recorded: Boolean(
        state.writeConfirmedAt && state.firstReadAt &&
        state.afterRestartAt && state.restartDeclared
      ),
    },
    recent_events: (state.events || []).slice(-30).map((item) => ({
      at: item.at,
      message: String(item.message || "").replace(/MNPTEST:1:[0-9a-f]{32}/gi, "[TOKEN_OCULTO]"),
    })),
    caveat: "La relectura es un evento de Chrome; el cierre/reinicio fue declarado manualmente. No certifica autenticidad criptografica.",
  };
}
