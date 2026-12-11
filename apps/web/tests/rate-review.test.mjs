import assert from "node:assert/strict";
import test from "node:test";

import { buildApiProblemError } from "../src/lib/api-problem.ts";
import { describeRateImportError, rateValidity } from "../src/lib/rate-review.ts";

test("an import problem names the row and column", () => {
  assert.equal(
    describeRateImportError({ field: "row[3].unit_amount", reason: "Invalid decimal format" }),
    "Row 3, unit amount: Invalid decimal format",
  );
  assert.equal(
    describeRateImportError({ field: "csv_content", reason: "Missing CSV header row" }),
    "Missing CSV header row",
  );
});

test("field errors are read from a problem body, bounded and cleaned", () => {
  const headers = { get: () => null };
  const error = buildApiProblemError(
    "Rate CSV import",
    422,
    {
      errors: [
        { field: "row[2].mode", reason: "bad\u0007 mode" },
        { field: 5, reason: "x" },
        null,
        ...Array.from({ length: 500 }, () => ({ field: "f", reason: "r".repeat(5000) })),
      ],
    },
    headers,
  );
  assert.deepEqual(error.fieldErrors[0], { field: "row[2].mode", reason: "bad mode" });
  assert.ok(error.fieldErrors.length <= 101);
  assert.ok(error.fieldErrors.every((entry) => entry.reason.length <= 200));
  assert.deepEqual(buildApiProblemError("X", 500, { errors: "no" }, headers).fieldErrors, []);
});

test("rate validity includes both end dates", () => {
  assert.equal(rateValidity("2026-01-01", "2026-12-31", "2026-12-31"), "current");
  assert.equal(rateValidity("2026-01-01", "2026-12-30", "2026-12-31"), "expired");
  assert.equal(rateValidity("2027-01-01", "2027-12-31", "2026-12-31"), "future");
});
