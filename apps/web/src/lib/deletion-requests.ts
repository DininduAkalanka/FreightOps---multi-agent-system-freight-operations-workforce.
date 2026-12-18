/**
 * Privacy deletion requests (FR-21): form checks and run rules for the admin screen.
 *
 * Catches typing mistakes before a request is sent; the server stays the authority on the
 * subject, the legal hold and the admin's recent sign-in. Dependency-free for `node --test`.
 */

export const DELETION_SUBJECT_TYPES = ["customer", "email", "document"] as const;
export type DeletionSubjectType = (typeof DELETION_SUBJECT_TYPES)[number];

export interface DeletionRequestForm {
  subjectType: string;
  subjectId: string;
  legalBasis: string;
  legalHold: boolean;
  holdReason: string;
}

export interface DeletionRequestPayload {
  subject_type: DeletionSubjectType;
  subject_id: string;
  legal_basis: string;
  legal_hold: boolean;
  hold_reason: string | null;
}

export type DeletionFormErrors = Partial<Record<keyof DeletionRequestForm, string>>;

const UUID_PATTERN = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

function isSubjectType(value: string): value is DeletionSubjectType {
  return (DELETION_SUBJECT_TYPES as readonly string[]).includes(value);
}

export function buildDeletionRequest(
  form: DeletionRequestForm,
): { payload: DeletionRequestPayload; errors?: undefined } | { payload?: undefined; errors: DeletionFormErrors } {
  const errors: DeletionFormErrors = {};
  const subjectId = form.subjectId.trim().toLowerCase();
  const legalBasis = form.legalBasis.trim();
  const holdReason = form.holdReason.trim();

  if (!isSubjectType(form.subjectType)) {
    errors.subjectType = "Choose a customer, an email or a document.";
  }
  if (!UUID_PATTERN.test(subjectId)) {
    errors.subjectId = "Paste the record's ID (36 characters, like 1a2b3c4d-...).";
  }
  if (legalBasis.length < 3 || legalBasis.length > 128) {
    errors.legalBasis = "Give the legal basis in 3 to 128 characters.";
  }
  if (form.legalHold && (holdReason === "" || holdReason.length > 500)) {
    errors.holdReason = "Say why the hold applies, in up to 500 characters.";
  }
  if (Object.keys(errors).length > 0 || !isSubjectType(form.subjectType)) {
    return { errors };
  }
  return {
    payload: {
      subject_type: form.subjectType,
      subject_id: subjectId,
      legal_basis: legalBasis,
      legal_hold: form.legalHold,
      hold_reason: form.legalHold ? holdReason : null,
    },
  };
}

/** Only a pending request without a legal hold can be run; the server checks again. */
export function canRunDeletion(request: { status: string; legal_hold: boolean }): boolean {
  return request.status === "pending" && !request.legal_hold;
}

const STATUS_LABELS: Record<string, string> = {
  pending: "Waiting to run",
  blocked_legal_hold: "Blocked by legal hold",
  executed: "Deleted",
};

export function deletionStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status;
}
