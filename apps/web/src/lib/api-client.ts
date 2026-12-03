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
