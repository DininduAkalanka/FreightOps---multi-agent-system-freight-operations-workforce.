"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  createQuote,
  exportApprovedQuote,
  fetchPricingRules,
  fetchQuoteDetail,
  fetchQuoteOutboundEffects,
  importRateCsv,
  reconcileOutboundEffect,
  sendApprovedQuote,
  submitQuote,
  type InquirySummaryOut,
  type OutboundEffectOut,
  type PricingRuleOut,
  type QuoteDetailOut,
  type QuoteExportOut,
  type QuoteSummaryOut,
  type RateVersionSummaryOut,
} from "@/lib/api-client";
import { PricingRulesPanel } from "@/components/pricing-rules-panel";
import { RateReviewPanel } from "@/components/rate-review-panel";
import { ApiProblemError, type ApiFieldError } from "@/lib/api-problem";
import { describeRateImportError } from "@/lib/rate-review";
import { QuoteRecalculatePanel } from "@/components/quote-recalculate-panel";
import { currencyRuleLabel } from "@/lib/pricing-rules";
import { formatAuditTimestamp } from "@/lib/provenance";
import { createRecordSelection, messageFor } from "@/lib/record-selection";
import {
  blockedDetail,
  canSubmitRevision,
  describeQuoteInputs,
  hasFirmPrice,
  listBlockedFields,
  quoteExpiryState,
} from "@/lib/quote-evidence";
import { UNSAVED_CHANGES_PROMPT } from "@/lib/unsaved-changes";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface QuoteEditorPanelProps {
  token: string;
  tenantId: string;
  role: string;
  outboundSendEnabled: boolean;
  inquiries: InquirySummaryOut[];
  rateVersions: RateVersionSummaryOut[];
  quotes: QuoteSummaryOut[];
  onDataRefresh: () => Promise<void>;
  onApprovalsChanged?: () => Promise<void>;
  inquiriesLoadMore?: ReactNode;
  ratesLoadMore?: ReactNode;
  quotesLoadMore?: ReactNode;
}

export function QuoteEditorPanel({
  token,
  tenantId,
  role,
  outboundSendEnabled,
  inquiries,
  rateVersions,
  quotes,
  onDataRefresh,
  onApprovalsChanged,
  inquiriesLoadMore,
  ratesLoadMore,
  quotesLoadMore,
}: QuoteEditorPanelProps) {
  const [rateName, setRateName] = useState("");
  const [rateCsv, setRateCsv] = useState("");
  const [importErrors, setImportErrors] = useState<readonly ApiFieldError[]>([]);
  const [reviewRateId, setReviewRateId] = useState<string | null>(null);
  const [showRules, setShowRules] = useState(false);
  const ruleDraftDirty = useRef(false);
  const handleRuleDirty = useCallback((dirty: boolean) => {
    ruleDraftDirty.current = dirty;
  }, []);
  const [selectedInquiryId, setSelectedInquiryId] = useState("");
  const [selectedRateVersionId, setSelectedRateVersionId] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [fxRules, setFxRules] = useState<PricingRuleOut[] | null>([]);
  const [fxRulesVersion, setFxRulesVersion] = useState(0);
  const [fxRuleRef, setFxRuleRef] = useState("");
  const [allowClarification, setAllowClarification] = useState(false);
  const [selectedQuote, setSelectedQuote] = useState<QuoteDetailOut | null>(null);
  const [exportedQuote, setExportedQuote] = useState<QuoteExportOut | null>(null);
  const [outboundEffects, setOutboundEffects] = useState<OutboundEffectOut[]>([]);
  const [recipientEmail, setRecipientEmail] = useState("shipper@client.example.invalid");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  // Export text, dispatch records and messages must stay with the quote they belong to.
  const quoteSelection = useRef(createRecordSelection());

  useEffect(() => {
    let cancelled = false;
    fetchPricingRules(token, tenantId)
      .then((rules) => {
        if (cancelled) return;
        setFxRules(rules.filter((rule) => rule.rule_kind === "fx" && rule.status === "approved"));
      })
      .catch(() => {
        // Quotes in the currency of the rates still work, so this only shows a note.
        if (!cancelled) setFxRules(null);
      });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId, fxRulesVersion]);

  // An unimported rate draft would be lost when this panel unmounts or the page unloads.
  useUnsavedChangesGuard(rateName.trim() !== "" || rateCsv.trim() !== "");

  const confirmedInquiries = inquiries.filter((i) => i.status === "confirmed" || i.status === "clarification");
  const publishedRates = rateVersions.filter((rv) => rv.status === "published");
  const latestQuoteRev =
    selectedQuote && selectedQuote.revisions.length > 0
      ? selectedQuote.revisions[selectedQuote.revisions.length - 1]
      : null;
  const quoteRateVersion = latestQuoteRev?.rate_version_id
    ? (rateVersions.find((rv) => rv.id === latestQuoteRev.rate_version_id) ?? null)
    : null;
  const quoteInputs = latestQuoteRev ? describeQuoteInputs(latestQuoteRev.input_snapshot) : [];
  const quoteBlockedFields = latestQuoteRev ? listBlockedFields(latestQuoteRev.input_snapshot) : [];
  const quoteBlockedDetail = latestQuoteRev ? blockedDetail(latestQuoteRev.input_snapshot) : null;
  const quoteExpiry = latestQuoteRev ? quoteExpiryState(latestQuoteRev.expires_at) : "unknown";

  // Export text and dispatch effects belong to one quote; never carry them over to another.
  function showQuote(detail: QuoteDetailOut) {
    quoteSelection.current.show(detail.id);
    setSelectedQuote(detail);
    setExportedQuote(null);
    setOutboundEffects([]);
  }

  async function refreshAll() {
    await onDataRefresh();
  }

  async function handleImportRateCsv() {
    if (!rateName.trim() || !rateCsv.trim()) {
      setErrorMessage("Provide both rate version name and CSV content.");
      return;
    }
    setSubmitting(true);
    setImportErrors([]);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await importRateCsv(token, tenantId, rateName.trim(), rateCsv);
      await refreshAll();
      setStatusMessage(`Imported draft rate version '${created.name}' (${created.rows.length} rows).`);
      setRateName("");
      setRateCsv("");
    } catch (err) {
      if (err instanceof ApiProblemError) setImportErrors(err.fieldErrors);
      setErrorMessage(err instanceof Error ? err.message : "Rate import failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCreateQuote() {
    const inq = inquiries.find((i) => i.id === selectedInquiryId);
    if (!inq) {
      setErrorMessage("Select a confirmed inquiry before calculating a quote.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const detail = await createQuote(token, tenantId, {
        inquiry_id: inq.id,
        inquiry_revision: inq.current_revision,
        rate_version_id: selectedRateVersionId || null,
        currency,
        fx_rule_ref: fxRuleRef || null,
        allow_clarification_draft: allowClarification,
      });
      showQuote(detail);
      await refreshAll();
      setStatusMessage(`Created quote revision ${detail.current_revision} (${detail.status}).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Quote calculation blocked");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleInspectQuote(quoteId: string) {
    setErrorMessage(null);
    // Only the quote opened last is shown, whichever answer arrives first.
    const isLatest = quoteSelection.current.begin();
    try {
      const detail = await fetchQuoteDetail(token, tenantId, quoteId);
      if (isLatest()) showQuote(detail);
    } catch (err) {
      if (!isLatest()) return;
      setErrorMessage(err instanceof Error ? err.message : "Failed to load quote detail");
    }
  }

  function quoteMessage(quoteId: string, text: string): string {
    return messageFor(quoteSelection.current, quoteId, "Quote", text);
  }

  async function handleSubmitForApproval() {
    if (!selectedQuote || !latestQuoteRev) return;
    const quoteId = selectedQuote.id;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const app = await submitQuote(
        token,
        tenantId,
        selectedQuote.id,
        selectedQuote.current_revision,
        selectedQuote.version,
        latestQuoteRev.payload_hash,
      );
      const updatedDetail = await fetchQuoteDetail(token, tenantId, quoteId);
      if (quoteSelection.current.isShown(quoteId)) setSelectedQuote(updatedDetail);
      await refreshAll();
      if (onApprovalsChanged) await onApprovalsChanged();
      setStatusMessage(
        quoteMessage(quoteId, `Submitted revision ${app.revision_num} for distinct reviewer approval.`),
      );
    } catch (err) {
      setErrorMessage(
        quoteMessage(quoteId, err instanceof Error ? err.message : "Failed to submit quote"),
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleExportApproved() {
    if (!selectedQuote) return;
    const quoteId = selectedQuote.id;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const exp = await exportApprovedQuote(token, tenantId, quoteId);
      // Export text is shown only under its own quote, never under one opened meanwhile.
      if (quoteSelection.current.isShown(quoteId)) setExportedQuote(exp);
      if (outboundSendEnabled) {
        const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, quoteId);
        if (quoteSelection.current.isShown(quoteId)) setOutboundEffects(effectsRes.items);
      }
      setStatusMessage(quoteMessage(quoteId, "Generated approved manual export bundle."));
    } catch (err) {
      setErrorMessage(
        quoteMessage(quoteId, err instanceof Error ? err.message : "Quote export blocked"),
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleOutboundSend() {
    if (!selectedQuote || !latestQuoteRev) return;
    const quoteId = selectedQuote.id;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const sent = await sendApprovedQuote(token, tenantId, quoteId, {
        recipient_email: recipientEmail.trim(),
        expected_payload_hash: latestQuoteRev.payload_hash,
        channel: "email_mock",
      });
      const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, quoteId);
      if (quoteSelection.current.isShown(quoteId)) setOutboundEffects(effectsRes.items);
      setStatusMessage(
        quoteMessage(
          quoteId,
          `Dispatched approved quote rev ${sent.revision} (state: ${sent.state}, event: ${sent.provider_event_id ?? "pending"}).`,
        ),
      );
    } catch (err) {
      if (outboundSendEnabled) {
        try {
          const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, quoteId);
          if (quoteSelection.current.isShown(quoteId)) setOutboundEffects(effectsRes.items);
        } catch {
          // Ignore follow-up read error when original dispatch failed.
        }
      }
      setErrorMessage(
        quoteMessage(quoteId, err instanceof Error ? err.message : "Outbound dispatch failed"),
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReconcileEffect(
    eff: OutboundEffectOut,
    outcome: "confirmed_sent" | "confirmed_not_sent",
  ) {
    if (!selectedQuote) return;
    const quoteId = selectedQuote.id;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const reconciled = await reconcileOutboundEffect(token, tenantId, eff.id, {
        outcome,
        reason: "Verified manually with outbound provider console",
        expected_version: eff.version,
      });
      const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, quoteId);
      if (quoteSelection.current.isShown(quoteId)) setOutboundEffects(effectsRes.items);
      setStatusMessage(
        quoteMessage(
          quoteId,
          `Reconciled outbound effect ${reconciled.id.slice(0, 8)} to ${reconciled.state}.`,
        ),
      );
    } catch (err) {
      setErrorMessage(
        quoteMessage(quoteId, err instanceof Error ? err.message : "Reconciliation failed"),
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="quote-engine-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="quote-engine-heading" className="text-base font-semibold text-slate-900">
          Rates &amp; Deterministic Decimal Quotations (M4)
        </h2>
        <span className="text-xs text-slate-600">
          {rateVersions.length} rate version(s) · {quotes.length} quote(s)
        </span>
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

      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div className="rounded border border-slate-200 bg-slate-50 p-4 text-sm">
          <h3 className="font-semibold text-slate-900">Rate Versions &amp; CSV Import</h3>
          <div className="mt-3 space-y-2">
            <div>
              <label htmlFor="rate-version-name" className="block text-xs font-medium text-slate-700">
                Rate Sheet Name
              </label>
              <input
                id="rate-version-name"
                value={rateName}
                onChange={(e) => setRateName(e.target.value)}
                placeholder="Air Synthetic Tariff Q4"
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="rate-csv-input" className="block text-xs font-medium text-slate-700">
                Rate CSV (no formulas; validated before draft save)
              </label>
              <textarea
                id="rate-csv-input"
                rows={3}
                value={rateCsv}
                onChange={(e) => setRateCsv(e.target.value)}
                placeholder="rate_ref,carrier_ref,mode,origin_namespace,origin_code,..."
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
              />
            </div>
            <button
              type="button"
              disabled={submitting}
              onClick={handleImportRateCsv}
              className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              Validate &amp; Import Draft
            </button>
            {importErrors.length > 0 ? (
              <div
                className="max-h-48 overflow-y-auto rounded border border-red-200 bg-red-50 p-2 text-xs text-red-900"
                role="region"
                aria-label="Rate CSV problems"
                tabIndex={0}
              >
                <p className="font-medium">Nothing was imported. Fix these and try again:</p>
                <ul className="mt-1 list-disc pl-5">
                  {importErrors.map((problem, index) => (
                    <li key={index}>{describeRateImportError(problem)}</li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          <ul className="mt-4 space-y-2 text-xs">
            {rateVersions.map((rv) => (
              <li
                key={rv.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 bg-white px-3 py-2"
              >
                <div>
                  <p className="font-semibold text-slate-900">
                    {rv.name} · [{rv.status}]
                  </p>
                  <p className="text-slate-600">
                    {rv.row_count} row(s) · hash {rv.content_hash.slice(0, 12)}
                  </p>
                </div>
                <button
                  type="button"
                  aria-expanded={reviewRateId === rv.id}
                  onClick={() =>
                    setReviewRateId((current) => (current === rv.id ? null : rv.id))
                  }
                  className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                >
                  {reviewRateId === rv.id ? "Hide Rates" : "View Rates"}
                </button>
                {reviewRateId === rv.id ? (
                  <RateReviewPanel
                    key={`${rv.id}-${rv.version}`}
                    token={token}
                    tenantId={tenantId}
                    rateVersionId={rv.id}
                    onPublished={async (name) => {
                      setErrorMessage(null);
                      setStatusMessage(`Published rate version '${name}'.`);
                      await refreshAll();
                    }}
                  />
                ) : null}
              </li>
            ))}
          </ul>
          {ratesLoadMore}
          <button
            type="button"
            aria-expanded={showRules}
            onClick={() => {
              if (ruleDraftDirty.current && !window.confirm(UNSAVED_CHANGES_PROMPT)) return;
              setShowRules((current) => !current);
            }}
            className="mt-4 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
          >
            {showRules ? "Hide Pricing Rules" : "View Pricing Rules"}
          </button>
          {showRules ? (
            <PricingRulesPanel
              token={token}
              tenantId={tenantId}
              role={role}
              onDirtyChange={handleRuleDirty}
              onApproved={() => setFxRulesVersion((version) => version + 1)}
            />
          ) : null}
        </div>

        <div className="rounded border border-slate-200 bg-white p-4 text-sm">
          <h3 className="font-semibold text-slate-900">Quote Generator (Decimal Only)</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="quote-inquiry-select" className="block text-xs font-medium text-slate-700">
                Confirmed Inquiry
              </label>
              <select
                id="quote-inquiry-select"
                value={selectedInquiryId}
                onChange={(e) => setSelectedInquiryId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
              >
                <option value="">Select inquiry...</option>
                {confirmedInquiries.map((inq) => (
                  <option key={inq.id} value={inq.id}>
                    {inq.classification} rev {inq.current_revision} ({inq.status})
                  </option>
                ))}
              </select>
              {inquiriesLoadMore}
            </div>
            <div>
              <label htmlFor="quote-rate-select" className="block text-xs font-medium text-slate-700">
                Published Rate Version
              </label>
              <select
                id="quote-rate-select"
                value={selectedRateVersionId}
                onChange={(e) => setSelectedRateVersionId(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
              >
                <option value="">None (clarification only)</option>
                {publishedRates.map((rv) => (
                  <option key={rv.id} value={rv.id}>
                    {rv.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="quote-currency" className="block text-xs font-medium text-slate-700">
                Target Currency
              </label>
              <select
                id="quote-currency"
                value={currency}
                onChange={(e) => setCurrency(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
              >
                <option value="USD">USD</option>
                <option value="EUR">EUR</option>
                <option value="GBP">GBP</option>
                <option value="SGD">SGD</option>
              </select>
            </div>
            <div>
              <label htmlFor="quote-fx-rule" className="block text-xs font-medium text-slate-700">
                Currency rule (if rates are in another currency)
              </label>
              <select
                id="quote-fx-rule"
                value={fxRuleRef}
                onChange={(e) => setFxRuleRef(e.target.value)}
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-sm"
              >
                <option value="">None</option>
                {(fxRules ?? []).map((rule) => (
                  <option key={rule.id} value={rule.rule_ref}>
                    {currencyRuleLabel(rule)}
                  </option>
                ))}
              </select>
              {fxRules === null ? (
                <p className="mt-1 text-xs text-amber-900">Currency rules could not be loaded.</p>
              ) : null}
            </div>
            <div className="flex items-end">
              <label className="flex items-center gap-2 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={allowClarification}
                  onChange={(e) => setAllowClarification(e.target.checked)}
                />
                Allow factual clarification draft if blocked
              </label>
            </div>
          </div>

          <button
            type="button"
            disabled={submitting}
            onClick={handleCreateQuote}
            className="mt-3 rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Calculate Deterministic Quote
          </button>

          {quotes.length > 0 ? (
            <ul className="mt-4 space-y-1.5 text-xs">
              {quotes.map((q) => (
                <li
                  key={q.id}
                  className="flex items-center justify-between rounded border border-slate-200 px-2.5 py-1.5"
                >
                  <span>
                    Quote {q.id.slice(0, 8)} · rev {q.current_revision} · {q.status}
                    <span className="block text-slate-600">
                      Created {formatAuditTimestamp(q.created_at)}
                    </span>
                  </span>
                  <button
                    type="button"
                    onClick={() => handleInspectQuote(q.id)}
                    className="rounded border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-50"
                  >
                    Inspect Lines
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
          {quotesLoadMore}
        </div>
      </div>

      {selectedQuote && latestQuoteRev ? (
        <div className="mt-5 rounded border border-slate-200 bg-slate-50 p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-slate-900">
              Quote Revision {latestQuoteRev.revision} ({latestQuoteRev.status}) ·{" "}
              {hasFirmPrice(latestQuoteRev.status)
                ? `Total: ${latestQuoteRev.total} ${latestQuoteRev.currency}`
                : "No price: clarification needed"}
            </h3>
            <span
              className="font-mono text-xs text-slate-600"
              title={latestQuoteRev.payload_hash}
            >
              hash: {latestQuoteRev.payload_hash.slice(0, 16)}
            </span>
          </div>
          {quoteExpiry !== "valid" ? (
            <p className="mt-2 text-xs font-medium text-amber-900">
              {quoteExpiry === "expired"
                ? "This revision has expired and cannot be submitted, approved or exported."
                : "The expiry of this revision could not be read; treat it as unverified."}
            </p>
          ) : null}
          {!hasFirmPrice(latestQuoteRev.status) ? (
            <div className="mt-3 rounded border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
              <h4 className="font-semibold">Missing or Blocked Fields</h4>
              {quoteBlockedDetail ? <p className="mt-1">{quoteBlockedDetail}</p> : null}
              {quoteBlockedFields.length > 0 ? (
                <ul className="mt-1 list-disc pl-5">
                  {quoteBlockedFields.map((f, index) => (
                    <li key={`${index}-${f.field}`}>
                      {f.field}: {f.reason}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1">No specific fields were recorded.</p>
              )}
            </div>
          ) : null}
          <dl className="mt-3 grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <dt className="font-medium text-slate-600">Rate version</dt>
              <dd className="text-slate-900">
                {latestQuoteRev.rate_version_id ? (
                  <span title={latestQuoteRev.rate_version_id}>
                    {quoteRateVersion
                      ? `${quoteRateVersion.name} [${quoteRateVersion.status}]`
                      : `Rate version ${latestQuoteRev.rate_version_id.slice(0, 8)}`}
                  </span>
                ) : (
                  "None used"
                )}
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-600">Pricing rules</dt>
              <dd className="break-all text-slate-900">
                {latestQuoteRev.rule_version}
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-600">Inquiry revision</dt>
              <dd className="text-slate-900">
                {latestQuoteRev.inquiry_revision}
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-600">Currency</dt>
              <dd className="text-slate-900">
                {latestQuoteRev.currency}
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-600">Subtotal</dt>
              <dd className="text-slate-900">
                {hasFirmPrice(latestQuoteRev.status)
                  ? `${latestQuoteRev.subtotal} ${latestQuoteRev.currency}`
                  : "Not priced"}
              </dd>
            </div>
            <div>
              <dt className="font-medium text-slate-600">Valid until</dt>
              <dd className="text-slate-900">
                {formatAuditTimestamp(latestQuoteRev.expires_at)}
                {quoteExpiry === "expired" ? " (expired)" : ""}
              </dd>
            </div>
          </dl>
          <h4 className="mt-4 text-xs font-semibold text-slate-900">Calculation Inputs</h4>
          {quoteInputs.length > 0 ? (
            <dl className="mt-1 grid gap-x-4 gap-y-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
              {quoteInputs.map((row) => (
                <div key={row.label}>
                  <dt className="font-medium text-slate-600">{row.label}</dt>
                  <dd className="text-slate-900">{row.value}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="mt-1 text-xs text-slate-600">No calculation inputs were recorded.</p>
          )}
          {latestQuoteRev.lines.length > 0 ? (
            <div
              className="mt-3 overflow-x-auto"
              role="region"
              aria-label="Quote line items table"
              tabIndex={0}
            >
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-300 text-slate-700">
                    <th scope="col" className="py-1.5 pr-3">Code</th>
                    <th scope="col" className="py-1.5 pr-3">Description</th>
                    <th scope="col" className="py-1.5 pr-3">Basis</th>
                    <th scope="col" className="py-1.5 pr-3">Qty</th>
                    <th scope="col" className="py-1.5 pr-3">Unit Price</th>
                    <th scope="col" className="py-1.5 pr-3">Amount</th>
                    <th scope="col" className="py-1.5">Rate Source</th>
                  </tr>
                </thead>
                <tbody>
                  {latestQuoteRev.lines.map((ln) => (
                    <tr key={ln.id} className="border-b border-slate-200 last:border-b-0">
                      <td className="py-1.5 pr-3 font-medium">{ln.charge_code}</td>
                      <td className="py-1.5 pr-3">{ln.description}</td>
                      <td className="py-1.5 pr-3">{ln.basis}</td>
                      <td className="py-1.5 pr-3">{ln.quantity}</td>
                      <td className="py-1.5 pr-3">{ln.unit_price}</td>
                      <td className="py-1.5 pr-3 font-medium">
                        {ln.amount} {ln.currency}
                      </td>
                      <td className="py-1.5">
                        {ln.source_rate_row_id ? "Published rate row" : "No rate row (rule)"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <h4 className="mt-4 text-xs font-semibold text-slate-900">Draft Preview</h4>
          <pre className="mt-1 whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 font-sans text-xs text-slate-800">
            {latestQuoteRev.draft_text}
          </pre>
          <div className="mt-3 flex flex-wrap gap-2">
            {canSubmitRevision(selectedQuote.status, latestQuoteRev.status) ? (
              <button
                type="button"
                disabled={submitting}
                onClick={handleSubmitForApproval}
                className="rounded border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
              >
                Submit Revision {selectedQuote.current_revision} for Approval
              </button>
            ) : null}
            <button
              type="button"
              disabled={submitting}
              onClick={handleExportApproved}
              className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Export Approved Draft (Manual)
            </button>
          </div>
          {exportedQuote ? (
            <pre className="mt-3 whitespace-pre-wrap rounded border border-emerald-300 bg-emerald-50 p-3 font-mono text-xs text-emerald-950">
              {exportedQuote.export_text}
            </pre>
          ) : null}

          <QuoteRecalculatePanel
            key={`${selectedQuote.id}-${selectedQuote.version}`}
            token={token}
            tenantId={tenantId}
            role={role}
            quote={selectedQuote}
            current={latestQuoteRev}
            publishedRates={publishedRates}
            fxRules={fxRules ?? []}
            onRecalculated={async (detail) => {
              // Another quote may have been opened while the new revision was calculated.
              const message = quoteMessage(
                detail.id,
                `Created quote revision ${detail.current_revision} (${detail.status}).`,
              );
              if (quoteSelection.current.isShown(detail.id)) showQuote(detail);
              setErrorMessage(null);
              setStatusMessage(message);
              await refreshAll();
              if (onApprovalsChanged) await onApprovalsChanged();
            }}
          />

          <div className="mt-4 rounded border border-slate-200 bg-white p-3 space-y-2">
            <h4 className="text-xs font-semibold text-slate-900">
              Flag-Gated Outbound Dispatch (FR-26 · {outboundSendEnabled ? "Enabled" : "Disabled"})
            </h4>
            {!outboundSendEnabled ? (
              <p className="text-xs text-slate-600">
                Outbound dispatch is gated off (<code>ENABLE_OUTBOUND_SEND=false</code>); use
                approved manual export above.
              </p>
            ) : (
              <div className="space-y-2">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                  <div className="flex-1">
                    <label htmlFor="outbound-recipient-email" className="block text-xs text-slate-700">
                      Recipient Email (Synthetic / Customer)
                    </label>
                    <input
                      id="outbound-recipient-email"
                      type="email"
                      value={recipientEmail}
                      onChange={(e) => setRecipientEmail(e.target.value)}
                      className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1 text-xs"
                    />
                  </div>
                  <button
                    type="button"
                    disabled={submitting || selectedQuote.status !== "approved"}
                    onClick={handleOutboundSend}
                    className="rounded bg-indigo-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-800 disabled:opacity-50"
                  >
                    Send Approved Quote
                  </button>
                </div>
                {outboundEffects.length > 0 ? (
                  <ul className="space-y-1.5 pt-1 text-xs">
                    {outboundEffects.map((eff) => (
                      <li key={eff.id} className="rounded border border-slate-200 bg-slate-50 p-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span>
                            Rev {eff.revision} -&gt; {eff.recipient_email} ·{" "}
                            <strong>{eff.state}</strong>
                          </span>
                          <span className="text-slate-600">
                            {eff.provider_event_id ?? eff.error_code ?? eff.provider_name}
                          </span>
                        </div>
                        {eff.state === "unknown_effect_frozen" &&
                        ["reviewer", "manager", "tenant_admin"].includes(role) ? (
                          <div className="mt-2 flex gap-2">
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => handleReconcileEffect(eff, "confirmed_sent")}
                              className="rounded bg-emerald-700 px-2 py-0.5 text-xs text-white"
                            >
                              Reconcile: Confirmed Sent
                            </button>
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => handleReconcileEffect(eff, "confirmed_not_sent")}
                              className="rounded bg-amber-700 px-2 py-0.5 text-xs text-white"
                            >
                              Reconcile: Void / Safe Retry
                            </button>
                          </div>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
