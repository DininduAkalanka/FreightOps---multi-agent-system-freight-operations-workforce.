"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { removeMember, type TenantMemberOut } from "@/lib/api-client";

interface MemberRemoveFormProps {
  token: string;
  tenantId: string;
  member: TenantMemberOut;
  onRemoved: () => void;
  onCancel: () => void;
}

export function MemberRemoveForm({
  token,
  tenantId,
  member,
  onRemoved,
  onCancel,
}: MemberRemoveFormProps) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  const savingRef = useRef(false);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Focus the safe choice, so pressing Enter by accident removes nobody.
  useEffect(() => cancelRef.current?.focus(), []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      await removeMember(token, tenantId, member.id);
      onRemoved();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to remove the member");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      aria-label="Remove member"
      className="mt-3 rounded border border-red-200 bg-red-50 p-4 text-xs"
    >
      <p className="text-slate-800">
        Remove <strong>{member.display_name}</strong> ({member.email})? They lose access
        immediately. Their past work and audit records are kept.
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        <button
          ref={cancelRef}
          type="button"
          disabled={saving}
          onClick={onCancel}
          className="rounded border border-slate-300 bg-white px-3 py-1.5 text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-red-800 px-3 py-1.5 font-medium text-white hover:bg-red-900 disabled:opacity-50"
        >
          Confirm removal
        </button>
      </div>
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </form>
  );
}
