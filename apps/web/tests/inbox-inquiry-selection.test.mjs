import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const shell = fs.readFileSync(
  path.join(webRoot, "src", "components", "tenant-workspace-shell.tsx"),
  "utf8",
);

function body(name) {
  const start = shell.indexOf(`function ${name}(`);
  assert.ok(start > 0, name);
  return shell.slice(start, shell.indexOf("\n  }\n", start));
}

function callsOutside(setter, allowed) {
  const found = [];
  for (const match of shell.matchAll(new RegExp(`${setter}\\(`, "g"))) {
    const owner = allowed.find((name) => {
      const start = shell.indexOf(`function ${name}(`);
      return start > 0 && match.index > start && match.index < shell.indexOf("\n  }\n", start);
    });
    const value = shell.slice(match.index + setter.length + 1, match.index + setter.length + 6);
    if (!owner && !value.startsWith("null")) found.push(match.index);
  }
  return found;
}

test("an email or inquiry is shown only through one place that records it", () => {
  assert.match(body("showEmail"), /emailSelection\.current\.show\(detail\.id\);\s+setSelectedEmail\(detail\);/);
  assert.match(body("showInquiry"), /inquirySelection\.current\.show\(detail\.id\);\s+setSelectedInquiry\(detail\);/);
  // Clearing is allowed anywhere; showing a record goes through showEmail / showInquiry.
  assert.deepEqual(callsOutside("setSelectedEmail", ["showEmail"]), []);
  assert.deepEqual(callsOutside("setSelectedInquiry", ["showInquiry"]), []);
});

test("only the email or inquiry opened last is shown, whichever answer arrives first", () => {
  for (const [name, selection, show] of [
    ["handleSelectEmail", "emailSelection", "showEmail"],
    ["handleSelectInquiry", "inquirySelection", "showInquiry"],
  ]) {
    const text = body(name);
    assert.match(text, new RegExp(`const isLatest = ${selection}\\.current\\.begin\\(\\);`), name);
    assert.match(text, new RegExp(`if \\(isCurrent\\(\\) && isLatest\\(\\)\\) ${show}\\(detail\\);`), name);
    assert.match(text, /if \(!isCurrent\(\) \|\| !isLatest\(\)\) return;/, name);
  }
});

test("a finished inquiry action replaces the detail only for the inquiry still shown", () => {
  const text = body("handleInquiryUpdated");
  assert.match(text, /if \(inquirySelection\.current\.isShown\(updated\.id\)\) showInquiry\(updated\);/);
  // The list row is still brought up to date.
  assert.match(text, /setInquiries\(/);
});
