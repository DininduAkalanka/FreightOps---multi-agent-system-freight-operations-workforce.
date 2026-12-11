/**
 * Quote editor evidence (UX quote editor: rate version, inputs, line items, currency, totals,
 * expiry, missing fields, draft preview).
 *
 * `input_snapshot` is a free-form JSON object recorded with each immutable quote revision. Only
 * the allowlisted keys below are displayed, values are shown verbatim (never recalculated), and
 * anything that is not a short string or finite number is ignored. The server remains the
 * authority on expiry and status. Dependency-free so it can be unit tested with `node --test`.
 */

export interface QuoteInputRow {
  label: string;
  value: string;
}

export interface QuoteBlockedField {
  field: string;
  reason: string;
}

export type QuoteExpiryState = "valid" | "expired" | "unknown";

const MAX_VALUE_LENGTH = 160;
const MAX_BLOCKED_FIELDS = 20;

/** Display order and labels; keys match the snapshots written by the backend quotation module. */
export const QUOTE_INPUT_LABELS: ReadonlyArray<readonly [key: string, label: string]> = [
  ["mode", "Mode"],
  ["origin", "Origin"],
  ["origin_code", "Origin"],
  ["destination", "Destination"],
  ["destination_code", "Destination"],
  ["service", "Service"],
  ["effective_date", "Rate effective date"],
  ["rate_row_ref", "Rate row reference"],
  ["gross_kg", "Gross weight (kg)"],
  ["volume_cbm", "Volume (cbm)"],
  ["volumetric_divisor_cm3_per_kg", "Volumetric divisor (cm3/kg)"],
  ["volumetric_kg", "Volumetric weight (kg)"],
  ["chargeable_qty", "Chargeable quantity"],
  ["chargeable_unit", "Chargeable unit"],
  ["fx_rule_ref", "Currency rule"],
  ["fx_rule_version", "Currency rule version"],
  ["fx_multiplier", "FX multiplier"],
  ["tax_rate", "Tax rate"],
];

function displayValue(value: unknown): string | null {
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : null;
  if (typeof value !== "string") return null;
  const cleaned = value.replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
  if (cleaned === "") return null;
  return cleaned.length > MAX_VALUE_LENGTH ? `${cleaned.slice(0, MAX_VALUE_LENGTH)}…` : cleaned;
}

function ownValue(record: Record<string, unknown>, key: string): unknown {
  return Object.prototype.hasOwnProperty.call(record, key) ? record[key] : undefined;
}

export function describeQuoteInputs(snapshot: Record<string, unknown>): QuoteInputRow[] {
  const rows: QuoteInputRow[] = [];
  for (const [key, label] of QUOTE_INPUT_LABELS) {
    const value = displayValue(ownValue(snapshot, key));
    if (value !== null) rows.push({ label, value });
  }
  return rows;
}

/** Fields that stopped a firm price, as recorded by the server on a clarification revision. */
export function listBlockedFields(snapshot: Record<string, unknown>): QuoteBlockedField[] {
  const raw = ownValue(snapshot, "missing_or_blocked_fields");
  if (!Array.isArray(raw)) return [];
  const fields: QuoteBlockedField[] = [];
  for (const entry of raw as unknown[]) {
    if (fields.length >= MAX_BLOCKED_FIELDS) break;
    if (typeof entry !== "object" || entry === null) continue;
    const record = entry as Record<string, unknown>;
    const field = displayValue(ownValue(record, "field"));
    if (field === null) continue;
    fields.push({ field, reason: displayValue(ownValue(record, "reason")) ?? "unspecified" });
  }
  return fields;
}

/** Server explanation of why no firm price exists, when recorded. */
export function blockedDetail(snapshot: Record<string, unknown>): string | null {
  return displayValue(ownValue(snapshot, "blocked_detail"));
}

/** A clarification revision stores zero totals as placeholders; they must never read as a price. */
export function hasFirmPrice(revisionStatus: string): boolean {
  return revisionStatus !== "clarification";
}

export function quoteExpiryState(expiresAt: string, nowMs: number = Date.now()): QuoteExpiryState {
  const expiresMs = Date.parse(expiresAt);
  if (Number.isNaN(expiresMs)) return "unknown";
  return expiresMs <= nowMs ? "expired" : "valid";
}

/** Only an unsubmitted draft revision can be submitted (the server rejects every other status). */
export function canSubmitRevision(quoteStatus: string, revisionStatus: string): boolean {
  return quoteStatus === "draft" && revisionStatus === "draft";
}

/** Display gate only: the server enforces the same roles. Reviewers approve but never reprice. */
export function canRecalculateQuote(role: string): boolean {
  return ["coordinator", "pricing_officer", "manager"].includes(role);
}

/** What recalculating gives up, for quotes already sent to or through review. */
export function recalculationWarning(quoteStatus: string): string | null {
  if (quoteStatus === "pending_approval") {
    return "This quote is waiting for approval. Recalculating withdraws that request.";
  }
  if (quoteStatus === "approved") {
    return "This quote is approved. After recalculating, it cannot be exported until it is approved again.";
  }
  return null;
}
