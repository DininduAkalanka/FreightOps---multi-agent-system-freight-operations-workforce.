/**
 * Workspace invitation codes (FR-03).
 *
 * The workspace sends no email, so an administrator shares the code themselves. A code is not a
 * secret: the server accepts it only from the person signed in with the invited, verified email.
 * Dependency-free so it can be unit tested with `node --test`.
 */

const UUID = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}";
const CODE_PATTERN = new RegExp(`^(${UUID})\\.(${UUID})$`, "i");

export function formatInvitationCode(tenantId: string, invitationId: string): string {
  return `${tenantId}.${invitationId}`;
}

export function parseInvitationCode(
  text: string,
): { tenantId: string; invitationId: string } | null {
  const match = CODE_PATTERN.exec(text.trim());
  const tenantId = match?.[1];
  const invitationId = match?.[2];
  return tenantId && invitationId ? { tenantId, invitationId } : null;
}

/** Catches typing mistakes only; the server validates the address. */
export function looksLikeEmail(text: string): boolean {
  const parts = text.trim().split("@");
  const [local, domain] = parts;
  return (
    parts.length === 2 &&
    Boolean(local) &&
    domain !== undefined &&
    domain.includes(".") &&
    !/\s/.test(text.trim()) &&
    text.trim().length <= 320
  );
}

const STATUS_LABELS: Record<string, string> = {
  pending: "Waiting for acceptance",
  accepted: "Accepted",
  expired: "Expired",
  revoked: "Cancelled",
};

export function invitationStatusLabel(status: string): string {
  return Object.prototype.hasOwnProperty.call(STATUS_LABELS, status)
    ? (STATUS_LABELS[status] ?? "Unrecognized status")
    : "Unrecognized status";
}
