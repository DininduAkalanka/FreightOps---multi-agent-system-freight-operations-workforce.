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
