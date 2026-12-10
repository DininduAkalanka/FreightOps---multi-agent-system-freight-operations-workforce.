/**
 * Cursor paging rules shared by the workspace lists.
 *
 * Cursors are opaque, signed by the server and bound to tenant, route and filters; the browser
 * only passes them back. Dependency-free so it can be unit tested with `node --test`.
 */

export const DEFAULT_PAGE_SIZE = 25;
/** Server maximum (`MAX_PAGE_LIMIT`). */
export const MAX_PAGE_SIZE = 100;

export interface PageRequest {
  cursor?: string | null;
  limit?: number;
}

/** Query string for a list request; empty for the default first page. */
export function pageQuery(page: PageRequest): string {
  const params = new URLSearchParams();
  if (page.cursor) params.set("cursor", page.cursor);
  if (page.limit !== undefined && page.limit !== DEFAULT_PAGE_SIZE) {
    params.set("limit", String(page.limit));
  }
  const query = params.toString();
  return query === "" ? "" : `?${query}`;
}

/** Page size that keeps already loaded rows visible after a refresh, within the server maximum. */
export function refreshLimit(loadedCount: number): number {
  return Math.min(MAX_PAGE_SIZE, Math.max(DEFAULT_PAGE_SIZE, loadedCount));
}
