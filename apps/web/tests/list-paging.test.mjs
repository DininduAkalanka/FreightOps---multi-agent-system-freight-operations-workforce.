import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { pageQuery, refreshLimit } from "../src/lib/list-paging.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (...parts) => fs.readFileSync(path.join(webRoot, "src", ...parts), "utf8");

test("page queries stay empty by default and encode cursors safely", () => {
  assert.equal(pageQuery({}), "");
  assert.equal(pageQuery({ cursor: null, limit: 25 }), "");
  assert.equal(pageQuery({ limit: 60 }), "?limit=60");
  assert.equal(pageQuery({ cursor: "a+b&limit=999" }), "?cursor=a%2Bb%26limit%3D999");
});

test("refreshing keeps loaded rows within the server page limits", () => {
  assert.equal(refreshLimit(0), 25);
  assert.equal(refreshLimit(26), 26);
  assert.equal(refreshLimit(100), 100);
  assert.equal(refreshLimit(400), 100);
});

test("every paged workspace list can request further pages and is wired to a control", () => {
  const client = read("lib", "api-client.ts");
  for (const route of [
    "inbound-aliases",
    "inquiries",
    "rate-versions",
    "quotes",
    "approvals",
    "customers",
    "shipments",
    "exceptions",
  ]) {
    assert.ok(client.includes(`/api/v1/${route}\${pageQuery(page)}`), `${route} must accept paging`);
  }
  const shell = read("components", "tenant-workspace-shell.tsx");
  for (const key of [
    "aliases",
    "inquiries",
    "rateVersions",
    "quotes",
    "approvals",
    "customers",
    "shipments",
    "exceptions",
  ]) {
    assert.ok(shell.includes(`loadMoreBar("${key}"`), `${key} must have a load-more control`);
  }
});

test("switching workspace discards cursors and in-flight pages", () => {
  const shell = read("components", "tenant-workspace-shell.tsx");
  const reset = shell.slice(
    shell.indexOf("function resetTenantCollections()"),
    shell.indexOf("async function loadTenantData"),
  );
  assert.ok(reset.includes("setListCursors(NO_CURSORS)"));
  assert.ok(reset.includes("listEpoch.current += 1"));
  assert.match(shell, /if \(epoch !== listEpoch\.current\) return false;/);
});
