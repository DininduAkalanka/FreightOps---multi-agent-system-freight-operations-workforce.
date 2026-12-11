import assert from "node:assert/strict";
import test from "node:test";

import {
  formatInvitationCode,
  invitationStatusLabel,
  looksLikeEmail,
  parseInvitationCode,
} from "../src/lib/invitations.ts";

const TENANT = "11111111-1111-4111-8111-111111111111";
const INVITATION = "22222222-2222-4222-8222-222222222222";

test("an invitation code round-trips and tolerates surrounding spaces", () => {
  const code = formatInvitationCode(TENANT, INVITATION);
  assert.deepEqual(parseInvitationCode(`  ${code}\n`), {
    tenantId: TENANT,
    invitationId: INVITATION,
  });
});

test("malformed invitation codes are rejected before any request", () => {
  for (const bad of [
    "",
    TENANT,
    `${TENANT}.`,
    `${TENANT}.${INVITATION}.x`,
    `${TENANT}/${INVITATION}`,
    `${TENANT}.../../../me`,
  ]) {
    assert.equal(parseInvitationCode(bad), null, bad);
  }
});

test("obvious email mistakes are caught", () => {
  assert.equal(looksLikeEmail(" person@company.example "), true);
  for (const bad of ["", "person", "person@", "@company.example", "a b@c.example", "a@b@c.example", "a@b"]) {
    assert.equal(looksLikeEmail(bad), false, bad);
  }
});

test("unknown invitation statuses are not guessed", () => {
  assert.equal(invitationStatusLabel("revoked"), "Cancelled");
  assert.equal(invitationStatusLabel("constructor"), "Unrecognized status");
});
