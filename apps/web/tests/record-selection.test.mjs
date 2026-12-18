import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { createRecordSelection, messageFor } from "../src/lib/record-selection.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (name) =>
  fs.readFileSync(path.join(webRoot, "src", "components", name), "utf8");

const QUOTE_A = "aaaaaaaa-0000-4000-8000-000000000001";
const QUOTE_B = "bbbbbbbb-0000-4000-8000-000000000002";

test("only the record opened last is shown, whichever answer arrives first", () => {
  const selection = createRecordSelection();
  const openA = selection.begin();
  const openB = selection.begin();
  // B answers first and is shown; A answers late and must be dropped.
  assert.equal(openB(), true);
  selection.show(QUOTE_B);
  assert.equal(openA(), false);
  assert.equal(selection.isShown(QUOTE_B), true);
  assert.equal(selection.isShown(QUOTE_A), false);
});

test("showing a record directly also outdates loads still running", () => {
  const selection = createRecordSelection();
  const openA = selection.begin();
  selection.show(QUOTE_B);
  assert.equal(openA(), false);
  assert.equal(selection.isShown(""), false);
});

test("messages about a record no longer shown name that record", () => {
  const selection = createRecordSelection();
  selection.show(QUOTE_A);
  assert.equal(messageFor(selection, QUOTE_A, "Quote", "Exported."), "Exported.");
  selection.show(QUOTE_B);
  assert.equal(messageFor(selection, QUOTE_A, "Quote", "Exported."), "Quote aaaaaaaa: Exported.");
});

test("quote results are applied only to the quote they belong to", () => {
  const editor = read("quote-editor-panel.tsx");
  assert.match(editor, /function showQuote\(detail: QuoteDetailOut\) \{\s+quoteSelection\.current\.show\(detail\.id\);/);
  // Export text and dispatch records are set only while their quote is the one shown.
  for (const setter of ["setExportedQuote(exp)", "setOutboundEffects(effectsRes.items)"]) {
    let from = 0;
    let found = 0;
    for (;;) {
      const at = editor.indexOf(setter, from);
      if (at < 0) break;
      const line = editor.slice(editor.lastIndexOf("\n", at), at);
      assert.match(line, /if \(quoteSelection\.current\.isShown\(quoteId\)\) $/, setter);
      found += 1;
      from = at + setter.length;
    }
    assert.ok(found > 0, setter);
  }
  // No action reads the selected quote again after it starts waiting.
  for (const name of ["handleSubmitForApproval", "handleExportApproved", "handleOutboundSend", "handleReconcileEffect"]) {
    const start = editor.indexOf(`async function ${name}(`);
    const body = editor.slice(start, editor.indexOf("\n  }\n", start));
    // The first call's own arguments are read before it waits.
    const firstWait = body.indexOf("await ");
    const afterFirstWait = body.slice(body.indexOf(");\n", firstWait));
    assert.doesNotMatch(afterFirstWait, /selectedQuote\./, name);
  }
});

test("review evidence and its loading state follow the request opened last", () => {
  const queue = read("review-queue-panel.tsx");
  const start = queue.indexOf("async function handleInspect(");
  const body = queue.slice(start, queue.indexOf("\n  }\n", start));
  assert.match(body, /requestSelection\.current\.begin\(\)/);
  assert.equal(body.match(/if \(!isLatest\(\)\) return;/g)?.length, 2);
  assert.match(body, /if \(isLatest\(\)\) setLoadingEvidence\(false\);/);
});

test("clearing the screen outdates loads still running and shows no record", () => {
  const selection = createRecordSelection();
  selection.show(QUOTE_A);
  const openB = selection.begin();
  selection.clear();
  assert.equal(openB(), false);
  assert.equal(selection.isShown(QUOTE_A), false);
});
