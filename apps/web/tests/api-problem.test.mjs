import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  ApiProblemError,
  buildApiProblemError,
  buildNetworkProblemError,
  classifyApiError,
  fetchOrNetworkProblem,
  parseRetryAfter,
  toApiProblemError,
} from "../src/lib/api-problem.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

function headers(map = {}) {
  const lower = Object.fromEntries(Object.entries(map).map(([k, v]) => [k.toLowerCase(), v]));
  return { get: (name) => lower[name.toLowerCase()] ?? null };
}

test("UX/SEC-12: 429 RATE_LIMITED shows backend detail, retry hint and support reference", () => {
  const err = buildApiProblemError(
    "Inbox lookup",
    429,
    {
      code: "RATE_LIMITED",
      detail: "Request rate limit of 600 per minute exceeded. Retry after 7 seconds.",
      trace_id: "trace-abc-123",
    },
    headers({ "Retry-After": "7" }),
  );
  assert.ok(err instanceof ApiProblemError);
  assert.ok(err instanceof Error);
  assert.equal(err.kind, "rate_limited");
  assert.equal(err.status, 429);
  assert.equal(err.code, "RATE_LIMITED");
  assert.equal(err.retryAfterSeconds, 7);
  assert.equal(err.traceId, "trace-abc-123");
  assert.match(err.message, /^Inbox lookup failed \(429 RATE_LIMITED\): Request rate limit/);
  assert.match(err.message, /Retry in 7s\./);
  assert.match(err.message, /Reference: trace-abc-123\.$/);
});

test("UX: AI quota 429 is classified as quota-paused, not throttling", () => {
  const err = buildApiProblemError("Email extraction", 429, { code: "AI_QUOTA_EXCEEDED" }, headers());
  assert.equal(err.kind, "quota_paused");
  assert.match(err.message, /Manual workflows remain available/);
});

test("UX: status codes stay visible for E2E/support and map to UX states", () => {
  const cases = [
    [401, "unauthenticated"],
    [403, "permission_denied"],
    [404, "not_found"],
    [409, "conflict"],
    [413, "validation"],
    [415, "validation"],
    [422, "validation"],
    [500, "server_error"],
    [503, "unavailable"],
    [418, "unknown"],
  ];
  for (const [status, kind] of cases) {
    assert.equal(classifyApiError(status, null), kind, `status ${status}`);
    const err = buildApiProblemError("Quote submit", status, null, headers());
    assert.ok(err.message.includes(`(${status}`), `message keeps status ${status}`);
  }
});

test("TC-35: untrusted bodies are bounded, control characters stripped, bad codes and trace IDs dropped", () => {
  const long = "x".repeat(1000);
  const err = buildApiProblemError(
    "Quote export",
    422,
    { code: "<script>", detail: `line1\n\u0007line2 ${long}`, trace_id: "bad id with spaces" },
    headers({ "X-Request-ID": "req-777" }),
  );
  assert.equal(err.code, null);
  assert.ok(err.detail !== null && err.detail.length <= 300);
  assert.ok(!/[\u0000-\u001f]/.test(err.detail));
  assert.ok(err.detail.startsWith("line1 line2"));
  assert.equal(err.traceId, "req-777", "falls back to validated X-Request-ID header");
  assert.ok(!err.message.includes("<script>"));
});

test("UX: non-object bodies fall back to a role-safe hint per state", () => {
  for (const body of [null, "plain text", ["array"], 42]) {
    const err = buildApiProblemError("Shipment update", 409, body, headers());
    assert.equal(err.code, null);
    assert.equal(err.detail, null);
    assert.match(err.message, /^Shipment update failed \(409\): The record changed since it was loaded/);
  }
});

test("Retry-After parsing supports delta-seconds and HTTP-date with bounds", () => {
  const now = Date.parse("2026-12-09T12:00:00Z");
  assert.equal(parseRetryAfter("15", now), 15);
  assert.equal(parseRetryAfter(" 0 ", now), 0);
  assert.equal(parseRetryAfter("999999999", now), 86400);
  assert.equal(parseRetryAfter("Wed, 09 Dec 2026 12:00:30 GMT", now), 30);
  assert.equal(parseRetryAfter("Wed, 09 Dec 2026 11:00:00 GMT", now), 0);
  assert.equal(parseRetryAfter("soon", now), null);
  assert.equal(parseRetryAfter("", now), null);
  assert.equal(parseRetryAfter(null, now), null);
});

test("toApiProblemError reads JSON problem bodies but never surfaces raw HTML/text", async () => {
  const problem = new Response(
    JSON.stringify({ code: "SELF_APPROVAL_FORBIDDEN", detail: "Creator cannot approve.", trace_id: "t-1" }),
    { status: 403, headers: { "content-type": "application/problem+json" } },
  );
  const fromJson = await toApiProblemError("Approval decision", problem);
  assert.equal(fromJson.code, "SELF_APPROVAL_FORBIDDEN");
  assert.match(fromJson.message, /^Approval decision failed \(403 SELF_APPROVAL_FORBIDDEN\): Creator cannot approve\./);

  const html = new Response("<html><body>proxy error stack trace</body></html>", {
    status: 502,
    headers: { "content-type": "text/html" },
  });
  const fromHtml = await toApiProblemError("Quote list", html);
  assert.equal(fromHtml.detail, null);
  assert.ok(!fromHtml.message.includes("<html>"));
  assert.match(fromHtml.message, /^Quote list failed \(502\): An unexpected server error occurred\./);

  const broken = new Response("{not json", {
    status: 500,
    headers: { "content-type": "application/json" },
  });
  const fromBroken = await toApiProblemError("Usage lookup", broken);
  assert.equal(fromBroken.detail, null);
});

test("api-client routes every failed response through the typed problem parser", () => {
  const source = fs.readFileSync(path.join(webRoot, "src", "lib", "api-client.ts"), "utf8");
  assert.ok(!source.includes("throw new Error("), "raw Error throws must not return");
  assert.ok(!source.includes("errText"), "raw response bodies must not be surfaced");
  const typedThrows = source.match(/throw await toApiProblemError\("/g) ?? [];
  assert.ok(typedThrows.length >= 52, `expected >= 52 typed throw sites, got ${typedThrows.length}`);
});

test("UX offline: transport failures become a typed network problem without raw error text", async () => {
  const failing = async () => {
    throw new TypeError("Failed to fetch http://internal-api.local:8000");
  };
  await assert.rejects(
    fetchOrNetworkProblem("Inbox lookup", "http://api.example.invalid/x", undefined, failing),
    (err) => {
      assert.ok(err instanceof ApiProblemError);
      assert.equal(err.kind, "network");
      assert.equal(err.status, 0);
      assert.equal(err.code, null);
      assert.match(err.message, /^Inbox lookup failed \(network\): The FreightOps API could not be reached/);
      assert.match(err.message, /reload to confirm the current state before retrying/);
      assert.ok(!err.message.includes("internal-api"), "raw transport error text must not leak");
      return true;
    },
  );
  assert.equal(buildNetworkProblemError("Quote export").kind, "network");
});

test("UX offline: caller aborts are rethrown unchanged and are never reported as outages", async () => {
  const abort = new DOMException("The operation was aborted.", "AbortError");
  const aborting = async () => {
    throw abort;
  };
  await assert.rejects(
    fetchOrNetworkProblem("Backend capability probe", "http://api.example.invalid/x", undefined, aborting),
    (err) => err === abort,
  );
});

test("UX offline: successful and HTTP-error responses pass through untouched", async () => {
  const calls = [];
  const response = new Response("{}", { status: 503 });
  const ok = async (url, init) => {
    calls.push([url, init]);
    return response;
  };
  const init = { method: "POST" };
  const result = await fetchOrNetworkProblem("Rate import", "http://api.example.invalid/r", init, ok);
  assert.equal(result, response, "HTTP errors stay on the problem-details path");
  assert.deepEqual(calls, [["http://api.example.invalid/r", init]]);
});

test("api-client sends every request through the network-aware wrapper with its action label", () => {
  const source = fs.readFileSync(path.join(webRoot, "src", "lib", "api-client.ts"), "utf8");
  assert.ok(!/await fetch\(/.test(source), "raw fetch calls must not return");
  const wrapped = source.match(/await apiFetch\("/g) ?? [];
  const typedThrows = source.match(/throw await toApiProblemError\("/g) ?? [];
  assert.equal(wrapped.length, typedThrows.length, "each request pairs with one typed error path");
  assert.ok(wrapped.length >= 52, `expected >= 52 wrapped requests, got ${wrapped.length}`);
});
