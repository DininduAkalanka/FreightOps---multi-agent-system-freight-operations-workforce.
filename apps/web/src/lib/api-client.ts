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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/system/capabilities`, {
    method: "GET",
    headers: { Accept: "application/json" },
    cache: "no-store",
    signal,
  });
  if (!response.ok) {
    throw new Error(`Backend capability probe failed (${response.status})`);
  }
  return (await response.json()) as SystemCapabilities;
}

export async function issueMockToken(input: {
  subject: string;
  email: string;
  display_name: string;
  mfa_verified?: boolean;
}): Promise<{ access_token: string; mock: boolean; warning: string }> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/auth/mock-token`, {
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
    throw new Error(`Mock token issuance failed (${response.status})`);
  }
  return (await response.json()) as {
    access_token: string;
    mock: boolean;
    warning: string;
  };
}

export async function fetchMe(token: string): Promise<MeResponse> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/me`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Session check failed (${response.status})`);
  }
  return (await response.json()) as MeResponse;
}

export async function fetchInboundAliases(
  token: string,
  tenantId: string,
): Promise<CursorPage<InboundAliasOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/inbound-aliases`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Inbound alias lookup failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<InboundAliasOut>;
}

export async function fetchInboxEmails(
  token: string,
  tenantId: string,
): Promise<CursorPage<EmailSummaryOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/emails`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Inbox lookup failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<EmailSummaryOut>;
}

export async function fetchEmailDetail(
  token: string,
  tenantId: string,
  emailId: string,
): Promise<EmailDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/emails/${emailId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Email detail lookup failed (${response.status})`);
  }
  return (await response.json()) as EmailDetailOut;
}

export async function triggerEmailExtraction(
  token: string,
  tenantId: string,
  emailId: string,
): Promise<InquiryDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/emails/${emailId}/extract`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Email extraction failed (${response.status})`);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function fetchInquiries(
  token: string,
  tenantId: string,
): Promise<CursorPage<InquirySummaryOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/inquiries`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Inquiry list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<InquirySummaryOut>;
}

export async function fetchInquiryDetail(
  token: string,
  tenantId: string,
  inquiryId: string,
): Promise<InquiryDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Inquiry detail failed (${response.status})`);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function correctInquiry(
  token: string,
  tenantId: string,
  inquiryId: string,
  payload: InquiryCorrectionIn,
): Promise<InquiryDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}`, {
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
    throw new Error(`Inquiry correction failed (${response.status})`);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function confirmInquiry(
  token: string,
  tenantId: string,
  inquiryId: string,
  payload: InquiryConfirmIn,
): Promise<InquiryDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/inquiries/${inquiryId}/confirm`, {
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
    throw new Error(`Inquiry confirmation failed (${response.status})`);
  }
  return (await response.json()) as InquiryDetailOut;
}

export async function fetchRateVersions(
  token: string,
  tenantId: string,
): Promise<CursorPage<RateVersionSummaryOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/rate-versions`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Rate version list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<RateVersionSummaryOut>;
}

export async function importRateCsv(
  token: string,
  tenantId: string,
  name: string,
  csvContent: string,
): Promise<RateVersionOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/rate-imports`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({ name, csv_content: csvContent }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Rate CSV import failed (${response.status})`);
  }
  return (await response.json()) as RateVersionOut;
}

export async function publishRateVersion(
  token: string,
  tenantId: string,
  rateVersionId: string,
  expectedVersion: number,
): Promise<RateVersionOut> {
  const response = await fetch(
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
    throw new Error(`Rate version publish failed (${response.status})`);
  }
  return (await response.json()) as RateVersionOut;
}

export async function fetchQuotes(
  token: string,
  tenantId: string,
): Promise<CursorPage<QuoteSummaryOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Quote list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<QuoteSummaryOut>;
}

export async function fetchQuoteDetail(
  token: string,
  tenantId: string,
  quoteId: string,
): Promise<QuoteDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes/${quoteId}`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Quote detail failed (${response.status})`);
  }
  return (await response.json()) as QuoteDetailOut;
}

export async function createQuote(
  token: string,
  tenantId: string,
  payload: QuoteCreateIn,
): Promise<QuoteDetailOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes`, {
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
    throw new Error(`Quote creation failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes/${quoteId}/submit`, {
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
    throw new Error(`Quote submit failed (${response.status})`);
  }
  return (await response.json()) as ApprovalOut;
}

export async function fetchApprovals(
  token: string,
  tenantId: string,
): Promise<CursorPage<ApprovalOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/approvals`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Approval queue failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/approvals/${approvalId}/decision`, {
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
    throw new Error(`Approval decision failed (${response.status})`);
  }
  return (await response.json()) as ApprovalOut;
}

export async function exportApprovedQuote(
  token: string,
  tenantId: string,
  quoteId: string,
): Promise<QuoteExportOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes/${quoteId}/export`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Quote export failed (${response.status})`);
  }
  return (await response.json()) as QuoteExportOut;
}

export async function fetchCustomers(
  token: string,
  tenantId: string,
): Promise<CursorPage<CustomerOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/customers`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Customer list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<CustomerOut>;
}

export async function createCustomer(
  token: string,
  tenantId: string,
  payload: { name: string; external_ref: string; contact_email: string },
): Promise<CustomerOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/customers`, {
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
    throw new Error(`Customer creation failed (${response.status})`);
  }
  return (await response.json()) as CustomerOut;
}

export async function fetchShipments(
  token: string,
  tenantId: string,
): Promise<CursorPage<ShipmentOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/shipments`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Shipment list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<ShipmentOut>;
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/shipments`, {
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
    throw new Error(`Shipment creation failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/shipments/${shipmentId}`, {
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
    throw new Error(`Shipment update failed (${response.status})`);
  }
  return (await response.json()) as ShipmentOut;
}

export async function fetchExceptions(
  token: string,
  tenantId: string,
): Promise<CursorPage<ExceptionOut>> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/exceptions`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Exception list failed (${response.status})`);
  }
  return (await response.json()) as CursorPage<ExceptionOut>;
}

export async function resolveException(
  token: string,
  tenantId: string,
  exceptionId: string,
  resolutionReason: string,
  expectedVersion: number,
): Promise<ExceptionOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/exceptions/${exceptionId}/resolve`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    body: JSON.stringify({
      resolution_reason: resolutionReason,
      expected_version: expectedVersion,
    }),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Exception resolve failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/exceptions/${exceptionId}/reopen`, {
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
    throw new Error(`Exception reopen failed (${response.status})`);
  }
  return (await response.json()) as ExceptionOut;
}

export async function fetchUsageSummary(
  token: string,
  tenantId: string,
): Promise<UsageSummaryOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/usage`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Usage lookup failed (${response.status})`);
  }
  return (await response.json()) as UsageSummaryOut;
}

export async function fetchDashboardMetrics(
  token: string,
  tenantId: string,
): Promise<DashboardMetricsOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/metrics`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Metrics lookup failed (${response.status})`);
  }
  return (await response.json()) as DashboardMetricsOut;
}

export async function fetchPrivacyExports(
  token: string,
  tenantId: string,
): Promise<PrivacyExportOut[]> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/exports`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Privacy export lookup failed (${response.status})`);
  }
  return (await response.json()) as PrivacyExportOut[];
}

export async function createPrivacyExport(
  token: string,
  tenantId: string,
): Promise<PrivacyExportOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/exports`, {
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
    throw new Error(`Privacy export failed (${response.status})`);
  }
  return (await response.json()) as PrivacyExportOut;
}

export async function fetchDeletionRequests(
  token: string,
  tenantId: string,
): Promise<DeletionRequestOut[]> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/deletion-requests`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Deletion request list failed (${response.status})`);
  }
  return (await response.json()) as DeletionRequestOut[];
}

export async function triggerTombstoneReconcile(
  token: string,
  tenantId: string,
): Promise<{ tombstones_checked: number; records_rescrubbed: number }> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/privacy/restore-reconcile`, {
    method: "POST",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Tombstone reconcile failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/knowledge/documents`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Knowledge documents lookup failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/knowledge/documents`, {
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
    const errText = await response.text();
    throw new Error(`Create SOP failed (${response.status}): ${errText}`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/knowledge/documents/${documentId}/approve`, {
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
    const errText = await response.text();
    throw new Error(`Approve SOP failed (${response.status}): ${errText}`);
  }
  return (await response.json()) as KnowledgeDocumentOut;
}

export async function revokeKnowledgeDocument(
  token: string,
  tenantId: string,
  documentId: string,
  reason: string,
): Promise<KnowledgeDocumentOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/knowledge/documents/${documentId}/revoke`, {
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
    const errText = await response.text();
    throw new Error(`Revoke SOP failed (${response.status}): ${errText}`);
  }
  return (await response.json()) as KnowledgeDocumentOut;
}

export async function queryKnowledgeRag(
  token: string,
  tenantId: string,
  query: string,
  maxResults = 3,
): Promise<KnowledgeQueryOut> {
  const response = await fetch(`${getApiBaseUrl()}/api/v1/knowledge/query`, {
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
    const errText = await response.text();
    throw new Error(`Knowledge query failed (${response.status}): ${errText}`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes/${quoteId}/outbound-effects`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Outbound effects lookup failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/quotes/${quoteId}/send`, {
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
    const errText = await response.text();
    throw new Error(`Outbound dispatch failed (${response.status}): ${errText}`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/outbound-effects/${effectId}/reconcile`, {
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
    const errText = await response.text();
    throw new Error(`Outbound reconcile failed (${response.status}): ${errText}`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/mail-connections`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Mail connections lookup failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/mail-connections/start`, {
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
    throw new Error(`OAuth start failed (${response.status})`);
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
  const response = await fetch(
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
    throw new Error(`OAuth callback failed (${response.status})`);
  }
  return (await response.json()) as MailOAuthConnectionOut;
}

export async function syncMailConnection(
  token: string,
  tenantId: string,
  connectionId: string,
): Promise<{ fetched_count: number; ingested_count: number; deduplicated_count: number }> {
  const response = await fetch(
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
    throw new Error(`Mailbox sync failed (${response.status})`);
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
  const response = await fetch(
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
    throw new Error(`Revoke failed (${response.status})`);
  }
  return (await response.json()) as MailOAuthConnectionOut;
}

export async function syncShipmentTracking(
  token: string,
  tenantId: string,
  shipmentId: string,
): Promise<ShipmentTrackingTimelineOut> {
  const response = await fetch(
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
    throw new Error(`Tracking sync failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/finance/reconciliations`, {
    method: "GET",
    headers: {
      Accept: "application/json",
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(`Invoice reconciliation list failed (${response.status})`);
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
  const response = await fetch(`${getApiBaseUrl()}/api/v1/finance/reconciliations`, {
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
    const errText = await response.text();
    throw new Error(`Reconciliation failed (${response.status}): ${errText}`);
  }
  return (await response.json()) as InvoiceReconciliationOut;
}

export async function acknowledgeInvoiceReconciliation(
  token: string,
  tenantId: string,
  reconciliationId: string,
  payload: { review_note: string; expected_version: number },
): Promise<InvoiceReconciliationOut> {
  const response = await fetch(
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
    const errText = await response.text();
    throw new Error(`Acknowledge failed (${response.status}): ${errText}`);
  }
  return (await response.json()) as InvoiceReconciliationOut;
}
