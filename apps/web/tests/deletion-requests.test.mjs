import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  buildDeletionRequest,
  canRunDeletion,
  deletionStatusLabel,
} from "../src/lib/deletion-requests.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const SUBJECT = "33333333-3333-4333-8333-333333333333";
const form = (over = {}) => ({
  subjectType: "customer",
  subjectId: SUBJECT,
  legalBasis: "Customer asked for erasure",
  legalHold: false,
  holdReason: "",
  ...over,
});

test("a complete form becomes the exact request body the server accepts", () => {
  assert.deepEqual(buildDeletionRequest(form({ subjectId: `  ${SUBJECT.toUpperCase()} ` })), {
    payload: {
      subject_type: "customer",
      subject_id: SUBJECT,
      legal_basis: "Customer asked for erasure",
      legal_hold: false,
      hold_reason: null,
    },
  });
  const held = buildDeletionRequest(form({ legalHold: true, holdReason: " Open claim " }));
  assert.equal(held.payload.legal_hold, true);
  assert.equal(held.payload.hold_reason, "Open claim");
});

test("mistakes are caught before any request is sent", () => {
  const cases = [
    [{ subjectType: "shipment" }, "subjectType"],
    [{ subjectId: "not-an-id" }, "subjectId"],
    [{ subjectId: "" }, "subjectId"],
    [{ legalBasis: "  x " }, "legalBasis"],
    [{ legalBasis: "a".repeat(129) }, "legalBasis"],
    [{ legalHold: true, holdReason: "   " }, "holdReason"],
    [{ legalHold: true, holdReason: "r".repeat(501) }, "holdReason"],
  ];
  for (const [over, field] of cases) {
    const result = buildDeletionRequest(form(over));
    assert.equal(result.payload, undefined, field);
    assert.ok(result.errors[field], field);
  }
});

test("a hold reason is dropped when no hold is set", () => {
  const result = buildDeletionRequest(form({ holdReason: "left over" }));
  assert.equal(result.payload.hold_reason, null);
});

test("only a pending request without a hold can be run", () => {
  assert.equal(canRunDeletion({ status: "pending", legal_hold: false }), true);
  assert.equal(canRunDeletion({ status: "pending", legal_hold: true }), false);
  assert.equal(canRunDeletion({ status: "blocked_legal_hold", legal_hold: true }), false);
  assert.equal(canRunDeletion({ status: "executed", legal_hold: false }), false);
});

test("statuses read as plain words", () => {
  assert.equal(deletionStatusLabel("pending"), "Waiting to run");
  assert.equal(deletionStatusLabel("blocked_legal_hold"), "Blocked by legal hold");
  assert.equal(deletionStatusLabel("executed"), "Deleted");
  assert.equal(deletionStatusLabel("something_new"), "something_new");
});

test("the panel creates with a retry key and asks before a permanent deletion", () => {
  const client = fs.readFileSync(path.join(webRoot, "src", "lib", "api-client.ts"), "utf8");
  const at = client.indexOf('await apiFetch("Deletion request creation"');
  assert.ok(at > 0);
  const call = client.slice(at, client.indexOf(";", client.indexOf("\n  }", at)) + 1);
  assert.match(call, /\}, RETRY_SAFE\);$/);
  assert.match(client, /\/api\/v1\/deletion-requests\/\$\{encodeURIComponent\(requestId\)\}\/execute/);
  assert.match(client, /expected_version: expectedVersion/);

  const panel = fs.readFileSync(
    path.join(webRoot, "src", "components", "privacy-governance-panel.tsx"),
    "utf8",
  );
  assert.match(panel, /buildDeletionRequest\(/);
  assert.match(panel, /canRunDeletion\(/);
  // Running is two steps: choose the request, then confirm the permanent deletion.
  assert.match(panel, /confirmingId === dr\.id/);
  assert.match(panel, /Confirm permanent deletion/);
  assert.match(panel, /executeDeletionRequest\(token, tenantId, dr\.id, dr\.version\)/);
});
