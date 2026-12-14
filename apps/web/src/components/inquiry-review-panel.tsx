"use client";

import { useEffect, useState, type ReactNode } from "react";
import {
  confirmInquiry,
  correctInquiry,
  type InquiryDetailOut,
  type InquirySummaryOut,
} from "@/lib/api-client";
import { ManualInquiryForm } from "@/components/manual-inquiry-form";
import { LOCATION_TYPES } from "@/lib/manual-inquiry-draft";
import { describeRevisionSource, formatAuditTimestamp, shortUserRef } from "@/lib/provenance";
import { confirmWorkspaceNavigation, useUnsavedChangesGuard } from "@/lib/use-browser-state";

/** Roles the API lets create and correct requests. */
const WRITE_ROLES = ["coordinator", "pricing_officer", "reviewer", "manager"];
const DEFAULT_LOCATION_TYPE = "UNLOCODE";

interface InquiryReviewPanelProps {
  token: string;
  tenantId: string;
  role: string;
  inquiries: InquirySummaryOut[];
  selectedInquiry: InquiryDetailOut | null;
  onSelectInquiry: (inquiryId: string) => Promise<void>;
  onInquiryUpdated: (updated: InquiryDetailOut) => void;
  onInquiryCreated: (created: InquiryDetailOut) => void;
  loadMore?: ReactNode;
}

export function InquiryReviewPanel({
  token,
  tenantId,
  role,
  inquiries,
  selectedInquiry,
  onSelectInquiry,
  onInquiryUpdated,
  onInquiryCreated,
  loadMore,
}: InquiryReviewPanelProps) {
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualDirty, setManualDirty] = useState(false);
  const [modeInput, setModeInput] = useState("");
  const [originInput, setOriginInput] = useState("");
  const [originTypeInput, setOriginTypeInput] = useState(DEFAULT_LOCATION_TYPE);
  const [destInput, setDestInput] = useState("");
  const [destTypeInput, setDestTypeInput] = useState(DEFAULT_LOCATION_TYPE);
  const [weightInput, setWeightInput] = useState("");
  const [weightUnitInput, setWeightUnitInput] = useState("kg");
  const [reasonInput, setReasonInput] = useState("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const latestRevision =
    selectedInquiry && selectedInquiry.revisions.length > 0
      ? selectedInquiry.revisions[selectedInquiry.revisions.length - 1]
      : null;

  // A draft differs from the latest saved revision, or carries an unsaved correction reason.
  const hasUnsavedDraft = latestRevision
    ? modeInput !== (latestRevision.mode ?? "") ||
      originInput !== (latestRevision.origin_code ?? "") ||
      originTypeInput !== (latestRevision.origin_namespace ?? DEFAULT_LOCATION_TYPE) ||
      destInput !== (latestRevision.destination_code ?? "") ||
      destTypeInput !== (latestRevision.destination_namespace ?? DEFAULT_LOCATION_TYPE) ||
      weightInput !== (latestRevision.gross_weight ?? "") ||
      weightUnitInput !== (latestRevision.weight_unit ?? "kg") ||
      reasonInput.trim() !== ""
    : false;
  useUnsavedChangesGuard(hasUnsavedDraft);
  const latestProvenance = latestRevision ? describeRevisionSource(latestRevision.source_kind) : null;

  useEffect(() => {
    if (!selectedInquiry) return;
    const rev = selectedInquiry.revisions[selectedInquiry.revisions.length - 1];
    if (!rev) return;
    setModeInput(rev.mode ?? "");
    setOriginInput(rev.origin_code ?? "");
    setOriginTypeInput(rev.origin_namespace ?? DEFAULT_LOCATION_TYPE);
    setDestInput(rev.destination_code ?? "");
    setDestTypeInput(rev.destination_namespace ?? DEFAULT_LOCATION_TYPE);
    setWeightInput(rev.gross_weight ?? "");
    setWeightUnitInput(rev.weight_unit ?? "kg");
    setReasonInput("");
  }, [selectedInquiry]);

  function syncDraftFields(detail: InquiryDetailOut) {
    const rev = detail.revisions[detail.revisions.length - 1];
    if (!rev) return;
    setModeInput(rev.mode ?? "");
    setOriginInput(rev.origin_code ?? "");
    setOriginTypeInput(rev.origin_namespace ?? DEFAULT_LOCATION_TYPE);
    setDestInput(rev.destination_code ?? "");
    setDestTypeInput(rev.destination_namespace ?? DEFAULT_LOCATION_TYPE);
    setWeightInput(rev.gross_weight ?? "");
    setWeightUnitInput(rev.weight_unit ?? "kg");
    setReasonInput("");
  }

  function handleCancelManual() {
    if (manualDirty && !confirmWorkspaceNavigation()) return;
    setShowManualForm(false);
  }

  function handleManualCreated(created: InquiryDetailOut) {
    setShowManualForm(false);
    setErrorMessage(null);
    onInquiryCreated(created);
    setStatusMessage(
      `Saved the request as revision ${created.current_revision}. Review it, then confirm it.`,
    );
  }

  async function handleInspect(inquiryId: string) {
    if (selectedInquiry?.id !== inquiryId && !confirmWorkspaceNavigation()) return;
    setErrorMessage(null);
    setStatusMessage(null);
    await onSelectInquiry(inquiryId);
  }

  async function handleSaveCorrection() {
    if (!selectedInquiry || !reasonInput.trim()) {
      setErrorMessage("Enter a correction reason before saving a new revision.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    const originCode = originInput.trim().toUpperCase() || null;
    const destCode = destInput.trim().toUpperCase() || null;
    try {
      const updated = await correctInquiry(token, tenantId, selectedInquiry.id, {
        expected_version: selectedInquiry.version,
        correction_reason: reasonInput.trim(),
        mode: modeInput.trim() || null,
        origin_code: originCode,
        // A code is priced only together with its location type.
        origin_namespace: originCode ? originTypeInput : null,
        destination_code: destCode,
        destination_namespace: destCode ? destTypeInput : null,
        gross_weight: weightInput.trim() || null,
        weight_unit: weightInput.trim() ? weightUnitInput : null,
      });
      onInquiryUpdated(updated);
      syncDraftFields(updated);
      setStatusMessage(`Saved immutable revision ${updated.current_revision}.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to save correction");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleConfirm() {
    if (!selectedInquiry) return;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await confirmInquiry(token, tenantId, selectedInquiry.id, {
        revision: selectedInquiry.current_revision,
        expected_version: selectedInquiry.version,
      });
      onInquiryUpdated(updated);
      setStatusMessage(
        `Confirmed revision ${updated.current_revision} (status: ${updated.status}).`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to confirm inquiry");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="inquiry-review-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="inquiry-review-heading" className="text-base font-semibold text-slate-900">
          Inquiry Extraction &amp; Split-Source Review (M3)
        </h2>
        <div className="flex items-center gap-3">
          <span className="text-xs text-slate-600">{inquiries.length} inquiry(ies)</span>
          {WRITE_ROLES.includes(role) && !showManualForm ? (
            <button
              type="button"
              onClick={() => setShowManualForm(true)}
              className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
            >
              New Request
            </button>
          ) : null}
        </div>
      </div>

      {showManualForm ? (
        <ManualInquiryForm
          token={token}
          tenantId={tenantId}
          onCreated={handleManualCreated}
          onCancel={handleCancelManual}
          onDirtyChange={setManualDirty}
        />
      ) : null}

      {inquiries.length === 0 ? (
        <p className="mt-2 text-sm text-slate-600">
          No inquiries yet. Run extraction on a clean email from the inbox, or enter a request
          by hand.
        </p>
      ) : (
        <div
          className="mt-3 overflow-x-auto"
          role="region"
          aria-label="Extracted inquiries table"
          tabIndex={0}
        >
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-slate-700">
                <th scope="col" className="py-2 pr-4 font-medium">
                  Classification
                </th>
                <th scope="col" className="py-2 pr-4 font-medium">
                  Status
                </th>
                <th scope="col" className="py-2 pr-4 font-medium">
                  Revision
                </th>
                <th scope="col" className="py-2 pr-4 font-medium">
                  Warnings
                </th>
                <th scope="col" className="py-2 font-medium">
                  Action
                </th>
              </tr>
            </thead>
            <tbody>
              {inquiries.map((inq) => (
                <tr key={inq.id} className="border-b border-slate-100 last:border-b-0">
                  <td className="py-2 pr-4 font-medium text-slate-900">{inq.classification}</td>
                  <td className="py-2 pr-4 text-slate-700">{inq.status}</td>
                  <td className="py-2 pr-4 text-slate-700">
                    rev {inq.current_revision} (v{inq.version})
                  </td>
                  <td className="py-2 pr-4 text-xs text-amber-700">
                    {inq.warnings.length > 0 ? inq.warnings.join(", ") : "None"}
                  </td>
                  <td className="py-2">
                    <button
                      type="button"
                      onClick={() => handleInspect(inq.id)}
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                    >
                      Review
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {loadMore}

      {selectedInquiry && latestRevision ? (
        <div className="mt-5 grid gap-5 border-t border-slate-200 pt-5 lg:grid-cols-2">
          <div className="rounded border border-slate-200 bg-slate-50 p-4 text-sm">
            <h3 className="font-semibold text-slate-900">Source Message &amp; Verified Evidence</h3>
            <p className="mt-1 text-xs text-slate-600">
              {selectedInquiry.source_subject ?? "Manual inquiry"} ·{" "}
              {selectedInquiry.source_sender ?? "No email sender"}
            </p>
            <pre className="mt-3 whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 font-sans text-xs text-slate-800">
              {selectedInquiry.source_text ?? "No source email body attached."}
            </pre>

            <h4 className="mt-4 text-xs font-semibold uppercase tracking-wide text-slate-700">
              Source Evidence Spans (Revision {latestRevision.revision})
            </h4>
            {latestRevision.evidence.length === 0 ? (
              <p className="mt-1 text-xs text-slate-600">No AI source spans on this revision.</p>
            ) : (
              <ul className="mt-2 space-y-1.5 text-xs text-slate-700">
                {latestRevision.evidence.map((ev) => (
                  <li key={ev.id} className="rounded border border-slate-200 bg-white px-2.5 py-1.5">
                    <span className="font-semibold text-slate-900">{ev.field_path}:</span> &ldquo;
                    {ev.raw_text}&rdquo; ({ev.source_type} [{ev.start_offset}:{ev.end_offset}])
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="rounded border border-slate-200 bg-white p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="font-semibold text-slate-900">
                Structured RFQ Fields · {selectedInquiry.status}
              </h3>
              <button
                type="button"
                onClick={() => syncDraftFields(selectedInquiry)}
                className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
              >
                Load Current Values
              </button>
            </div>

            <p className="mt-2 rounded border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <span className="font-semibold text-slate-900">
                Current values: {latestProvenance?.label}
              </span>{" "}
              (revision {latestRevision.revision}). {latestProvenance?.description}
            </p>

            {selectedInquiry.missing_fields.length > 0 ? (
              <p className="mt-2 rounded border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                Missing required fields: {selectedInquiry.missing_fields.join(", ")}
              </p>
            ) : null}

            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="inq-mode" className="block text-xs font-medium text-slate-700">
                  Mode (current: {latestRevision.mode ?? "null"})
                </label>
                <input
                  id="inq-mode"
                  value={modeInput}
                  onChange={(e) => setModeInput(e.target.value)}
                  placeholder="air / ocean / road"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="inq-weight" className="block text-xs font-medium text-slate-700">
                  Gross Weight (current: {latestRevision.gross_weight ?? "null"}{" "}
                  {latestRevision.weight_unit ?? ""})
                </label>
                <div className="mt-1 flex gap-2">
                  <input
                    id="inq-weight"
                    value={weightInput}
                    onChange={(e) => setWeightInput(e.target.value)}
                    placeholder="2450"
                    className="w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                  />
                  <select
                    aria-label="Weight Unit"
                    value={weightUnitInput}
                    onChange={(e) => setWeightUnitInput(e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                  >
                    <option value="kg">kg</option>
                    <option value="lbs">lbs</option>
                    <option value="mt">mt</option>
                  </select>
                </div>
              </div>
              <div>
                <label htmlFor="inq-origin" className="block text-xs font-medium text-slate-700">
                  Origin Code (current: {latestRevision.origin_code ?? "null"})
                </label>
                <input
                  id="inq-origin"
                  value={originInput}
                  onChange={(e) => setOriginInput(e.target.value)}
                  placeholder="CNSHA"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
                <select
                  aria-label="Origin Code Type"
                  id="inq-origin-type"
                  value={originTypeInput}
                  onChange={(e) => setOriginTypeInput(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  {LOCATION_TYPES.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="inq-dest" className="block text-xs font-medium text-slate-700">
                  Destination Code (current: {latestRevision.destination_code ?? "null"})
                </label>
                <input
                  id="inq-dest"
                  value={destInput}
                  onChange={(e) => setDestInput(e.target.value)}
                  placeholder="USLAX"
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
                <select
                  aria-label="Destination Code Type"
                  id="inq-dest-type"
                  value={destTypeInput}
                  onChange={(e) => setDestTypeInput(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
                >
                  {LOCATION_TYPES.map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="mt-3">
              <label htmlFor="inq-reason" className="block text-xs font-medium text-slate-700">
                Correction Reason (required for new immutable revision)
              </label>
              <input
                id="inq-reason"
                value={reasonInput}
                onChange={(e) => setReasonInput(e.target.value)}
                placeholder="Verified shipper weight confirmation"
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

            <div className="mt-4 flex flex-wrap gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={handleSaveCorrection}
                className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
              >
                Save New Revision
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={handleConfirm}
                className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                Confirm Revision {selectedInquiry.current_revision}
              </button>
            </div>
          </div>

          <section
            aria-labelledby="inquiry-history-heading"
            className="rounded border border-slate-200 bg-white p-4 text-sm lg:col-span-2"
          >
            <h3 id="inquiry-history-heading" className="font-semibold text-slate-900">
              Revision History &amp; Provenance ({selectedInquiry.revisions.length})
            </h3>
            <p className="mt-1 text-xs text-slate-600">
              Every revision is immutable. Newest first; AI-proposed values are never trusted until
              a person confirms them.
            </p>
            <ol className="mt-3 space-y-2" aria-label="Inquiry revisions, newest first">
              {[...selectedInquiry.revisions].reverse().map((rev) => {
                const provenance = describeRevisionSource(rev.source_kind);
                return (
                  <li
                    key={rev.id}
                    data-testid="inquiry-revision"
                    className="rounded border border-slate-200 px-3 py-2 text-xs text-slate-700"
                  >
                    <p className="font-semibold text-slate-900">
                      Revision {rev.revision} · {provenance.label}
                      {rev.revision === selectedInquiry.current_revision ? " · current" : ""}
                    </p>
                    <p className="mt-0.5">
                      Created {formatAuditTimestamp(rev.created_at)} by{" "}
                      <span title={rev.created_by_user_id ?? undefined}>
                        {shortUserRef(rev.created_by_user_id)}
                      </span>
                      . Evidence spans: {rev.evidence.length}.
                    </p>
                    {rev.correction_reason ? (
                      <p className="mt-0.5">Correction reason: {rev.correction_reason}</p>
                    ) : null}
                    {rev.confirmed_at ? (
                      <p className="mt-0.5">
                        Human confirmation: {formatAuditTimestamp(rev.confirmed_at)} by{" "}
                        <span title={rev.confirmed_by_user_id ?? undefined}>
                          {shortUserRef(rev.confirmed_by_user_id)}
                        </span>
                        .
                      </p>
                    ) : (
                      <p className="mt-0.5">Human confirmation: not confirmed.</p>
                    )}
                  </li>
                );
              })}
            </ol>
          </section>
        </div>
      ) : null}
    </section>
  );
}
