"use client";

import { useRef, useState } from "react";
import { compareDocuments, type DocumentCompareOut } from "@/lib/api-client";
import { mismatchFieldLabel } from "@/lib/discrepancy";
import { MAX_COMPARE, MIN_COMPARE, comparisonSummary } from "@/lib/document-processing";

interface DocumentCompareBarProps {
  token: string;
  tenantId: string;
  selected: ReadonlyArray<{ id: string; filename: string }>;
  /** Refreshes the exceptions list after a comparison; reports its own failures. */
  onCompared: () => Promise<void>;
}

/** Keyed by selection, so a result is never shown beside a different set of documents. */
export function DocumentCompareBar({
  token,
  tenantId,
  selected,
  onCompared,
}: DocumentCompareBarProps) {
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<DocumentCompareOut | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleCompare() {
    if (busyRef.current || selected.length < MIN_COMPARE) return;
    busyRef.current = true;
    setBusy(true);
    setResult(null);
    setErrorMessage(null);
    let opened = false;
    try {
      const ids = selected.map((doc) => doc.id);
      const comparison = await compareDocuments(token, tenantId, ids);
      setResult(comparison);
      opened = comparison.exceptions_opened.length > 0;
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "The documents could not be compared");
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
    if (opened) await onCompared();
  }

  const filename = (id: string) =>
    selected.find((doc) => doc.id === id)?.filename ?? `Document ${id.slice(0, 8)}`;

  return (
    <div className="mt-3 text-xs">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          disabled={busy || selected.length < MIN_COMPARE}
          onClick={() => void handleCompare()}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Compare selected ({selected.length})
        </button>
        <p className="text-slate-600">
          Select {MIN_COMPARE} to {MAX_COMPARE} documents that have extracted values.
        </p>
      </div>
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="mt-2 font-medium text-slate-800">
        {result ? comparisonSummary(result) : null}
      </p>
      {result && result.mismatches.length > 0 ? (
        <>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-slate-800">
            {result.mismatches.map((mismatch) => (
              <li key={mismatch.field_name} className="break-all">
                <strong>{mismatchFieldLabel(mismatch.field_name)}:</strong>{" "}
                {Object.entries(mismatch.values_by_document)
                  .map(([id, value]) => `${value} (${filename(id)})`)
                  .join(", ")}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-slate-600">
            Resolve mismatches under Shipments &amp; Exceptions.
          </p>
        </>
      ) : null}
    </div>
  );
}
