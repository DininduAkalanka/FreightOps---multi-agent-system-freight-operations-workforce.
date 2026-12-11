import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  MAX_UPLOAD_BYTES,
  UPLOAD_ACCEPT,
  canUploadDocuments,
  checkUploadFile,
} from "../src/lib/document-upload.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("only coordinators are offered document upload", () => {
  assert.equal(canUploadDocuments("coordinator"), true);
  for (const role of ["pricing_officer", "reviewer", "manager", "tenant_admin", ""]) {
    assert.equal(canUploadDocuments(role), false);
  }
});

test("supported files get the media type the server expects", () => {
  for (const [name, mime] of [
    ["invoice.pdf", "application/pdf"],
    ["SCAN.PNG", "image/png"],
    ["photo.jpg", "image/jpeg"],
    ["photo.jpeg", "image/jpeg"],
    ["message.eml", "message/rfc822"],
    ["rates.v2.csv", "text/csv"],
  ]) {
    assert.deepEqual(checkUploadFile({ name, size: 10 }), { ok: true, mime });
  }
});

test("unsupported, disguised and unnamed file types are refused", () => {
  for (const name of [
    "macro.xlsm",
    "archive.zip",
    "page.html",
    "invoice.pdf.exe",
    "noextension",
    ".pdf",
    "trailing.",
    "x.constructor",
    "",
  ]) {
    assert.equal(checkUploadFile({ name, size: 10 }).ok, false, name);
  }
});

test("size and name limits are enforced at the boundary", () => {
  assert.equal(checkUploadFile({ name: "a.pdf", size: 0 }).ok, false);
  assert.equal(checkUploadFile({ name: "a.pdf", size: MAX_UPLOAD_BYTES }).ok, true);
  assert.equal(checkUploadFile({ name: "a.pdf", size: MAX_UPLOAD_BYTES + 1 }).ok, false);
  assert.equal(checkUploadFile({ name: `${"a".repeat(251)}.pdf`, size: 1 }).ok, true);
  assert.equal(checkUploadFile({ name: `${"a".repeat(252)}.pdf`, size: 1 }).ok, false);
});

test("the file picker lists exactly the supported extensions", () => {
  assert.equal(UPLOAD_ACCEPT, ".pdf,.png,.jpg,.jpeg,.eml,.csv");
});

test("upload sends the one-time token as a header and lets the browser set the boundary", () => {
  const client = fs.readFileSync(path.join(webRoot, "src", "lib", "api-client.ts"), "utf8");
  const start = client.indexOf("export async function uploadDocument(");
  const body = client.slice(start, client.indexOf("\n}", start));
  assert.ok(start >= 0);
  assert.ok(body.includes('"X-Upload-Token": registered.upload_token'));
  assert.ok(!body.includes('multipart/form-data"'));
  assert.ok(!/console\.|localStorage|sessionStorage/.test(body));
});
