"use client";

import { useCallback, useRef, useState, type FormEvent } from "react";
import { ListControls, usePagedList } from "@/components/paged-list";
import { MEMBER_ROLE_OPTIONS, memberRoleLabel } from "@/lib/admin-workspace";
import {
  cancelInvitation,
  createInvitation,
  fetchInvitations,
  type InvitationOut,
} from "@/lib/api-client";
import {
  formatInvitationCode,
  invitationStatusLabel,
  looksLikeEmail,
} from "@/lib/invitations";
import { formatAuditTimestamp } from "@/lib/provenance";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface InvitationsSectionProps {
  token: string;
  tenantId: string;
  /** Refreshes the audit trail after a change. */
  onChanged: () => void;
}

const TH = "px-2 py-1.5 font-medium";
const TD = "px-2 py-1.5";
const FIELD = "mt-1 rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900";

export function InvitationsSection({ token, tenantId, onChanged }: InvitationsSectionProps) {
  const savingRef = useRef(false);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("");
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const fetchPage = useCallback(
    (cursor: string | null) => fetchInvitations(token, tenantId, cursor),
    [token, tenantId],
  );
  const invitations = usePagedList<InvitationOut>(fetchPage, "Failed to load invitations");

  useUnsavedChangesGuard(email.trim() !== "");

  async function run(action: () => Promise<string>) {
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      setStatusMessage(await action());
      void invitations.load(null);
      onChanged();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to update invitations");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!looksLikeEmail(email)) {
      setErrorMessage("Enter a valid email address.");
      return;
    }
    if (role === "") {
      setErrorMessage("Choose a role.");
      return;
    }
    void run(async () => {
      const created = await createInvitation(token, tenantId, email.trim(), role);
      setEmail("");
      setRole("");
      return `Invited ${created.email}. Share the code below with them.`;
    });
  }

  return (
    <section
      aria-labelledby="admin-invitations-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <h2 id="admin-invitations-heading" className="text-base font-semibold text-slate-900">
        Invitations
      </h2>
      <p className="mt-1 text-xs text-slate-600">
        No email is sent. Share the code yourself; only the person who signs in with the invited
        email address can use it.
      </p>
      <form
        onSubmit={handleCreate}
        aria-label="Invite a member"
        className="mt-3 flex flex-wrap items-end gap-3 text-xs"
      >
        <div>
          <label htmlFor="invite-email" className="block font-medium text-slate-700">
            Email address
          </label>
          <input
            id="invite-email"
            inputMode="email"
            autoComplete="off"
            value={email}
            disabled={saving}
            onChange={(e) => setEmail(e.target.value)}
            className={`${FIELD} w-64 max-w-full`}
          />
        </div>
        <div>
          <label htmlFor="invite-role" className="block font-medium text-slate-700">
            Role for the new member
          </label>
          <select
            id="invite-role"
            value={role}
            disabled={saving}
            onChange={(e) => setRole(e.target.value)}
            className={FIELD}
          >
            <option value="">Choose a role</option>
            {MEMBER_ROLE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Create invitation
        </button>
      </form>
      {errorMessage ? (
        <p role="alert" className="mt-2 text-xs font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="mt-2 text-xs font-medium text-emerald-800">
        {statusMessage}
      </p>

      {invitations.items.length > 0 ? (
        <div className="mt-2 overflow-x-auto" role="region" aria-label="Invitation list" tabIndex={0}>
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-300 text-slate-700">
                <th scope="col" className={TH}>Email</th>
                <th scope="col" className={TH}>Role</th>
                <th scope="col" className={TH}>Status</th>
                <th scope="col" className={TH}>Expires (UTC)</th>
                <th scope="col" className={TH}>Invitation Code</th>
                <th scope="col" className={TH}>Action</th>
              </tr>
            </thead>
            <tbody>
              {invitations.items.map((invitation) => (
                <tr key={invitation.id} className="border-b border-slate-100 last:border-b-0">
                  <td className={`${TD} font-medium text-slate-900`}>{invitation.email}</td>
                  <td className={TD}>{memberRoleLabel(invitation.role)}</td>
                  <td className={TD}>{invitationStatusLabel(invitation.status)}</td>
                  <td className={`${TD} whitespace-nowrap`}>
                    {formatAuditTimestamp(invitation.expires_at)}
                  </td>
                  <td className={TD}>
                    {invitation.status === "pending" ? (
                      <code className="select-all break-all">
                        {formatInvitationCode(tenantId, invitation.id)}
                      </code>
                    ) : null}
                  </td>
                  <td className={TD}>
                    {invitation.status === "pending" ? (
                      <button
                        type="button"
                        disabled={saving}
                        aria-label={`Cancel invitation for ${invitation.email}`}
                        onClick={() =>
                          void run(async () => {
                            await cancelInvitation(token, tenantId, invitation.id);
                            return `Cancelled the invitation for ${invitation.email}.`;
                          })
                        }
                        className="rounded border border-slate-300 px-2 py-0.5 text-slate-800 hover:bg-slate-50 disabled:opacity-50"
                      >
                        Cancel invitation
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <ListControls noun="invitations" list={invitations} />
    </section>
  );
}
