"use client";

import { useState } from "react";
import { InquiryReviewPanel } from "@/components/inquiry-review-panel";
import { OpsWorkspacePanel } from "@/components/ops-workspace-panel";
import { PrivacyGovernancePanel } from "@/components/privacy-governance-panel";
import { QuoteEditorPanel } from "@/components/quote-editor-panel";
import { ReviewQueuePanel } from "@/components/review-queue-panel";
import {
  fetchApprovals,
  fetchCustomers,
  fetchDashboardMetrics,
  fetchDeletionRequests,
  fetchEmailDetail,
  fetchExceptions,
  fetchInboundAliases,
  fetchInboxEmails,
  fetchInquiries,
  fetchInquiryDetail,
  fetchMe,
  fetchPrivacyExports,
  fetchQuotes,
  fetchRateVersions,
  fetchShipments,
  fetchUsageSummary,
  triggerEmailExtraction,
  type ApprovalOut,
  type CustomerOut,
  type DashboardMetricsOut,
  type DeletionRequestOut,
  type EmailDetailOut,
  type EmailSummaryOut,
  type ExceptionOut,
  type InboundAliasOut,
  type InquiryDetailOut,
  type InquirySummaryOut,
  type MeResponse,
  type PrivacyExportOut,
  type QuoteSummaryOut,
  type RateVersionSummaryOut,
  type ShipmentOut,
  type UsageSummaryOut,
} from "@/lib/api-client";

export function TenantContextPanel() {
  // Keep mock token purely in React memory (never persisted to localStorage per SEC-01/web baseline).
  const [tokenInput, setTokenInput] = useState("");
  const [me, setMe] = useState<MeResponse | null>(null);
  const [selectedTenantId, setSelectedTenantId] = useState<string>("");
  const [aliases, setAliases] = useState<InboundAliasOut[]>([]);
  const [emails, setEmails] = useState<EmailSummaryOut[]>([]);
  const [selectedEmail, setSelectedEmail] = useState<EmailDetailOut | null>(null);
  const [inquiries, setInquiries] = useState<InquirySummaryOut[]>([]);
  const [selectedInquiry, setSelectedInquiry] = useState<InquiryDetailOut | null>(null);
  const [rateVersions, setRateVersions] = useState<RateVersionSummaryOut[]>([]);
  const [quotes, setQuotes] = useState<QuoteSummaryOut[]>([]);
  const [approvals, setApprovals] = useState<ApprovalOut[]>([]);
  const [customers, setCustomers] = useState<CustomerOut[]>([]);
  const [shipments, setShipments] = useState<ShipmentOut[]>([]);
  const [exceptions, setExceptions] = useState<ExceptionOut[]>([]);
  const [usageSummary, setUsageSummary] = useState<UsageSummaryOut | null>(null);
  const [metricsSummary, setMetricsSummary] = useState<DashboardMetricsOut | null>(null);
  const [privacyExports, setPrivacyExports] = useState<PrivacyExportOut[]>([]);
  const [deletionRequests, setDeletionRequests] = useState<DeletionRequestOut[]>([]);
  const [activeRole, setActiveRole] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function loadTenantData(token: string, tenantId: string, role: string) {
    setActiveRole(role);
    const aliasPage = await fetchInboundAliases(token, tenantId);
    setAliases(aliasPage.items);
    if (role !== "tenant_admin") {
      const [
        inboxPage,
        inquiryPage,
        ratesPage,
        quotesPage,
        approvalsPage,
        custPage,
        shipPage,
        excPage,
        usageRes,
        metricsRes,
      ] = await Promise.all([
        fetchInboxEmails(token, tenantId),
        fetchInquiries(token, tenantId),
        fetchRateVersions(token, tenantId),
        fetchQuotes(token, tenantId),
        fetchApprovals(token, tenantId),
        fetchCustomers(token, tenantId),
        fetchShipments(token, tenantId),
        fetchExceptions(token, tenantId),
        fetchUsageSummary(token, tenantId),
        fetchDashboardMetrics(token, tenantId),
      ]);
      setEmails(inboxPage.items);
      setInquiries(inquiryPage.items);
      setRateVersions(ratesPage.items);
      setQuotes(quotesPage.items);
      setApprovals(approvalsPage.items);
      setCustomers(custPage.items);
      setShipments(shipPage.items);
      setExceptions(excPage.items);
      setUsageSummary(usageRes);
      setMetricsSummary(metricsRes);
      setPrivacyExports([]);
      setDeletionRequests([]);
    } else {
      const [usageRes, metricsRes, expRes, delRes] = await Promise.all([
        fetchUsageSummary(token, tenantId),
        fetchDashboardMetrics(token, tenantId),
        fetchPrivacyExports(token, tenantId),
        fetchDeletionRequests(token, tenantId),
      ]);
      setEmails([]);
      setInquiries([]);
      setRateVersions([]);
      setQuotes([]);
      setApprovals([]);
      setCustomers([]);
      setShipments([]);
      setExceptions([]);
      setUsageSummary(usageRes);
      setMetricsSummary(metricsRes);
      setPrivacyExports(expRes);
      setDeletionRequests(delRes);
    }
  }

  async function handleLoadSession() {
    if (!tokenInput.trim()) {
      setErrorMessage("Paste a local synthetic mock-OIDC token to inspect memberships.");
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    // Clear prior tenant state whenever session reloads (use-cases-and-ux.md).
    setSelectedTenantId("");
    setAliases([]);
    setEmails([]);
    setSelectedEmail(null);
    setInquiries([]);
    setSelectedInquiry(null);
    setRateVersions([]);
    setQuotes([]);
    setApprovals([]);
    setCustomers([]);
    setShipments([]);
    setExceptions([]);
    setUsageSummary(null);
    setMetricsSummary(null);
    setPrivacyExports([]);
    setDeletionRequests([]);
    try {
      const profile = await fetchMe(tokenInput.trim());
      setMe(profile);
      const first = profile.memberships[0];
      if (first) {
        setSelectedTenantId(first.tenant_id);
        await loadTenantData(tokenInput.trim(), first.tenant_id, first.role);
      }
    } catch (err) {
      setMe(null);
      setErrorMessage(err instanceof Error ? err.message : "Failed to load session");
    } finally {
      setLoading(false);
    }
  }

  async function handleSwitchTenant(newTenantId: string) {
    // Never reuse prior tenant query cache when switching active tenant.
    setSelectedTenantId(newTenantId);
    setAliases([]);
    setEmails([]);
    setSelectedEmail(null);
    setInquiries([]);
    setSelectedInquiry(null);
    setRateVersions([]);
    setQuotes([]);
    setApprovals([]);
    setCustomers([]);
    setShipments([]);
    setExceptions([]);
    setUsageSummary(null);
    setMetricsSummary(null);
    setPrivacyExports([]);
    setDeletionRequests([]);
    setErrorMessage(null);
    if (!newTenantId || !tokenInput.trim() || !me) return;
    const membership = me.memberships.find((m) => m.tenant_id === newTenantId);
    setLoading(true);
    try {
      await loadTenantData(tokenInput.trim(), newTenantId, membership?.role ?? "coordinator");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load tenant workspace");
    } finally {
      setLoading(false);
    }
  }

  async function handleSelectEmail(emailId: string) {
    if (!selectedTenantId || !tokenInput.trim()) return;
    setErrorMessage(null);
    try {
      const detail = await fetchEmailDetail(tokenInput.trim(), selectedTenantId, emailId);
      setSelectedEmail(detail);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load email detail");
    }
  }

  async function handleExtractEmail(emailId: string) {
    if (!selectedTenantId || !tokenInput.trim()) return;
    setErrorMessage(null);
    try {
      const extracted = await triggerEmailExtraction(tokenInput.trim(), selectedTenantId, emailId);
      setSelectedInquiry(extracted);
      const inquiryPage = await fetchInquiries(tokenInput.trim(), selectedTenantId);
      setInquiries(inquiryPage.items);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to extract inquiry");
    }
  }

  async function handleSelectInquiry(inquiryId: string) {
    if (!selectedTenantId || !tokenInput.trim()) return;
    setErrorMessage(null);
    try {
      const detail = await fetchInquiryDetail(tokenInput.trim(), selectedTenantId, inquiryId);
      setSelectedInquiry(detail);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load inquiry detail");
    }
  }

  function handleInquiryUpdated(updated: InquiryDetailOut) {
    setSelectedInquiry(updated);
    setInquiries((prev) =>
      prev.map((item) =>
        item.id === updated.id
          ? {
              ...item,
              status: updated.status,
              current_revision: updated.current_revision,
              classification: updated.classification,
              review_required: updated.review_required,
              warnings: updated.warnings,
              version: updated.version,
              updated_at: updated.updated_at,
            }
          : item,
      ),
    );
  }

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="tenant-session-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="tenant-session-heading" className="text-base font-semibold text-slate-900">
            Workspace Session &amp; Tenant Switcher (Mock OIDC · M1/M2)
          </h2>
          <span className="rounded border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700">
            In-memory token only
          </span>
        </div>

        <div className="mt-3 flex flex-col gap-3 sm:flex-row">
          <label htmlFor="mock-token-input" className="sr-only">
            Mock OIDC Bearer Token
          </label>
          <input
            id="mock-token-input"
            type="password"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder="Paste synthetic bearer token from POST /api/v1/auth/mock-token"
            className="flex-1 rounded border border-slate-300 px-3 py-2 text-sm text-slate-900"
          />
          <button
            type="button"
            onClick={handleLoadSession}
            disabled={loading}
            className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {loading ? "Loading..." : "Verify Session"}
          </button>
        </div>

        {errorMessage ? (
          <p role="alert" className="mt-3 text-sm font-medium text-red-700">
            {errorMessage}
          </p>
        ) : null}

        {me ? (
          <div className="mt-4 space-y-3 border-t border-slate-100 pt-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-slate-700">
                Signed in as <span className="font-semibold text-slate-900">{me.display_name}</span>{" "}
                ({me.email}) · MFA: {me.mfa_verified ? "Verified" : "Not verified"}
              </p>
              <div>
                <label htmlFor="tenant-switcher" className="mr-2 font-medium text-slate-700">
                  Active Tenant:
                </label>
                <select
                  id="tenant-switcher"
                  value={selectedTenantId}
                  onChange={(e) => handleSwitchTenant(e.target.value)}
                  className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
                >
                  {me.memberships.length === 0 ? (
                    <option value="">No active memberships</option>
                  ) : (
                    me.memberships.map((m) => (
                      <option key={m.membership_id} value={m.tenant_id}>
                        {m.organization_name} ({m.role})
                      </option>
                    ))
                  )}
                </select>
              </div>
            </div>

            <div>
              <p className="font-medium text-slate-800">Verified Inbound Aliases ({aliases.length})</p>
              {aliases.length === 0 ? (
                <p className="mt-1 text-slate-600">No inbound aliases configured for this tenant.</p>
              ) : (
                <ul className="mt-1 list-disc pl-5 text-slate-700">
                  {aliases.map((a) => (
                    <li key={a.id}>
                      {a.alias_address} ({a.provider})
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        ) : null}
      </section>

      {me && selectedTenantId ? (
        <section
          aria-labelledby="smart-inbox-heading"
          className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="smart-inbox-heading" className="text-base font-semibold text-slate-900">
              Smart Logistics Inbox (Sanitized Plain Text Only · M2)
            </h2>
            <span className="text-xs text-slate-600">{emails.length} message(s)</span>
          </div>

          {emails.length === 0 ? (
            <p className="mt-2 text-sm text-slate-600">
              No ingested emails visible for this role/workspace.
            </p>
          ) : (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-700">
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Sender
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Subject
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Scan Status
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {emails.map((email) => (
                    <tr key={email.id} className="border-b border-slate-100 last:border-b-0">
                      <td className="py-2 pr-4 text-slate-800">{email.sender}</td>
                      <td className="py-2 pr-4 font-medium text-slate-900">{email.subject}</td>
                      <td className="py-2 pr-4 text-slate-700">{email.scan_state}</td>
                      <td className="py-2">
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            onClick={() => handleSelectEmail(email.id)}
                            className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                          >
                            Inspect
                          </button>
                          <button
                            type="button"
                            onClick={() => handleExtractEmail(email.id)}
                            className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                          >
                            Extract Inquiry
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {selectedEmail ? (
            <div className="mt-4 rounded border border-slate-200 bg-slate-50 p-4 text-sm">
              <p className="font-semibold text-slate-900">{selectedEmail.subject}</p>
              <p className="mt-1 text-xs text-slate-600">
                From: {selectedEmail.sender} · To: {selectedEmail.recipient_alias}
              </p>
              <pre className="mt-3 whitespace-pre-wrap font-sans text-slate-800">
                {selectedEmail.sanitized_text_preview}
              </pre>
              <p className="mt-3 text-xs font-medium text-slate-700">
                Attachments ({selectedEmail.attachments.length}):{" "}
                {selectedEmail.attachments
                  .map((a) => `${a.filename} [${a.parse_status}]`)
                  .join(", ") || "None"}
              </p>
            </div>
          ) : null}
        </section>
      ) : null}

      {me && selectedTenantId ? (
        <InquiryReviewPanel
          token={tokenInput.trim()}
          tenantId={selectedTenantId}
          inquiries={inquiries}
          selectedInquiry={selectedInquiry}
          onSelectInquiry={handleSelectInquiry}
          onInquiryUpdated={handleInquiryUpdated}
        />
      ) : null}

      {me && selectedTenantId ? (
        <QuoteEditorPanel
          token={tokenInput.trim()}
          tenantId={selectedTenantId}
          inquiries={inquiries}
          rateVersions={rateVersions}
          quotes={quotes}
          onDataRefresh={(nextRates, nextQuotes) => {
            setRateVersions(nextRates);
            setQuotes(nextQuotes);
          }}
          onApprovalsChanged={async () => {
            const page = await fetchApprovals(tokenInput.trim(), selectedTenantId);
            setApprovals(page.items);
          }}
        />
      ) : null}

      {me && selectedTenantId ? (
        <ReviewQueuePanel
          token={tokenInput.trim()}
          tenantId={selectedTenantId}
          approvals={approvals}
          onDecisionRecorded={async () => {
            const [appPage, qPage] = await Promise.all([
              fetchApprovals(tokenInput.trim(), selectedTenantId),
              fetchQuotes(tokenInput.trim(), selectedTenantId),
            ]);
            setApprovals(appPage.items);
            setQuotes(qPage.items);
          }}
        />
      ) : null}

      {me && selectedTenantId && activeRole === "tenant_admin" ? (
        <PrivacyGovernancePanel
          token={tokenInput.trim()}
          tenantId={selectedTenantId}
          exportsList={privacyExports}
          deletionRequests={deletionRequests}
          onRefresh={async () => {
            await loadTenantData(tokenInput.trim(), selectedTenantId, activeRole);
          }}
        />
      ) : null}

      {me && selectedTenantId ? (
        <OpsWorkspacePanel
          token={tokenInput.trim()}
          tenantId={selectedTenantId}
          customers={customers}
          shipments={shipments}
          exceptions={exceptions}
          usage={usageSummary}
          metrics={metricsSummary}
          onRefresh={async () => {
            const membership = me.memberships.find((m) => m.tenant_id === selectedTenantId);
            await loadTenantData(
              tokenInput.trim(),
              selectedTenantId,
              membership?.role ?? "coordinator",
            );
          }}
        />
      ) : null}
    </div>
  );
}
