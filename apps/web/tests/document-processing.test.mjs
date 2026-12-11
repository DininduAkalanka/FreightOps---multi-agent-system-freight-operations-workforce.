import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_COMPARE,
  canProcessDocuments,
  checkDocumentText,
  comparisonSummary,
  extractedFields,
  isComparable,
  isProcessable,
  matchStatusLabel,
  toggleSelection,
} from "../src/lib/document-processing.ts";

test("processing is offered only to the roles the API permits", () => {
  for (const role of ["coordinator", "reviewer", "manager"]) {
    assert.equal(canProcessDocuments(role), true);
  }
  for (const role of ["pricing_officer", "tenant_admin", "", "MANAGER"]) {
    assert.equal(canProcessDocuments(role), false);
  }
});

test("only scanned, ready documents are processable and only identified ones comparable", () => {
  const ready = { scan_state: "clean", parse_status: "ready_for_extraction", doc_type: "unknown" };
  assert.equal(isProcessable(ready), true);
  assert.equal(isComparable(ready), false);
  assert.equal(isComparable({ ...ready, doc_type: "packing_list" }), true);
  assert.equal(isProcessable({ ...ready, scan_state: "blocked" }), false);
  assert.equal(isProcessable({ ...ready, scan_state: "new_state" }), false);
  for (const status of ["deleted", "registered", "blocked"]) {
    assert.equal(isComparable({ ...ready, doc_type: "pod", parse_status: status }), false);
  }
});

test("document text is checked against the API limits", () => {
  assert.equal(checkDocumentText("Gross Weight: 1 kg"), null);
  assert.match(checkDocumentText("    a    "), /at least 5/);
  assert.equal(checkDocumentText("x".repeat(200_000)), null);
  assert.match(checkDocumentText("x".repeat(200_001)), /too long/);
});

test("missing values and units are stated, never invented", () => {
  const empty = {
    external_ref: null,
    origin_code: null,
    destination_code: null,
    gross_weight: null,
    net_weight: null,
    weight_unit: null,
    package_count: null,
    currency: null,
    total_amount: null,
  };
  assert.ok(extractedFields(empty).every((field) => field.value === "Not found"));
  const values = Object.fromEntries(
    extractedFields({ ...empty, gross_weight: "350", package_count: 0, total_amount: "9.5" }).map(
      (field) => [field.label, field.value],
    ),
  );
  assert.equal(values["Gross weight"], "350 (unit unknown)");
  assert.equal(values["Package count"], "0");
  assert.equal(values["Total"], "(currency unknown) 9.5");
  assert.match(matchStatusLabel("surprise"), /Unrecognized/);
});

test("selection toggles and never exceeds the comparison limit", () => {
  assert.deepEqual(toggleSelection([], "a"), ["a"]);
  assert.deepEqual(toggleSelection(["a", "b"], "a"), ["b"]);
  const full = Array.from({ length: MAX_COMPARE }, (_, i) => `d${i}`);
  assert.deepEqual(toggleSelection(full, "extra"), full);
  assert.equal(toggleSelection(full, "d0").length, MAX_COMPARE - 1);
});

test("the comparison summary separates new from already recorded exceptions", () => {
  const summary = (matched, mismatched, opened, recorded) =>
    comparisonSummary({
      matched_fields: Array(matched),
      mismatches: Array(mismatched),
      exceptions_opened: Array(opened),
      exceptions_already_recorded: Array(recorded),
    });
  assert.equal(summary(0, 0, 0, 0), "These documents have no values in common to compare.");
  assert.equal(summary(1, 0, 0, 0), "No mismatches in 1 field.");
  assert.equal(summary(0, 1, 1, 0), "1 mismatch found; 1 new exception opened.");
  assert.equal(
    summary(2, 3, 2, 1),
    "3 mismatches found; 2 new exceptions opened; 1 already recorded.",
  );
});
