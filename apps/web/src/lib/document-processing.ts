/**
 * Document processing rules (FR-09, FR-10): which documents can be processed or compared, and how
 * extracted values are shown. The server enforces every rule again.
 * Dependency-free so it can be unit tested with `node --test`.
 */

/** Roles the API permits to extract, link and compare documents. */
const PROCESS_ROLES: readonly string[] = ["coordinator", "reviewer", "manager"];

const MIN_TEXT_LENGTH = 5;
const MAX_TEXT_LENGTH = 200_000;
export const MIN_COMPARE = 2;
export const MAX_COMPARE = 10;

export const DOCUMENT_TYPE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "", label: "Detect from the text" },
  { value: "commercial_invoice", label: "Commercial invoice" },
  { value: "packing_list", label: "Packing list" },
  { value: "bill_of_lading", label: "Bill of lading" },
  { value: "air_waybill", label: "Air waybill" },
  { value: "pod", label: "Proof of delivery" },
  { value: "other", label: "Other" },
];

interface DocumentState {
  scan_state: string;
  parse_status: string;
  doc_type: string;
}

interface ExtractedValues {
  external_ref: string | null;
  origin_code: string | null;
  destination_code: string | null;
  gross_weight: string | null;
  net_weight: string | null;
  weight_unit: string | null;
  package_count: number | null;
  currency: string | null;
  total_amount: string | null;
}

/** Display gate only: the server enforces the same roles on every request. */
export function canProcessDocuments(role: string): boolean {
  return PROCESS_ROLES.includes(role);
}

export function isProcessable(doc: DocumentState): boolean {
  return doc.scan_state === "clean" && doc.parse_status === "ready_for_extraction";
}

/** Extraction identifies the type, so an unidentified document has no values to compare yet. */
export function isComparable(doc: DocumentState): boolean {
  return isProcessable(doc) && doc.doc_type !== "unknown";
}

/** Returns the problem to show, or null when the text can be submitted. */
export function checkDocumentText(text: string): string | null {
  if (text.trim().length < MIN_TEXT_LENGTH) {
    return `Enter the document text (at least ${MIN_TEXT_LENGTH} characters).`;
  }
  if (text.length > MAX_TEXT_LENGTH) return "The text is too long (maximum 200,000 characters).";
  return null;
}

const NOT_FOUND = "Not found";

/** Every field is listed, so a value that was not found is visible rather than silently missing. */
export function extractedFields(
  extraction: ExtractedValues,
): Array<{ label: string; value: string }> {
  const weight = (amount: string | null) =>
    amount === null ? NOT_FOUND : `${amount} ${extraction.weight_unit ?? "(unit unknown)"}`;
  return [
    { label: "Shipment reference", value: extraction.external_ref ?? NOT_FOUND },
    { label: "Origin", value: extraction.origin_code ?? NOT_FOUND },
    { label: "Destination", value: extraction.destination_code ?? NOT_FOUND },
    { label: "Gross weight", value: weight(extraction.gross_weight) },
    { label: "Net weight", value: weight(extraction.net_weight) },
    {
      label: "Package count",
      value: extraction.package_count === null ? NOT_FOUND : String(extraction.package_count),
    },
    {
      label: "Total",
      value:
        extraction.total_amount === null
          ? NOT_FOUND
          : `${extraction.currency ?? "(currency unknown)"} ${extraction.total_amount}`,
    },
  ];
}

export function matchStatusLabel(status: string): string {
  if (status === "matched") return "The document is linked to a shipment.";
  if (status === "review_required") {
    return "The shipment match needs review under Shipments & Exceptions.";
  }
  if (status === "unmatched") return "No matching shipment was found.";
  return "Unrecognized shipment match result.";
}

/** Adds or removes a document, keeping the selection within the API's comparison limit. */
export function toggleSelection(selected: readonly string[], id: string): string[] {
  if (selected.includes(id)) return selected.filter((entry) => entry !== id);
  return selected.length >= MAX_COMPARE ? [...selected] : [...selected, id];
}

function count(total: number, one: string, many: string): string {
  return `${total} ${total === 1 ? one : many}`;
}

export function comparisonSummary(result: {
  matched_fields: readonly unknown[];
  mismatches: readonly unknown[];
  exceptions_opened: readonly unknown[];
  exceptions_already_recorded: readonly unknown[];
}): string {
  const matched = result.matched_fields.length;
  const mismatched = result.mismatches.length;
  if (matched === 0 && mismatched === 0) {
    return "These documents have no values in common to compare.";
  }
  if (mismatched === 0) return `No mismatches in ${count(matched, "field", "fields")}.`;
  const parts = [`${count(mismatched, "mismatch", "mismatches")} found`];
  const opened = result.exceptions_opened.length;
  const recorded = result.exceptions_already_recorded.length;
  if (opened > 0) parts.push(`${count(opened, "new exception", "new exceptions")} opened`);
  if (recorded > 0) parts.push(`${recorded} already recorded`);
  return `${parts.join("; ")}.`;
}
