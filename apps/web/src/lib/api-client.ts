export interface SystemCapabilities {
  product: string;
  version: string;
  environment: string;
  phase: string;
  adapters: {
    oidc: string;
    model_gateway: string;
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
