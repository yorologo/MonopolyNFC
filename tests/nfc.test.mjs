import test from "node:test";
import assert from "node:assert/strict";
import {
  TOKEN_PATTERN, generateTestToken, isExpectedToken,
  readTextRecord, describeNfcError, publicDiagnostic,
} from "../src/monopoly_nfc/diagnostic/nfc.mjs";

test("test token uses 128 random bits and distinct namespace", () => {
  const token = generateTestToken((buffer) => buffer.fill(0xab));
  assert.equal(token, "MNPTEST:1:" + "ab".repeat(16));
  assert.match(token, TOKEN_PATTERN);
  assert.equal(token.startsWith("MNP:1:J:"), false);
});

test("exact comparison rejects other tags", () => {
  const token = "MNPTEST:1:" + "a1".repeat(16);
  assert.equal(isExpectedToken(token, token), true);
  assert.equal(isExpectedToken(token.toUpperCase(), token), false);
  assert.equal(isExpectedToken("MNP:1:J:" + "a1".repeat(16), token), false);
  assert.equal(isExpectedToken(token, "invalid"), false);
});

test("NDEF text decoding ignores non-text records", () => {
  const message = { records: [
    { recordType: "url", data: new TextEncoder().encode("https://example.com") },
    { recordType: "text", encoding: "utf-8", data: new TextEncoder().encode("hola") },
  ] };
  assert.equal(readTextRecord(message), "hola");
  assert.equal(readTextRecord({ records: [] }), null);
  assert.equal(readTextRecord({ records: [
    { recordType: "text", encoding: "utf-8", data: new Uint8Array([0xff]) },
  ] }), null);
});

test("NFC errors have recoverable Spanish guidance", () => {
  assert.match(describeNfcError({ name: "NotAllowedError" }), /Permiso/);
  assert.match(describeNfcError({ name: "AbortError" }), /cancelada/);
  assert.match(describeNfcError({ name: "NotSupportedError" }), /compatible/);
  assert.match(describeNfcError({ name: "UnknownError" }), /no clasificado/);
});

test("public diagnostic hides NFC tokens and does not assert unverified success", () => {
  const state = {
    token: "MNPTEST:1:" + "ed".repeat(16),
    startedAt: "2026-11-07T00:00:00Z",
    writeConfirmedAt: "2026-11-07T00:01:00Z",
    firstReadAt: null, afterRestartAt: null, restartDeclared: false,
    events: [{ at: "2026-11-07T00:02:00Z", message: "intentó leer " + "MNPTEST:1:" + "ed".repeat(16) }],
  };
  const report = publicDiagnostic(state, {
    secure: true, api: true, visible: true,
    userAgent: "Chrome", origin: "http://localhost:8080",
  });
  assert.equal(report.evidence.all_checkpoints_recorded, false);
  assert.equal(JSON.stringify(report).includes(state.token), false);
  assert.equal(report.environment.secure_context, true);
});

test("report requires all physical checkpoints and manual restart declaration", () => {
  const state = {
    startedAt: "2026-11-07T00:00:00Z",
    writeConfirmedAt: "2026-11-07T00:01:00Z",
    firstReadAt: "2026-11-07T00:02:00Z",
    afterRestartAt: "2026-11-07T00:03:00Z",
    restartDeclared: false, events: [],
  };
  const env = { secure: true, api: true, visible: true };
  assert.equal(publicDiagnostic(state, env).evidence.all_checkpoints_recorded, false);
  state.restartDeclared = true;
  assert.equal(publicDiagnostic(state, env).evidence.all_checkpoints_recorded, true);
});
