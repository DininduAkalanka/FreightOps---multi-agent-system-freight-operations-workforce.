/**
 * Document mismatch evidence and resolution rules (UC-03, FR-10, FR-18).
 *
 * Exception evidence is free-form JSON, so it is validated before display: anything that does not
 * have the exact mismatch shape falls back to the plain exception view. The server re-checks every
 * resolution against its own stored evidence. Dependency-free so it can be tested with `node --test`.
 */

export interface MismatchValue {
  documentId: string;
  value: string;
}

export interface Mismatch {
  fieldLabel: string;
  /** How the values were compared, so staff know what "different" means. */
  comparisonNote: string;
  values: MismatchValue[];
}

export interface HistoryEntry {
  action: string;
  actorId: string | null;
  at: string | null;
  reason: string | null;
  decision: string | null;
  /** Who the exception was assigned to, for assignment entries. */
  assignedToId: string | null;
}

/** Radio value for "the documents cannot be compared"; never a valid document ID. */
export const NOT_COMPARABLE = "not_comparable";

const UUID_PATTERN = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const MAX_DOCUMENTS = 10;
const MAX_TEXT = 500;

const WEIGHT_NOTE =
  "Weights were converted to kilograms before comparing. Gross weight is never compared with net weight.";
const EXACT_NOTE = "Values must match exactly.";

const FIELDS: Record<string, { label: string; note: string }> = {
  gross_weight: { label: "Gross weight", note: WEIGHT_NOTE },
  net_weight: { label: "Net weight", note: WEIGHT_NOTE },
  package_count: { label: "Package count", note: EXACT_NOTE },
  origin_code: { label: "Origin", note: EXACT_NOTE },
  destination_code: { label: "Destination", note: EXACT_NOTE },
};

export function mismatchFieldLabel(fieldName: string): string {
  return Object.prototype.hasOwnProperty.call(FIELDS, fieldName)
    ? (FIELDS[fieldName]?.label ?? "Unrecognized field")
    : "Unrecognized field";
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function own(record: Record<string, unknown>, key: string): unknown {
  return Object.prototype.hasOwnProperty.call(record, key) ? record[key] : undefined;
}

function text(value: unknown): string | null {
  if (typeof value !== "string" || value.trim() === "") return null;
  return value.length > MAX_TEXT ? `${value.slice(0, MAX_TEXT)}…` : value;
}

export function parseMismatch(exception: {
  kind: string;
  evidence_json: Record<string, unknown>;
}): Mismatch | null {
  if (exception.kind !== "document_mismatch" || !isRecord(exception.evidence_json)) return null;
  const fieldName = own(exception.evidence_json, "field_name");
  const rawValues = own(exception.evidence_json, "values");
  if (typeof fieldName !== "string" || !isRecord(rawValues)) return null;
  const field = Object.prototype.hasOwnProperty.call(FIELDS, fieldName) ? FIELDS[fieldName] : null;
  if (!field) return null;
  const values: MismatchValue[] = [];
  for (const [documentId, raw] of Object.entries(rawValues)) {
    const value = text(raw);
    if (!UUID_PATTERN.test(documentId) || value === null) return null;
    values.push({ documentId, value });
  }
  if (values.length < 2 || values.length > MAX_DOCUMENTS) return null;
  return { fieldLabel: field.label, comparisonNote: field.note, values };
}

/** Resolution payload for a choice, or null when the choice is not one of the offered options. */
export function buildMismatchResolution(
  mismatch: Mismatch,
  choice: string,
): Record<string, string> | null {
  if (choice === NOT_COMPARABLE) return { decision: "not_comparable" };
  return mismatch.values.some((entry) => entry.documentId === choice)
    ? { decision: "confirm_value", document_id: choice }
    : null;
}

const ACTION_LABELS: Record<string, string> = {
  opened: "Opened",
  assigned: "Assigned",
  resolved: "Resolved",
  reopened: "Reopened",
};

function describeDecision(evidence: unknown): string | null {
  if (!isRecord(evidence)) return null;
  const decision = own(evidence, "decision");
  if (decision === "not_comparable") return "Marked as not comparable";
  if (decision === "confirm_value") {
    const value = text(own(evidence, "value"));
    return value === null ? null : `Confirmed value: ${value}`;
  }
  return null;
}

/** Append-only history, oldest first; malformed entries are skipped rather than guessed. */
export function describeHistory(history: ReadonlyArray<Record<string, unknown>>): HistoryEntry[] {
  const entries: HistoryEntry[] = [];
  for (const raw of history as readonly unknown[]) {
    if (!isRecord(raw)) continue;
    const action = own(raw, "action");
    if (typeof action !== "string") continue;
    const actor = own(raw, "actor_id");
    const assignedTo = own(raw, "assigned_to");
    entries.push({
      action: Object.prototype.hasOwnProperty.call(ACTION_LABELS, action)
        ? (ACTION_LABELS[action] ?? "Unrecognized change")
        : "Unrecognized change",
      actorId: typeof actor === "string" && UUID_PATTERN.test(actor) ? actor : null,
      at: text(own(raw, "at")),
      reason: text(own(raw, "reason")),
      decision: describeDecision(own(raw, "evidence")),
      assignedToId:
        typeof assignedTo === "string" && UUID_PATTERN.test(assignedTo) ? assignedTo : null,
    });
  }
  return entries;
}
