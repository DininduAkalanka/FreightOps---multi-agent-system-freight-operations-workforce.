"use client";

import { useState } from "react";
import {
  createQuote,
  exportApprovedQuote,
  fetchQuoteDetail,
  fetchQuoteOutboundEffects,
  fetchQuotes,
  fetchRateVersions,
  importRateCsv,
  publishRateVersion,
  reconcileOutboundEffect,
  sendApprovedQuote,
  submitQuote,
  type InquirySummaryOut,
  type OutboundEffectOut,
  type QuoteDetailOut,
  type QuoteExportOut,
  type QuoteSummaryOut,
  type RateVersionSummaryOut,
} from "@/lib/api-client";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface QuoteEditorPanelProps {
  token: string;
  tenantId: string;
  role: string;
  outboundSendEnabled: boolean;
  inquiries: InquirySummaryOut[];
  rateVersions: RateVersionSummaryOut[];
  quotes: QuoteSummaryOut[];
  onDataRefresh: (
    nextRates: RateVersionSummaryOut[],
    nextQuotes: QuoteSummaryOut[],
  ) => void;
  onApprovalsChanged?: () => Promise<void>;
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
}: QuoteEditorPanelProps) {
  const [rateName, setRateName] = useState("");
  const [rateCsv, setRateCsv] = useState("");
  const [selectedInquiryId, setSelectedInquiryId] = useState("");
  const [selectedRateVersionId, setSelectedRateVersionId] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [allowClarification, setAllowClarification] = useState(false);
  const [selectedQuote, setSelectedQuote] = useState<QuoteDetailOut | null>(null);
  const [exportedQuote, setExportedQuote] = useState<QuoteExportOut | null>(null);
  const [outboundEffects, setOutboundEffects] = useState<OutboundEffectOut[]>([]);
  const [recipientEmail, setRecipientEmail] = useState("shipper@client.example.invalid");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // An unimported rate draft would be lost when this panel unmounts or the page unloads.
  useUnsavedChangesGuard(rateName.trim() !== "" || rateCsv.trim() !== "");

  const confirmedInquiries = inquiries.filter((i) => i.status === "confirmed" || i.status === "clarification");
  const publishedRates = rateVersions.filter((rv) => rv.status === "published");
  const latestQuoteRev =
    selectedQuote && selectedQuote.revisions.length > 0
      ? selectedQuote.revisions[selectedQuote.revisions.length - 1]
      : null;

  async function refreshAll() {
    const [rvPage, qPage] = await Promise.all([
      fetchRateVersions(token, tenantId),
      fetchQuotes(token, tenantId),
    ]);
    onDataRefresh(rvPage.items, qPage.items);
  }

  async function handleImportRateCsv() {
    if (!rateName.trim() || !rateCsv.trim()) {
      setErrorMessage("Provide both rate version name and CSV content.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const created = await importRateCsv(token, tenantId, rateName.trim(), rateCsv);
      await refreshAll();
      setStatusMessage(`Imported draft rate version '${created.name}' (${created.rows.length} rows).`);
      setRateName("");
      setRateCsv("");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Rate import failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handlePublishRate(rv: RateVersionSummaryOut) {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await publishRateVersion(token, tenantId, rv.id, rv.version);
      await refreshAll();
      setStatusMessage(`Published rate version '${rv.name}'.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Publish failed");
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
        allow_clarification_draft: allowClarification,
      });
      setSelectedQuote(detail);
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
    setExportedQuote(null);
    try {
      const detail = await fetchQuoteDetail(token, tenantId, quoteId);
      setSelectedQuote(detail);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load quote detail");
    }
  }

  async function handleSubmitForApproval() {
    if (!selectedQuote || !latestQuoteRev) return;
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
      const updatedDetail = await fetchQuoteDetail(token, tenantId, selectedQuote.id);
      setSelectedQuote(updatedDetail);
      await refreshAll();
      if (onApprovalsChanged) await onApprovalsChanged();
      setStatusMessage(`Submitted revision ${app.revision_num} for distinct reviewer approval.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to submit quote");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleExportApproved() {
    if (!selectedQuote) return;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const exp = await exportApprovedQuote(token, tenantId, selectedQuote.id);
      setExportedQuote(exp);
      if (outboundSendEnabled) {
        const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, selectedQuote.id);
        setOutboundEffects(effectsRes.items);
      }
      setStatusMessage("Generated approved manual export bundle.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Quote export blocked");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleOutboundSend() {
    if (!selectedQuote || !latestQuoteRev) return;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const sent = await sendApprovedQuote(token, tenantId, selectedQuote.id, {
        recipient_email: recipientEmail.trim(),
        expected_payload_hash: latestQuoteRev.payload_hash,
        channel: "email_mock",
      });
      const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, selectedQuote.id);
      setOutboundEffects(effectsRes.items);
      setStatusMessage(
        `Dispatched approved quote rev ${sent.revision} (state: ${sent.state}, event: ${sent.provider_event_id ?? "pending"}).`,
      );
    } catch (err) {
      if (outboundSendEnabled) {
        try {
          const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, selectedQuote.id);
          setOutboundEffects(effectsRes.items);
        } catch {
          // Ignore follow-up read error when original dispatch failed.
        }
      }
      setErrorMessage(err instanceof Error ? err.message : "Outbound dispatch failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleReconcileEffect(
    eff: OutboundEffectOut,
    outcome: "confirmed_sent" | "confirmed_not_sent",
  ) {
    if (!selectedQuote) return;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const reconciled = await reconcileOutboundEffect(token, tenantId, eff.id, {
        outcome,
        reason: "Verified manually with outbound provider console",
        expected_version: eff.version,
      });
      const effectsRes = await fetchQuoteOutboundEffects(token, tenantId, selectedQuote.id);
      setOutboundEffects(effectsRes.items);
      setStatusMessage(`Reconciled outbound effect ${reconciled.id.slice(0, 8)} to ${reconciled.state}.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Reconciliation failed");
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
                {rv.status === "draft" ? (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handlePublishRate(rv)}
                    className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                  >
                    Publish (Reviewer)
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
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
                    Quote rev {q.current_revision} · {q.status}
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
        </div>
      </div>

      {selectedQuote && latestQuoteRev ? (
        <div className="mt-5 rounded border border-slate-200 bg-slate-50 p-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-slate-900">
              Quote Revision {latestQuoteRev.revision} ({latestQuoteRev.status}) · Total:{" "}
              {latestQuoteRev.total} {latestQuoteRev.currency}
            </h3>
            <span className="font-mono text-xs text-slate-600">
              hash: {latestQuoteRev.payload_hash.slice(0, 16)}
            </span>
          </div>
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
                    <th scope="col" className="py-1.5 pr-3">Qty</th>
                    <th scope="col" className="py-1.5 pr-3">Unit Price</th>
                    <th scope="col" className="py-1.5">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {latestQuoteRev.lines.map((ln) => (
                    <tr key={ln.id} className="border-b border-slate-200 last:border-b-0">
                      <td className="py-1.5 pr-3 font-medium">{ln.charge_code}</td>
                      <td className="py-1.5 pr-3">{ln.description}</td>
                      <td className="py-1.5 pr-3">{ln.quantity}</td>
                      <td className="py-1.5 pr-3">{ln.unit_price}</td>
                      <td className="py-1.5 font-medium">
                        {ln.amount} {ln.currency}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <pre className="mt-3 whitespace-pre-wrap rounded border border-slate-200 bg-white p-3 font-sans text-xs text-slate-800">
            {latestQuoteRev.draft_text}
          </pre>
          <div className="mt-3 flex flex-wrap gap-2">
            {selectedQuote.status === "draft" ? (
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
