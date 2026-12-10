import assert from "node:assert/strict";
import test from "node:test";

import {
  canViewDocuments,
  documentListQuery,
  documentProcessingLabel,
  documentScanLabel,
  documentTypeLabel,
  formatFileSize,
} from "../src/lib/documents.ts";

test("documents are offered only to the roles the API permits", () => {
  for (const role of ["coordinator", "pricing_officer", "reviewer", "manager"]) {
    assert.equal(canViewDocuments(role), true);
  }
  for (const role of ["tenant_admin", "", "COORDINATOR"]) assert.equal(canViewDocuments(role), false);
});

test("unknown statuses are never presented as safe", () => {
  assert.equal(documentScanLabel("clean", null), "Clean");
  assert.equal(documentScanLabel("blocked", "MIME_MISMATCH"), "Blocked (MIME_MISMATCH)");
  assert.equal(documentScanLabel("blocked", "<b>not a code</b>"), "Blocked");
  assert.equal(documentScanLabel("clean", "IGNORED"), "Clean");
  assert.equal(documentScanLabel("", null), "Unrecognized scan result");
  assert.equal(documentScanLabel("new_state", null), "Unrecognized scan result");
  assert.equal(documentTypeLabel("air_waybill"), "Air waybill");
  assert.equal(documentTypeLabel("constructor"), "Unrecognized type");
  assert.equal(documentProcessingLabel("deleted"), "Deleted");
  assert.equal(documentProcessingLabel("toString"), "Unrecognized status");
});

test("file sizes are readable and invalid sizes are unknown", () => {
  assert.equal(formatFileSize(0), "0 B");
  assert.equal(formatFileSize(1023), "1023 B");
  assert.equal(formatFileSize(1536), "1.5 KB");
  assert.equal(formatFileSize(2 * 1024 * 1024), "2.0 MB");
  assert.equal(formatFileSize(-1), "Unknown");
  assert.equal(formatFileSize(NaN), "Unknown");
});

test("list query allowlists the filter and encodes cursors", () => {
  assert.equal(documentListQuery("", null), "");
  assert.equal(documentListQuery("clean", null), "?scan_state=clean");
  assert.equal(documentListQuery("evil&limit=1", null), "");
  assert.equal(documentListQuery("blocked", "a+b"), "?scan_state=blocked&cursor=a%2Bb");
});
