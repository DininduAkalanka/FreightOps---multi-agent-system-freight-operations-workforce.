"use client";

import { useRef, useState, type FormEvent } from "react";
import {
  fetchInquiryDetail,
  recalculateQuote,
  type PricingRuleOut,
  type QuoteDetailOut,
  type QuoteRevisionOut,
  type RateVersionSummaryOut,
} from "@/lib/api-client";
import { currencyRuleLabel } from "@/lib/pricing-rules";
import { formatAuditTimestamp } from "@/lib/provenance";
import { canRecalculateQuote, hasFirmPrice, recalculationWarning } from "@/lib/quote-evidence";

interface QuoteRecalculatePanelProps {
  token: string;
  tenantId: string;
  role: string;
  quote: QuoteDetailOut;
  current: QuoteRevisionOut;
  publishedRates: RateVersionSummaryOut[];
  fxRules: PricingRuleOut[];
  onRecalculated: (detail: QuoteDetailOut) => Promise<void>;
}

const CURRENCIES = ["USD", "EUR", "GBP", "SGD"];
const FIELD = "mt-1 rounded border border-slate-300 bg-white px-2 py-1 text-slate-900";

/** Creates a new quote revision. Mount with a key of the quote ID and version. */
export function QuoteRecalculatePanel({
  token,
  tenantId,
  role,
  quote,
  current,
  publishedRates,
  fxRules,
  onRecalculated,
}: QuoteRecalculatePanelProps) {
  const savingRef = useRef(false);
  const [rateVersionId, setRateVersionId] = useState(
    publishedRates.some((rate) => rate.id === current.rate_version_id)
      ? (current.rate_version_id ?? "")
      : "",
  );
  const [currency, setCurrency] = useState(current.currency);
  const previousFxRef = current.input_snapshot.fx_rule_ref;
  const [fxRuleRef, setFxRuleRef] = useState(
    typeof previousFxRef === "string" ? previousFxRef : "",
  );
  const [allowClarification, setAllowClarification] = useState(false);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const warning = recalculationWarning(quote.status);
  const currencies = CURRENCIES.includes(current.currency)
    ? CURRENCIES
    : [current.currency, ...CURRENCIES];

  // A rule no longer in use cannot be chosen again, so it must not be sent unseen.
  const usableFxRef = fxRules.some((rule) => rule.rule_ref === fxRuleRef) ? fxRuleRef : "";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    if (rateVersionId === "") {
      setErrorMessage("Choose a published rate version.");
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      // Read fresh: the inquiry may have been corrected since this screen was loaded.
      const inquiry = await fetchInquiryDetail(token, tenantId, quote.inquiry_id);
      const detail = await recalculateQuote(token, tenantId, quote.id, {
        expected_version: quote.version,
        inquiry_revision: inquiry.current_revision,
        rate_version_id: rateVersionId,
        currency,
        fx_rule_ref: usableFxRef || null,
        allow_clarification_draft: allowClarification,
      });
      await onRecalculated(detail);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to recalculate the quote");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <div className="mt-4 rounded border border-slate-200 bg-white p-3 text-xs">
      <h4 className="font-semibold text-slate-900">Revisions</h4>
      <ol className="mt-1 space-y-0.5 text-slate-700">
        {quote.revisions.map((revision) => (
          <li key={revision.id}>
            Revision {revision.revision} ·{" "}
            {hasFirmPrice(revision.status)
              ? `${revision.total} ${revision.currency}`
              : "no price"}{" "}
            · {revision.status} · inquiry revision {revision.inquiry_revision} ·{" "}
            {formatAuditTimestamp(revision.created_at)}
          </li>
        ))}
      </ol>

      {canRecalculateQuote(role) ? (
        <details className="mt-2">
          <summary className="cursor-pointer font-medium text-slate-800">
            Recalculate this quote
          </summary>
          <form onSubmit={handleSubmit} aria-label="Recalculate quote" className="mt-2 space-y-2">
            <p className="text-slate-600">
              Adds revision {quote.current_revision + 1} from the latest inquiry details. Earlier
              revisions are kept, and the new one needs approval.
            </p>
            {warning ? <p className="font-medium text-amber-900">{warning}</p> : null}
            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label htmlFor="recalculate-rate" className="block font-medium text-slate-700">
                  Rate version to use
                </label>
                <select
                  id="recalculate-rate"
                  value={rateVersionId}
                  disabled={saving}
                  onChange={(e) => setRateVersionId(e.target.value)}
                  className={FIELD}
                >
                  <option value="">Choose a rate version</option>
                  {publishedRates.map((rate) => (
                    <option key={rate.id} value={rate.id}>
                      {rate.name}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="recalculate-currency" className="block font-medium text-slate-700">
                  Quote currency
                </label>
                <select
                  id="recalculate-currency"
                  value={currency}
                  disabled={saving}
                  onChange={(e) => setCurrency(e.target.value)}
                  className={FIELD}
                >
                  {currencies.map((code) => (
                    <option key={code} value={code}>
                      {code}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="recalculate-fx-rule" className="block font-medium text-slate-700">
                  Currency rule (if rates are in another currency)
                </label>
                <select
                  id="recalculate-fx-rule"
                  value={usableFxRef}
                  disabled={saving}
                  onChange={(e) => setFxRuleRef(e.target.value)}
                  className={FIELD}
                >
                  <option value="">None</option>
                  {fxRules.map((rule) => (
                    <option key={rule.id} value={rule.rule_ref}>
                      {currencyRuleLabel(rule)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <label className="flex items-center gap-2 text-slate-700">
              <input
                type="checkbox"
                checked={allowClarification}
                disabled={saving}
                onChange={(e) => setAllowClarification(e.target.checked)}
              />
              Create a clarification draft if a price cannot be calculated
            </label>
            <button
              type="submit"
              disabled={saving}
              className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Create revision {quote.current_revision + 1}
            </button>
          </form>
        </details>
      ) : null}
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </div>
  );
}
