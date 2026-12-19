import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import {
  JOB_STAGE_OPTIONS,
  canRetryJobs,
  isRetryable,
  jobListQuery,
  jobStageLabel,
} from "../src/lib/jobs.ts";

const webRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (...parts) => fs.readFileSync(path.join(webRoot, "src", ...parts), "utf8");

test("the stage filter offers every stage the server accepts, plus all", () => {
  assert.deepEqual(
    JOB_STAGE_OPTIONS.map((o) => o.value),
    ["", "dead_letter", "failed", "retry_scheduled", "processing", "queued", "quarantined", "blocked", "completed"],
  );
});

test("only a known stage reaches the query string", () => {
  assert.equal(jobListQuery("", null), "");
  assert.equal(jobListQuery("dead_letter", null), "?stage=dead_letter");
  assert.equal(jobListQuery("dead_letter", "abc.def"), "?stage=dead_letter&cursor=abc.def");
  assert.equal(jobListQuery("done&admin=1", null), "");
  assert.equal(jobListQuery("__proto__", "c"), "?cursor=c");
});

test("stages read as plain words and unknown ones are never shown as fine", () => {
  assert.equal(jobStageLabel("dead_letter"), "Out of attempts");
  assert.equal(jobStageLabel("completed"), "Completed");
  assert.equal(jobStageLabel("toString"), "Unrecognized stage");
  assert.equal(jobStageLabel("something_new"), "Unrecognized stage");
});

test("retry is offered to the roles the server allows, for failed jobs only", () => {
  for (const role of ["coordinator", "manager", "tenant_admin"]) assert.equal(canRetryJobs(role), true);
  for (const role of ["pricing_officer", "reviewer", "", "owner"]) assert.equal(canRetryJobs(role), false);
  assert.equal(isRetryable({ stage: "dead_letter" }), true);
  assert.equal(isRetryable({ stage: "failed" }), true);
  for (const stage of ["queued", "processing", "retry_scheduled", "completed", "blocked"]) {
    assert.equal(isRetryable({ stage }), false, stage);
  }
});

test("the client lists jobs by stage and retries one by ID", () => {
  const client = read("lib", "api-client.ts");
  assert.match(client, /await apiFetch\("Job list", url,/);
  assert.match(client, /\/api\/v1\/jobs\$\{jobListQuery\(stage, cursor\)\}/);
  assert.match(client, /\/api\/v1\/jobs\/\$\{encodeURIComponent\(jobId\)\}\/retry/);
});

test("the jobs screen pages the list and asks before a retry", () => {
  const panel = read("components", "jobs-panel.tsx");
  assert.match(panel, /usePagedList<JobOut>\(fetchPage/);
  assert.match(panel, /canRetryJobs\(role\) && isRetryable\(job\)/);
  assert.match(panel, /confirmingId === job\.id/);
  assert.match(panel, /Confirm retry/);
  assert.match(panel, /retryJob\(token, tenantId, job\.id\)/);
  // Untrusted error codes are shown as plain text only.
  assert.doesNotMatch(panel, /dangerouslySetInnerHTML/);

  const shell = read("components", "tenant-workspace-shell.tsx");
  assert.match(shell, /\{ id: "jobs", label: "Background Jobs" \}/);
  assert.match(shell, /<JobsPanel\s+key=\{selectedTenantId\}/);
});
