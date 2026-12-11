"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { fetchLinkedDocument, resolveException, type ExceptionOut } from "@/lib/api-client";
import {
  NOT_COMPARABLE,
  buildMismatchResolution,
  describeHistory,
  type Mismatch,
} from "@/lib/discrepancy";
import { formatAuditTimestamp, shortUserRef } from "@/lib/provenance";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface DiscrepancyPanelProps {
  token: string;
  tenantId: string;
  exception: ExceptionOut;
  mismatch: Mismatch;
  onResolved: () => Promise<void>;
}

const MIN_REASON = 3;

export function DiscrepancyPanel({
  token,
  tenantId,
  exception,
  mismatch,
  onResolved,
}: DiscrepancyPanelProps) {
  const [choice, setChoice] = useState("");
  const [reason, setReason] = useState("");
  const [names, setNames] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const submittingRef = useRef(false);
  const open = exception.state !== "resolved";

  useUnsavedChangesGuard(open && reason.trim() !== "");

  // Stable across refreshes: the evidence of an exception never changes.
  const documentIds = mismatch.values.map((entry) => entry.documentId).join(",");
  useEffect(() => {
    let cancelled = false;
    void Promise.allSettled(
      documentIds.split(",").map((id) => fetchLinkedDocument(token, tenantId, id)),
    ).then((results) => {
      if (cancelled) return;
      const loaded: Record<string, string> = {};
      for (const result of results) {
        if (result.status === "fulfilled") loaded[result.value.id] = result.value.filename;
      }
      setNames(loaded);
    });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId, documentIds]);

  const documentName = (id: string) => names[id] ?? `Document ${id.slice(0, 8)}`;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submittingRef.current) return;
    const resolution = buildMismatchResolution(mismatch, choice);
    if (!resolution) {
      setErrorMessage("Choose which value is correct, or mark the documents as not comparable.");
      return;
    }
    if (reason.trim().length < MIN_REASON) {
      setErrorMessage("Explain the decision (at least 3 characters).");
      return;
    }
    submittingRef.current = true;
    setSubmitting(true);
    setErrorMessage(null);
    try {
      await resolveException(
        token,
        tenantId,
        exception.id,
        reason.trim(),
        exception.version,
        resolution,
      );
      setReason("");
      setChoice("");
      await onResolved();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to record the decision");
    } finally {
      submittingRef.current = false;
      setSubmitting(false);
    }
  }

  const history = describeHistory(exception.history_json);
  const reasonId = `mismatch-reason-${exception.id}`;

  return (
    <div className="mt-2 rounded border border-slate-200 bg-slate-50 p-3">
      <h4 className="font-semibold text-slate-900">{mismatch.fieldLabel} mismatch</h4>
      <p className="mt-0.5 text-slate-600">
        {mismatch.comparisonNote} The original documents are never changed.
      </p>

      {open ? (
        <form onSubmit={handleSubmit} className="mt-2 space-y-2">
          <fieldset disabled={submitting}>
            <legend className="font-medium text-slate-700">Which value is correct?</legend>
            <div className="mt-1 space-y-1">
              {mismatch.values.map((entry) => (
                <label key={entry.documentId} className="flex items-start gap-2 text-slate-800">
                  <input
                    type="radio"
                    name={`mismatch-${exception.id}`}
                    value={entry.documentId}
                    checked={choice === entry.documentId}
                    onChange={() => setChoice(entry.documentId)}
                  />
                  <span className="break-all">
                    <strong>{entry.value}</strong> — {documentName(entry.documentId)}
                  </span>
                </label>
              ))}
              <label className="flex items-start gap-2 text-slate-800">
                <input
                  type="radio"
                  name={`mismatch-${exception.id}`}
                  value={NOT_COMPARABLE}
                  checked={choice === NOT_COMPARABLE}
                  onChange={() => setChoice(NOT_COMPARABLE)}
                />
                <span>These values cannot be compared</span>
              </label>
            </div>
          </fieldset>
          <div>
            <label htmlFor={reasonId} className="block font-medium text-slate-700">
              Reason (required)
            </label>
            <input
              id={reasonId}
              value={reason}
              maxLength={500}
              onChange={(e) => setReason(e.target.value)}
              className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5"
            />
          </div>
          {errorMessage ? (
            <p role="alert" className="font-medium text-red-700">
              {errorMessage}
            </p>
          ) : null}
          <button
            type="submit"
            disabled={submitting}
            className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Record Decision
          </button>
        </form>
      ) : (
        <ul className="mt-2 list-disc pl-5 text-slate-800">
          {mismatch.values.map((entry) => (
            <li key={entry.documentId} className="break-all">
              <strong>{entry.value}</strong> — {documentName(entry.documentId)}
            </li>
          ))}
        </ul>
      )}

      <h5 className="mt-3 font-medium text-slate-700">History</h5>
      <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-slate-700">
        {history.map((entry, index) => (
          <li key={`${index}-${entry.action}`}>
            {entry.action} {formatAuditTimestamp(entry.at)} by{" "}
            <span title={entry.actorId ?? undefined}>{shortUserRef(entry.actorId)}</span>
            {entry.decision ? ` · ${entry.decision}` : ""}
            {entry.reason ? ` · ${entry.reason}` : ""}
          </li>
        ))}
      </ol>
    </div>
  );
}
