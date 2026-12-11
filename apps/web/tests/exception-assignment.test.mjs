import assert from "node:assert/strict";
import test from "node:test";

import { describeHistory } from "../src/lib/discrepancy.ts";
import { memberDisplayName } from "../src/lib/exception-assignment.ts";

const USER = "11111111-1111-4111-8111-111111111111";

test("a member is named, and an unknown member is not guessed", () => {
  const assignees = [{ user_id: USER, display_name: "Sample Person", role: "reviewer" }];
  assert.equal(memberDisplayName(USER, assignees), "Sample Person");
  assert.equal(memberDisplayName(USER, []), "User 11111111");
});

test("history exposes who an exception was assigned to", () => {
  const [assigned, malformed, opened] = describeHistory([
    { action: "assigned", actor_id: USER, assigned_to: USER, at: "2026-12-01T10:00:00Z" },
    { action: "assigned", actor_id: USER, assigned_to: "<b>x</b>" },
    { action: "opened", actor_id: USER },
  ]);
  assert.equal(assigned.assignedToId, USER);
  assert.equal(malformed.assignedToId, null);
  assert.equal(opened.assignedToId, null);
});
