"use client";

import { useState, type FormEvent, type ReactNode } from "react";
import {
  acknowledgeInvoiceReconciliation,
  createInvoiceReconciliation,
  type InvoiceReconciliationOut,
  type QuoteSummaryOut,
} from "@/lib/api-client";

interface InvoiceReconciliationPanelProps {
  token: string;
  tenantId: string;
  role: string;
  financeEnabled: boolean;
  quotes: QuoteSummaryOut[];
  reconciliations: InvoiceReconciliationOut[];
  onRefresh: () => Promise<void>;
  quotesLoadMore?: ReactNode;
}

export function InvoiceReconciliationPanel({
  token,
  tenantId,
  role,
  financeEnabled,
  quotes,
  reconciliations,
  onRefresh,
  quotesLoadMore,
}: InvoiceReconciliationPanelProps) {
  const [selectedQuoteId, setSelectedQuoteId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("INV-2026-001");
  const [vendorName, setVendorName] = useState("Global Carrier Synthetic");
  const [invoiceCurrency, setInvoiceCurrency] = useState("USD");
  const [invoiceTotal, setInvoiceTotal] = useState("1580.00");
  const [linesCsv, setLinesCsv] = useState("FREIGHT_BASE,1250.00\nHANDLING,200.00\nFUEL,130.00");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const approvedQuotes = quotes.filter((q) => q.status === "approved");
  const canCompare = ["pricing_officer", "reviewer", "manager", "tenant_admin"].includes(role);
  const canAck = ["reviewer", "manager", "tenant_admin"].includes(role);

  if (!financeEnabled) {
    return (
      <section
        aria-labelledby="finance-reconcile-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-2"
      >
        <h2 id="finance-reconcile-heading" className="text-base font-semibold text-slate-900">
          Invoice Variance Reconciliation (P2 Feature-Flagged)
        </h2>
        <p className="text-sm text-slate-700">
          P2 Decimal Invoice Reconciliation is currently disabled (
          <code>ENABLE_INVOICE_RECONCILIATION=false</code>). Payment execution remains permanently
          prohibited.
        </p>
      </section>
    );
  }

  async function handleCompare(e: FormEvent) {
    e.preventDefault();
    const targetQuote = selectedQuoteId || approvedQuotes[0]?.id || "";
    if (!targetQuote) {
      setErrorMessage("Select an approved quote revision to compare against.");
      return;
    }
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const parsedLines = linesCsv
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((row) => {
          const [charge_code, amount] = row.split(",").map((p) => p.trim());
          return { charge_code: charge_code || "UNSPECIFIED", amount: amount || "0.00" };
        });

      const created = await createInvoiceReconciliation(token, tenantId, {
        quote_id: targetQuote,
        invoice_number: invoiceNumber.trim(),
        vendor_name: vendorName.trim(),
        invoice_currency: invoiceCurrency.trim().toUpperCase(),
        invoice_total: invoiceTotal.trim(),
        tolerance_amount: "0.00",
        invoice_lines: parsedLines,
      });
      await onRefresh();
      setStatusMessage(
        `Reconciled ${created.invoice_number}: variance ${created.variance_amount} ${created.quote_currency} (${created.status}). No payment action permitted.`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Invoice reconciliation failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleAcknowledge(rec: InvoiceReconciliationOut) {
    setBusy(true);
    setErrorMessage(null);
    try {
      await acknowledgeInvoiceReconciliation(token, tenantId, rec.id, {
        review_note: "Reviewed variance findings in finance triage; payment remains manual outside FreightOps.",
        expected_version: rec.version,
      });
      await onRefresh();
      setStatusMessage(`Acknowledged variance for ${rec.invoice_number} (no payment action).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Acknowledge failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="finance-reconcile-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 id="finance-reconcile-heading" className="text-base font-semibold text-slate-900">
              Invoice vs. Approved Quote Variance Engine (P2 · Decimal)
            </h2>
            <p className="text-xs text-slate-600">
              Detects overbilling, currency mismatches, and unapproved charges. Never authorizes or
              executes vendor payments.
            </p>
          </div>
          <span className="rounded-full border border-slate-300 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-800">
            Read-Only Variance · No Payment Action
          </span>
        </div>

        {statusMessage ? (
          <p role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
            {statusMessage}
          </p>
        ) : null}
        {errorMessage ? (
          <p role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
            {errorMessage}
          </p>
        ) : null}

        {canCompare ? (
          <form onSubmit={handleCompare} className="space-y-3 rounded border border-slate-200 bg-slate-50 p-4 text-xs">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label htmlFor="fin-quote-select" className="block font-medium text-slate-700">
                  Approved Quote
                </label>
                <select
                  id="fin-quote-select"
                  value={selectedQuoteId || approvedQuotes[0]?.id || ""}
                  onChange={(e) => setSelectedQuoteId(e.target.value)}
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                >
                  {approvedQuotes.length === 0 ? (
                    <option value="">No approved quotes</option>
                  ) : (
                    approvedQuotes.map((q) => (
                      <option key={q.id} value={q.id}>
                        {q.id.slice(0, 8)} (rev {q.current_revision})
                      </option>
                    ))
                  )}
                </select>
                {quotesLoadMore}
              </div>
              <div>
                <label htmlFor="fin-inv-num" className="block font-medium text-slate-700">
                  Invoice Number
                </label>
                <input
                  id="fin-inv-num"
                  type="text"
                  value={invoiceNumber}
                  onChange={(e) => setInvoiceNumber(e.target.value)}
                  required
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                />
              </div>
              <div>
                <label htmlFor="fin-vendor" className="block font-medium text-slate-700">
                  Vendor Name
                </label>
                <input
                  id="fin-vendor"
                  type="text"
                  value={vendorName}
                  onChange={(e) => setVendorName(e.target.value)}
                  required
                  className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                />
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="fin-ccy" className="block font-medium text-slate-700">
                    Currency
                  </label>
                  <input
                    id="fin-ccy"
                    type="text"
                    value={invoiceCurrency}
                    onChange={(e) => setInvoiceCurrency(e.target.value)}
                    required
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                  />
                </div>
                <div>
                  <label htmlFor="fin-total" className="block font-medium text-slate-700">
                    Invoice Total
                  </label>
                  <input
                    id="fin-total"
                    type="text"
                    value={invoiceTotal}
                    onChange={(e) => setInvoiceTotal(e.target.value)}
                    required
                    className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5"
                  />
                </div>
              </div>
            </div>
            <div>
              <label htmlFor="fin-lines" className="block font-medium text-slate-700">
                Invoice Charge Lines (`CHARGE_CODE,AMOUNT` per line)
              </label>
              <textarea
                id="fin-lines"
                rows={3}
                value={linesCsv}
                onChange={(e) => setLinesCsv(e.target.value)}
                required
                className="mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 font-mono"
              />
            </div>
            <button
              type="submit"
              disabled={busy || approvedQuotes.length === 0}
              className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Compare Invoice Variance
            </button>
          </form>
        ) : null}

        <div tabIndex={0} className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-slate-700">
              <tr>
                <th scope="col" className="px-3 py-2 font-semibold">Invoice</th>
                <th scope="col" className="px-3 py-2 font-semibold">Vendor</th>
                <th scope="col" className="px-3 py-2 font-semibold">Quote Total</th>
                <th scope="col" className="px-3 py-2 font-semibold">Invoice Total</th>
                <th scope="col" className="px-3 py-2 font-semibold">Variance</th>
                <th scope="col" className="px-3 py-2 font-semibold">Status</th>
                <th scope="col" className="px-3 py-2 font-semibold">Payment</th>
                <th scope="col" className="px-3 py-2 font-semibold">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {reconciliations.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-3 py-4 text-slate-600">
                    No invoice variance records created yet.
                  </td>
                </tr>
              ) : (
                reconciliations.map((rec) => (
                  <tr key={rec.id}>
                    <td className="px-3 py-2 font-medium text-slate-900">{rec.invoice_number}</td>
                    <td className="px-3 py-2 text-slate-700">{rec.vendor_name}</td>
                    <td className="px-3 py-2 text-slate-700">
                      {rec.approved_quote_total} {rec.quote_currency}
                    </td>
                    <td className="px-3 py-2 text-slate-700">
                      {rec.invoice_total} {rec.invoice_currency}
                    </td>
                    <td className="px-3 py-2 font-semibold text-slate-900">
                      {rec.variance_amount} {rec.quote_currency}
                    </td>
                    <td className="px-3 py-2 text-slate-700">{rec.status}</td>
                    <td className="px-3 py-2 text-slate-700">
                      {rec.payment_authorized ? "Unexpected" : "Never Authorized"}
                    </td>
                    <td className="px-3 py-2">
                      {canAck && rec.status !== "acknowledged_no_payment" ? (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleAcknowledge(rec)}
                          className="rounded border border-slate-300 px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                        >
                          Acknowledge (No Pay)
                        </button>
                      ) : (
                        <span className="text-slate-500">v{rec.version}</span>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
