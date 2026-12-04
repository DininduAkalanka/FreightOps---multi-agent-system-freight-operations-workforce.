"use client";

import { useState } from "react";
import { decideApproval, type ApprovalOut } from "@/lib/api-client";

interface ReviewQueuePanelProps {
  token: string;
  tenantId: string;
  approvals: ApprovalOut[];
  onDecisionRecorded: () => Promise<void>;
}

export function ReviewQueuePanel({
  token,
  tenantId,
  approvals,
  onDecisionRecorded,
}: ReviewQueuePanelProps) {
  const [reasonInput, setReasonInput] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleDecision(item: ApprovalOut, decision: "approved" | "rejected") {
    if (reasonInput.trim().length < 3) {
      setErrorMessage("Provide a review rationale (at least 3 characters).");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await decideApproval(
        token,
        tenantId,
        item.id,
        decision,
        reasonInput.trim(),
        item.payload_hash,
        item.version,
      );
      await onDecisionRecorded();
      setReasonInput("");
      setStatusMessage(
        `Recorded ${updated.decision} on quote revision ${updated.revision_num}.`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Approval decision failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="review-queue-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="review-queue-heading" className="text-base font-semibold text-slate-900">
          Review Queue &amp; Distinct Human Approval Gate (M5)
        </h2>
        <span className="text-xs text-slate-600">{approvals.length} item(s)</span>
      </div>

      <div className="mt-3">
        <label htmlFor="review-decision-reason" className="block text-xs font-medium text-slate-700">
          Decision Reason (required for distinct reviewer approve/reject)
        </label>
        <input
          id="review-decision-reason"
          value={reasonInput}
          onChange={(e) => setReasonInput(e.target.value)}
          placeholder="Verified lane, Decimal totals, and validity expiry"
          className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
        />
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

      {approvals.length === 0 ? (
        <p className="mt-3 text-sm text-slate-600">No approval requests in queue.</p>
      ) : (
        <div
          className="mt-3 overflow-x-auto"
          role="region"
          aria-label="Approval queue table"
          tabIndex={0}
        >
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-slate-700">
                <th scope="col" className="py-2 pr-3 font-medium">Action</th>
                <th scope="col" className="py-2 pr-3 font-medium">Quote Rev</th>
                <th scope="col" className="py-2 pr-3 font-medium">Decision</th>
                <th scope="col" className="py-2 pr-3 font-medium">Payload Hash</th>
                <th scope="col" className="py-2 pr-3 font-medium">Expires (UTC)</th>
                <th scope="col" className="py-2 font-medium">Controls</th>
              </tr>
            </thead>
            <tbody>
              {approvals.map((item) => (
                <tr key={item.id} className="border-b border-slate-100 last:border-b-0">
                  <td className="py-2 pr-3 font-medium text-slate-900">{item.action_type}</td>
                  <td className="py-2 pr-3 text-slate-700">rev {item.revision_num}</td>
                  <td className="py-2 pr-3 font-medium text-slate-800">{item.decision}</td>
                  <td className="py-2 pr-3 font-mono text-slate-600">
                    {item.payload_hash.slice(0, 14)}
                  </td>
                  <td className="py-2 pr-3 text-slate-700">{item.expires_at.slice(0, 10)}</td>
                  <td className="py-2">
                    {item.decision === "pending" ? (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => handleDecision(item, "approved")}
                          className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => handleDecision(item, "rejected")}
                          className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                        >
                          Reject
                        </button>
                      </div>
                    ) : (
                      <span className="text-slate-600">{item.reason ?? item.decision}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
