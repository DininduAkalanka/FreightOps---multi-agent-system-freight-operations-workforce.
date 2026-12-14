import assert from "node:assert/strict";
import test from "node:test";

import { buildManualInquiry, EMPTY_INQUIRY_DRAFT } from "../src/lib/manual-inquiry-draft.ts";

const draft = (changes) => ({ ...EMPTY_INQUIRY_DRAFT, ...changes });
const errorOf = (changes) => buildManualInquiry(draft(changes)).error;

test("a full request is sent with normalized codes and exact amounts", () => {
  assert.deepEqual(
    buildManualInquiry(
      draft({
        mode: "ocean",
        originCode: " cnsha ",
        destinationType: "IATA",
        destinationCode: "lax",
        grossWeight: "1200.50",
        weightUnit: "lbs",
        volume: "2.5",
        commodity: " Machine parts ",
        packageCount: "12",
        incoterm: "fob",
        readinessDate: "2027-01-15",
      }),
    ).request,
    {
      mode: "ocean",
      origin_code: "CNSHA",
      origin_namespace: "UNLOCODE",
      destination_code: "LAX",
      destination_namespace: "IATA",
      gross_weight: "1200.50",
      weight_unit: "lbs",
      volume: "2.5",
      volume_unit: "cbm",
      commodity: "Machine parts",
      package_count: 12,
      incoterm: "FOB",
      readiness_date: "2027-01-15",
    },
  );
});

test("empty fields stay out of the request so the review shows them as missing", () => {
  assert.deepEqual(buildManualInquiry(draft({ mode: "air" })).request, { mode: "air" });
  assert.equal(errorOf({}), "Enter at least one detail of the request.");
  assert.equal(errorOf({ commodity: "   " }), "Enter at least one detail of the request.");
});

test("values that cannot be priced or read exactly are refused", () => {
  assert.match(errorOf({ mode: "sea" }), /Transport mode/);
  assert.match(errorOf({ originCode: "CNSHA", originType: "ZIP" }), /Origin: choose the type/);
  assert.match(errorOf({ destinationCode: "X".repeat(33) }), /Destination: the code is over 32/);
  for (const weight of ["0", "-5", "1,200", "1e3", "12.1234567", "abc"]) {
    assert.match(errorOf({ grossWeight: weight }), /Gross weight: enter a number/, weight);
  }
  assert.match(errorOf({ grossWeight: "10", weightUnit: "stone" }), /Gross weight: choose a unit/);
  assert.match(errorOf({ volume: "0" }), /Volume/);
  for (const count of ["0", "1.5", "-1", "12345678"]) {
    assert.match(errorOf({ packageCount: count }), /Packages/, count);
  }
  assert.match(errorOf({ commodity: "x".repeat(201) }), /Commodity/);
  assert.match(errorOf({ incoterm: "x".repeat(17) }), /Incoterm/);
  assert.match(errorOf({ readinessDate: "15/01/2027" }), /Ready date/);
});
