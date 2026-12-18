import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createRetryKeys, retrySafeFetch } from "../src/lib/retry-keys.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
// The server accepts 1-128 letters, digits, ".", "_", ":" and "-".
const SERVER_KEY = /^[A-Za-z0-9._:-]{1,128}$/;
const URL_A = "http://api.example.invalid/api/v1/shipments";
const init = (body, tenant = "tenant-a") => ({
  method: "POST",
  headers: { "Content-Type": "application/json", "X-Tenant-ID": tenant },
  body,
});

function fakeSend(outcomes) {
  const sent = [];
  const send = async (input, options) => {
    sent.push(options.headers["Idempotency-Key"]);
    const next = outcomes.shift();
    if (next instanceof Error) throw next;
    return new Response(null, { status: next });
  };
  return { sent, send };
}

test("the same change sent again reuses its key; keys suit the server", () => {
  const keys = createRetryKeys();
  const first = keys.keyFor("scope-1");
  assert.match(first, SERVER_KEY);
  assert.equal(keys.keyFor("scope-1"), first);
  assert.notEqual(keys.keyFor("scope-2"), first);
});

test("a retry after a lost answer reuses the key, so the server creates once", async () => {
  const keys = createRetryKeys();
  const { sent, send } = fakeSend([new TypeError("network down"), 201]);
  await assert.rejects(retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send));
  const ok = await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
  assert.equal(ok.status, 201);
  assert.equal(sent[0], sent[1]);
});

test("after success the next identical create is a new one", async () => {
  const keys = createRetryKeys();
  const { sent, send } = fakeSend([201, 201]);
  await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
  await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
  assert.notEqual(sent[0], sent[1]);
});

test("only answers that prove nothing was created release the key", async () => {
  for (const [status, released] of [
    [201, true],
    [422, true],
    [403, true],
    [409, false],
    [500, false],
    [503, false],
  ]) {
    const keys = createRetryKeys();
    const { sent, send } = fakeSend([status, 201]);
    await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
    await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
    assert.equal(sent[0] !== sent[1], released, `status ${status}`);
  }
});

test("a changed body, another route or another workspace gets its own key", async () => {
  const keys = createRetryKeys();
  const { sent, send } = fakeSend([500, 500, 500, 500]);
  await retrySafeFetch(keys, URL_A, init('{"ref":"A"}'), send);
  await retrySafeFetch(keys, URL_A, init('{"ref":"B"}'), send);
  await retrySafeFetch(keys, `${URL_A}x`, init('{"ref":"A"}'), send);
  await retrySafeFetch(keys, URL_A, init('{"ref":"A"}', "tenant-b"), send);
  assert.equal(new Set(sent).size, 4);
});

test("the key store stays small", () => {
  const keys = createRetryKeys(3);
  const oldest = keys.keyFor("s0");
  for (const scope of ["s1", "s2", "s3"]) keys.keyFor(scope);
  assert.notEqual(keys.keyFor("s0"), oldest);
});

test("caller headers are kept and the key is added", async () => {
  const keys = createRetryKeys();
  let seen;
  await retrySafeFetch(keys, URL_A, init("{}"), async (_input, options) => {
    seen = options.headers;
    return new Response(null, { status: 201 });
  });
  assert.equal(seen["X-Tenant-ID"], "tenant-a");
  assert.match(seen["Idempotency-Key"], SERVER_KEY);
});

test("every create the server makes retry-safe is sent with a key", () => {
  const source = fs.readFileSync(path.join(webRoot, "src", "lib", "api-client.ts"), "utf8");
  for (const action of [
    "Manual request entry",
    "Quote creation",
    "Customer creation",
    "Shipment creation",
    "Invitation",
    "Rate CSV import",
    "Create SOP",
    "Reconciliation",
  ]) {
    const at = source.indexOf(`await apiFetch("${action}"`);
    assert.ok(at > 0, action);
    // The call ends where its options object closes at the call's own indentation.
    const close = source.indexOf("\n  }", at);
    const call = source.slice(at, source.indexOf(";", close) + 1);
    assert.match(call, /\}, RETRY_SAFE\);$/, action);
  }
});
