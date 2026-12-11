/**
 * Admin workspace display rules (UX admin: member roles, limits, audit).
 *
 * Presentation helpers and input checks. Unknown server values are labelled as unrecognized instead of
 * being guessed. Dependency-free so it can be unit tested with `node --test`.
 */

const ROLE_LABELS: Record<string, string> = {
  tenant_admin: "Tenant administrator",
  manager: "Manager",
  coordinator: "Coordinator",
  pricing_officer: "Pricing officer",
  reviewer: "Reviewer",
};

const POLICY_RESULT_LABELS: Record<string, string> = {
  allowed: "Allowed",
  denied: "Denied",
  abstained: "Abstained",
  degraded: "Degraded",
  flagged: "Flagged",
  frozen: "Frozen",
};

/** Roles the API permits to read tenant members and the audit trail. */
const ADMIN_VIEW_ROLES: readonly string[] = ["tenant_admin", "manager"];

/** Share of the monthly AI limit at which the workspace warns. */
const QUOTA_WARNING_PERCENT = 80;

function ownLabel(labels: Record<string, string>, value: string): string {
  return Object.prototype.hasOwnProperty.call(labels, value)
    ? (labels[value] ?? "Unrecognized")
    : "Unrecognized";
}

export function memberRoleLabel(role: string): string {
  return ownLabel(ROLE_LABELS, role);
}

export function policyResultLabel(result: string): string {
  return ownLabel(POLICY_RESULT_LABELS, result);
}

/** Display gate only: the server enforces the same roles on every request. */
export function canViewAdminRecords(role: string): boolean {
  return ADMIN_VIEW_ROLES.includes(role);
}

/** Display gate only: the server also requires MFA and a recent sign-in. */
export function canChangeMemberRoles(role: string): boolean {
  return role === "tenant_admin";
}

export const MEMBER_ROLE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = Object.entries(
  ROLE_LABELS,
).map(([value, label]) => ({ value, label }));

/** Matches the server's maximum monthly AI limit. */
export const MAX_AI_LIMIT = 1_000_000;

/** A whole number within the server's range, or null. */
export function parseAiLimit(text: string): number | null {
  const trimmed = text.trim();
  if (!/^[0-9]{1,7}$/.test(trimmed)) return null;
  const limit = Number(trimmed);
  return limit <= MAX_AI_LIMIT ? limit : null;
}

/** Never labels a system or worker action as a person. */
export function describeAuditActor(actorKind: string, actorId: string): string {
  if (actorKind === "user") return `User ${actorId.slice(0, 8)}`;
  if (actorKind === "system") return `System (${actorId.slice(0, 40)})`;
  if (actorKind === "worker") return `Worker (${actorId.slice(0, 40)})`;
  return "Unrecognized actor";
}

export type QuotaState = "ok" | "near_limit" | "exhausted";

export interface QuotaUsage {
  monthly_ai_limit: number;
  used_this_period: number;
  quota_exceeded: boolean;
}

export interface QuotaAssessment {
  state: QuotaState;
  /** Whole percent of the limit used, capped at 100. A zero limit counts as fully used. */
  percentUsed: number;
}

export function assessQuota(usage: QuotaUsage): QuotaAssessment {
  const limit = usage.monthly_ai_limit;
  const percentUsed =
    limit <= 0 ? 100 : Math.min(100, Math.max(0, Math.floor((usage.used_this_period / limit) * 100)));
  if (usage.quota_exceeded || percentUsed >= 100) return { state: "exhausted", percentUsed: 100 };
  return { state: percentUsed >= QUOTA_WARNING_PERCENT ? "near_limit" : "ok", percentUsed };
}

/** Append a page while keeping loaded order and dropping rows already shown. */
export function appendPage<T extends { id: string }>(current: readonly T[], next: readonly T[]): T[] {
  const seen = new Set(current.map((row) => row.id));
  return [...current, ...next.filter((row) => !seen.has(row.id))];
}
