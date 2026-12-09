/**
 * Human vs AI provenance labels for immutable inquiry revisions.
 *
 * The backend records why each revision exists (`source_kind`) and who created or confirmed it.
 * Reviewers must be able to tell AI-proposed values from human-entered ones before confirming.
 * Dependency-free so it can be unit tested directly with `node --test`.
 */

export type RevisionActor = "ai" | "human" | "unknown";

export interface RevisionProvenance {
  actor: RevisionActor;
  label: string;
  description: string;
}

const KNOWN_SOURCES: Record<string, RevisionProvenance> = {
  ai_extracted: {
    actor: "ai",
    label: "AI-proposed",
    description:
      "Values proposed by AI extraction from the cited source text. Not trusted until a person reviews and confirms them.",
  },
  human_corrected: {
    actor: "human",
    label: "Human-corrected",
    description: "Values edited by a signed-in user with a recorded correction reason.",
  },
  manual_fallback: {
    actor: "human",
    label: "Manual entry (no AI values)",
    description:
      "No AI values were accepted: AI extraction was disabled, failed verification, or the inquiry was created by hand.",
  },
};

const SOURCE_KIND_PATTERN = /^[a-z][a-z0-9_]{0,31}$/;

export function describeRevisionSource(sourceKind: string): RevisionProvenance {
  const known = Object.prototype.hasOwnProperty.call(KNOWN_SOURCES, sourceKind)
    ? KNOWN_SOURCES[sourceKind]
    : undefined;
  if (known) return known;
  const safeKind = SOURCE_KIND_PATTERN.test(sourceKind) ? sourceKind : "invalid";
  return {
    actor: "unknown",
    label: `Unrecognized source (${safeKind})`,
    description: "Provenance could not be determined. Treat these values as unverified.",
  };
}

/** Stable, timezone-explicit timestamp for audit display (avoids locale-dependent output). */
export function formatAuditTimestamp(iso: string | null): string {
  if (iso === null) return "unknown time";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "unknown time";
  return `${date.toISOString().slice(0, 16).replace("T", " ")} UTC`;
}

/** Short display reference to a user ID; render the full ID in the element title for audit. */
export function shortUserRef(userId: string | null): string {
  if (userId === null || userId.trim() === "") return "system";
  return `user ${userId.slice(0, 8)}`;
}
