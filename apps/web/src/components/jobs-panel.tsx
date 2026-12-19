"use client";

import { useCallback, useState } from "react";
import { ListControls, usePagedList } from "@/components/paged-list";
import { fetchJobs, retryJob, type JobOut } from "@/lib/api-client";
import {
  JOB_STAGE_OPTIONS,
  canRetryJobs,
  isRetryable,
  jobStageLabel,
} from "@/lib/jobs";
import { formatAuditTimestamp } from "@/lib/provenance";

interface JobsPanelProps {
  token: string;
  tenantId: string;
  role: string;
}

const TH = "px-2 py-1.5 font-medium";
const TD = "px-2 py-1.5";

/** FR-22: background jobs for this workspace, with an operator retry for failed ones. */
export function JobsPanel({ token, tenantId, role }: JobsPanelProps) {
  const [stageFilter, setStageFilter] = useState("dead_letter");
  const [confirmingId, setConfirmingId] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const fetchPage = useCallback(
    (cursor: string | null) => fetchJobs(token, tenantId, stageFilter, cursor),
    [token, tenantId, stageFilter],
  );
  const jobs = usePagedList<JobOut>(fetchPage, "Failed to load background jobs");

  async function handleRetry(job: JobOut) {
    setRetrying(true);
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      const replayed = await retryJob(token, tenantId, job.id);
      setStatusMessage(
        `Job ${replayed.id.slice(0, 8)} sent back to the queue: ${jobStageLabel(replayed.stage)}.`,
      );
      await jobs.load(null);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Job retry failed");
    } finally {
      setConfirmingId(null);
      setRetrying(false);
    }
  }

  return (
    <section
      aria-labelledby="jobs-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <h2 id="jobs-heading" className="text-base font-semibold text-slate-900">
        Background Jobs
      </h2>
      <p className="mt-1 text-xs text-slate-600">
        Email intake and document jobs run in the background. A job that ran out of attempts
        waits here until someone checks the cause and sends it back to the queue.
      </p>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="job-stage-filter" className="block text-xs font-medium text-slate-700">
            Stage
          </label>
          <select
            id="job-stage-filter"
            value={stageFilter}
            onChange={(e) => {
              setConfirmingId(null);
              setStageFilter(e.target.value);
            }}
            className="mt-1 rounded border border-slate-300 px-2 py-1.5 text-sm text-slate-900"
          >
            {JOB_STAGE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <button
          type="button"
          disabled={jobs.loading}
          onClick={() => void jobs.load(null)}
          className="rounded border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Refresh jobs
        </button>
      </div>

      {errorMessage ? (
        <p role="alert" className="mt-3 text-xs font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      {statusMessage ? (
        <p aria-live="polite" className="mt-3 text-xs font-medium text-emerald-700">
          {statusMessage}
        </p>
      ) : null}

      {jobs.items.length > 0 ? (
        <div className="mt-3 overflow-x-auto" role="region" aria-label="Job list" tabIndex={0}>
          <table className="min-w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-700">
              <tr>
                <th scope="col" className={TH}>Created</th>
                <th scope="col" className={TH}>Type</th>
                <th scope="col" className={TH}>Stage</th>
                <th scope="col" className={TH}>Attempts</th>
                <th scope="col" className={TH}>Last error</th>
                <th scope="col" className={TH}>Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-slate-800">
              {jobs.items.map((job) => (
                <tr key={job.id}>
                  <td className={TD}>{formatAuditTimestamp(job.created_at)}</td>
                  <td className={TD}>{job.workflow_type}</td>
                  <td className={TD}>{jobStageLabel(job.stage)}</td>
                  <td className={TD}>
                    {job.attempts} of {job.max_attempts}
                  </td>
                  <td className={`${TD} font-mono`}>{job.last_error_code ?? "None"}</td>
                  <td className={TD}>
                    {canRetryJobs(role) && isRetryable(job) ? (
                      confirmingId === job.id ? (
                        <span className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            disabled={retrying}
                            onClick={() => void handleRetry(job)}
                            className="rounded bg-slate-900 px-2 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                          >
                            Confirm retry
                          </button>
                          <button
                            type="button"
                            disabled={retrying}
                            onClick={() => setConfirmingId(null)}
                            className="rounded border border-slate-300 px-2 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                          >
                            Cancel
                          </button>
                        </span>
                      ) : (
                        <button
                          type="button"
                          disabled={retrying}
                          onClick={() => setConfirmingId(job.id)}
                          className="rounded border border-slate-300 px-2 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                        >
                          Retry
                        </button>
                      )
                    ) : (
                      <span className="text-slate-500">None</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {!jobs.loading && !jobs.error && jobs.items.length === 0 ? (
        <p className="mt-3 text-sm text-slate-600">No jobs in this stage.</p>
      ) : null}
      <ListControls noun="jobs" list={jobs} />
    </section>
  );
}
