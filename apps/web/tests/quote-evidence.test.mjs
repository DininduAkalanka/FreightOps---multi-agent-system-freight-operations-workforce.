import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  blockedDetail,
  canRecalculateQuote,
  canSubmitRevision,
  describeQuoteInputs,
  hasFirmPrice,
  listBlockedFields,
  quoteExpiryState,
  recalculationWarning,
} from "../src/lib/quote-evidence.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("quote inputs show only allowlisted values, verbatim and in a fixed order", () => {
  const rows = describeQuoteInputs({
    tax_rate: "0.0800",
    internal_note: "must not be displayed",
    mode: "air",
    origin: "IATA:CMB",
    chargeable_qty: "500.000",
    fx_multiplier: "1",
  });
  assert.deepEqual(rows, [
    { label: "Mode", value: "air" },
    { label: "Origin", value: "IATA:CMB" },
    { label: "Chargeable quantity", value: "500.000" },
    { label: "FX multiplier", value: "1" },
    { label: "Tax rate", value: "0.0800" },
  ]);
});

test("quote inputs ignore malformed values and bound long or control-character text", () => {
  assert.deepEqual(describeQuoteInputs({ mode: null, origin: { x: 1 }, service: "  ", tax_rate: NaN }), []);
  const [row] = describeQuoteInputs({ service: `A\u0000B${"x".repeat(500)}` });
  assert.ok(row.value.startsWith("A B"));
  assert.ok(row.value.length <= 161);
  assert.deepEqual(describeQuoteInputs(Object.create({ mode: "inherited" })), []);
});

test("blocked fields come from the recorded snapshot and tolerate malformed entries", () => {
  assert.deepEqual(
    listBlockedFields({
      missing_or_blocked_fields: [
        { field: "gross_weight", reason: "missing" },
        { field: "rate_version_id" },
        { reason: "no field" },
        null,
        "text",
      ],
    }),
    [
      { field: "gross_weight", reason: "missing" },
      { field: "rate_version_id", reason: "unspecified" },
    ],
  );
  assert.deepEqual(listBlockedFields({}), []);
  assert.deepEqual(listBlockedFields({ missing_or_blocked_fields: "gross_weight" }), []);
  const many = Array.from({ length: 50 }, (_, i) => ({ field: `f${i}`, reason: "missing" }));
  assert.equal(listBlockedFields({ missing_or_blocked_fields: many }).length, 20);
  assert.equal(blockedDetail({ blocked_detail: "Rate required." }), "Rate required.");
  assert.equal(blockedDetail({}), null);
});

test("clarification revisions never present placeholder zero totals as a price", () => {
  assert.equal(hasFirmPrice("clarification"), false);
  for (const status of ["draft", "submitted", "approved"]) assert.equal(hasFirmPrice(status), true);
});

test("expiry is inclusive like the server check, and invalid dates are unknown", () => {
  const now = Date.parse("2026-12-10T12:00:00Z");
  assert.equal(quoteExpiryState("2026-12-10T12:00:01Z", now), "valid");
  assert.equal(quoteExpiryState("2026-12-10T12:00:00Z", now), "expired");
  assert.equal(quoteExpiryState("not-a-date", now), "unknown");
});

test("submit is offered only for a draft revision of a draft quote", () => {
  assert.equal(canSubmitRevision("draft", "draft"), true);
  // A rejected revision returns the quote header to draft, but the revision itself is final.
  assert.equal(canSubmitRevision("draft", "rejected"), false);
  assert.equal(canSubmitRevision("pending_approval", "submitted"), false);
  assert.equal(canSubmitRevision("clarification", "clarification"), false);
});

test("only pricing roles may recalculate, and losing an approval is stated first", () => {
  assert.equal(canRecalculateQuote("pricing_officer"), true);
  assert.equal(canRecalculateQuote("reviewer"), false);
  assert.match(recalculationWarning("pending_approval"), /withdraws/);
  assert.match(recalculationWarning("approved"), /approved again/);
  assert.equal(recalculationWarning("draft"), null);
});

test("quote editor renders the required evidence and clears results from another quote", () => {
  const panel = fs.readFileSync(
    path.join(webRoot, "src", "components", "quote-editor-panel.tsx"),
    "utf8",
  );
  for (const required of [
    "latestQuoteRev.subtotal",
    "latestQuoteRev.rule_version",
    "latestQuoteRev.expires_at",
    "latestQuoteRev.rate_version_id",
    "latestQuoteRev.inquiry_revision",
    "Calculation Inputs",
    "Missing or Blocked Fields",
  ]) {
    assert.ok(panel.includes(required), `quote editor must render ${required}`);
  }
  assert.match(panel, /function showQuote\([\s\S]*?setExportedQuote\(null\);[\s\S]*?setOutboundEffects\(\[\]\);/);
  assert.equal(panel.match(/showQuote\(detail\)/g)?.length, 3);
});
