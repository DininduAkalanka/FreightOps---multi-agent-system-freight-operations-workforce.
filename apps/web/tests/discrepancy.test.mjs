import assert from "node:assert/strict";
import test from "node:test";

import {
  NOT_COMPARABLE,
  buildMismatchResolution,
  describeHistory,
  parseMismatch,
} from "../src/lib/discrepancy.ts";

const DOC_A = "11111111-1111-4111-8111-111111111111";
const DOC_B = "22222222-2222-4222-8222-222222222222";
const mismatch = (evidence, kind = "document_mismatch") =>
  parseMismatch({ kind, evidence_json: evidence });
const valid = { field_name: "gross_weight", values: { [DOC_A]: "350 kg", [DOC_B]: "380 kg" } };

test("a valid mismatch exposes each document's value and how it was compared", () => {
  const parsed = mismatch(valid);
  assert.equal(parsed.fieldLabel, "Gross weight");
  assert.match(parsed.comparisonNote, /never compared with net weight/);
  assert.deepEqual(parsed.values, [
    { documentId: DOC_A, value: "350 kg" },
    { documentId: DOC_B, value: "380 kg" },
  ]);
});

test("anything that is not a complete mismatch falls back to the plain view", () => {
  assert.equal(mismatch(valid, "customs_hold"), null);
  for (const evidence of [
    {},
    null,
    { field_name: "gross_weight" },
    { field_name: "constructor", values: valid.values },
    { field_name: "unknown_field", values: valid.values },
    { field_name: "gross_weight", values: [] },
    { field_name: "gross_weight", values: { [DOC_A]: "350 kg" } },
    { field_name: "gross_weight", values: { [DOC_A]: "350 kg", "not-an-id": "380 kg" } },
    { field_name: "gross_weight", values: { [DOC_A]: "350 kg", [DOC_B]: { x: 1 } } },
    { field_name: "gross_weight", values: { [DOC_A]: "350 kg", [DOC_B]: " " } },
  ]) {
    assert.equal(mismatch(evidence), null, JSON.stringify(evidence));
  }
});

test("only offered choices produce a resolution", () => {
  const parsed = mismatch(valid);
  assert.deepEqual(buildMismatchResolution(parsed, DOC_B), {
    decision: "confirm_value",
    document_id: DOC_B,
  });
  assert.deepEqual(buildMismatchResolution(parsed, NOT_COMPARABLE), { decision: "not_comparable" });
  assert.equal(buildMismatchResolution(parsed, ""), null);
  assert.equal(
    buildMismatchResolution(parsed, "33333333-3333-4333-8333-333333333333"),
    null,
  );
});

test("history keeps order, separates people from the system and skips malformed entries", () => {
  const entries = describeHistory([
    { action: "opened", actor_id: "doc-comparator", at: "2026-12-11T05:00:00Z" },
    {
      action: "resolved",
      actor_id: DOC_A,
      at: "2026-12-11T06:00:00Z",
      reason: "Scale slip",
      evidence: { decision: "confirm_value", value: "380 kg" },
    },
    { action: "resolved", evidence: { decision: "not_comparable" } },
    { action: "__proto__" },
    null,
    { actor_id: DOC_A },
  ]);
  assert.deepEqual(
    entries.map((e) => [e.action, e.actorId, e.decision]),
    [
      ["Opened", null, null],
      ["Resolved", DOC_A, "Confirmed value: 380 kg"],
      ["Resolved", null, "Marked as not comparable"],
      ["Unrecognized change", null, null],
    ],
  );
});
