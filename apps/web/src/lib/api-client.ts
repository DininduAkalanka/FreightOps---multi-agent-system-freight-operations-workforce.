import type { ManualInquiryRequest } from "./manual-inquiry-draft";
import type { PricingRuleRequest } from "./pricing-rule-draft";
import type { DeletionRequestPayload } from "./deletion-requests";
import { fetchOrNetworkProblem, toApiProblemError } from "./api-problem";
import { pageQuery, type PageRequest } from "./list-paging";
import { createRetryKeys, retrySafeFetch } from "./retry-keys";
import { EMPTY_INBOX_FILTERS, inboxFilterQuery, type EmailReviewReason, type InboxFilters } from "./inbox-triage";

/** Marks a create the server makes retry-safe: it is sent with the key for its change. */
const RETRY_SAFE = true;
const retryKeys = createRetryKeys();

/** All API calls go through this so transport failures surface as typed `network` problems. */
const apiFetch = (action: string, input: string, init?: RequestInit, retrySafe = false) =>
  retrySafe && init
    ? retrySafeFetch(retryKeys, input, init, (url, options) =>
        fetchOrNetworkProblem(action, url, options),
      )
    : fetchOrNetworkProblem(action, input, init);

import { documentListQuery } from "./documents";
import { jobListQuery } from "./jobs";
export { ApiProblemError } from "./api-problem";
export type { ApiErrorKind } from "./api-problem";

export interface SystemCapabilities {
  product: string;
  version: string;
  environment: string;
  phase: string;
  adapters: {
    oidc: string;
    storage?: string;
    model_gateway: string;
    outbound_dispatch?: string;
    native_mail?: string;
    carrier_tracking?: string;
  };
  p1_capabilities?: {
    knowledge_rag: boolean;
    outbound_send?: boolean;
    native_mail?: boolean;
    carrier_tracking?: boolean;
  };
  p2_capabilities?: {
    invoice_reconciliation: boolean;
  };
  deferred_features: {
    outbound_send: boolean;
    native_mail: boolean;
    carrier_tracking: boolean;
    invoice_reconciliation: boolean;
  };
}

export interface ActiveMembershipSummary {
  membership_id: string;
  tenant_id: string;
  organization_name: string;
  role: string;
  status: string;
}

export interface MeResponse {
  user_id: string;
  issuer: string;
  subject: string;
  email: string;
  display_name: string;
  mfa_verified: boolean;
  memberships: ActiveMembershipSummary[];
}

export interface InboundAliasOut {
  id: string;
  tenant_id: string;
  alias_address: string;
  provider: string;
  provider_account_binding: string;
  enabled: boolean;
  verified_at: string | null;
  created_at: string;
  version: number;
}

export interface EmailSummaryOut {
  id: string;
  tenant_id: string;
  provider: string;
  sender: string;
  recipient_alias: string;
  subject: string;
  classification: string;
  scan_state: string;
  received_at: string;
  created_at: string;
  linked_inquiry_id: string | null;
  review_reasons: EmailReviewReason[];
}

export interface EmailAttachmentSummaryOut {
  id: string;
  filename: string;
  doc_type: string;
  parse_status: string;
}

export interface EmailDetailOut {
  id: string;
  tenant_id: string;
  provider: string;
  message_id: string;
  sender: string;
  recipient_alias: string;
  subject: string;
  sanitized_text_preview: string;
  classification: string;
  scan_state: string;
  received_at: string;
  attachments: EmailAttachmentSummaryOut[];
}

/** A background workflow job (FR-22); `last_error_code` is untrusted plain text. */
export interface JobOut {
  id: string;
  tenant_id: string;
  workflow_type: string;
  subject_id: string;
  stage: string;
  attempts: number;
  max_attempts: number;
  next_run_at: string;
  lease_owner: string | null;
  lease_until: string | null;
  fencing_token: number;
  last_error_code: string | null;
  correlation_id: string;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface CursorPage<T> {
  items: T[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface FieldEvidenceOut {
  id: string;
  source_type: string;
  source_id: string;
  field_path: string;
  start_offset: number | null;
  end_offset: number | null;
  page_number: number | null;
  raw_text: string;
  normalized_value: string | null;
  review_status: string;
  created_at: string;
}

export interface InquiryRevisionOut {
  id: string;
  revision: number;
  source_kind: string;
  mode: string | null;
  origin_code: string | null;
  origin_namespace: string | null;
  destination_code: string | null;
  destination_namespace: string | null;
  commodity: string | null;
  package_count: number | null;
  package_type: string | null;
  gross_weight: string | null;
  weight_unit: string | null;
  volume: string | null;
  volume_unit: string | null;
  dimensions_text: string | null;
  incoterm: string | null;
  readiness_date: string | null;
  correction_reason: string | null;
  source_metadata: Record<string, unknown>;
  created_by_user_id: string | null;
  confirmed_by_user_id: string | null;
  confirmed_at: string | null;
  created_at: string;
  evidence: FieldEvidenceOut[];
}

export interface InquirySummaryOut {
  id: string;
  email_id: string | null;
  status: string;
  current_revision: number;
  classification: string;
  classification_reason: string;
  review_required: boolean;
  warnings: string[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface InquiryDetailOut {
  id: string;
  email_id: string | null;
  source_subject: string | null;
  source_sender: string | null;
  source_text: string | null;
  status: string;
  current_revision: number;
  classification: string;
  classification_reason: string;
  review_required: boolean;
  warnings: string[];
  missing_fields: string[];
  version: number;
  created_at: string;
  updated_at: string;
  revisions: InquiryRevisionOut[];
}

export interface InquiryCorrectionIn {
  expected_version: number;
  correction_reason: string;
  mode?: string | null;
  origin_code?: string | null;
  origin_namespace?: string | null;
  destination_code?: string | null;
  destination_namespace?: string | null;
  commodity?: string | null;
  gross_weight?: string | null;
  weight_unit?: string | null;
  volume?: string | null;
  volume_unit?: string | null;
  incoterm?: string | null;
}

export interface InquiryConfirmIn {
  revision: number;
  expected_version: number;
}

export interface RateRowOut {
  id: string;
  rate_ref: string;
  carrier_ref: string;
  mode: string;
  origin_namespace: string;
  origin_code: string;
  destination_namespace: string;
  destination_code: string;
  service: string;
  basis: string;
  min_qty: string;
  max_qty: string;
  currency: string;
  unit_amount: string;
  minimum_charge: string;
  effective_from: string;
  effective_to: string;
  priority: number;
  surcharge_rule_ref: string | null;
  volumetric_divisor_ref: string | null;
}

export interface PricingRuleOut {
  id: string;
  rule_ref: string;
  rule_version: string;
  rule_kind: string;
  status: string;
  config_json: Record<string, unknown>;
  created_by_user_id: string;
  approved_by_user_id: string | null;
  created_at: string;
}

export interface RateVersionSummaryOut {
  id: string;
  name: string;
  status: string;
  content_hash: string;
  mapping_version: string;
  row_count: number;
  created_by_user_id: string;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_at: string;
  version: number;
}

export interface RateVersionOut {
  id: string;
  name: string;
  status: string;
  content_hash: string;
  mapping_version: string;
  source_object_id: string | null;
  created_by_user_id: string;
  approved_by_user_id: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  version: number;
  rows: RateRowOut[];
}

export interface QuoteLineOut {
  id: string;
  line_order: number;
  charge_code: string;
  description: string;
  basis: string;
  quantity: string;
  unit_price: string;
  amount: string;
  currency: string;
  source_rate_row_id: string | null;
}

export interface QuoteRevisionOut {
  id: string;
  revision: number;
  inquiry_revision: number;
  rate_version_id: string | null;
  status: string;
  input_snapshot: Record<string, unknown>;
  rule_version: string;
  currency: string;
  subtotal: string;
  total: string;
  expires_at: string;
  payload_hash: string;
  draft_text: string;
  created_by_user_id: string;
  created_at: string;
  lines: QuoteLineOut[];
}

export interface QuoteSummaryOut {
  id: string;
  inquiry_id: string;
  status: string;
  current_revision: number;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface QuoteDetailOut {
  id: string;
  inquiry_id: string;
  status: string;
  current_revision: number;
  created_by_user_id: string;
  created_at: string;
  updated_at: string;
  version: number;
  revisions: QuoteRevisionOut[];
}

export interface QuoteCreateIn {
  inquiry_id: string;
  inquiry_revision: number;
  rate_version_id?: string | null;
  service?: string;
  currency?: string;
  fx_rule_ref?: string | null;
  allow_clarification_draft?: boolean;
}

export interface ApprovalOut {
  id: string;
  action_type: string;
  quote_id: string;
  quote_revision_id: string;
  revision_num: number;
  payload_hash: string;
  requested_by_user_id: string;
  reviewer_id: string | null;
  decision: string;
  reason: string | null;
  expires_at: string;
  decided_at: string | null;
  created_at: string;
  version: number;
}

export interface QuoteExportOut {
  quote_id: string;
  revision: number;
  status: string;
  payload_hash: string;
  approved_by_user_id: string;
  approved_at: string;
  expires_at: string;
  currency: string;
  subtotal: string;
  total: string;
  lines: QuoteLineOut[];
  export_text: string;
  outbound_send_enabled: boolean;
}

export interface CustomerOut {
  id: string;
  name: string;
  external_ref: string;
  contact_email: string;
  contact_name: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface ShipmentOut {
  id: string;
  customer_id: string;
  quote_id: string | null;
  external_ref: string;
  mode: string;
  origin_code: string;
  destination_code: string;
  status: string;
  current_eta: string | null;
  owner_user_id: string;
  cancellation_reason: string | null;
  linked_document_ids: string[];
  created_at: string;
  updated_at: string;
  version: number;
}

export interface ExceptionOut {
  id: string;
  linked_type: string;
  linked_id: string;
  kind: string;
  severity: string;
  state: string;
  assigned_to_user_id: string | null;
  summary: string;
  evidence_json: Record<string, unknown>;
  history_json: Array<Record<string, unknown>>;
  resolution_reason: string | null;
  resolved_by_user_id: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface UsageSummaryOut {
  period_ym: string;
  monthly_ai_limit: number;
  used_this_period: number;
  remaining_this_period: number;
  quota_exceeded: boolean;
}

export interface TenantMemberOut {
  id: string;
  tenant_id: string;
  user_id: string;
  email: string;
  display_name: string;
  role: string;
  status: string;
  created_at: string;
  version: number;
}

/** The API also returns a redacted change payload; the workspace deliberately does not use it. */
export interface AuditEventOut {
  id: string;
  actor_kind: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  correlation_id: string;
  policy_result: string;
  created_at: string;
}

export interface DashboardMetricsOut {
  emails_total: number;
  inquiries_by_status: Record<string, number>;
  quotes_by_status: Record<string, number>;
  shipments_by_status: Record<string, number>;
  open_exceptions: number;
  avg_inquiry_to_quote_seconds: number | null;
  usage_period_ym: string;
  usage_period_total: number;
}

export interface PrivacyExportOut {
  id: string;
  status: string;
  record_counts: Record<string, number>;
  bundle_sha256: string;
  expires_at: string;
  created_at: string;
  records?: Record<string, Array<Record<string, unknown>>> | null;
}

export interface DeletionRequestOut {
  id: string;
  subject_type: string;
  subject_id: string;
  legal_basis: string;
  legal_hold: boolean;
  hold_reason: string | null;
  status: string;
  requested_by_user_id: string;
  approved_by_user_id: string | null;
  executed_at: string | null;
  created_at: string;
  version: number;
}

export function getApiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
}

export async function fetchSystemCapabilities(
  signal?: AbortSignal,
): Promise<SystemCapabilities> {
  const response = await apiFetch("Backend capability probe", `${getApiBaseUrl()}/api/v1/system/capabilities`, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });
  if (!response.ok) {
    throw await toApiProblemError("Backend capability probe", response);
  }
  return (await response.json()) as SystemCapabilities;
}

export async function issueMockToken(input: {
  subject: string;
  email: string;
  display_name: string;
  mfa_verified?: boolean;
}): Promise<{ access_token: string; mock: boolean; warning: string }> {
  const response = await apiFetch("Mock token issuance", `${getApiBaseUrl()}/api/v1/auth/mock-token`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      subject: input.subject,
      email: input.email,
      display_name: input.display_name,
      mfa_verified: input.mfa_verified ?? true,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Mock token issuance", response);
  }
  return (await response.json()) as {
    access_token: string;
    mock: boolean;
    warning: string;
  };
}

export async function fetchMe(token: string): Promise<MeResponse> {
  const response = await apiFetch("Session check", `${getApiBaseUrl()}/api/v1/me`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Session check", response);
  }
  return (await response.json()) as MeResponse;
}

export async function fetchInboundAliases(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<InboundAliasOut>> {
  const response = await apiFetch("Inbound alias lookup", `${getApiBaseUrl()}/api/v1/inbound-aliases${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inbound alias lookup", response);
  }
  return (await response.json()) as CursorPage<InboundAliasOut>;
}

export async function fetchInboxEmails(
  token: string,
  tenantId: string,
  filters: InboxFilters = EMPTY_INBOX_FILTERS,
  cursor: string | null = null,
): Promise<CursorPage<EmailSummaryOut>> {
  const query = inboxFilterQuery(filters, cursor);
  const response = await apiFetch("Inbox lookup", `${getApiBaseUrl()}/api/v1/emails${query}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inbox lookup", response);
  }
  return (await response.json()) as CursorPage<EmailSummaryOut>;
}

export async function fetchEmailDetail(
  token: string,
  tenantId: string,
  emailId: string,
): Promise<EmailDetailOut> {
  const response = await apiFetch("Email detail lookup", `${getApiBaseUrl()}/api/v1/emails/${emailId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Email detail lookup", response);
  }
  return (await response.json()) as EmailDetailOut;
}

export async function triggerEmailExtraction(
  token: string,
  tenantId: string,
  emailId: string,
): Promise<InquiryDetailOut> {
  const response = await apiFetch("Email extraction", `${getApiBaseUrl()}/api/v1/emails/${emailId}/extract`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Email extraction", response);
  }
  return (await response.json()) as InquiryDetailOut;
}

/** Creates a request typed in by hand; it calls no AI and starts unconfirmed (FR-08, FR-23). */
export async function createManualInquiry(
  token: string,
  tenantId: string,
  payload: ManualInquiryRequest,
): Promise<InquiryDetailOut> {
  const response = await apiFetch("Manual request entry", `${getApiBaseUrl()}/api/v1/inquiries`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Manual request entry", response);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function fetchInquiries(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<InquirySummaryOut>> {
  const response = await apiFetch("Inquiry list", `${getApiBaseUrl()}/api/v1/inquiries${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inquiry list", response);
  }
  return (await response.json()) as CursorPage<InquirySummaryOut>;
}

export async function fetchInquiryDetail(
  token: string,
  tenantId: string,
  inquiryId: string,
): Promise<InquiryDetailOut> {
  const response = await apiFetch("Inquiry detail", `${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inquiry detail", response);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function correctInquiry(
  token: string,
  tenantId: string,
  inquiryId: string,
  payload: InquiryCorrectionIn,
): Promise<InquiryDetailOut> {
  const response = await apiFetch("Inquiry correction", `${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}`, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inquiry correction", response);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function confirmInquiry(
  token: string,
  tenantId: string,
  inquiryId: string,
  payload: InquiryConfirmIn,
): Promise<InquiryDetailOut> {
  const response = await apiFetch("Inquiry confirmation", `${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}/confirm`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Inquiry confirmation", response);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function fetchRateVersions(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<RateVersionSummaryOut>> {
  const response = await apiFetch("Rate version list", `${getApiBaseUrl()}/api/v1/rate-versions${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Rate version list", response);
  }
  return (await response.json()) as CursorPage<RateVersionSummaryOut>;
}

export async function importRateCsv(
  token: string,
  tenantId: string,
  name: string,
  csvContent: string,
): Promise<RateVersionOut> {
  const response = await apiFetch("Rate CSV import", `${getApiBaseUrl()}/api/v1/rate-imports`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ name, csv_content: csvContent }),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Rate CSV import", response);
  }
  return (await response.json()) as RateVersionOut;
}

export async function fetchRateVersionDetail(
  token: string,
  tenantId: string,
  rateVersionId: string,
): Promise<RateVersionOut> {
  const url = `${getApiBaseUrl()}/api/v1/rate-versions/${encodeURIComponent(rateVersionId)}`;
  const response = await apiFetch("Rate version detail", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Rate version detail", response);
  }
  return (await response.json()) as RateVersionOut;
}

export async function publishRateVersion(
  token: string,
  tenantId: string,
  rateVersionId: string,
  expectedVersion: number,
): Promise<RateVersionOut> {
  const response = await apiFetch("Rate version publish", 
    `${getApiBaseUrl()}/api/v1/rate-versions/${rateVersionId}/publish`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      body: JSON.stringify({ expected_version: expectedVersion }),
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("Rate version publish", response);
  }
  return (await response.json()) as RateVersionOut;
}

export async function fetchPricingRules(
  token: string,
  tenantId: string,
): Promise<PricingRuleOut[]> {
  const response = await apiFetch("Pricing rule list", `${getApiBaseUrl()}/api/v1/pricing-rules`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Pricing rule list", response);
  }
  return (await response.json()) as PricingRuleOut[];
}

export async function createPricingRule(
  token: string,
  tenantId: string,
  rule: PricingRuleRequest,
): Promise<PricingRuleOut> {
  const response = await apiFetch("Pricing rule creation", `${getApiBaseUrl()}/api/v1/pricing-rules`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(rule),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Pricing rule creation", response);
  }
  return (await response.json()) as PricingRuleOut;
}

export async function approvePricingRule(
  token: string,
  tenantId: string,
  ruleId: string,
): Promise<PricingRuleOut> {
  const url = `${getApiBaseUrl()}/api/v1/pricing-rules/${encodeURIComponent(ruleId)}/approve`;
  const response = await apiFetch("Pricing rule approval", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Pricing rule approval", response);
  }
  return (await response.json()) as PricingRuleOut;
}

export async function fetchQuotes(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<QuoteSummaryOut>> {
  const response = await apiFetch("Quote list", `${getApiBaseUrl()}/api/v1/quotes${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Quote list", response);
  }
  return (await response.json()) as CursorPage<QuoteSummaryOut>;
}

export async function fetchQuoteDetail(
  token: string,
  tenantId: string,
  quoteId: string,
): Promise<QuoteDetailOut> {
  const response = await apiFetch("Quote detail", `${getApiBaseUrl()}/api/v1/quotes/${quoteId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Quote detail", response);
  }
  return (await response.json()) as QuoteDetailOut;
}

export async function createQuote(
  token: string,
  tenantId: string,
  payload: QuoteCreateIn,
): Promise<QuoteDetailOut> {
  const response = await apiFetch("Quote creation", `${getApiBaseUrl()}/api/v1/quotes`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Quote creation", response);
  }
  return (await response.json()) as QuoteDetailOut;
}

export interface QuoteRecalculateIn {
  expected_version: number;
  inquiry_revision: number;
  rate_version_id: string;
  currency: string;
  fx_rule_ref: string | null;
  allow_clarification_draft: boolean;
}

/** Adds a revision; a pending approval is withdrawn by the server. */
export async function recalculateQuote(
  token: string,
  tenantId: string,
  quoteId: string,
  payload: QuoteRecalculateIn,
): Promise<QuoteDetailOut> {
  const url = `${getApiBaseUrl()}/api/v1/quotes/${encodeURIComponent(quoteId)}/recalculate`;
  const response = await apiFetch("Quote recalculation", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Quote recalculation", response);
  }
  return (await response.json()) as QuoteDetailOut;
}

export async function submitQuote(
  token: string,
  tenantId: string,
  quoteId: string,
  revision: number,
  expectedVersion: number,
  expectedPayloadHash: string,
): Promise<ApprovalOut> {
  const response = await apiFetch("Quote submit", `${getApiBaseUrl()}/api/v1/quotes/${quoteId}/submit`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      revision,
      expected_version: expectedVersion,
      expected_payload_hash: expectedPayloadHash,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Quote submit", response);
  }
  return (await response.json()) as ApprovalOut;
}

export async function fetchApprovals(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<ApprovalOut>> {
  const response = await apiFetch("Approval queue", `${getApiBaseUrl()}/api/v1/approvals${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Approval queue", response);
  }
  return (await response.json()) as CursorPage<ApprovalOut>;
}

export async function decideApproval(
  token: string,
  tenantId: string,
  approvalId: string,
  decision: "approved" | "rejected",
  reason: string,
  expectedPayloadHash: string,
  expectedVersion: number,
): Promise<ApprovalOut> {
  const response = await apiFetch("Approval decision", `${getApiBaseUrl()}/api/v1/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      decision,
      reason,
      expected_payload_hash: expectedPayloadHash,
      expected_version: expectedVersion,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Approval decision", response);
  }
  return (await response.json()) as ApprovalOut;
}

export async function exportApprovedQuote(
  token: string,
  tenantId: string,
  quoteId: string,
): Promise<QuoteExportOut> {
  const response = await apiFetch("Quote export", `${getApiBaseUrl()}/api/v1/quotes/${quoteId}/export`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Quote export", response);
  }
  return (await response.json()) as QuoteExportOut;
}

export async function fetchCustomers(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<CustomerOut>> {
  const response = await apiFetch("Customer list", `${getApiBaseUrl()}/api/v1/customers${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Customer list", response);
  }
  return (await response.json()) as CursorPage<CustomerOut>;
}

export async function createCustomer(
  token: string,
  tenantId: string,
  payload: { name: string; external_ref: string; contact_email: string },
): Promise<CustomerOut> {
  const response = await apiFetch("Customer creation", `${getApiBaseUrl()}/api/v1/customers`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Customer creation", response);
  }
  return (await response.json()) as CustomerOut;
}

export async function fetchShipments(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<ShipmentOut>> {
  const response = await apiFetch("Shipment list", `${getApiBaseUrl()}/api/v1/shipments${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Shipment list", response);
  }
  return (await response.json()) as CursorPage<ShipmentOut>;
}

export interface ShipmentMilestoneOut {
  event: "created" | "updated";
  from_status: string | null;
  to_status: string | null;
  version: number | null;
  actor_user_id: string | null;
  recorded_at: string;
}

export interface ShipmentHistoryOut {
  shipment_id: string;
  milestones: ShipmentMilestoneOut[];
  truncated: boolean;
}

export interface LinkedDocumentOut {
  id: string;
  shipment_id: string | null;
  filename: string;
  doc_type: string;
  revision: number;
  parse_status: string;
  scan_state: string;
}

export async function fetchShipmentHistory(
  token: string,
  tenantId: string,
  shipmentId: string,
): Promise<ShipmentHistoryOut> {
  const url = `${getApiBaseUrl()}/api/v1/shipments/${encodeURIComponent(shipmentId)}/history`;
  const response = await apiFetch("Shipment history", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Shipment history", response);
  }
  return (await response.json()) as ShipmentHistoryOut;
}

export interface DocumentSummaryOut {
  id: string;
  email_id: string | null;
  shipment_id: string | null;
  filename: string;
  doc_type: string;
  parse_status: string;
  scan_state: string;
  scan_reason: string | null;
  size_bytes: number;
  created_at: string;
}

export async function fetchDocuments(
  token: string,
  tenantId: string,
  scanState: string,
  cursor: string | null,
): Promise<CursorPage<DocumentSummaryOut>> {
  const url = `${getApiBaseUrl()}/api/v1/documents${documentListQuery(scanState, cursor)}`;
  const response = await apiFetch("Document list", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Document list", response);
  }
  return (await response.json()) as CursorPage<DocumentSummaryOut>;
}

interface DocumentRegisterOut {
  document_id: string;
  object_id: string;
  parse_status: string;
  upload_token: string;
}

/**
 * Register a quarantined upload, then send the bytes with its short-lived one-time token.
 * Resolves only when the server's security scan passed; a blocked file rejects with its reason.
 */
export async function uploadDocument(
  token: string,
  tenantId: string,
  file: File,
  mime: string,
): Promise<void> {
  const registerUrl = `${getApiBaseUrl()}/api/v1/documents`;
  const registration = await apiFetch("Document registration", registerUrl, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      filename: file.name,
      declared_mime: mime,
      expected_bytes: file.size,
    }),
  });
  if (!registration.ok) {
    throw await toApiProblemError("Document registration", registration);
  }
  const registered = (await registration.json()) as DocumentRegisterOut;

  const form = new FormData();
  form.append("file", file, file.name);
  const uploadUrl = `${registerUrl}/${encodeURIComponent(registered.document_id)}/complete`;
  // No Content-Type here: the browser must add the multipart boundary itself.
  const response = await apiFetch("Document upload", uploadUrl, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
      "X-Upload-Token": registered.upload_token,
    },
    body: form,
  });
  if (!response.ok) {
    throw await toApiProblemError("Document upload", response);
  }
}

export interface DocumentExtractionOut {
  id: string;
  document_id: string;
  shipment_id: string | null;
  doc_type: string;
  external_ref: string | null;
  origin_code: string | null;
  destination_code: string | null;
  gross_weight: string | null;
  net_weight: string | null;
  weight_unit: string | null;
  package_count: number | null;
  currency: string | null;
  total_amount: string | null;
  match_status: string;
  exceptions_opened: ExceptionOut[];
}

export interface DocumentCompareOut {
  matched_fields: string[];
  mismatches: Array<{
    field_name: string;
    values_by_document: Record<string, string>;
    detail: string;
  }>;
  exceptions_opened: ExceptionOut[];
  exceptions_already_recorded: ExceptionOut[];
}

export async function extractDocument(
  token: string,
  tenantId: string,
  documentId: string,
  textContent: string,
  docType: string | null,
): Promise<DocumentExtractionOut> {
  const url = `${getApiBaseUrl()}/api/v1/documents/${encodeURIComponent(documentId)}/extract`;
  const response = await apiFetch("Document extraction", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ text_content: textContent, doc_type: docType }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Document extraction", response);
  }
  return (await response.json()) as DocumentExtractionOut;
}

export async function linkDocumentToShipment(
  token: string,
  tenantId: string,
  documentId: string,
  shipmentId: string,
): Promise<DocumentExtractionOut> {
  const url = `${getApiBaseUrl()}/api/v1/documents/${encodeURIComponent(documentId)}/link-shipment`;
  const response = await apiFetch("Document link", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ shipment_id: shipmentId }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Document link", response);
  }
  return (await response.json()) as DocumentExtractionOut;
}

export async function compareDocuments(
  token: string,
  tenantId: string,
  documentIds: string[],
): Promise<DocumentCompareOut> {
  const url = `${getApiBaseUrl()}/api/v1/documents/compare`;
  const response = await apiFetch("Document comparison", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ document_ids: documentIds }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Document comparison", response);
  }
  return (await response.json()) as DocumentCompareOut;
}

export async function fetchLinkedDocument(
  token: string,
  tenantId: string,
  documentId: string,
): Promise<LinkedDocumentOut> {
  const url = `${getApiBaseUrl()}/api/v1/documents/${encodeURIComponent(documentId)}`;
  const response = await apiFetch("Linked document lookup", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Linked document lookup", response);
  }
  return (await response.json()) as LinkedDocumentOut;
}

export async function createShipment(
  token: string,
  tenantId: string,
  payload: {
    customer_id: string;
    external_ref: string;
    mode: "air" | "ocean" | "road" | "rail";
    origin_code: string;
    destination_code: string;
  },
): Promise<ShipmentOut> {
  const response = await apiFetch("Shipment creation", `${getApiBaseUrl()}/api/v1/shipments`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Shipment creation", response);
  }
  return (await response.json()) as ShipmentOut;
}

export async function updateShipmentStatus(
  token: string,
  tenantId: string,
  shipmentId: string,
  status: string,
  expectedVersion: number,
  cancellationReason?: string,
): Promise<ShipmentOut> {
  const response = await apiFetch("Shipment update", `${getApiBaseUrl()}/api/v1/shipments/${shipmentId}`, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      status,
      expected_version: expectedVersion,
      ...(cancellationReason ? { cancellation_reason: cancellationReason } : {}),
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Shipment update", response);
  }
  return (await response.json()) as ShipmentOut;
}

export async function fetchExceptions(
  token: string,
  tenantId: string,
  page: PageRequest = {},
): Promise<CursorPage<ExceptionOut>> {
  const response = await apiFetch("Exception list", `${getApiBaseUrl()}/api/v1/exceptions${pageQuery(page)}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Exception list", response);
  }
  return (await response.json()) as CursorPage<ExceptionOut>;
}

export interface ExceptionAssigneeOut {
  user_id: string;
  display_name: string;
  role: string;
}

export async function fetchExceptionAssignees(
  token: string,
  tenantId: string,
): Promise<ExceptionAssigneeOut[]> {
  const url = `${getApiBaseUrl()}/api/v1/exceptions/assignees`;
  const response = await apiFetch("Assignee lookup", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Assignee lookup", response);
  }
  return (await response.json()) as ExceptionAssigneeOut[];
}

export async function assignException(
  token: string,
  tenantId: string,
  exceptionId: string,
  assigneeUserId: string,
  expectedVersion: number,
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/exceptions/${encodeURIComponent(exceptionId)}/assign`;
  const response = await apiFetch("Exception assignment", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      assigned_to_user_id: assigneeUserId,
      expected_version: expectedVersion,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Exception assignment", response);
  }
}

export async function resolveException(
  token: string,
  tenantId: string,
  exceptionId: string,
  resolutionReason: string,
  expectedVersion: number,
  resolutionEvidence?: Record<string, string>,
): Promise<ExceptionOut> {
  const response = await apiFetch("Exception resolve", `${getApiBaseUrl()}/api/v1/exceptions/${exceptionId}/resolve`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      resolution_reason: resolutionReason,
      ...(resolutionEvidence ? { resolution_evidence: resolutionEvidence } : {}),
      expected_version: expectedVersion,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Exception resolve", response);
  }
  return (await response.json()) as ExceptionOut;
}

export async function reopenException(
  token: string,
  tenantId: string,
  exceptionId: string,
  reason: string,
  expectedVersion: number,
): Promise<ExceptionOut> {
  const response = await apiFetch("Exception reopen", `${getApiBaseUrl()}/api/v1/exceptions/${exceptionId}/reopen`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ reason, expected_version: expectedVersion }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Exception reopen", response);
  }
  return (await response.json()) as ExceptionOut;
}

export async function fetchTenantMembers(
  token: string,
  tenantId: string,
  cursor: string | null = null,
): Promise<CursorPage<TenantMemberOut>> {
  const query = cursor ? `?${new URLSearchParams({ cursor }).toString()}` : "";
  const response = await apiFetch("Member lookup", `${getApiBaseUrl()}/api/v1/memberships/tenant${query}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Member lookup", response);
  }
  return (await response.json()) as CursorPage<TenantMemberOut>;
}

/** Pass the version that was shown, so a concurrent change is rejected rather than overwritten. */
export async function changeMemberRole(
  token: string,
  tenantId: string,
  membershipId: string,
  role: string,
  expectedVersion: number,
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/memberships/${encodeURIComponent(membershipId)}`;
  const response = await apiFetch("Role change", url, {
    method: "PATCH",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ role, expected_version: expectedVersion }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Role change", response);
  }
}

export interface InvitationOut {
  id: string;
  email: string;
  role: string;
  status: string;
  expires_at: string;
  created_at: string;
}

export async function fetchInvitations(
  token: string,
  tenantId: string,
  cursor: string | null = null,
): Promise<CursorPage<InvitationOut>> {
  const query = cursor ? `?${new URLSearchParams({ cursor }).toString()}` : "";
  const url = `${getApiBaseUrl()}/api/v1/memberships/invitations${query}`;
  const response = await apiFetch("Invitation lookup", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Invitation lookup", response);
  }
  return (await response.json()) as CursorPage<InvitationOut>;
}

export async function createInvitation(
  token: string,
  tenantId: string,
  email: string,
  role: string,
): Promise<InvitationOut> {
  const url = `${getApiBaseUrl()}/api/v1/memberships/invitations`;
  const response = await apiFetch("Invitation", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ email, role }),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Invitation", response);
  }
  return (await response.json()) as InvitationOut;
}

export async function cancelInvitation(
  token: string,
  tenantId: string,
  invitationId: string,
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/memberships/invitations/${encodeURIComponent(invitationId)}`;
  const response = await apiFetch("Invitation cancellation", url, {
    method: "DELETE",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Invitation cancellation", response);
  }
}

/** The tenant comes from the invitation code: the caller is not a member yet. */
export async function acceptInvitation(
  token: string,
  tenantId: string,
  invitationId: string,
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/memberships/invitations/${encodeURIComponent(invitationId)}/accept`;
  const response = await apiFetch("Invitation acceptance", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Invitation acceptance", response);
  }
}

export async function removeMember(
  token: string,
  tenantId: string,
  membershipId: string,
): Promise<void> {
  const url = `${getApiBaseUrl()}/api/v1/memberships/${encodeURIComponent(membershipId)}`;
  const response = await apiFetch("Member removal", url, {
    method: "DELETE",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Member removal", response);
  }
}

export async function updateUsageLimit(
  token: string,
  tenantId: string,
  monthlyAiLimit: number,
): Promise<UsageSummaryOut> {
  const url = `${getApiBaseUrl()}/api/v1/usage/quota`;
  const response = await apiFetch("Usage limit change", url, {
    method: "PUT",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ monthly_ai_limit: monthlyAiLimit }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Usage limit change", response);
  }
  return (await response.json()) as UsageSummaryOut;
}

export async function fetchAuditEvents(
  token: string,
  tenantId: string,
  cursor: string | null = null,
): Promise<CursorPage<AuditEventOut>> {
  const query = cursor ? `?${new URLSearchParams({ cursor }).toString()}` : "";
  const response = await apiFetch("Audit trail lookup", `${getApiBaseUrl()}/api/v1/audit${query}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Audit trail lookup", response);
  }
  return (await response.json()) as CursorPage<AuditEventOut>;
}

export async function fetchUsageSummary(
  token: string,
  tenantId: string,
): Promise<UsageSummaryOut> {
  const response = await apiFetch("Usage lookup", `${getApiBaseUrl()}/api/v1/usage`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Usage lookup", response);
  }
  return (await response.json()) as UsageSummaryOut;
}

export async function fetchDashboardMetrics(
  token: string,
  tenantId: string,
): Promise<DashboardMetricsOut> {
  const response = await apiFetch("Metrics lookup", `${getApiBaseUrl()}/api/v1/metrics`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Metrics lookup", response);
  }
  return (await response.json()) as DashboardMetricsOut;
}

export async function fetchPrivacyExports(
  token: string,
  tenantId: string,
): Promise<PrivacyExportOut[]> {
  const response = await apiFetch("Privacy export lookup", `${getApiBaseUrl()}/api/v1/exports`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Privacy export lookup", response);
  }
  return (await response.json()) as PrivacyExportOut[];
}

export async function createPrivacyExport(
  token: string,
  tenantId: string,
): Promise<PrivacyExportOut> {
  const response = await apiFetch("Privacy export", `${getApiBaseUrl()}/api/v1/exports`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ expires_in_days: 7 }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Privacy export", response);
  }
  return (await response.json()) as PrivacyExportOut;
}

export async function fetchDeletionRequests(
  token: string,
  tenantId: string,
): Promise<DeletionRequestOut[]> {
  const response = await apiFetch("Deletion request list", `${getApiBaseUrl()}/api/v1/deletion-requests`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Deletion request list", response);
  }
  return (await response.json()) as DeletionRequestOut[];
}

export async function createDeletionRequest(
  token: string,
  tenantId: string,
  payload: DeletionRequestPayload,
): Promise<DeletionRequestOut> {
  const response = await apiFetch("Deletion request creation", `${getApiBaseUrl()}/api/v1/deletion-requests`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Deletion request creation", response);
  }
  return (await response.json()) as DeletionRequestOut;
}

/** Runs a permanent deletion; `expectedVersion` makes a repeat or a stale screen fail with 409. */
export async function executeDeletionRequest(
  token: string,
  tenantId: string,
  requestId: string,
  expectedVersion: number,
): Promise<DeletionRequestOut> {
  const url = `${getApiBaseUrl()}/api/v1/deletion-requests/${encodeURIComponent(requestId)}/execute`;
  const response = await apiFetch("Deletion run", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ expected_version: expectedVersion }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Deletion run", response);
  }
  return (await response.json()) as DeletionRequestOut;
}

export async function triggerTombstoneReconcile(
  token: string,
  tenantId: string,
): Promise<{ tombstones_checked: number; records_rescrubbed: number }> {
  const response = await apiFetch("Tombstone reconcile", `${getApiBaseUrl()}/api/v1/privacy/restore-reconcile`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Tombstone reconcile", response);
  }
  return (await response.json()) as {
    tombstones_checked: number;
    records_rescrubbed: number;
  };
}

export interface KnowledgeDocumentOut {
  id: string;
  tenant_id: string;
  title: string;
  doc_category: string;
  status: string;
  acl_roles: string[];
  doc_version: number;
  source_sha256: string;
  created_by_user_id: string;
  approved_by_user_id: string | null;
  approved_at: string | null;
  revoked_at: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeDocumentListOut {
  items: KnowledgeDocumentOut[];
  total: number;
}

export interface KnowledgeCitationOut {
  document_id: string;
  document_title: string;
  doc_category: string;
  doc_version: number;
  chunk_id: string;
  page_number: number;
  section_heading: string | null;
  relevance_score: number;
  excerpt: string;
}

export interface KnowledgeQueryOut {
  query: string;
  abstained: boolean;
  abstention_reason: string | null;
  answer: string;
  citations: KnowledgeCitationOut[];
  security_warnings: string[];
  retrieval_mode: string;
}

export async function fetchKnowledgeDocuments(
  token: string,
  tenantId: string,
): Promise<KnowledgeDocumentListOut> {
  const response = await apiFetch("Knowledge documents lookup", `${getApiBaseUrl()}/api/v1/knowledge/documents`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Knowledge documents lookup", response);
  }
  return (await response.json()) as KnowledgeDocumentListOut;
}

export async function createKnowledgeDocument(
  token: string,
  tenantId: string,
  payload: {
    title: string;
    doc_category: "sop" | "policy" | "service_guidance" | "quote_precedent";
    acl_roles: string[];
    content: string;
  },
): Promise<KnowledgeDocumentOut> {
  const response = await apiFetch("Create SOP", `${getApiBaseUrl()}/api/v1/knowledge/documents`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Create SOP", response);
  }
  return (await response.json()) as KnowledgeDocumentOut;
}

export async function approveKnowledgeDocument(
  token: string,
  tenantId: string,
  documentId: string,
  expectedDocVersion: number,
  expectedSourceSha256: string,
): Promise<KnowledgeDocumentOut> {
  const response = await apiFetch("Approve SOP", `${getApiBaseUrl()}/api/v1/knowledge/documents/${documentId}/approve`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      expected_doc_version: expectedDocVersion,
      expected_source_sha256: expectedSourceSha256,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Approve SOP", response);
  }
  return (await response.json()) as KnowledgeDocumentOut;
}

export async function revokeKnowledgeDocument(
  token: string,
  tenantId: string,
  documentId: string,
  reason: string,
): Promise<KnowledgeDocumentOut> {
  const response = await apiFetch("Revoke SOP", `${getApiBaseUrl()}/api/v1/knowledge/documents/${documentId}/revoke`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ reason }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Revoke SOP", response);
  }
  return (await response.json()) as KnowledgeDocumentOut;
}

export async function queryKnowledgeRag(
  token: string,
  tenantId: string,
  query: string,
  maxResults = 3,
): Promise<KnowledgeQueryOut> {
  const response = await apiFetch("Knowledge query", `${getApiBaseUrl()}/api/v1/knowledge/query`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ query, max_results: maxResults }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Knowledge query", response);
  }
  return (await response.json()) as KnowledgeQueryOut;
}

export interface OutboundEffectOut {
  id: string;
  tenant_id: string;
  quote_id: string;
  quote_revision_id: string;
  approval_id: string;
  revision: number;
  payload_hash: string;
  effect_hash: string;
  recipient_email: string;
  channel: string;
  idempotency_key: string;
  state: string;
  provider_name: string;
  provider_event_id: string | null;
  error_code: string | null;
  error_detail: string | null;
  initiated_by_user_id: string;
  reconciled_by_user_id: string | null;
  reconciliation_note: string | null;
  reconciled_at: string | null;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface OutboundEffectListOut {
  items: OutboundEffectOut[];
  total: number;
}

export async function fetchQuoteOutboundEffects(
  token: string,
  tenantId: string,
  quoteId: string,
): Promise<OutboundEffectListOut> {
  const response = await apiFetch("Outbound effects lookup", `${getApiBaseUrl()}/api/v1/quotes/${quoteId}/outbound-effects`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Outbound effects lookup", response);
  }
  return (await response.json()) as OutboundEffectListOut;
}

export async function sendApprovedQuote(
  token: string,
  tenantId: string,
  quoteId: string,
  payload: {
    recipient_email: string;
    expected_payload_hash: string;
    channel?: "email_mock" | "webhook";
  },
  idempotencyKey?: string,
): Promise<OutboundEffectOut> {
  const response = await apiFetch("Outbound dispatch", `${getApiBaseUrl()}/api/v1/quotes/${quoteId}/send`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
      ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Outbound dispatch", response);
  }
  return (await response.json()) as OutboundEffectOut;
}

export async function reconcileOutboundEffect(
  token: string,
  tenantId: string,
  effectId: string,
  payload: {
    outcome: "confirmed_sent" | "confirmed_not_sent";
    reason: string;
    expected_version: number;
    provider_event_id?: string;
  },
): Promise<OutboundEffectOut> {
  const response = await apiFetch("Outbound reconcile", `${getApiBaseUrl()}/api/v1/outbound-effects/${effectId}/reconcile`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Outbound reconcile", response);
  }
  return (await response.json()) as OutboundEffectOut;
}

export interface MailOAuthConnectionOut {
  id: string;
  tenant_id: string;
  provider: string;
  mailbox_address: string;
  account_binding: string;
  granted_scopes: string[];
  status: string;
  has_encrypted_token: boolean;
  last_synced_at: string | null;
  revoked_at: string | null;
  created_at: string;
  updated_at: string;
  version: number;
}

export interface TrackingEventOut {
  id: string;
  shipment_id: string;
  provider_name: string;
  provider_event_id: string;
  event_code: string;
  normalized_status: string;
  location_code: string | null;
  event_timezone: string;
  event_timestamp: string;
  ingested_at: string;
  observed_eta: string | null;
}

export interface ShipmentTrackingTimelineOut {
  shipment_id: string;
  external_ref: string;
  latest_event_at: string | null;
  last_as_of_at: string | null;
  observed_eta: string | null;
  suggested_status: string | null;
  is_stale: boolean;
  stale_threshold_hours: number;
  stale_reason: string | null;
  events: TrackingEventOut[];
  ingested_new_count: number;
  deduplicated_count: number;
}

export async function fetchMailConnections(
  token: string,
  tenantId: string,
): Promise<{ items: MailOAuthConnectionOut[]; total: number }> {
  const response = await apiFetch("Mail connections lookup", `${getApiBaseUrl()}/api/v1/mail-connections`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Mail connections lookup", response);
  }
  return (await response.json()) as { items: MailOAuthConnectionOut[]; total: number };
}

export async function startMailOAuth(
  token: string,
  tenantId: string,
  payload: {
    provider: "gmail" | "ms_graph";
    mailbox_address: string;
    account_binding: string;
    scopes: string[];
  },
): Promise<{ connection_id: string; state: string; authorization_url: string }> {
  const response = await apiFetch("OAuth start", `${getApiBaseUrl()}/api/v1/mail-connections/start`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("OAuth start", response);
  }
  return (await response.json()) as {
    connection_id: string;
    state: string;
    authorization_url: string;
  };
}

export async function completeMailOAuthCallback(
  token: string,
  tenantId: string,
  connectionId: string,
  payload: { state: string; code: string; account_binding: string },
): Promise<MailOAuthConnectionOut> {
  const response = await apiFetch("OAuth callback", 
    `${getApiBaseUrl()}/api/v1/mail-connections/${connectionId}/callback`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("OAuth callback", response);
  }
  return (await response.json()) as MailOAuthConnectionOut;
}

export async function syncMailConnection(
  token: string,
  tenantId: string,
  connectionId: string,
): Promise<{ fetched_count: number; ingested_count: number; deduplicated_count: number }> {
  const response = await apiFetch("Mailbox sync", 
    `${getApiBaseUrl()}/api/v1/mail-connections/${connectionId}/sync`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("Mailbox sync", response);
  }
  return (await response.json()) as {
    fetched_count: number;
    ingested_count: number;
    deduplicated_count: number;
  };
}

export async function revokeMailConnection(
  token: string,
  tenantId: string,
  connectionId: string,
  reason: string,
): Promise<MailOAuthConnectionOut> {
  const response = await apiFetch("Revoke", 
    `${getApiBaseUrl()}/api/v1/mail-connections/${connectionId}/revoke`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      body: JSON.stringify({ reason }),
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("Revoke", response);
  }
  return (await response.json()) as MailOAuthConnectionOut;
}

export async function syncShipmentTracking(
  token: string,
  tenantId: string,
  shipmentId: string,
): Promise<ShipmentTrackingTimelineOut> {
  const response = await apiFetch("Tracking sync", 
    `${getApiBaseUrl()}/api/v1/shipments/${shipmentId}/tracking/sync`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("Tracking sync", response);
  }
  return (await response.json()) as ShipmentTrackingTimelineOut;
}

export interface InvoiceLineVarianceOut {
  charge_code: string;
  quote_amount: string;
  invoice_amount: string;
  variance_amount: string;
  match_status:
    | "matched"
    | "overbilled"
    | "underbilled"
    | "unmatched_invoice_charge"
    | "missing_quote_charge";
}

export interface InvoiceReconciliationOut {
  id: string;
  tenant_id: string;
  quote_id: string;
  quote_revision_id: string;
  document_id: string | null;
  exception_id: string | null;
  invoice_number: string;
  vendor_name: string;
  quote_currency: string;
  invoice_currency: string;
  approved_quote_total: string;
  invoice_total: string;
  variance_amount: string;
  variance_percent: string | null;
  tolerance_amount: string;
  status: string;
  line_mappings: InvoiceLineVarianceOut[];
  payment_authorized: boolean;
  payment_action_permitted: boolean;
  created_by_user_id: string;
  reviewed_by_user_id: string | null;
  review_note: string | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
  version: number;
}

export async function fetchInvoiceReconciliations(
  token: string,
  tenantId: string,
): Promise<{ items: InvoiceReconciliationOut[]; total: number }> {
  const response = await apiFetch("Invoice reconciliation list", `${getApiBaseUrl()}/api/v1/finance/reconciliations`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Invoice reconciliation list", response);
  }
  return (await response.json()) as { items: InvoiceReconciliationOut[]; total: number };
}

export async function createInvoiceReconciliation(
  token: string,
  tenantId: string,
  payload: {
    quote_id: string;
    invoice_number: string;
    vendor_name: string;
    invoice_currency: string;
    invoice_total: string;
    tolerance_amount?: string;
    invoice_lines: Array<{ charge_code: string; description?: string; amount: string }>;
  },
): Promise<InvoiceReconciliationOut> {
  const response = await apiFetch("Reconciliation", `${getApiBaseUrl()}/api/v1/finance/reconciliations`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify(payload),
    cache: "no-store",
  }, RETRY_SAFE);
  if (!response.ok) {
    throw await toApiProblemError("Reconciliation", response);
  }
  return (await response.json()) as InvoiceReconciliationOut;
}

export async function acknowledgeInvoiceReconciliation(
  token: string,
  tenantId: string,
  reconciliationId: string,
  payload: { review_note: string; expected_version: number },
): Promise<InvoiceReconciliationOut> {
  const response = await apiFetch("Acknowledge", 
    `${getApiBaseUrl()}/api/v1/finance/reconciliations/${reconciliationId}/acknowledge`,
    {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
        "X-Tenant-ID": tenantId,
      },
      body: JSON.stringify(payload),
      cache: "no-store",
    },
  );
  if (!response.ok) {
    throw await toApiProblemError("Acknowledge", response);
  }
  return (await response.json()) as InvoiceReconciliationOut;
}

export async function fetchJobs(
  token: string,
  tenantId: string,
  stage: string,
  cursor: string | null,
): Promise<CursorPage<JobOut>> {
  const url = `${getApiBaseUrl()}/api/v1/jobs${jobListQuery(stage, cursor)}`;
  const response = await apiFetch("Job list", url, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Job list", response);
  }
  return (await response.json()) as CursorPage<JobOut>;
}

/** Replays a failed or out-of-attempts job; the server refuses any other stage. */
export async function retryJob(token: string, tenantId: string, jobId: string): Promise<JobOut> {
  const url = `${getApiBaseUrl()}/api/v1/jobs/${encodeURIComponent(jobId)}/retry`;
  const response = await apiFetch("Job retry", url, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw await toApiProblemError("Job retry", response);
  }
  return (await response.json()) as JobOut;
}
