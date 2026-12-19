"use client";

import { useEffect, useRef, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { AcceptInvitationForm } from "@/components/accept-invitation-form";
import { AdminWorkspacePanel } from "@/components/admin-workspace-panel";
import { DocumentsPanel } from "@/components/documents-panel";
import { InquiryReviewPanel } from "@/components/inquiry-review-panel";
import { InvoiceReconciliationPanel } from "@/components/invoice-reconciliation-panel";
import { KnowledgeRagPanel } from "@/components/knowledge-rag-panel";
import { LoadMoreBar } from "@/components/load-more-bar";
import { JobsPanel } from "@/components/jobs-panel";
import { NativeMailPanel } from "@/components/native-mail-panel";
import { OpsWorkspacePanel } from "@/components/ops-workspace-panel";
import { PrivacyGovernancePanel } from "@/components/privacy-governance-panel";
import { QuoteEditorPanel } from "@/components/quote-editor-panel";
import { ReviewQueuePanel } from "@/components/review-queue-panel";
import { appendPage, canViewAdminRecords } from "@/lib/admin-workspace";
import {
  CLASSIFICATION_OPTIONS,
  EMPTY_INBOX_FILTERS,
  SCAN_STATE_OPTIONS,
  classificationLabel,
  describeReviewReasons,
  hasActiveInboxFilters,
  mergeInboxPage,
  scanStateLabel,
  type InboxFilters,
} from "@/lib/inbox-triage";
import { refreshLimit, type PageRequest } from "@/lib/list-paging";
import { createRecordSelection } from "@/lib/record-selection";
import { createWorkspaceView, workspaceKey } from "@/lib/workspace-view";
import { formatAuditTimestamp } from "@/lib/provenance";
import { confirmWorkspaceNavigation, useOnlineStatus } from "@/lib/use-browser-state";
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
  fetchInvoiceReconciliations,
  fetchMe,
  fetchKnowledgeDocuments,
  fetchMailConnections,
  fetchPrivacyExports,
  fetchQuotes,
  fetchRateVersions,
  fetchShipments,
  fetchSystemCapabilities,
  fetchUsageSummary,
  issueMockToken,
  triggerEmailExtraction,
  type ApprovalOut,
  type CustomerOut,
  type DashboardMetricsOut,
  type DeletionRequestOut,
  type EmailDetailOut,
  type CursorPage,
  type EmailSummaryOut,
  type ExceptionOut,
  type InboundAliasOut,
  type InquiryDetailOut,
  type InquirySummaryOut,
  type InvoiceReconciliationOut,
  type KnowledgeDocumentOut,
  type MailOAuthConnectionOut,
  type MeResponse,
  type PrivacyExportOut,
  type QuoteSummaryOut,
  type RateVersionSummaryOut,
  type ShipmentOut,
  type SystemCapabilities,
  type UsageSummaryOut,
} from "@/lib/api-client";

export type WorkspaceTabId =
  | "overview"
  | "inbox"
  | "inquiries"
  | "quotations"
  | "review"
  | "operations"
  | "documents"
  | "jobs"
  | "finance"
  | "knowledge"
  | "analytics"
  | "settings";

/** Lists paged by the shell (the inbox pages separately because its cursor is filter-bound). */
type PagedListKey =
  | "aliases"
  | "inquiries"
  | "rateVersions"
  | "quotes"
  | "approvals"
  | "customers"
  | "shipments"
  | "exceptions";

const NO_CURSORS: Partial<Record<PagedListKey, string | null>> = {};

const MOCK_DEMO_PERSONAS = [
  {
    label: "Demo Coordinator",
    subject: "demo-coord",
    email: "coord@acme.example.invalid",
    display_name: "Acme Coordinator",
    mfa_verified: true,
    defaultTab: "inbox" as WorkspaceTabId,
  },
  {
    label: "Demo Pricing Officer",
    subject: "demo-pricing",
    email: "pricing@acme.example.invalid",
    display_name: "Acme Pricing",
    mfa_verified: true,
    defaultTab: "quotations" as WorkspaceTabId,
  },
  {
    label: "Demo Reviewer (MFA)",
    subject: "demo-reviewer",
    email: "reviewer@acme.example.invalid",
    display_name: "Acme Reviewer",
    mfa_verified: true,
    defaultTab: "review" as WorkspaceTabId,
  },
  {
    label: "Demo Admin (MFA)",
    subject: "demo-admin",
    email: "admin@acme.example.invalid",
    display_name: "Acme Tenant Admin",
    mfa_verified: true,
    defaultTab: "settings" as WorkspaceTabId,
  },
] as const;

interface TenantContextPanelProps {
  overviewContent?: ReactNode;
}

export function TenantContextPanel({ overviewContent }: TenantContextPanelProps) {
  // Keep mock token purely in React memory (never persisted to localStorage per SEC-01/web baseline).
  const [tokenInput, setTokenInput] = useState("");
  // The token signed in with. Panels use only this one, never text still being typed in the box.
  const [sessionToken, setSessionToken] = useState("");
  const [activeTab, setActiveTab] = useState<WorkspaceTabId>("overview");
  const [capabilities, setCapabilities] = useState<SystemCapabilities | null>(null);
  const [me, setMe] = useState<MeResponse | null>(null);
  const [selectedTenantId, setSelectedTenantId] = useState<string>("");
  const [aliases, setAliases] = useState<InboundAliasOut[]>([]);
  const [emails, setEmails] = useState<EmailSummaryOut[]>([]);
  const [inboxFilters, setInboxFilters] = useState<InboxFilters>(EMPTY_INBOX_FILTERS);
  const [inboxCursor, setInboxCursor] = useState<string | null>(null);
  const [inboxLoadingMore, setInboxLoadingMore] = useState(false);
  const inboxLoadingMoreRef = useRef(false);
  const inboxStatusRef = useRef<HTMLParagraphElement>(null);
  const inboxRequestSeq = useRef(0);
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
  const [knowledgeDocuments, setKnowledgeDocuments] = useState<KnowledgeDocumentOut[]>([]);
  const [reconciliations, setReconciliations] = useState<InvoiceReconciliationOut[]>([]);
  const [mailConnections, setMailConnections] = useState<MailOAuthConnectionOut[]>([]);
  const [activeRole, setActiveRole] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const isOnline = useOnlineStatus();
  const [listCursors, setListCursors] = useState(NO_CURSORS);
  const [loadingList, setLoadingList] = useState<PagedListKey | null>(null);
  const loadingListRef = useRef(false);
  // Any first-page reload or workspace switch supersedes a page that is still in flight.
  const listEpoch = useRef(0);
  const workspaceView = useRef(createWorkspaceView());
  // Only the email or inquiry opened last is shown, and a finished action for one no longer
  // shown never replaces the one on screen.
  const emailSelection = useRef(createRecordSelection());
  const inquirySelection = useRef(createRecordSelection());
  const loadedCounts = useRef<Partial<Record<PagedListKey, number>>>({});
  // The workspace this render shows. Callbacks handed to a screen keep it, so a screen left
  // behind by a switch or a new sign-in can no longer change the workspace now on screen.
  const viewKey = workspaceKey(sessionToken, selectedTenantId);

  function stillShown(): boolean {
    return workspaceView.current.shows(viewKey);
  }

  function forThisView<A extends unknown[]>(
    handler: (...args: A) => unknown,
  ): (...args: A) => Promise<void> {
    return async (...args: A) => {
      if (stillShown()) await handler(...args);
    };
  }

  useEffect(() => {
    const controller = new AbortController();
    fetchSystemCapabilities(controller.signal)
      .then((caps) => setCapabilities(caps))
      .catch(() => {
        // Ignore probe failures during static SSR or offline inspection.
      });
    return () => controller.abort();
  }, []);

  /** Request that re-reads a list without hiding rows the user already loaded. */
  function reloadRequest(key: PagedListKey): PageRequest {
    return { limit: refreshLimit(loadedCounts.current[key] ?? 0) };
  }

  function showFirstPage<T>(
    key: PagedListKey,
    page: CursorPage<T>,
    setItems: Dispatch<SetStateAction<T[]>>,
  ) {
    listEpoch.current += 1;
    loadedCounts.current[key] = page.items.length;
    setItems(page.items);
    setListCursors((current) => ({ ...current, [key]: page.next_cursor }));
  }

  async function loadMoreList<T extends { id: string }>(
    key: PagedListKey,
    fetchPage: (token: string, tenantId: string, page: PageRequest) => Promise<CursorPage<T>>,
    setItems: Dispatch<SetStateAction<T[]>>,
  ): Promise<boolean> {
    const cursor = listCursors[key];
    const token = sessionToken;
    if (!cursor || !token || !selectedTenantId || loadingListRef.current) return false;
    const epoch = listEpoch.current;
    loadingListRef.current = true;
    setLoadingList(key);
    setErrorMessage(null);
    try {
      const page = await fetchPage(token, selectedTenantId, { cursor });
      if (epoch !== listEpoch.current) return false;
      loadedCounts.current[key] = (loadedCounts.current[key] ?? 0) + page.items.length;
      setItems((current) => appendPage(current, page.items));
      setListCursors((current) => ({ ...current, [key]: page.next_cursor }));
      return page.next_cursor === null;
    } catch (err) {
      if (epoch === listEpoch.current) {
        setErrorMessage(err instanceof Error ? err.message : "Failed to load more records");
      }
      return false;
    } finally {
      loadingListRef.current = false;
      setLoadingList(null);
    }
  }

  function loadMoreBar<T extends { id: string }>(
    key: PagedListKey,
    noun: string,
    items: readonly T[],
    fetchPage: (token: string, tenantId: string, page: PageRequest) => Promise<CursorPage<T>>,
    setItems: Dispatch<SetStateAction<T[]>>,
  ) {
    return (
      <LoadMoreBar
        noun={noun}
        count={items.length}
        hasMore={Boolean(listCursors[key])}
        loading={loadingList === key}
        onLoadMore={() => loadMoreList(key, fetchPage, setItems)}
      />
    );
  }

  function resetTenantCollections() {
    workspaceView.current.replace();
    listEpoch.current += 1;
    loadedCounts.current = {};
    setListCursors(NO_CURSORS);
    setAliases([]);
    setEmails([]);
    setInboxFilters(EMPTY_INBOX_FILTERS);
    setInboxCursor(null);
    inboxRequestSeq.current += 1;
    emailSelection.current.clear();
    setSelectedEmail(null);
    setInquiries([]);
    inquirySelection.current.clear();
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
    setKnowledgeDocuments([]);
    setReconciliations([]);
    setMailConnections([]);
  }

  async function loadTenantData(
    token: string,
    tenantId: string,
    role: string,
  ): Promise<boolean> {
    // An answer that arrives after a switch or a new sign-in belongs to another workspace.
    const isCurrent = workspaceView.current.capture(workspaceKey(token, tenantId));
    if (!isCurrent()) return false;
    setActiveRole(role);
    const aliasPage = await fetchInboundAliases(token, tenantId, reloadRequest("aliases"));
    if (!isCurrent()) return false;
    showFirstPage("aliases", aliasPage, setAliases);
    if (role !== "tenant_admin") {
      const inboxSeq = ++inboxRequestSeq.current;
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
        fetchInquiries(token, tenantId, reloadRequest("inquiries")),
        fetchRateVersions(token, tenantId, reloadRequest("rateVersions")),
        fetchQuotes(token, tenantId, reloadRequest("quotes")),
        fetchApprovals(token, tenantId, reloadRequest("approvals")),
        fetchCustomers(token, tenantId, reloadRequest("customers")),
        fetchShipments(token, tenantId, reloadRequest("shipments")),
        fetchExceptions(token, tenantId, reloadRequest("exceptions")),
        fetchUsageSummary(token, tenantId),
        fetchDashboardMetrics(token, tenantId),
      ]);
      if (!isCurrent()) return false;
      // A filter applied while this initial (unfiltered) load was in flight takes precedence.
      if (inboxSeq === inboxRequestSeq.current) showFirstInboxPage(inboxPage);
      showFirstPage("inquiries", inquiryPage, setInquiries);
      showFirstPage("rateVersions", ratesPage, setRateVersions);
      showFirstPage("quotes", quotesPage, setQuotes);
      showFirstPage("approvals", approvalsPage, setApprovals);
      showFirstPage("customers", custPage, setCustomers);
      showFirstPage("shipments", shipPage, setShipments);
      showFirstPage("exceptions", excPage, setExceptions);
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
      if (!isCurrent()) return false;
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
    if (capabilities?.p1_capabilities?.knowledge_rag) {
      const docsRes = await fetchKnowledgeDocuments(token, tenantId);
      if (!isCurrent()) return false;
      setKnowledgeDocuments(docsRes.items);
    } else {
      setKnowledgeDocuments([]);
    }
    if (capabilities?.p2_capabilities?.invoice_reconciliation) {
      const finRes = await fetchInvoiceReconciliations(token, tenantId);
      if (!isCurrent()) return false;
      setReconciliations(finRes.items);
    } else {
      setReconciliations([]);
    }
    if (
      capabilities?.p1_capabilities?.native_mail &&
      ["tenant_admin", "manager", "coordinator"].includes(role)
    ) {
      const mailRes = await fetchMailConnections(token, tenantId);
      if (!isCurrent()) return false;
      setMailConnections(mailRes.items);
    } else {
      setMailConnections([]);
    }
    return true;
  }

  async function signInWithToken(rawToken: string, targetTab?: WorkspaceTabId) {
    const cleanToken = rawToken.trim();
    if (!cleanToken) {
      setErrorMessage("Paste a local synthetic mock-OIDC token or select a Demo Persona.");
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    setMe(null);
    setSessionToken(cleanToken);
    setSelectedTenantId("");
    resetTenantCollections();
    const isCurrent = workspaceView.current.capture();
    try {
      const profile = await fetchMe(cleanToken);
      if (!isCurrent()) return;
      const first = profile.memberships[0];
      if (first) {
        workspaceView.current.show(workspaceKey(cleanToken, first.tenant_id));
        if (!(await loadTenantData(cleanToken, first.tenant_id, first.role))) return;
        setSelectedTenantId(first.tenant_id);
        if (targetTab) {
          setActiveTab(targetTab);
        } else if (activeTab === "overview") {
          setActiveTab(first.role === "tenant_admin" ? "settings" : "inbox");
        }
      }
      setMe(profile);
    } catch (err) {
      if (!isCurrent()) return;
      setMe(null);
      setErrorMessage(err instanceof Error ? err.message : "Failed to load session");
    } finally {
      // A newer sign-in or switch owns the loading state now.
      if (isCurrent()) setLoading(false);
    }
  }

  async function handleQuickDemoSignIn(persona: (typeof MOCK_DEMO_PERSONAS)[number]) {
    if (!confirmWorkspaceNavigation()) return;
    setLoading(true);
    setErrorMessage(null);
    setMe(null);
    setSelectedTenantId("");
    resetTenantCollections();
    const isCurrent = workspaceView.current.capture();
    try {
      const issued = await issueMockToken({
        subject: persona.subject,
        email: persona.email,
        display_name: persona.display_name,
        mfa_verified: persona.mfa_verified,
      });
      if (!isCurrent()) return;
      setTokenInput(issued.access_token);
      await signInWithToken(issued.access_token, persona.defaultTab);
    } catch (err) {
      if (!isCurrent()) return;
      setErrorMessage(err instanceof Error ? err.message : "Failed to issue synthetic mock token");
      setLoading(false);
    }
  }

  async function handleSwitchTenant(newTenantId: string) {
    if (newTenantId === selectedTenantId || !confirmWorkspaceNavigation()) return;
    setSelectedTenantId(newTenantId);
    resetTenantCollections();
    setErrorMessage(null);
    if (!newTenantId || !sessionToken || !me) return;
    const membership = me.memberships.find((m) => m.tenant_id === newTenantId);
    const workspace = workspaceKey(sessionToken, newTenantId);
    workspaceView.current.show(workspace);
    setLoading(true);
    const isCurrent = workspaceView.current.capture(workspace);
    try {
      await loadTenantData(sessionToken, newTenantId, membership?.role ?? "coordinator");
    } catch (err) {
      if (isCurrent()) {
        setErrorMessage(err instanceof Error ? err.message : "Failed to load tenant workspace");
      }
    } finally {
      if (isCurrent()) setLoading(false);
    }
  }

  async function handleSelectEmail(emailId: string) {
    if (!selectedTenantId || !sessionToken) return;
    setErrorMessage(null);
    const isCurrent = workspaceView.current.capture(viewKey);
    const isLatest = emailSelection.current.begin();
    try {
      const detail = await fetchEmailDetail(sessionToken, selectedTenantId, emailId);
      if (isCurrent() && isLatest()) showEmail(detail);
    } catch (err) {
      if (!isCurrent() || !isLatest()) return;
      setErrorMessage(err instanceof Error ? err.message : "Failed to load email detail");
    }
  }

  async function handleExtractEmail(emailId: string) {
    if (!selectedTenantId || !sessionToken) return;
    setErrorMessage(null);
    const isCurrent = workspaceView.current.capture(viewKey);
    try {
      const extracted = await triggerEmailExtraction(sessionToken, selectedTenantId, emailId);
      if (!isCurrent()) return;
      // The user asked for this inquiry, so it replaces whatever inquiry was shown.
      showInquiry(extracted);
      const requestSeq = ++inboxRequestSeq.current;
      const [inquiryPage, inboxPage] = await Promise.all([
        fetchInquiries(sessionToken, selectedTenantId, reloadRequest("inquiries")),
        fetchInboxEmails(sessionToken, selectedTenantId, inboxFilters),
      ]);
      if (!isCurrent()) return;
      showFirstPage("inquiries", inquiryPage, setInquiries);
      if (requestSeq === inboxRequestSeq.current) showFirstInboxPage(inboxPage);
      setActiveTab("inquiries");
    } catch (err) {
      if (!isCurrent()) return;
      setErrorMessage(err instanceof Error ? err.message : "Failed to extract inquiry");
    }
  }

  function showFirstInboxPage(page: CursorPage<EmailSummaryOut>) {
    setEmails(page.items);
    setInboxCursor(page.next_cursor);
  }

  async function handleLoadMoreEmails() {
    if (!inboxCursor || inboxLoadingMoreRef.current) return;
    if (!selectedTenantId || !sessionToken) return;
    // Not a new sequence: any filter change, extraction or tenant switch supersedes this page.
    const requestSeq = inboxRequestSeq.current;
    inboxLoadingMoreRef.current = true;
    setInboxLoadingMore(true);
    setErrorMessage(null);
    try {
      const page = await fetchInboxEmails(
        sessionToken,
        selectedTenantId,
        inboxFilters,
        inboxCursor,
      );
      if (requestSeq !== inboxRequestSeq.current) return;
      // The button disappears after the last page, so move keyboard focus somewhere meaningful.
      if (page.next_cursor === null) inboxStatusRef.current?.focus();
      setEmails((current) => mergeInboxPage(current, page.items));
      setInboxCursor(page.next_cursor);
    } catch (err) {
      if (requestSeq === inboxRequestSeq.current) {
        setErrorMessage(err instanceof Error ? err.message : "Failed to load more messages");
      }
    } finally {
      inboxLoadingMoreRef.current = false;
      setInboxLoadingMore(false);
    }
  }

  async function handleInboxFilterChange(next: InboxFilters) {
    setInboxFilters(next);
    // Cursors are bound to the filters they were issued for.
    setInboxCursor(null);
    if (!selectedTenantId || !sessionToken) return;
    const requestSeq = ++inboxRequestSeq.current;
    setErrorMessage(null);
    try {
      const page = await fetchInboxEmails(sessionToken, selectedTenantId, next);
      // Ignore responses that were overtaken by a newer filter change or tenant switch.
      if (requestSeq === inboxRequestSeq.current) showFirstInboxPage(page);
    } catch (err) {
      if (requestSeq === inboxRequestSeq.current) {
        setErrorMessage(err instanceof Error ? err.message : "Failed to filter inbox");
      }
    }
  }

  async function handleOpenLinkedInquiry(inquiryId: string) {
    if (!inquiryId || !confirmWorkspaceNavigation()) return;
    await handleSelectInquiry(inquiryId);
    setActiveTab("inquiries");
  }

  async function handleSelectInquiry(inquiryId: string) {
    if (!selectedTenantId || !sessionToken) return;
    setErrorMessage(null);
    const isCurrent = workspaceView.current.capture(viewKey);
    const isLatest = inquirySelection.current.begin();
    try {
      const detail = await fetchInquiryDetail(sessionToken, selectedTenantId, inquiryId);
      if (isCurrent() && isLatest()) showInquiry(detail);
    } catch (err) {
      if (!isCurrent() || !isLatest()) return;
      setErrorMessage(err instanceof Error ? err.message : "Failed to load inquiry detail");
    }
  }

  function showEmail(detail: EmailDetailOut) {
    emailSelection.current.show(detail.id);
    setSelectedEmail(detail);
  }

  function showInquiry(detail: InquiryDetailOut) {
    inquirySelection.current.show(detail.id);
    setSelectedInquiry(detail);
  }

  function handleInquiryCreated(created: InquiryDetailOut) {
    showInquiry(created);
    const summary: InquirySummaryOut = {
      id: created.id,
      email_id: created.email_id,
      status: created.status,
      current_revision: created.current_revision,
      classification: created.classification,
      classification_reason: created.classification_reason,
      review_required: created.review_required,
      warnings: created.warnings,
      version: created.version,
      created_at: created.created_at,
      updated_at: created.updated_at,
    };
    setInquiries((prev) => [summary, ...prev.filter((item) => item.id !== created.id)]);
  }

  function handleInquiryUpdated(updated: InquiryDetailOut) {
    if (inquirySelection.current.isShown(updated.id)) showInquiry(updated);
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

  const navItems: Array<{ id: WorkspaceTabId; label: string; count?: number }> = [
    { id: "overview", label: "Overview" },
    { id: "inbox", label: "Inbox", count: me ? emails.length : undefined },
    { id: "inquiries", label: "Inquiries", count: me ? inquiries.length : undefined },
    { id: "quotations", label: "Quotations & Rates", count: me ? quotes.length : undefined },
    { id: "review", label: "Review Queue", count: me ? approvals.length : undefined },
    {
      id: "operations",
      label: "Shipments & Exceptions",
      count: me ? shipments.length + exceptions.length : undefined,
    },
    { id: "documents", label: "Documents" },
    { id: "jobs", label: "Background Jobs" },
    {
      id: "finance",
      label: "Finance Variance",
      count:
        me && capabilities?.p2_capabilities?.invoice_reconciliation
          ? reconciliations.length
          : undefined,
    },
    {
      id: "knowledge",
      label: "Knowledge & SOPs",
      count:
        me && capabilities?.p1_capabilities?.knowledge_rag
          ? knowledgeDocuments.length
          : undefined,
    },
    { id: "analytics", label: "Analytics & Quota" },
    {
      id: "settings",
      label: "Settings & Privacy",
      count: me ? aliases.length + privacyExports.length : undefined,
    },
  ];

  const isMockMode = capabilities === null || capabilities.adapters.oidc === "mock";

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside
        aria-label="Primary workspace navigation"
        className="w-full shrink-0 border-b border-slate-200 bg-slate-900 text-slate-100 md:w-64 md:border-b-0 md:border-r"
      >
        <div className="border-b border-slate-800 px-5 py-4">
          <p className="text-base font-semibold tracking-tight">FreightOps AI</p>
          <p className="mt-0.5 text-xs text-slate-300">P0 Synthetic Baseline · M0–M7</p>
        </div>
        <nav className="p-3">
          <ul className="space-y-1">
            {navItems.map((item) => {
              const active = activeTab === item.id;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    aria-current={active ? "page" : undefined}
                    disabled={loading}
                    onClick={() => {
                      if (item.id !== activeTab && confirmWorkspaceNavigation()) {
                        setActiveTab(item.id);
                      }
                    }}
                    className={`flex w-full items-center justify-between rounded px-3 py-2 text-left text-sm transition disabled:opacity-60 ${
                      active
                        ? "bg-slate-800 font-semibold text-white"
                        : "text-slate-200 hover:bg-slate-800/60"
                    }`}
                  >
                    <span>{item.label}</span>
                    {item.count !== undefined ? (
                      <span className="rounded bg-slate-700 px-2 py-0.5 text-xs text-slate-100">
                        {item.count}
                      </span>
                    ) : null}
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="border-b border-slate-200 bg-white px-6 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <h1 className="text-xl font-semibold text-slate-900">
                FreightOps AI — Operations Workspace
              </h1>
              <p className="text-sm text-slate-600">
                P0 synthetic workspace (M0–M7) — mock OIDC + MFA auth, tenant RLS context, grounded
                extraction, Decimal pricing, dual-control approvals &amp; privacy governance.
              </p>
            </div>
            <span className="inline-flex shrink-0 items-center rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900">
              Mode: {capabilities?.adapters.oidc ?? "mock"} /{" "}
              {capabilities?.adapters.model_gateway ?? "mock"}
            </span>
          </div>
        </header>

        <main id="main-content" className="min-w-0 flex-1 space-y-6 p-6">
          <div role="status" aria-live="polite" className="empty:my-0">
            {isOnline ? null : (
              <p
                id="offline-banner"
                className="rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900"
              >
                <strong>Offline:</strong> this browser has lost its network connection. Records
                shown may be out of date, and changes cannot be saved until the connection
                returns.
              </p>
            )}
          </div>
          <section
            aria-labelledby="tenant-session-heading"
            className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-4"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="tenant-session-heading" className="text-base font-semibold text-slate-900">
                Workspace Session &amp; Tenant Switcher
              </h2>
              <span className="rounded border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700">
                In-memory session token only
              </span>
            </div>

            {isMockMode ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-medium text-slate-700">
                  Quick Local Sign-In (Mock OIDC):
                </span>
                {MOCK_DEMO_PERSONAS.map((persona) => (
                  <button
                    key={persona.subject}
                    type="button"
                    disabled={loading}
                    onClick={() => handleQuickDemoSignIn(persona)}
                    className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
                  >
                    {persona.label}
                  </button>
                ))}
              </div>
            ) : null}

            <div className="flex flex-col gap-3 sm:flex-row">
              <label htmlFor="mock-token-input" className="sr-only">
                Mock OIDC Bearer Token
              </label>
              <input
                id="mock-token-input"
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste bearer token or click a Quick Local Sign-In persona above"
                className="min-w-0 flex-1 rounded border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
              <button
                type="button"
                onClick={() => {
                  if (confirmWorkspaceNavigation()) void signInWithToken(tokenInput);
                }}
                disabled={loading}
                className="shrink-0 rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {loading ? "Loading..." : "Verify Session"}
              </button>
            </div>

            {errorMessage ? (
              <p role="alert" className="text-sm font-medium text-red-700">
                {errorMessage}
              </p>
            ) : null}

            {me ? (
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-3 text-sm">
                <p className="text-slate-700">
                  Signed in as <span className="font-semibold text-slate-900">{me.display_name}</span>{" "}
                  ({me.email}) · Role:{" "}
                  <span className="font-medium text-slate-900">{activeRole || "member"}</span> ·
                  MFA: {me.mfa_verified ? "Verified" : "Not verified"}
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
            ) : null}
            {me ? (
              <AcceptInvitationForm
                key={me.user_id}
                token={sessionToken}
                defaultOpen={me.memberships.length === 0}
                onAccepted={() => signInWithToken(sessionToken)}
              />
            ) : null}
          </section>

          {activeTab === "overview" ? overviewContent : null}

          {activeTab !== "overview" && (!me || !selectedTenantId) ? (
            <section className="rounded-lg border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">
              Sign in with one of the <strong>Quick Local Sign-In</strong> personas above (or paste
              a mock token) to inspect live <strong>{activeTab}</strong> records for{" "}
              <em>Acme Freight Synthetic</em>.
            </section>
          ) : null}

          {me && selectedTenantId && activeTab === "inbox" ? (
            <section
              aria-labelledby="smart-inbox-heading"
              className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 id="smart-inbox-heading" className="text-base font-semibold text-slate-900">
                  Smart Logistics Inbox (Sanitized Plain Text Only · M2)
                </h2>
                <span className="text-xs text-slate-600">
                  {emails.length} message(s){inboxCursor ? " loaded" : ""}
                </span>
              </div>

              <div className="mt-3 flex flex-wrap items-end gap-3">
                <div>
                  <label htmlFor="inbox-scan-filter" className="block text-xs font-medium text-slate-700">
                    Scan status
                  </label>
                  <select
                    id="inbox-scan-filter"
                    value={inboxFilters.scanState}
                    onChange={(e) =>
                      handleInboxFilterChange({ ...inboxFilters, scanState: e.target.value })
                    }
                    className="mt-1 rounded border border-slate-300 px-2 py-1.5 text-sm text-slate-900"
                  >
                    {SCAN_STATE_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="inbox-type-filter" className="block text-xs font-medium text-slate-700">
                    Message type
                  </label>
                  <select
                    id="inbox-type-filter"
                    value={inboxFilters.classification}
                    onChange={(e) =>
                      handleInboxFilterChange({ ...inboxFilters, classification: e.target.value })
                    }
                    className="mt-1 rounded border border-slate-300 px-2 py-1.5 text-sm text-slate-900"
                  >
                    {CLASSIFICATION_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {emails.length === 0 ? (
                <p className="mt-3 text-sm text-slate-600">
                  {hasActiveInboxFilters(inboxFilters)
                    ? "No messages match the selected filters."
                    : "No ingested emails visible for this role/workspace."}
                </p>
              ) : (
                <div
                  className="mt-3 overflow-x-auto"
                  role="region"
                  aria-label="Sanitized logistics inbox table"
                  tabIndex={0}
                >
                  <table className="w-full border-collapse text-left text-sm">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-700">
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Received (UTC)
                        </th>
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Sender
                        </th>
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Subject
                        </th>
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Type
                        </th>
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Scan Status
                        </th>
                        <th scope="col" className="py-2 pr-4 font-medium">
                          Needs Review
                        </th>
                        <th scope="col" className="py-2 font-medium">
                          Action
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {emails.map((email) => {
                        const reasons = describeReviewReasons(email.review_reasons);
                        return (
                          <tr key={email.id} className="border-b border-slate-100 last:border-b-0">
                            <td className="py-2 pr-4 whitespace-nowrap text-slate-700">
                              {formatAuditTimestamp(email.received_at)}
                            </td>
                            <td className="py-2 pr-4 text-slate-800">{email.sender}</td>
                            <td className="py-2 pr-4 font-medium text-slate-900">{email.subject}</td>
                            <td className="py-2 pr-4 text-slate-700">
                              {classificationLabel(email.classification)}
                            </td>
                            <td className="py-2 pr-4 text-slate-700">
                              {scanStateLabel(email.scan_state)}
                            </td>
                            <td className="py-2 pr-4 text-slate-700">
                              {reasons.length === 0 ? (
                                "No"
                              ) : (
                                <ul className="list-disc space-y-0.5 pl-4 text-xs">
                                  {reasons.map((reason) => (
                                    <li key={reason}>{reason}</li>
                                  ))}
                                </ul>
                              )}
                            </td>
                            <td className="py-2">
                              <div className="flex flex-wrap gap-2">
                                <button
                                  type="button"
                                  onClick={() => handleSelectEmail(email.id)}
                                  className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                                >
                                  Inspect
                                </button>
                                {email.linked_inquiry_id ? (
                                  <button
                                    type="button"
                                    onClick={() => handleOpenLinkedInquiry(email.linked_inquiry_id ?? "")}
                                    className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                                  >
                                    Open Linked Inquiry
                                  </button>
                                ) : null}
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
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {emails.length > 0 ? (
                <div className="mt-3 flex flex-wrap items-center gap-3">
                  <p
                    ref={inboxStatusRef}
                    role="status"
                    tabIndex={-1}
                    className="text-xs text-slate-600"
                  >
                    {inboxLoadingMore
                      ? "Loading more messages…"
                      : inboxCursor
                        ? `Showing ${emails.length} messages. More are available.`
                        : `Showing ${emails.length} message(s).`}
                  </p>
                  {inboxCursor ? (
                    <button
                      type="button"
                      aria-disabled={inboxLoadingMore}
                      onClick={handleLoadMoreEmails}
                      className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50"
                    >
                      Load More Messages
                    </button>
                  ) : null}
                </div>
              ) : null}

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

          {me && selectedTenantId && activeTab === "inquiries" ? (
            <InquiryReviewPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole}
              inquiries={inquiries}
              selectedInquiry={selectedInquiry}
              onSelectInquiry={forThisView(handleSelectInquiry)}
              onInquiryUpdated={forThisView(handleInquiryUpdated)}
              onInquiryCreated={forThisView(handleInquiryCreated)}
              loadMore={loadMoreBar("inquiries", "inquiries", inquiries, fetchInquiries, setInquiries)}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "quotations" ? (
            <QuoteEditorPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole || "coordinator"}
              outboundSendEnabled={Boolean(capabilities?.p1_capabilities?.outbound_send)}
              inquiries={inquiries}
              rateVersions={rateVersions}
              quotes={quotes}
              onDataRefresh={forThisView(async () => {
                const [ratesPage, quotesPage] = await Promise.all([
                  fetchRateVersions(sessionToken, selectedTenantId, reloadRequest("rateVersions")),
                  fetchQuotes(sessionToken, selectedTenantId, reloadRequest("quotes")),
                ]);
                if (!stillShown()) return;
                showFirstPage("rateVersions", ratesPage, setRateVersions);
                showFirstPage("quotes", quotesPage, setQuotes);
              })}
              onApprovalsChanged={forThisView(async () => {
                const page = await fetchApprovals(sessionToken, selectedTenantId, reloadRequest("approvals"));
                if (!stillShown()) return;
                showFirstPage("approvals", page, setApprovals);
              })}
              inquiriesLoadMore={loadMoreBar("inquiries", "inquiries", inquiries, fetchInquiries, setInquiries)}
              ratesLoadMore={loadMoreBar("rateVersions", "rate versions", rateVersions, fetchRateVersions, setRateVersions)}
              quotesLoadMore={loadMoreBar("quotes", "quotes", quotes, fetchQuotes, setQuotes)}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "review" ? (
            <ReviewQueuePanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              approvals={approvals}
              onDecisionRecorded={forThisView(async () => {
                const [appPage, qPage] = await Promise.all([
                  fetchApprovals(sessionToken, selectedTenantId, reloadRequest("approvals")),
                  fetchQuotes(sessionToken, selectedTenantId, reloadRequest("quotes")),
                ]);
                if (!stillShown()) return;
                showFirstPage("approvals", appPage, setApprovals);
                showFirstPage("quotes", qPage, setQuotes);
              })}
              loadMore={loadMoreBar("approvals", "approval requests", approvals, fetchApprovals, setApprovals)}
            />
          ) : null}

          {me && selectedTenantId && (activeTab === "operations" || activeTab === "analytics") ? (
            <OpsWorkspacePanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              trackingEnabled={Boolean(capabilities?.p1_capabilities?.carrier_tracking)}
              customers={customers}
              shipments={shipments}
              exceptions={exceptions}
              usage={usageSummary}
              metrics={metricsSummary}
              customersLoadMore={loadMoreBar("customers", "customers", customers, fetchCustomers, setCustomers)}
              shipmentsLoadMore={loadMoreBar("shipments", "shipments", shipments, fetchShipments, setShipments)}
              exceptionsLoadMore={loadMoreBar("exceptions", "exceptions", exceptions, fetchExceptions, setExceptions)}
              onRefresh={forThisView(async () => {
                const membership = me.memberships.find((m) => m.tenant_id === selectedTenantId);
                await loadTenantData(
                  sessionToken,
                  selectedTenantId,
                  membership?.role ?? "coordinator",
                );
              })}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "documents" ? (
            <DocumentsPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole}
              onRecordsChanged={forThisView(async () => {
                await loadTenantData(sessionToken, selectedTenantId, activeRole || "coordinator");
              })}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "jobs" ? (
            <JobsPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "finance" ? (
            <InvoiceReconciliationPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole || "coordinator"}
              financeEnabled={Boolean(capabilities?.p2_capabilities?.invoice_reconciliation)}
              quotes={quotes}
              reconciliations={reconciliations}
              quotesLoadMore={loadMoreBar("quotes", "quotes", quotes, fetchQuotes, setQuotes)}
              onRefresh={forThisView(async () => {
                const membership = me.memberships.find((m) => m.tenant_id === selectedTenantId);
                await loadTenantData(
                  sessionToken,
                  selectedTenantId,
                  membership?.role ?? "coordinator",
                );
              })}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "knowledge" ? (
            <KnowledgeRagPanel
              key={selectedTenantId}
              token={sessionToken}
              tenantId={selectedTenantId}
              role={activeRole || "coordinator"}
              ragEnabled={Boolean(capabilities?.p1_capabilities?.knowledge_rag)}
              documents={knowledgeDocuments}
              onRefresh={forThisView(async () => {
                const membership = me.memberships.find((m) => m.tenant_id === selectedTenantId);
                await loadTenantData(
                  sessionToken,
                  selectedTenantId,
                  membership?.role ?? "coordinator",
                );
              })}
            />
          ) : null}

          {me && selectedTenantId && activeTab === "settings" ? (
            <div className="space-y-6">
              <section
                aria-labelledby="inbound-aliases-heading"
                className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
              >
                <h2 id="inbound-aliases-heading" className="text-base font-semibold text-slate-900">
                  Verified Inbound Forwarding Aliases ({aliases.length})
                </h2>
                {aliases.length === 0 ? (
                  <p className="mt-2 text-sm text-slate-600">
                    No inbound aliases configured for this workspace.
                  </p>
                ) : (
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
                    {aliases.map((a) => (
                      <li key={a.id}>
                        {a.alias_address} ({a.provider})
                      </li>
                    ))}
                  </ul>
                )}
                {loadMoreBar("aliases", "aliases", aliases, fetchInboundAliases, setAliases)}
              </section>

              {canViewAdminRecords(activeRole) ? (
                <AdminWorkspacePanel
                  key={selectedTenantId}
                  token={sessionToken}
                  tenantId={selectedTenantId}
                  role={activeRole}
                  currentUserId={me.user_id}
                  usage={usageSummary}
                  onUsageChanged={forThisView(setUsageSummary)}
                />
              ) : null}

              {activeRole === "tenant_admin" ? (
                <div className="space-y-6">
                  <NativeMailPanel
                    key={selectedTenantId}
                    token={sessionToken}
                    tenantId={selectedTenantId}
                    nativeMailEnabled={Boolean(capabilities?.p1_capabilities?.native_mail)}
                    connections={mailConnections}
                    onRefresh={forThisView(async () => {
                      await loadTenantData(sessionToken, selectedTenantId, activeRole);
                    })}
                  />
                  <PrivacyGovernancePanel
                    key={selectedTenantId}
                    token={sessionToken}
                    tenantId={selectedTenantId}
                    exportsList={privacyExports}
                    deletionRequests={deletionRequests}
                    onRefresh={forThisView(async () => {
                      await loadTenantData(sessionToken, selectedTenantId, activeRole);
                    })}
                  />
                </div>
              ) : (
                <section className="rounded-lg border border-slate-200 bg-white p-5 text-sm text-slate-700 shadow-xs">
                  Sign in with <strong>Demo Admin (MFA)</strong> (`tenant_admin`) above to manage
                  privacy exports, deletion legal holds, and tombstone reconciliation.
                </section>
              )}
            </div>
          ) : null}
        </main>
      </div>
    </div>
  );
}
