"use client";

import { useRef, useState, type FormEvent } from "react";
import { memberRoleLabel } from "@/lib/admin-workspace";
import { assignException, type ExceptionOut } from "@/lib/api-client";
import { describeHistory } from "@/lib/discrepancy";
import { memberDisplayName, type Assignee } from "@/lib/exception-assignment";
import { formatAuditTimestamp } from "@/lib/provenance";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface ExceptionAssignmentPanelProps {
  token: string;
  tenantId: string;
  exception: ExceptionOut;
  assignees: readonly Assignee[];
  assigneesError: string | null;
  onAssigned: (name: string) => Promise<void>;
}

export function ExceptionAssignmentPanel({
  token,
  tenantId,
  exception,
  assignees,
  assigneesError,
  onAssigned,
}: ExceptionAssignmentPanelProps) {
  const savingRef = useRef(false);
  const [userId, setUserId] = useState("");
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const selectId = `assignee-${exception.id}`;
  const resolved = exception.state === "resolved";
  const choices = assignees.filter((member) => member.user_id !== exception.assigned_to_user_id);

  useUnsavedChangesGuard(userId !== "");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current || userId === "") return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      await assignException(token, tenantId, exception.id, userId, exception.version);
      setUserId("");
      await onAssigned(memberDisplayName(userId, assignees));
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to assign the exception");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <div className="mt-2 rounded border border-slate-200 bg-slate-50 p-3">
      {resolved ? (
        <p className="text-slate-600">Reopen this exception to assign it.</p>
      ) : (
        <form onSubmit={handleSubmit} aria-label="Assign exception">
          <label htmlFor={selectId} className="font-medium text-slate-700">
            Assign to
          </label>
          <div className="mt-1 flex flex-wrap items-center gap-2">
            <select
              id={selectId}
              value={userId}
              disabled={saving}
              onChange={(e) => setUserId(e.target.value)}
              className="max-w-full rounded border border-slate-300 bg-white px-2 py-1 text-slate-900"
            >
              <option value="">Choose a member</option>
              {choices.map((member) => (
                <option key={member.user_id} value={member.user_id}>
                  {member.display_name} ({memberRoleLabel(member.role)})
                </option>
              ))}
            </select>
            <button
              type="submit"
              disabled={saving || userId === ""}
              className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Confirm assignment
            </button>
          </div>
          <p className="mt-1 text-slate-600">
            Once assigned, only that member or a manager can resolve it.
          </p>
        </form>
      )}
      {assigneesError ?? errorMessage ? (
        <p role="alert" className="mt-1 font-medium text-red-700">
          {errorMessage ?? assigneesError}
        </p>
      ) : null}

      <h4 className="mt-3 font-semibold text-slate-900">History</h4>
      <ol className="mt-1 space-y-0.5 text-slate-700">
        {describeHistory(exception.history_json).map((entry, index) => (
          <li key={index} className="break-words">
            {formatAuditTimestamp(entry.at)}: {entry.action}
            {entry.assignedToId ? ` to ${memberDisplayName(entry.assignedToId, assignees)}` : ""}
            {entry.actorId ? ` by ${memberDisplayName(entry.actorId, assignees)}` : " by the system"}
            {entry.reason ? ` — ${entry.reason}` : ""}
            {entry.decision ? ` (${entry.decision})` : ""}
          </li>
        ))}
      </ol>
    </div>
  );
}
