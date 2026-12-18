import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createWorkspaceView, workspaceKey } from "../src/lib/workspace-view.ts";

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
  // One check before the first change, then one after every wait.
  assert.equal(checks, waits + 1);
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
    assert.match(shell.slice(start, end), /workspaceView\.current\.capture\((viewKey|workspace)?\)/, name);
  }
});

test("a load for one workspace is dropped once another workspace is shown", () => {
  const view = createWorkspaceView();
  const a = workspaceKey("token-1", "tenant-a");
  const b = workspaceKey("token-1", "tenant-b");
  view.replace();
  view.show(a);
  const forA = view.capture(a);
  assert.equal(view.shows(a), true);
  assert.equal(forA(), true);
  // A screen left behind still holds workspace A after the switch to B.
  view.replace();
  view.show(b);
  assert.equal(view.shows(a), false);
  assert.equal(forA(), false);
  assert.equal(view.capture(a)(), false);
  assert.equal(view.capture(b)(), true);
});

test("the same workspace under another sign-in is another workspace", () => {
  const view = createWorkspaceView();
  view.show(workspaceKey("token-1", "tenant-a"));
  assert.equal(view.shows(workspaceKey("token-2", "tenant-a")), false);
  view.replace();
  assert.equal(view.shows(""), false);
  assert.equal(view.shows(workspaceKey("token-1", "tenant-a")), false);
});

test("workspace screens start fresh and keep the workspace they were opened for", () => {
  for (const name of [
    "InquiryReviewPanel",
    "QuoteEditorPanel",
    "ReviewQueuePanel",
    "OpsWorkspacePanel",
    "DocumentsPanel",
    "InvoiceReconciliationPanel",
    "KnowledgeRagPanel",
    "AdminWorkspacePanel",
    "NativeMailPanel",
    "PrivacyGovernancePanel",
  ]) {
    const start = shell.indexOf(`<${name}\n`);
    assert.ok(start > 0, name);
    const element = shell.slice(start, shell.indexOf("/>", start));
    assert.match(element, /key=\{selectedTenantId\}/, name);
    // Every callback the screen can call later is bound to the workspace it was opened for.
    for (const [, prop, value] of element.matchAll(/ (on[A-Z][A-Za-z]*)=\{([^\n]*)/g)) {
      assert.match(value, /^forThisView\(/, `${name}.${prop}`);
    }
  }
});
