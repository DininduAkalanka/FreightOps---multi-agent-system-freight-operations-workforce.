"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { MEMBER_ROLE_OPTIONS, memberRoleLabel } from "@/lib/admin-workspace";
import { changeMemberRole, type TenantMemberOut } from "@/lib/api-client";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface MemberRoleFormProps {
  token: string;
  tenantId: string;
  member: TenantMemberOut;
  onSaved: () => void;
  onCancel: () => void;
}

export function MemberRoleForm({
  token,
  tenantId,
  member,
  onSaved,
  onCancel,
}: MemberRoleFormProps) {
  const selectRef = useRef<HTMLSelectElement>(null);
  const savingRef = useRef(false);
  const [role, setRole] = useState(member.role);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const changed = role !== member.role;

  useUnsavedChangesGuard(changed);
  useEffect(() => selectRef.current?.focus(), []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current || !changed) return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      await changeMemberRole(token, tenantId, member.id, role, member.version);
      onSaved();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to change the role");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      aria-label="Change member role"
      className="mt-3 rounded border border-slate-200 bg-slate-50 p-4 text-xs"
    >
      <label htmlFor="member-role" className="block font-medium text-slate-700">
        New role for {member.display_name} ({member.email})
      </label>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <select
          ref={selectRef}
          id="member-role"
          value={role}
          disabled={saving}
          onChange={(e) => setRole(e.target.value)}
          className="rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900"
        >
          {MEMBER_ROLE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <button
          type="submit"
          disabled={saving || !changed}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Confirm role change
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={onCancel}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Cancel
        </button>
      </div>
      <p className="mt-2 text-slate-600">
        Current role: {memberRoleLabel(member.role)}. A change takes effect immediately and is
        recorded in the audit trail.
      </p>
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </form>
  );
}
