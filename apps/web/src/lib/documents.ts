/**
 * Document list labels and filters (UX documents, FR-05/FR-09).
 *
 * File names come from uploads and email attachments, so they are untrusted text: they are only
 * ever rendered as plain text. Unknown statuses are labelled as unrecognized, never as safe.
 * Dependency-free so it can be unit tested with `node --test`.
 */

export const DOCUMENT_SCAN_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "All scan results" },
  { value: "clean", label: "Clean" },
  { value: "blocked", label: "Blocked" },
  { value: "registered", label: "Upload not finished" },
];

const TYPE_LABELS: Record<string, string> = {
  commercial_invoice: "Commercial invoice",
  packing_list: "Packing list",
  bill_of_lading: "Bill of lading",
  air_waybill: "Air waybill",
  pod: "Proof of delivery",
  other: "Other",
  unknown: "Not yet identified",
};

const PROCESSING_LABELS: Record<string, string> = {
  registered: "Waiting for upload",
  ready_for_extraction: "Ready for extraction",
  blocked: "Blocked",
  deleted: "Deleted",
};

/** Roles the API permits to read documents. */
const DOCUMENT_ROLES: readonly string[] = ["coordinator", "pricing_officer", "reviewer", "manager"];

function ownLabel(labels: Record<string, string>, value: string, fallback: string): string {
  return Object.prototype.hasOwnProperty.call(labels, value) ? (labels[value] ?? fallback) : fallback;
}

/** Display gate only: the server enforces the same roles on every request. */
export function canViewDocuments(role: string): boolean {
  return DOCUMENT_ROLES.includes(role);
}

export function documentTypeLabel(docType: string): string {
  return ownLabel(TYPE_LABELS, docType, "Unrecognized type");
}

export function documentProcessingLabel(parseStatus: string): string {
  return ownLabel(PROCESSING_LABELS, parseStatus, "Unrecognized status");
}

const SCAN_REASON_PATTERN = /^[A-Z][A-Z0-9_]{0,63}$/;

export function documentScanLabel(scanState: string, scanReason: string | null): string {
  const option = DOCUMENT_SCAN_OPTIONS.find((o) => o.value !== "" && o.value === scanState);
  if (!option) return "Unrecognized scan result";
  return scanState === "blocked" && scanReason !== null && SCAN_REASON_PATTERN.test(scanReason)
    ? `${option.label} (${scanReason})`
    : option.label;
}

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "Unknown";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Allowlisted query string for `GET /api/v1/documents` (unknown filter values are dropped). */
export function documentListQuery(scanState: string, cursor: string | null): string {
  const params = new URLSearchParams();
  if (DOCUMENT_SCAN_OPTIONS.some((o) => o.value !== "" && o.value === scanState)) {
    params.set("scan_state", scanState);
  }
  if (cursor) params.set("cursor", cursor);
  const query = params.toString();
  return query === "" ? "" : `?${query}`;
}
