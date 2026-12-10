import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  CLASSIFICATION_OPTIONS,
  EMPTY_INBOX_FILTERS,
  SCAN_STATE_OPTIONS,
  classificationLabel,
  describeReviewReasons,
  hasActiveInboxFilters,
  inboxFilterQuery,
  mergeInboxPage,
  scanStateLabel,
} from "../src/lib/inbox-triage.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, "..", "..", "..");

test("UX inbox: review reason codes render as plain language; unknown codes still flag review", () => {
  assert.deepEqual(describeReviewReasons([]), []);
  assert.deepEqual(describeReviewReasons(["attachment_blocked", "inquiry_review_required"]), [
    "Attachment blocked by security scan",
    "Extracted inquiry needs human review",
  ]);
  assert.deepEqual(describeReviewReasons(["future_code", "__proto__"]), [
    "Needs review (unrecognized reason)",
    "Needs review (unrecognized reason)",
  ]);
});

test("UX inbox: filter query is allowlisted and URL-encoded by construction", () => {
  assert.equal(inboxFilterQuery(EMPTY_INBOX_FILTERS), "");
  assert.equal(
    inboxFilterQuery({ scanState: "partial_blocked", classification: "rfq" }),
    "?scan_state=partial_blocked&classification=rfq",
  );
  assert.equal(inboxFilterQuery({ scanState: "clean&tenant=x", classification: "drop" }), "");
  assert.equal(hasActiveInboxFilters({ scanState: "", classification: "pending" }), true);
  assert.equal(hasActiveInboxFilters({ scanState: "bogus", classification: "" }), false);
});

test("UX inbox: paging cursor is encoded and combines with filters", () => {
  assert.equal(inboxFilterQuery(EMPTY_INBOX_FILTERS, null), "");
  assert.equal(inboxFilterQuery(EMPTY_INBOX_FILTERS, "a.b&c=d"), "?cursor=a.b%26c%3Dd");
  assert.equal(
    inboxFilterQuery({ scanState: "clean", classification: "" }, "abc.def"),
    "?scan_state=clean&cursor=abc.def",
  );
});

test("UX inbox: appended pages keep order and never repeat a row", () => {
  const first = [{ id: "a", v: 1 }, { id: "b", v: 1 }];
  const next = [{ id: "b", v: 2 }, { id: "c", v: 1 }];
  assert.deepEqual(mergeInboxPage(first, next), [
    { id: "a", v: 1 },
    { id: "b", v: 2 },
    { id: "c", v: 1 },
  ]);
  assert.deepEqual(first, [{ id: "a", v: 1 }, { id: "b", v: 1 }], "inputs are not mutated");
});

test("UX inbox: labels cover every option and unknown values are marked unrecognized", () => {
  assert.equal(scanStateLabel("partial_blocked"), "Partially blocked");
  assert.equal(classificationLabel("rfq"), "RFQ");
  assert.equal(scanStateLabel(""), "Unrecognized scan state");
  assert.equal(classificationLabel("<b>x</b>"), "Unrecognized type");
});

test("UX inbox: filter options match the backend's allowlisted query values", () => {
  const schemas = fs.readFileSync(path.join(repoRoot, "backend", "app", "inbox", "schemas.py"), "utf8");
  const literalValues = (name) => {
    const match = schemas.match(new RegExp(`${name} = Literal\\[([^\\]]+)\\]`));
    assert.ok(match, `${name} Literal not found`);
    return [...match[1].matchAll(/"([a-z_]+)"/g)].map((m) => m[1]).sort();
  };
  const optionValues = (options) => options.map((o) => o.value).filter(Boolean).sort();
  assert.deepEqual(optionValues(SCAN_STATE_OPTIONS), literalValues("EmailScanStateFilter"));
  assert.deepEqual(optionValues(CLASSIFICATION_OPTIONS), literalValues("EmailClassificationFilter"));
});
