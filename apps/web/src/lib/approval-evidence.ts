/**
 * Review-queue evidence checks (UX review queue: action type, creator, immutable revision,
 * evidence, approve/reject with reason, optimistic version).
 *
 * The server remains the authority: it re-checks the payload hash, version, expiry, distinct
 * reviewer and membership on every decision. These checks only stop the UI from offering
 * "Approve" until the reviewer is looking at exactly the revision the approval is bound to.
 * Dependency-free so it can be unit tested with `node --test`.
 */

export interface ApprovalRef {
  quote_revision_id: string;
  revision_num: number;
  payload_hash: string;
  decision: string;
  expires_at: string;
}

export interface QuoteRevisionRef {
  id: string;
  revision: number;
  payload_hash: string;
}

export interface EvidenceAssessment {
  /** True only for a pending approval whose loaded revision matches it exactly. */
  canApprove: boolean;
  /** Blocking problems shown to the reviewer; Approve stays disabled while any exist. */
  problems: string[];
  /** Non-blocking notices (the server makes the final expiry decision). */
  notices: string[];
}

const DECISION_LABELS: Record<string, string> = {
  pending: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
  expired: "Expired",
  superseded: "Superseded by a newer revision",
};

export function approvalDecisionLabel(decision: string): string {
  return Object.prototype.hasOwnProperty.call(DECISION_LABELS, decision)
    ? (DECISION_LABELS[decision] ?? "Unrecognized status")
    : "Unrecognized status";
}

/** Find the immutable quote revision an approval is bound to (by ID, never by position). */
export function findApprovalRevision<T extends QuoteRevisionRef>(
  revisions: readonly T[],
  approval: ApprovalRef,
): T | null {
  return revisions.find((rev) => rev.id === approval.quote_revision_id) ?? null;
}

export function assessApprovalEvidence(
  approval: ApprovalRef,
  revision: QuoteRevisionRef | null,
  nowMs: number = Date.now(),
): EvidenceAssessment {
  const problems: string[] = [];
  const notices: string[] = [];

  if (revision === null) {
    problems.push("The quote revision bound to this approval could not be loaded.");
  } else {
    if (revision.revision !== approval.revision_num) {
      problems.push(
        `Revision number mismatch: approval is for revision ${approval.revision_num}, loaded revision ${revision.revision}.`,
      );
    }
    if (revision.payload_hash !== approval.payload_hash) {
      problems.push(
        "Payload hash mismatch: the loaded quote content differs from the content submitted for approval.",
      );
    }
  }

  const expiresMs = Date.parse(approval.expires_at);
  if (Number.isNaN(expiresMs)) {
    problems.push("Approval expiry is missing or invalid.");
  } else if (expiresMs <= nowMs) {
    notices.push("This approval request appears to have expired; the server will reject a late decision.");
  }

  const pending = approval.decision === "pending";
  return { canApprove: pending && problems.length === 0, problems, notices };
}
