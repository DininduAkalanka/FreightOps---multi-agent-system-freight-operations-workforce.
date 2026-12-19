/**
 * Background job list labels, filter and retry rules (FR-22).
 *
 * Error codes come from job runs, so they are only ever rendered as plain text. Unknown stages
 * are labelled as unrecognized, never as fine. Dependency-free so it can be unit tested with
 * `node --test`; the server enforces roles and replay rules on every request.
 */

export const JOB_STAGE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "All stages" },
  { value: "dead_letter", label: "Out of attempts" },
  { value: "failed", label: "Failed" },
  { value: "retry_scheduled", label: "Retry scheduled" },
  { value: "processing", label: "Running" },
  { value: "queued", label: "Queued" },
  { value: "quarantined", label: "Waiting to start" },
  { value: "blocked", label: "Blocked" },
  { value: "completed", label: "Completed" },
];

function knownStage(value: string): boolean {
  return JOB_STAGE_OPTIONS.some((o) => o.value !== "" && o.value === value);
}

export function jobStageLabel(stage: string): string {
  return knownStage(stage)
    ? (JOB_STAGE_OPTIONS.find((o) => o.value === stage)?.label ?? "Unrecognized stage")
    : "Unrecognized stage";
}

/** Query string for the job list; only a known stage is ever sent. */
export function jobListQuery(stage: string, cursor: string | null): string {
  const params = new URLSearchParams();
  if (knownStage(stage)) params.set("stage", stage);
  if (cursor) params.set("cursor", cursor);
  const query = params.toString();
  return query === "" ? "" : `?${query}`;
}

const RETRY_ROLES: readonly string[] = ["coordinator", "manager", "tenant_admin"];

/** Display gate only: the server allows the same roles to replay a job. */
export function canRetryJobs(role: string): boolean {
  return RETRY_ROLES.includes(role);
}

/** Jobs that need an operator; the server re-checks eligibility (including stuck runs). */
export function isRetryable(job: { stage: string }): boolean {
  return job.stage === "dead_letter" || job.stage === "failed";
}
