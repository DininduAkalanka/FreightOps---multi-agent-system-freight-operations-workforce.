/**
 * Exception assignment display rules (FR-18). Dependency-free for `node --test`.
 */

export interface Assignee {
  user_id: string;
  display_name: string;
  role: string;
}

/** A name when known, otherwise a short reference. Never guesses who or whether they left. */
export function memberDisplayName(userId: string, assignees: readonly Assignee[]): string {
  const found = assignees.find((member) => member.user_id === userId);
  return found ? found.display_name : `User ${userId.slice(0, 8)}`;
}
