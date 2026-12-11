import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  MAX_AI_LIMIT,
  MEMBER_ROLE_OPTIONS,
  appendPage,
  assessQuota,
  canChangeMemberRoles,
  canViewAdminRecords,
  describeAuditActor,
  memberRoleLabel,
  parseAiLimit,
  policyResultLabel,
} from "../src/lib/admin-workspace.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (...parts) => fs.readFileSync(path.join(webRoot, "src", ...parts), "utf8");

test("admin records are offered only to the roles the API permits", () => {
  for (const role of ["tenant_admin", "manager"]) assert.equal(canViewAdminRecords(role), true);
  for (const role of ["coordinator", "pricing_officer", "reviewer", "", "TENANT_ADMIN"]) {
    assert.equal(canViewAdminRecords(role), false);
  }
});

test("unknown roles, results and actors are never guessed", () => {
  assert.equal(memberRoleLabel("pricing_officer"), "Pricing officer");
  assert.equal(memberRoleLabel("superuser"), "Unrecognized");
  assert.equal(memberRoleLabel("constructor"), "Unrecognized");
  assert.equal(policyResultLabel("denied"), "Denied");
  assert.equal(policyResultLabel("toString"), "Unrecognized");
  assert.equal(describeAuditActor("user", "12345678-aaaa"), "User 12345678");
  assert.equal(describeAuditActor("system", "quota-enforcer"), "System (quota-enforcer)");
  assert.equal(describeAuditActor("worker", "w1"), "Worker (w1)");
  assert.equal(describeAuditActor("other", "x"), "Unrecognized actor");
});

test("quota assessment warns near the limit and treats zero as exhausted", () => {
  const q = (used, limit, exceeded = false) =>
    assessQuota({ used_this_period: used, monthly_ai_limit: limit, quota_exceeded: exceeded });
  assert.deepEqual(q(0, 100), { state: "ok", percentUsed: 0 });
  assert.deepEqual(q(79, 100), { state: "ok", percentUsed: 79 });
  assert.deepEqual(q(80, 100), { state: "near_limit", percentUsed: 80 });
  // Rounds down, so an unreached limit is never shown as 100%.
  assert.deepEqual(q(999, 1000), { state: "near_limit", percentUsed: 99 });
  assert.deepEqual(q(120, 100), { state: "exhausted", percentUsed: 100 });
  assert.deepEqual(q(0, 0), { state: "exhausted", percentUsed: 100 });
  assert.deepEqual(q(5, 100, true), { state: "exhausted", percentUsed: 100 });
});

test("only tenant administrators are offered role changes, limited to known roles", () => {
  for (const role of ["manager", "coordinator", "pricing_officer", "reviewer", ""]) {
    assert.equal(canChangeMemberRoles(role), false);
  }
  assert.equal(canChangeMemberRoles("tenant_admin"), true);
  assert.deepEqual(
    MEMBER_ROLE_OPTIONS.map((option) => option.value).sort(),
    ["coordinator", "manager", "pricing_officer", "reviewer", "tenant_admin"],
  );
});

test("the AI limit accepts only whole numbers in the server range", () => {
  assert.equal(parseAiLimit(" 250 "), 250);
  assert.equal(parseAiLimit("0"), 0);
  assert.equal(parseAiLimit(String(MAX_AI_LIMIT)), MAX_AI_LIMIT);
  for (const bad of ["", "-1", "1.5", "1e3", "1,000", "0x10", "abc", String(MAX_AI_LIMIT + 1)]) {
    assert.equal(parseAiLimit(bad), null, bad);
  }
});

test("pages append in order without duplicate rows", () => {
  assert.deepEqual(
    appendPage([{ id: "a" }, { id: "b" }], [{ id: "b" }, { id: "c" }]).map((r) => r.id),
    ["a", "b", "c"],
  );
});

test("admin panel is role gated, tenant scoped and never exposes raw audit deltas", () => {
  const shell = read("components", "tenant-workspace-shell.tsx");
  assert.match(shell, /canViewAdminRecords\(activeRole\) \? \(\s*<AdminWorkspacePanel\s+key=\{selectedTenantId\}/);
  assert.ok(!read("components", "admin-workspace-panel.tsx").includes("redacted_delta"));
  assert.ok(!read("lib", "api-client.ts").includes("redacted_delta: "));
});
