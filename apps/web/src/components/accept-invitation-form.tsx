"use client";

import { useRef, useState, type FormEvent } from "react";
import { acceptInvitation } from "@/lib/api-client";
import { parseInvitationCode } from "@/lib/invitations";
import { confirmWorkspaceNavigation } from "@/lib/use-browser-state";

interface AcceptInvitationFormProps {
  token: string;
  /** Open by default for someone who has no workspace yet. */
  defaultOpen: boolean;
  /** Reloads the session so the new workspace appears. */
  onAccepted: () => Promise<void>;
}

export function AcceptInvitationForm({
  token,
  defaultOpen,
  onAccepted,
}: AcceptInvitationFormProps) {
  const savingRef = useRef(false);
  const [open, setOpen] = useState(defaultOpen);
  const [code, setCode] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    const parsed = parseInvitationCode(code);
    if (!parsed) {
      setErrorMessage("Enter the complete invitation code.");
      return;
    }
    // Accepting reloads the session, which would discard unsaved work elsewhere.
    if (!confirmWorkspaceNavigation()) return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      await acceptInvitation(token, parsed.tenantId, parsed.invitationId);
      await onAccepted();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to accept the invitation");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <details
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
      className="border-t border-slate-100 pt-3 text-sm"
    >
      <summary className="cursor-pointer font-medium text-slate-700">
        Have an invitation code?
      </summary>
      <form onSubmit={handleSubmit} className="mt-2 flex flex-wrap items-center gap-2">
        <label htmlFor="invitation-code" className="text-slate-700">
          Invitation code
        </label>
        <input
          id="invitation-code"
          autoComplete="off"
          value={code}
          disabled={saving}
          onChange={(e) => setCode(e.target.value)}
          className="min-w-0 flex-1 rounded border border-slate-300 px-2.5 py-1.5 text-slate-900"
        />
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Accept invitation
        </button>
      </form>
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </details>
  );
}
