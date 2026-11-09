import test from "node:test";
import assert from "node:assert/strict";

class FakeElement {
  constructor() {
    this.listeners = new Map();
    this.textContent = "";
    this.disabled = false;
    this.checked = false;
    this.items = [];
  }
  addEventListener(kind, callback) {
    this.listeners.set(kind, callback);
  }
  async trigger(kind) {
    const callback = this.listeners.get(kind);
    assert.ok(callback, "Expected UI handler: " + kind);
    return callback();
  }
  replaceChildren() { this.items = []; }
  append(item) { this.items.push(item); }
}

class FakeReader {
  static instances = [];
  constructor() {
    this.listeners = new Map();
    FakeReader.instances.push(this);
  }
  addEventListener(name, callback) {
    this.listeners.set(name, callback);
  }
  async write(message, options) {
    this.message = message;
    this.options = options;
  }
  async scan(options) {
    this.options = options;
  }
  emit(name, payload = {}) {
    const callback = this.listeners.get(name);
    assert.ok(callback, "Missing NFC callback: " + name);
    callback(payload);
  }
}

function page() {
  const ids = [
    "secure-status", "api-status", "visibility-status", "consent",
    "write", "read", "stop", "reopened", "read-evidence",
    "restart-evidence", "status", "result", "export", "reset", "log",
  ];
  const elements = Object.fromEntries(ids.map((id) => [id, new FakeElement()]));
  const listeners = new Map();
  const document = {
    visibilityState: "visible",
    get hidden() { return this.visibilityState !== "visible"; },
    getElementById(id) { return elements[id]; },
    createElement() { return new FakeElement(); },
    addEventListener(kind, callback) { listeners.set(kind, callback); },
    emit(kind) { listeners.get(kind)(); },
  };
  Object.defineProperty(globalThis, "document", { configurable: true, value: document });
  Object.defineProperty(globalThis, "window", { configurable: true, value: {
    isSecureContext: true, NDEFReader: FakeReader, confirm: () => true,
  } });
  Object.defineProperty(globalThis, "NDEFReader", { configurable: true, value: FakeReader });
  Object.defineProperty(globalThis, "navigator", {
    configurable: true, value: { userAgent: "Fake Chrome Android" },
  });
  Object.defineProperty(globalThis, "location", {
    configurable: true, value: { origin: "http://localhost:8080" },
  });
  return { elements, document };
}

const storage = new Map();
Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
  setItem(key, value) { storage.set(key, value); },
  getItem(key) { return storage.get(key) || null; },
}});

const state = () => JSON.parse(storage.get("monopolynfc.nfc-smoke.v1"));

test("simulated UI: explicit write, independent read, reject wrong tag, resumed read", async () => {
  let { elements } = page();
  await import("../src/monopoly_nfc/diagnostic/app.mjs?ui-first");

  assert.equal(elements.write.disabled, true);
  elements.consent.checked = true;
  await elements.consent.trigger("change");
  assert.equal(elements.write.disabled, false);

  await elements.write.trigger("click");
  assert.equal(FakeReader.instances.length, 1);
  assert.equal(FakeReader.instances[0].options.overwrite, false);
  assert.match(state().token, /^MNPTEST:1:[0-9a-f]{32}$/);
  assert.ok(state().writeConfirmedAt);
  assert.equal(state().firstReadAt, null);
  assert.equal(elements.read.disabled, false);

  await elements.read.trigger("click");
  const reader = FakeReader.instances.at(-1);
  reader.emit("reading", {
    message: { records: [{
      recordType: "text", encoding: "utf-8",
      data: new TextEncoder().encode("MNPTEST:1:" + "ff".repeat(16)),
    }] },
  });
  assert.equal(state().firstReadAt, null);
  assert.equal(elements.stop.disabled, false);

  reader.emit("reading", {
    message: { records: [{
      recordType: "text", encoding: "utf-8",
      data: new TextEncoder().encode(state().token),
    }] },
  });
  assert.ok(state().firstReadAt);
  assert.equal(elements.stop.disabled, true);
  assert.equal(state().afterRestartAt, null);

  // Simular navegador reabierto: documento nuevo y estado persistido.
  ({ elements } = page());
  await import("../src/monopoly_nfc/diagnostic/app.mjs?ui-reloaded");
  assert.ok(elements["read-evidence"].textContent.includes("Primera lectura"));
  elements.reopened.checked = true;
  await elements.read.trigger("click");
  FakeReader.instances.at(-1).emit("reading", {
    message: { records: [{
      recordType: "text", encoding: "utf-8",
      data: new TextEncoder().encode(state().token),
    }] },
  });
  assert.ok(state().afterRestartAt);
  assert.equal(state().restartDeclared, true);
  assert.match(elements.result.textContent, /CHECKPOINTS REGISTRADOS/);
  assert.equal(elements.stop.disabled, true);
});

test("visibility loss cancels active listener and never records a read", async () => {
  const { elements, document } = page();
  await import("../src/monopoly_nfc/diagnostic/app.mjs?ui-hidden");
  await elements.read.trigger("click");
  assert.equal(elements.stop.disabled, false);
  const existingRead = state().afterRestartAt;
  document.visibilityState = "hidden";
  document.emit("visibilitychange");
  assert.equal(elements.stop.disabled, true);
  assert.equal(state().afterRestartAt, existingRead);
});
