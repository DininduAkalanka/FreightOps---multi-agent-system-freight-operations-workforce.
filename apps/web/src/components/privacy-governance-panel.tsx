"use client";

import { useState, type FormEvent } from "react";
import {
  createDeletionRequest,
  createPrivacyExport,
  executeDeletionRequest,
  triggerTombstoneReconcile,
  type DeletionRequestOut,
  type PrivacyExportOut,
} from "@/lib/api-client";
import {
  buildDeletionRequest,
  canRunDeletion,
  deletionStatusLabel,
  type DeletionFormErrors,
  type DeletionRequestForm,
} from "@/lib/deletion-requests";

const EMPTY_FORM: DeletionRequestForm = {
  subjectType: "customer",
  subjectId: "",
  legalBasis: "",
  legalHold: false,
  holdReason: "",
};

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
  const [form, setForm] = useState<DeletionRequestForm>(EMPTY_FORM);
  const [formErrors, setFormErrors] = useState<DeletionFormErrors>({});
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  async function handleCreateDeletion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setStatusMessage(null);
    const built = buildDeletionRequest(form);
    if (built.payload === undefined) {
      setFormErrors(built.errors);
      return;
    }
    setFormErrors({});
    setSubmitting(true);
    try {
      const created = await createDeletionRequest(token, tenantId, built.payload);
      setForm(EMPTY_FORM);
      await onRefresh();
      setStatusMessage(
        `Deletion request ${created.id.slice(0, 8)} recorded: ${deletionStatusLabel(created.status)}.`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Deletion request failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRunDeletion(dr: DeletionRequestOut) {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const done = await executeDeletionRequest(token, tenantId, dr.id, dr.version);
      setConfirmingId(null);
      await onRefresh();
      setStatusMessage(
        `Deletion request ${done.id.slice(0, 8)}: ${deletionStatusLabel(done.status)}.`,
      );
    } catch (err) {
      setConfirmingId(null);
      setErrorMessage(err instanceof Error ? err.message : "Deletion run failed");
    } finally {
      setSubmitting(false);
    }
  }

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
          <ul className="mt-2 space-y-2 text-slate-700">
            {deletionRequests.map((dr) => (
              <li key={dr.id} className="space-y-1">
                <div>
                  {dr.created_at.slice(0, 10)} · {dr.subject_type} {dr.subject_id.slice(0, 8)} ·{" "}
                  {deletionStatusLabel(dr.status)} {dr.legal_hold ? "(HOLD ACTIVE)" : ""}
                </div>
                <div className="text-slate-500">Basis: {dr.legal_basis}</div>
                {canRunDeletion(dr) ? (
                  confirmingId === dr.id ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-red-700">
                        This permanently removes the {dr.subject_type}&apos;s personal data.
                      </span>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleRunDeletion(dr)}
                        className="rounded bg-red-700 px-2 py-1 font-medium text-white hover:bg-red-800 disabled:opacity-50"
                      >
                        Confirm permanent deletion
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => setConfirmingId(null)}
                        className="rounded border border-slate-300 px-2 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => setConfirmingId(dr.id)}
                      className="rounded border border-red-300 px-2 py-1 font-medium text-red-700 hover:bg-red-50 disabled:opacity-50"
                    >
                      Run deletion
                    </button>
                  )
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <form
        onSubmit={(event) => void handleCreateDeletion(event)}
        noValidate
        aria-labelledby="deletion-request-heading"
        className="rounded border border-slate-200 p-3 text-xs space-y-3"
      >
        <h3 id="deletion-request-heading" className="font-semibold text-slate-900">
          Request a deletion
        </h3>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="font-medium text-slate-800">Record type</span>
            <select
              value={form.subjectType}
              onChange={(e) => setForm({ ...form, subjectType: e.target.value })}
              aria-invalid={formErrors.subjectType ? true : undefined}
              aria-describedby={formErrors.subjectType ? "deletion-subject-type-error" : undefined}
              className="rounded border border-slate-300 px-2 py-1"
            >
              <option value="customer">Customer</option>
              <option value="email">Email</option>
              <option value="document">Document</option>
            </select>
            {formErrors.subjectType ? (
              <span id="deletion-subject-type-error" className="text-red-700">
                {formErrors.subjectType}
              </span>
            ) : null}
          </label>
          <label className="flex flex-col gap-1">
            <span className="font-medium text-slate-800">Record ID</span>
            <input
              value={form.subjectId}
              onChange={(e) => setForm({ ...form, subjectId: e.target.value })}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={formErrors.subjectId ? true : undefined}
              aria-describedby={formErrors.subjectId ? "deletion-subject-id-error" : undefined}
              className="rounded border border-slate-300 px-2 py-1 font-mono"
            />
            {formErrors.subjectId ? (
              <span id="deletion-subject-id-error" className="text-red-700">
                {formErrors.subjectId}
              </span>
            ) : null}
          </label>
          <label className="flex flex-col gap-1 md:col-span-2">
            <span className="font-medium text-slate-800">Legal basis</span>
            <input
              value={form.legalBasis}
              onChange={(e) => setForm({ ...form, legalBasis: e.target.value })}
              maxLength={128}
              aria-invalid={formErrors.legalBasis ? true : undefined}
              aria-describedby={formErrors.legalBasis ? "deletion-legal-basis-error" : undefined}
              className="rounded border border-slate-300 px-2 py-1"
            />
            {formErrors.legalBasis ? (
              <span id="deletion-legal-basis-error" className="text-red-700">
                {formErrors.legalBasis}
              </span>
            ) : null}
          </label>
          <label className="flex items-center gap-2 md:col-span-2">
            <input
              type="checkbox"
              checked={form.legalHold}
              onChange={(e) => setForm({ ...form, legalHold: e.target.checked })}
            />
            <span className="font-medium text-slate-800">
              A legal hold applies (the request is recorded but cannot be run)
            </span>
          </label>
          {form.legalHold ? (
            <label className="flex flex-col gap-1 md:col-span-2">
              <span className="font-medium text-slate-800">Hold reason</span>
              <input
                value={form.holdReason}
                onChange={(e) => setForm({ ...form, holdReason: e.target.value })}
                maxLength={500}
                aria-invalid={formErrors.holdReason ? true : undefined}
                aria-describedby={formErrors.holdReason ? "deletion-hold-reason-error" : undefined}
                className="rounded border border-slate-300 px-2 py-1"
              />
              {formErrors.holdReason ? (
                <span id="deletion-hold-reason-error" className="text-red-700">
                  {formErrors.holdReason}
                </span>
              ) : null}
            </label>
          ) : null}
        </div>
        <button
          type="submit"
          disabled={submitting}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Record deletion request
        </button>
      </form>
    </section>
  );
}
