"use client";

import { useState } from "react";
import {
  createPrivacyExport,
  triggerTombstoneReconcile,
  type DeletionRequestOut,
  type PrivacyExportOut,
} from "@/lib/api-client";

interface PrivacyGovernancePanelProps {
  token: string;
  tenantId: string;
  exportsList: PrivacyExportOut[];
  deletionRequests: DeletionRequestOut[];
  onRefresh: () => Promise<void>;
}

export function PrivacyGovernancePanel({
  token,
  tenantId,
  exportsList,
  deletionRequests,
  onRefresh,
}: PrivacyGovernancePanelProps) {
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleExport() {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await createPrivacyExport(token, tenantId);
      await onRefresh();
      setStatusMessage(
        `Generated tenant privacy export ${res.id.slice(0, 8)} (SHA-256: ${res.bundle_sha256.slice(0, 12)}).`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Privacy export failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReconcile() {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await triggerTombstoneReconcile(token, tenantId);
      setStatusMessage(
        `Reconciled ${res.tombstones_checked} deletion tombstone(s); re-scrubbed ${res.records_rescrubbed}.`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Tombstone reconciliation failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="privacy-governance-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="privacy-governance-heading" className="text-base font-semibold text-slate-900">
          Privacy Export, Deletion Holds &amp; Restore Reconciliation (Admin MFA · M7)
        </h2>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={submitting}
            onClick={handleExport}
            className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Generate Tenant Export
          </button>
          <button
            type="button"
            disabled={submitting}
            onClick={handleReconcile}
            className="rounded border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            Reconcile Tombstones
          </button>
        </div>
      </div>

      {errorMessage ? (
        <p role="alert" className="text-xs font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      {statusMessage ? (
        <p aria-live="polite" className="text-xs font-medium text-emerald-700">
          {statusMessage}
        </p>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2 text-xs">
        <div className="rounded border border-slate-200 p-3">
          <h3 className="font-semibold text-slate-900">
            Tenant Export Receipts ({exportsList.length})
          </h3>
          <ul className="mt-2 space-y-1 text-slate-700">
            {exportsList.map((ex) => (
              <li key={ex.id}>
                {ex.created_at.slice(0, 10)} · {ex.status} · sha256 {ex.bundle_sha256.slice(0, 12)}
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded border border-slate-200 p-3">
          <h3 className="font-semibold text-slate-900">
            Deletion Requests &amp; Legal Holds ({deletionRequests.length})
          </h3>
          <ul className="mt-2 space-y-1 text-slate-700">
            {deletionRequests.map((dr) => (
              <li key={dr.id}>
                {dr.subject_type} · {dr.status} {dr.legal_hold ? "(HOLD ACTIVE)" : ""}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
