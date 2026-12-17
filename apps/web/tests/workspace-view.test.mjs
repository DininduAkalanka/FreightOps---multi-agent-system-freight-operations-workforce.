import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createWorkspaceView } from "../src/lib/workspace-view.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const shell = fs.readFileSync(
  path.join(webRoot, "src", "components", "tenant-workspace-shell.tsx"),
  "utf8",
);

test("a load started before a switch is out of date afterwards", () => {
  const view = createWorkspaceView();
  const before = view.capture();
  assert.equal(before(), true);
  view.replace();
  const after = view.capture();
  assert.equal(before(), false);
  assert.equal(after(), true);
});

test("loads in the same view do not cancel each other", () => {
  const view = createWorkspaceView();
  const first = view.capture();
  const second = view.capture();
  assert.equal(first(), true);
  assert.equal(second(), true);
});

test("the workspace drops late answers after every wait", () => {
  const load = shell.slice(
    shell.indexOf("async function loadTenantData("),
    shell.indexOf("async function signInWithToken("),
  );
  const waits = load.match(/await /g)?.length ?? 0;
  const checks = load.match(/if \(!isCurrent\(\)\) return false;/g)?.length ?? 0;
  assert.ok(waits >= 5);
  assert.equal(checks, waits);
  // Clearing the lists starts a new view, also for a "load more" still in flight.
  const reset = shell.slice(shell.indexOf("function resetTenantCollections("));
  assert.match(reset.slice(0, 400), /workspaceView\.current\.replace\(\);\s+listEpoch\.current \+= 1;/);
});

test("detail screens and sign-in drop answers from an earlier workspace", () => {
  for (const name of [
    "handleQuickDemoSignIn",
    "handleSelectEmail",
    "handleExtractEmail",
    "handleSelectInquiry",
    "handleSwitchTenant",
    "signInWithToken",
  ]) {
    const start = shell.indexOf(`async function ${name}(`);
    assert.ok(start > 0, name);
    const end = shell.indexOf("\n  }\n", start);
    assert.match(shell.slice(start, end), /workspaceView\.current\.capture\(\)/, name);
  }
});
