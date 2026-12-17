"use client";

import { useRef, useState, type ReactNode } from "react";
import {
  decideApproval,
  fetchQuoteDetail,
  type ApprovalOut,
  type QuoteRevisionOut,
} from "@/lib/api-client";
import {
  approvalDecisionLabel,
  assessApprovalEvidence,
  findApprovalRevision,
} from "@/lib/approval-evidence";
import { formatAuditTimestamp, shortUserRef } from "@/lib/provenance";
import { createRecordSelection } from "@/lib/record-selection";

interface ReviewQueuePanelProps {
  token: string;
  tenantId: string;
  approvals: ApprovalOut[];
  onDecisionRecorded: () => Promise<void>;
  loadMore?: ReactNode;
}

interface LoadedEvidence {
  approvalId: string;
  revision: QuoteRevisionOut | null;
}

export function ReviewQueuePanel({
  token,
  tenantId,
  approvals,
  onDecisionRecorded,
  loadMore,
}: ReviewQueuePanelProps) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<LoadedEvidence | null>(null);
  const [loadingEvidence, setLoadingEvidence] = useState(false);
  const [reasonInput, setReasonInput] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Evidence, its loading state and its errors belong to the request opened last.
  const requestSelection = useRef(createRecordSelection());

  const selected = approvals.find((item) => item.id === selectedId) ?? null;
  const selectedRevision =
    selected && evidence?.approvalId === selected.id ? evidence.revision : null;
  const assessment =
    selected && evidence?.approvalId === selected.id
      ? assessApprovalEvidence(selected, selectedRevision)
      : null;

  async function handleInspect(item: ApprovalOut) {
    setSelectedId(item.id);
    setEvidence(null);
    // A rationale typed for one request must never be applied to another.
    setReasonInput("");
    setErrorMessage(null);
    setStatusMessage(null);
    setLoadingEvidence(true);
    const isLatest = requestSelection.current.begin();
    try {
      const detail = await fetchQuoteDetail(token, tenantId, item.quote_id);
      if (!isLatest()) return;
      setEvidence({ approvalId: item.id, revision: findApprovalRevision(detail.revisions, item) });
    } catch (err) {
      if (!isLatest()) return;
      setEvidence({ approvalId: item.id, revision: null });
      setErrorMessage(err instanceof Error ? err.message : "Quote evidence lookup failed");
    } finally {
      if (isLatest()) setLoadingEvidence(false);
    }
  }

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
      <p className="mt-1 text-xs text-slate-600">
        Open a request to inspect the exact quote revision it is bound to. Approve is available only
        when the loaded revision matches the request&apos;s revision number and payload hash; the
        server re-checks hash, version, expiry and reviewer independence on every decision.
      </p>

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
                <th scope="col" className="py-2 pr-3 font-medium">Requested By</th>
                <th scope="col" className="py-2 pr-3 font-medium">Status</th>
                <th scope="col" className="py-2 pr-3 font-medium">Payload Hash</th>
                <th scope="col" className="py-2 pr-3 font-medium">Expires (UTC)</th>
                <th scope="col" className="py-2 font-medium">Controls</th>
              </tr>
            </thead>
            <tbody>
              {approvals.map((item) => (
                <tr
                  key={item.id}
                  className={`border-b border-slate-100 last:border-b-0 ${
                    item.id === selectedId ? "bg-slate-50" : ""
                  }`}
                >
                  <td className="py-2 pr-3 font-medium text-slate-900">{item.action_type}</td>
                  <td className="py-2 pr-3 text-slate-700">rev {item.revision_num}</td>
                  <td className="py-2 pr-3 text-slate-700">
                    <span title={item.requested_by_user_id}>
                      {shortUserRef(item.requested_by_user_id)}
                    </span>
                  </td>
                  <td className="py-2 pr-3 font-medium text-slate-800">
                    {approvalDecisionLabel(item.decision)}
                  </td>
                  <td className="py-2 pr-3 font-mono text-slate-600" title={item.payload_hash}>
                    {item.payload_hash.slice(0, 14)}
                  </td>
                  <td className="py-2 pr-3 whitespace-nowrap text-slate-700">
                    {formatAuditTimestamp(item.expires_at)}
                  </td>
                  <td className="py-2">
                    <button
                      type="button"
                      disabled={loadingEvidence || submitting}
                      onClick={() => handleInspect(item)}
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                    >
                      {item.decision === "pending" ? "Review Decision" : "View Evidence"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {loadMore}

      {selected ? (
        <section
          aria-labelledby="approval-evidence-heading"
          className="mt-4 rounded border border-slate-200 bg-slate-50 p-4 text-xs text-slate-700"
        >
          <h3 id="approval-evidence-heading" className="text-sm font-semibold text-slate-900">
            Approval Evidence · Quote Revision {selected.revision_num} ·{" "}
            {approvalDecisionLabel(selected.decision)}
          </h3>
          <p className="mt-1">
            Requested by{" "}
            <span title={selected.requested_by_user_id}>
              {shortUserRef(selected.requested_by_user_id)}
            </span>{" "}
            at {formatAuditTimestamp(selected.created_at)}. Request expires{" "}
            {formatAuditTimestamp(selected.expires_at)}.
          </p>
          <p className="mt-1 break-all font-mono text-slate-600">
            Bound payload hash: {selected.payload_hash}
          </p>
          {selected.decided_at ? (
            <p className="mt-1">
              Decided {formatAuditTimestamp(selected.decided_at)} by{" "}
              <span title={selected.reviewer_id ?? undefined}>
                {shortUserRef(selected.reviewer_id)}
              </span>
              {selected.reason ? `: ${selected.reason}` : "."}
            </p>
          ) : null}

          {loadingEvidence ? (
            <p className="mt-3" aria-live="polite">
              Loading quote evidence…
            </p>
          ) : null}

          {assessment ? (
            <div className="mt-3 space-y-1">
              {assessment.problems.length === 0 ? (
                <p className="font-medium text-emerald-800">
                  Evidence check passed: the loaded revision matches the approval request&apos;s
                  revision number and payload hash.
                </p>
              ) : (
                <ul className="list-disc space-y-0.5 pl-4 font-medium text-red-800">
                  {assessment.problems.map((problem) => (
                    <li key={problem}>Evidence check failed: {problem}</li>
                  ))}
                </ul>
              )}
              {assessment.notices.map((notice) => (
                <p key={notice} className="font-medium text-amber-900">
                  Notice: {notice}
                </p>
              ))}
            </div>
          ) : null}

          {selectedRevision ? (
            <div className="mt-3">
              <p className="font-semibold text-slate-900">
                Total: {selectedRevision.total} {selectedRevision.currency} (subtotal{" "}
                {selectedRevision.subtotal}) · rule {selectedRevision.rule_version} · inquiry
                revision {selectedRevision.inquiry_revision} · quote valid until{" "}
                {formatAuditTimestamp(selectedRevision.expires_at)}
              </p>
              <div
                className="mt-2 overflow-x-auto"
                role="region"
                aria-label="Quote revision line items"
                tabIndex={0}
              >
                <table className="w-full border-collapse bg-white text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-700">
                      <th scope="col" className="px-2 py-1.5 font-medium">Charge</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Description</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Basis</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Quantity</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Unit Price</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Amount</th>
                      <th scope="col" className="px-2 py-1.5 font-medium">Rate Source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selectedRevision.lines.map((line) => (
                      <tr key={line.id} className="border-b border-slate-100 last:border-b-0">
                        <td className="px-2 py-1.5 font-medium text-slate-900">{line.charge_code}</td>
                        <td className="px-2 py-1.5">{line.description}</td>
                        <td className="px-2 py-1.5">{line.basis}</td>
                        <td className="px-2 py-1.5">{line.quantity}</td>
                        <td className="px-2 py-1.5">{line.unit_price}</td>
                        <td className="px-2 py-1.5">
                          {line.amount} {line.currency}
                        </td>
                        <td className="px-2 py-1.5">
                          {line.source_rate_row_id ? "Published rate row" : "No rate row (rule)"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ) : null}

          {selected.decision === "pending" ? (
            <div className="mt-4 border-t border-slate-200 pt-3">
              <label
                htmlFor="review-decision-reason"
                className="block text-xs font-medium text-slate-700"
              >
                Decision reason for quote revision {selected.revision_num} (required)
              </label>
              <input
                id="review-decision-reason"
                value={reasonInput}
                onChange={(e) => setReasonInput(e.target.value)}
                placeholder="Verified lane, Decimal totals, and validity expiry"
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
              <div className="mt-2 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={submitting || loadingEvidence || !assessment?.canApprove}
                  onClick={() => handleDecision(selected, "approved")}
                  className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  Approve
                </button>
                <button
                  type="button"
                  disabled={submitting || loadingEvidence}
                  onClick={() => handleDecision(selected, "rejected")}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                >
                  Reject
                </button>
              </div>
            </div>
          ) : null}
        </section>
      ) : null}
    </section>
  );
}
