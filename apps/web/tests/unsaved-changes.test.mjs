import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  UNSAVED_CHANGES_PROMPT,
  confirmDiscardUnsavedChanges,
  createUnsavedChangesRegistry,
} from "../src/lib/unsaved-changes.ts";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(__dirname, "..");

test("UX unsaved: registry tracks dirty sources independently", () => {
  const registry = createUnsavedChangesRegistry();
  assert.equal(registry.hasUnsavedChanges(), false);
  registry.set("inquiry", true);
  registry.set("quote", true);
  registry.set("inquiry", false);
  assert.equal(registry.hasUnsavedChanges(), true, "quote draft is still unsaved");
  registry.set("quote", false);
  registry.set("quote", false);
  assert.equal(registry.hasUnsavedChanges(), false);
});

test("UX unsaved: navigation proceeds without prompting when nothing is unsaved", () => {
  const registry = createUnsavedChangesRegistry();
  let prompted = 0;
  const allowed = confirmDiscardUnsavedChanges(registry, () => {
    prompted += 1;
    return false;
  });
  assert.equal(allowed, true);
  assert.equal(prompted, 0);
});

test("UX unsaved: a dirty draft requires explicit confirmation to discard", () => {
  const registry = createUnsavedChangesRegistry();
  registry.set("quote", true);
  const messages = [];
  assert.equal(
    confirmDiscardUnsavedChanges(registry, (m) => {
      messages.push(m);
      return false;
    }),
    false,
    "cancel keeps the user on the screen",
  );
  assert.equal(confirmDiscardUnsavedChanges(registry, () => true), true);
  assert.deepEqual(messages, [UNSAVED_CHANGES_PROMPT]);
});

test("UX unsaved/offline: workspace navigation and editable panels are wired to the guards", () => {
  const read = (rel) => fs.readFileSync(path.join(webRoot, "src", "components", rel), "utf8");
  const shell = read("tenant-workspace-shell.tsx");
  const guardedNavigation = shell.match(/confirmWorkspaceNavigation\(\)/g) ?? [];
  assert.ok(guardedNavigation.length >= 4, "tab, tenant, persona and token sign-in are guarded");
  assert.match(shell, /useOnlineStatus\(\)/);
  assert.match(shell, /role="status" aria-live="polite"/);
  for (const panel of ["inquiry-review-panel.tsx", "quote-editor-panel.tsx"]) {
    assert.match(read(panel), /useUnsavedChangesGuard\(/, `${panel} must register its draft state`);
  }
});
