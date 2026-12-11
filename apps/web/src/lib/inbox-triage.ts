/**
 * Inbox triage labels and filters (UX inbox: received time, type, linked record, scan status,
 * review reason, status filter). The backend returns fixed reason codes; this module turns them
 * into plain-language text. Dependency-free so it can be unit tested with `node --test`.
 */

export type EmailReviewReason =
  | "scan_pending"
  | "attachment_blocked"
  | "unclassified"
  | "unknown_type"
  | "inquiry_review_required";

export interface InboxFilters {
  scanState: string;
  classification: string;
}

export const EMPTY_INBOX_FILTERS: InboxFilters = { scanState: "", classification: "" };

const REVIEW_REASON_LABELS: Record<EmailReviewReason, string> = {
  scan_pending: "Security scan not finished",
  attachment_blocked: "Attachment blocked by security scan",
  unclassified: "Not yet classified",
  unknown_type: "Unknown message type",
  inquiry_review_required: "Extracted inquiry needs human review",
};

export const SCAN_STATE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "All scan states" },
  { value: "clean", label: "Clean" },
  { value: "partial_blocked", label: "Partially blocked" },
  { value: "quarantined", label: "Quarantined (scan pending)" },
];

export const CLASSIFICATION_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "All types" },
  { value: "pending", label: "Not yet classified" },
  { value: "rfq", label: "RFQ" },
  { value: "booking_request", label: "Booking request" },
  { value: "documents_received", label: "Documents received" },
  { value: "tracking_inquiry", label: "Tracking inquiry" },
  { value: "schedule_change", label: "Schedule change" },
  { value: "complaint", label: "Complaint" },
  { value: "shipment_update", label: "Shipment update" },
  { value: "invoice", label: "Invoice" },
  { value: "other", label: "Other" },
  { value: "unknown", label: "Unknown" },
];

function labelFrom(options: ReadonlyArray<{ value: string; label: string }>, value: string) {
  return options.find((option) => option.value !== "" && option.value === value)?.label ?? null;
}

export function scanStateLabel(value: string): string {
  return labelFrom(SCAN_STATE_OPTIONS, value) ?? "Unrecognized scan state";
}

export function classificationLabel(value: string): string {
  return labelFrom(CLASSIFICATION_OPTIONS, value) ?? "Unrecognized type";
}

/** Plain-language review reasons; unknown future codes still flag the row for attention. */
export function describeReviewReasons(codes: readonly string[]): string[] {
  return codes.map((code) =>
    Object.prototype.hasOwnProperty.call(REVIEW_REASON_LABELS, code)
      ? REVIEW_REASON_LABELS[code as EmailReviewReason]
      : "Needs review (unrecognized reason)",
  );
}

/** Build the allowlisted query string for `GET /api/v1/emails` (unknown values are dropped). */
export function inboxFilterQuery(filters: InboxFilters, cursor: string | null = null): string {
  const params = new URLSearchParams();
  if (labelFrom(SCAN_STATE_OPTIONS, filters.scanState)) {
    params.set("scan_state", filters.scanState);
  }
  if (labelFrom(CLASSIFICATION_OPTIONS, filters.classification)) {
    params.set("classification", filters.classification);
  }
  if (cursor) {
    params.set("cursor", cursor);
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}

export function hasActiveInboxFilters(filters: InboxFilters): boolean {
  return inboxFilterQuery(filters) !== "";
}

/** Append a page without repeating rows already shown; the newer copy of a row wins. */
export function mergeInboxPage<T extends { id: string }>(
  current: readonly T[],
  next: readonly T[],
): T[] {
  const merged = new Map(current.map((row) => [row.id, row]));
  for (const row of next) merged.set(row.id, row);
  return [...merged.values()];
}
