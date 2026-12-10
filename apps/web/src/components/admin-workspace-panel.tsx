"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import {
  appendPage,
  assessQuota,
  describeAuditActor,
  memberRoleLabel,
  policyResultLabel,
} from "@/lib/admin-workspace";
import {
  fetchAuditEvents,
  fetchTenantMembers,
  type AuditEventOut,
  type CursorPage,
  type TenantMemberOut,
  type UsageSummaryOut,
} from "@/lib/api-client";
import { formatAuditTimestamp } from "@/lib/provenance";

interface AdminWorkspacePanelProps {
  token: string;
  tenantId: string;
  usage: UsageSummaryOut | null;
}

/** Cursor-paged list. `fetchPage` must be stable; a newer request always supersedes an older one. */
function usePagedList<T extends { id: string }>(
  fetchPage: (cursor: string | null) => Promise<CursorPage<T>>,
  fallbackError: string,
) {
  const [items, setItems] = useState<T[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);
  const statusRef = useRef<HTMLParagraphElement>(null);

  const load = useCallback(
    async (fromCursor: string | null) => {
      const seq = ++requestSeq.current;
      setLoading(true);
      setError(null);
      try {
        const page = await fetchPage(fromCursor);
        if (seq !== requestSeq.current) return;
        // The button disappears after the last page, so move keyboard focus somewhere meaningful.
        if (fromCursor !== null && page.next_cursor === null) statusRef.current?.focus();
        setItems((current) => (fromCursor === null ? page.items : appendPage(current, page.items)));
        setCursor(page.next_cursor);
      } catch (err) {
        if (seq !== requestSeq.current) return;
        setError(err instanceof Error ? err.message : fallbackError);
      } finally {
        if (seq === requestSeq.current) setLoading(false);
      }
    },
    [fetchPage, fallbackError],
  );

  useEffect(() => {
    void load(null);
    return () => {
      requestSeq.current += 1;
    };
  }, [load]);

  return { items, cursor, loading, error, load, statusRef };
}

interface ListControlsProps {
  noun: string;
  list: {
    items: readonly unknown[];
    cursor: string | null;
    loading: boolean;
    error: string | null;
    load: (cursor: string | null) => Promise<void>;
    statusRef: RefObject<HTMLParagraphElement | null>;
  };
}

function ListControls({ noun, list }: ListControlsProps) {
  const { items, cursor, loading, error, load, statusRef } = list;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
      <p ref={statusRef} tabIndex={-1} aria-live="polite" className="text-slate-600">
        {loading
          ? `Loading ${noun}...`
          : error
            ? `${items.length} ${noun} loaded; the list may be incomplete.`
            : `Showing ${items.length} ${noun}${cursor ? "; more available." : "."}`}
      </p>
      {cursor ? (
        <button
          type="button"
          disabled={loading}
          onClick={() => void load(cursor)}
          className="rounded border border-slate-300 px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Load more {noun}
        </button>
      ) : null}
      {error ? (
        <p role="alert" className="font-medium text-red-700">
          {error}
        </p>
      ) : null}
    </div>
  );
}

const TH = "px-2 py-1.5 font-medium";
const TD = "px-2 py-1.5";

export function AdminWorkspacePanel({ token, tenantId, usage }: AdminWorkspacePanelProps) {
  const fetchMembersPage = useCallback(
    (cursor: string | null) => fetchTenantMembers(token, tenantId, cursor),
    [token, tenantId],
  );
  const fetchAuditPage = useCallback(
    (cursor: string | null) => fetchAuditEvents(token, tenantId, cursor),
    [token, tenantId],
  );
  const members = usePagedList<TenantMemberOut>(fetchMembersPage, "Failed to load members");
  const audit = usePagedList<AuditEventOut>(fetchAuditPage, "Failed to load the audit trail");
  const quota = usage ? assessQuota(usage) : null;

  return (
    <>
      <section
        aria-labelledby="admin-members-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
      >
        <h2 id="admin-members-heading" className="text-base font-semibold text-slate-900">
          Workspace Members &amp; Roles
        </h2>
        {members.items.length > 0 ? (
          <div className="mt-3 overflow-x-auto" role="region" aria-label="Workspace members" tabIndex={0}>
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-300 text-slate-700">
                  <th scope="col" className={TH}>Name</th>
                  <th scope="col" className={TH}>Email</th>
                  <th scope="col" className={TH}>Role</th>
                  <th scope="col" className={TH}>Status</th>
                  <th scope="col" className={TH}>Member Since</th>
                </tr>
              </thead>
              <tbody>
                {members.items.map((member) => (
                  <tr key={member.id} className="border-b border-slate-100 last:border-b-0">
                    <td className={`${TD} font-medium text-slate-900`}>{member.display_name}</td>
                    <td className={TD}>{member.email}</td>
                    <td className={TD}>{memberRoleLabel(member.role)}</td>
                    <td className={TD}>{member.status}</td>
                    <td className={TD}>{formatAuditTimestamp(member.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        <ListControls noun="members" list={members} />
      </section>

      <section
        aria-labelledby="admin-limits-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
      >
        <h2 id="admin-limits-heading" className="text-base font-semibold text-slate-900">
          AI Usage Limit
        </h2>
        {usage && quota ? (
          <div className="mt-2 text-sm text-slate-700">
            <p>
              {usage.used_this_period} of {usage.monthly_ai_limit} AI operations used in{" "}
              {usage.period_ym} ({quota.percentUsed}%)
            </p>
            {quota.state === "exhausted" ? (
              <p className="mt-1 font-medium text-red-700">
                Limit reached: AI extraction is paused. Manual work continues.
              </p>
            ) : quota.state === "near_limit" ? (
              <p className="mt-1 font-medium text-amber-900">
                Close to the monthly limit. AI extraction pauses when it is reached.
              </p>
            ) : null}
          </div>
        ) : (
          <p className="mt-2 text-sm text-slate-600">Usage is not available.</p>
        )}
      </section>

      <section
        aria-labelledby="admin-audit-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="admin-audit-heading" className="text-base font-semibold text-slate-900">
            Audit Trail
          </h2>
          <button
            type="button"
            disabled={audit.loading}
            onClick={() => void audit.load(null)}
            className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            Refresh audit trail
          </button>
        </div>
        {audit.items.length > 0 ? (
          <div className="mt-3 overflow-x-auto" role="region" aria-label="Audit trail events" tabIndex={0}>
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-slate-300 text-slate-700">
                  <th scope="col" className={TH}>Time</th>
                  <th scope="col" className={TH}>Actor</th>
                  <th scope="col" className={TH}>Action</th>
                  <th scope="col" className={TH}>Resource</th>
                  <th scope="col" className={TH}>Result</th>
                  <th scope="col" className={TH}>Trace</th>
                </tr>
              </thead>
              <tbody>
                {audit.items.map((event) => (
                  <tr key={event.id} className="border-b border-slate-100 last:border-b-0">
                    <td className={`${TD} whitespace-nowrap`}>{formatAuditTimestamp(event.created_at)}</td>
                    <td className={TD}>
                      <span title={event.actor_id}>
                        {describeAuditActor(event.actor_kind, event.actor_id)}
                      </span>
                    </td>
                    <td className={`${TD} font-medium text-slate-900`}>{event.action}</td>
                    <td className={TD}>
                      <span title={event.resource_id}>
                        {event.resource_type} {event.resource_id.slice(0, 8)}
                      </span>
                    </td>
                    <td className={TD}>{policyResultLabel(event.policy_result)}</td>
                    <td className={`${TD} font-mono`}>
                      <span title={event.correlation_id}>{event.correlation_id.slice(0, 8)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        <ListControls noun="audit events" list={audit} />
      </section>
    </>
  );
}
