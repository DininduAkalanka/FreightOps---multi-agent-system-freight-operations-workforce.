"use client";

import { useEffect, useRef, useState } from "react";
import {
  fetchRateVersionDetail,
  publishRateVersion,
  type RateVersionOut,
} from "@/lib/api-client";
import { rateValidity } from "@/lib/rate-review";

interface RateReviewPanelProps {
  token: string;
  tenantId: string;
  rateVersionId: string;
  onPublished: (name: string) => Promise<void>;
}

const PAGE = 50;
const TH = "px-2 py-1 font-medium";
const TD = "px-2 py-1";
const VALIDITY_NOTES = { current: "", future: " (not started)", expired: " (expired)" };

/** Shows every rate, so a reviewer publishes only what they have seen. */
export function RateReviewPanel({
  token,
  tenantId,
  rateVersionId,
  onPublished,
}: RateReviewPanelProps) {
  const savingRef = useRef(false);
  const [detail, setDetail] = useState<RateVersionOut | null>(null);
  const [visible, setVisible] = useState(PAGE);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchRateVersionDetail(token, tenantId, rateVersionId)
      .then((loaded) => {
        if (!cancelled) setDetail(loaded);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setErrorMessage(err instanceof Error ? err.message : "Failed to load the rates");
      });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId, rateVersionId]);

  async function handlePublish() {
    if (savingRef.current || !detail) return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      // The version that was shown, so rates changed since are never published unseen.
      await publishRateVersion(token, tenantId, detail.id, detail.version);
      await onPublished(detail.name);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Publish failed");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  const today = new Date().toISOString().slice(0, 10);
  const total = detail?.rows.length ?? 0;
  const shown = Math.min(visible, total);

  return (
    <div className="w-full min-w-0">
      {detail ? (
        <>
          <div
            className="max-h-96 overflow-auto"
            role="region"
            aria-label={`Rates in ${detail.name}`}
            tabIndex={0}
          >
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-300 text-slate-700">
                  <th scope="col" className={TH}>Reference</th>
                  <th scope="col" className={TH}>Carrier</th>
                  <th scope="col" className={TH}>Mode</th>
                  <th scope="col" className={TH}>Route</th>
                  <th scope="col" className={TH}>Service</th>
                  <th scope="col" className={TH}>Quantity</th>
                  <th scope="col" className={TH}>Price</th>
                  <th scope="col" className={TH}>Minimum</th>
                  <th scope="col" className={TH}>Valid</th>
                  <th scope="col" className={TH}>Priority</th>
                  <th scope="col" className={TH}>Rules</th>
                </tr>
              </thead>
              <tbody>
                {detail.rows.slice(0, shown).map((row) => (
                  <tr key={row.id} className="border-b border-slate-100 last:border-b-0">
                    <td className={`${TD} font-medium text-slate-900`}>{row.rate_ref}</td>
                    <td className={TD}>{row.carrier_ref}</td>
                    <td className={TD}>{row.mode}</td>
                    <td className={`${TD} whitespace-nowrap`}>
                      {row.origin_namespace} {row.origin_code} to {row.destination_namespace}{" "}
                      {row.destination_code}
                    </td>
                    <td className={TD}>{row.service}</td>
                    <td className={`${TD} whitespace-nowrap`}>
                      {row.min_qty} to {row.max_qty}
                    </td>
                    <td className={`${TD} whitespace-nowrap font-medium text-slate-900`}>
                      {row.unit_amount} {row.currency} {row.basis.replaceAll("_", " ")}
                    </td>
                    <td className={`${TD} whitespace-nowrap`}>
                      {row.minimum_charge} {row.currency}
                    </td>
                    <td className={`${TD} whitespace-nowrap`}>
                      {row.effective_from} to {row.effective_to}
                      {VALIDITY_NOTES[rateValidity(row.effective_from, row.effective_to, today)]}
                    </td>
                    <td className={TD}>{row.priority}</td>
                    <td className={TD}>
                      {[row.surcharge_rule_ref, row.volumetric_divisor_ref]
                        .filter(Boolean)
                        .join(", ") || "None"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <p aria-live="polite" className="text-slate-600">
              Showing {shown} of {total} rates.
            </p>
            {shown < total ? (
              <button
                type="button"
                onClick={() => setVisible((current) => current + PAGE)}
                className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-800 hover:bg-slate-50"
              >
                Show more rates
              </button>
            ) : null}
            {detail.status === "draft" ? (
              <button
                type="button"
                disabled={saving}
                onClick={() => void handlePublish()}
                className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                Publish (Reviewer)
              </button>
            ) : null}
          </div>
        </>
      ) : errorMessage ? null : (
        <p className="text-slate-600">Loading rates...</p>
      )}
      {errorMessage ? (
        <p role="alert" className="mt-1 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </div>
  );
}
