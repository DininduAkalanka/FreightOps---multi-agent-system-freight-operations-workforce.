import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  approvalDecisionLabel,
  assessApprovalEvidence,
  findApprovalRevision,
} from "../src/lib/approval-evidence.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");
const NOW = Date.parse("2026-12-09T12:00:00Z");

const approval = {
  quote_revision_id: "rev-2",
  revision_num: 2,
  payload_hash: "a".repeat(64),
  decision: "pending",
  expires_at: "2026-12-10T12:00:00Z",
};
const revisions = [
  { id: "rev-1", revision: 1, payload_hash: "b".repeat(64) },
  { id: "rev-2", revision: 2, payload_hash: "a".repeat(64) },
];

test("UX review queue: approval binds to its revision by ID, never by list position", () => {
  assert.equal(findApprovalRevision(revisions, approval)?.id, "rev-2");
  assert.equal(findApprovalRevision([revisions[0]], approval), null);
});

test("UX review queue: Approve is offered only for a pending request with matching evidence", () => {
  const ok = assessApprovalEvidence(approval, revisions[1], NOW);
  assert.deepEqual(ok, { canApprove: true, problems: [], notices: [] });

  const decided = assessApprovalEvidence({ ...approval, decision: "approved" }, revisions[1], NOW);
  assert.equal(decided.canApprove, false, "decided requests cannot be approved again");
});

test("UX review queue: hash, revision and missing evidence each block approval", () => {
  const hashMismatch = assessApprovalEvidence(
    approval,
    { ...revisions[1], payload_hash: "c".repeat(64) },
    NOW,
  );
  assert.equal(hashMismatch.canApprove, false);
  assert.match(hashMismatch.problems.join(" "), /Payload hash mismatch/);

  const revMismatch = assessApprovalEvidence(approval, { ...revisions[1], revision: 3 }, NOW);
  assert.equal(revMismatch.canApprove, false);
  assert.match(revMismatch.problems.join(" "), /Revision number mismatch/);

  const missing = assessApprovalEvidence(approval, null, NOW);
  assert.equal(missing.canApprove, false);
  assert.match(missing.problems.join(" "), /could not be loaded/);

  const badExpiry = assessApprovalEvidence({ ...approval, expires_at: "soon" }, revisions[1], NOW);
  assert.equal(badExpiry.canApprove, false);
});

test("UX review queue: expiry is a notice (server decides), not a client-clock block", () => {
  const late = assessApprovalEvidence({ ...approval, expires_at: "2026-12-09T11:59:59Z" }, revisions[1], NOW);
  assert.equal(late.canApprove, true);
  assert.match(late.notices.join(" "), /appears to have expired/);
});

test("UX review queue: decision states use plain-language labels", () => {
  assert.equal(approvalDecisionLabel("pending"), "Pending review");
  assert.equal(approvalDecisionLabel("superseded"), "Superseded by a newer revision");
  assert.equal(approvalDecisionLabel("constructor"), "Unrecognized status");
});

test("UX review queue: panel gates Approve on the evidence check and resets reason per request", () => {
  const panel = fs.readFileSync(path.join(webRoot, "src", "components", "review-queue-panel.tsx"), "utf8");
  assert.match(panel, /disabled=\{submitting \|\| loadingEvidence \|\| !assessment\?\.canApprove\}/);
  assert.match(panel, /setReasonInput\(""\);\s*setErrorMessage\(null\);/);
  assert.match(panel, /findApprovalRevision\(detail\.revisions, item\)/);
});
