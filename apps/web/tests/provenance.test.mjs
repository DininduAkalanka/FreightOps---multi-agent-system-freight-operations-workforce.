import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  describeRevisionSource,
  formatAuditTimestamp,
  shortUserRef,
} from "../src/lib/provenance.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

test("FR-08/UX provenance: every backend revision source maps to an explicit AI or human label", () => {
  assert.deepEqual(
    ["ai_extracted", "human_corrected", "manual_fallback"].map((kind) => {
      const { actor, label } = describeRevisionSource(kind);
      return [kind, actor, label];
    }),
    [
      ["ai_extracted", "ai", "AI-proposed"],
      ["human_corrected", "human", "Human-corrected"],
      ["manual_fallback", "human", "Manual entry (no AI values)"],
    ],
  );
  assert.match(describeRevisionSource("ai_extracted").description, /Not trusted until a person/);
});

test("FR-08/UX provenance: unknown sources are flagged unverified and never echo unsafe values", () => {
  const future = describeRevisionSource("partner_import");
  assert.equal(future.actor, "unknown");
  assert.equal(future.label, "Unrecognized source (partner_import)");
  assert.match(future.description, /unverified/);
  assert.equal(describeRevisionSource("<img src=x>").label, "Unrecognized source (invalid)");
  assert.equal(describeRevisionSource("constructor").actor, "unknown", "no prototype lookups");
  assert.equal(describeRevisionSource("__proto__").label, "Unrecognized source (invalid)");
});

test("FR-08 audit display: timestamps are UTC and stable; user references are short", () => {
  assert.equal(formatAuditTimestamp("2026-12-09T14:03:59.123+02:00"), "2026-12-09 12:03 UTC");
  assert.equal(formatAuditTimestamp("not-a-date"), "unknown time");
  assert.equal(formatAuditTimestamp(null), "unknown time");
  assert.equal(shortUserRef("0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0"), "user 0f1e2d3c");
  assert.equal(shortUserRef(null), "system");
});

test("FR-08/UX provenance: inquiry review shows current provenance and full revision history", () => {
  const panel = fs.readFileSync(
    path.join(webRoot, "src", "components", "inquiry-review-panel.tsx"),
    "utf8",
  );
  assert.match(panel, /describeRevisionSource\(latestRevision\.source_kind\)/);
  assert.match(panel, /selectedInquiry\.revisions\]\.reverse\(\)\.map/);
  assert.match(panel, /Human confirmation:/);
});
