"use client";

import { useRef, useState, type FormEvent } from "react";
import { MAX_AI_LIMIT, parseAiLimit } from "@/lib/admin-workspace";
import { updateUsageLimit, type UsageSummaryOut } from "@/lib/api-client";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface UsageLimitFormProps {
  token: string;
  tenantId: string;
  currentLimit: number;
  onSaved: (usage: UsageSummaryOut) => void;
}

export function UsageLimitForm({ token, tenantId, currentLimit, onSaved }: UsageLimitFormProps) {
  const savingRef = useRef(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useUnsavedChangesGuard(draft.trim() !== "");

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    setStatusMessage(null);
    setErrorMessage(null);
    const limit = parseAiLimit(draft);
    if (limit === null) {
      setErrorMessage(`Enter a whole number from 0 to ${MAX_AI_LIMIT}.`);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    try {
      const usage = await updateUsageLimit(token, tenantId, limit);
      setDraft("");
      setStatusMessage(`Monthly AI limit set to ${usage.monthly_ai_limit}.`);
      onSaved(usage);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to change the limit");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} aria-label="Change AI usage limit" className="mt-3 text-xs">
      <label htmlFor="ai-usage-limit" className="block font-medium text-slate-700">
        New monthly limit
      </label>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <input
          id="ai-usage-limit"
          inputMode="numeric"
          autoComplete="off"
          value={draft}
          placeholder={String(currentLimit)}
          disabled={saving}
          aria-describedby="ai-usage-limit-help"
          onChange={(e) => setDraft(e.target.value)}
          className="w-32 rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900"
        />
        <button
          type="submit"
          disabled={saving}
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Save limit
        </button>
      </div>
      <p id="ai-usage-limit-help" className="mt-1 text-slate-600">
        0 pauses AI extraction. Manual work is never affected.
      </p>
      {errorMessage ? (
        <p role="alert" className="mt-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="mt-2 font-medium text-emerald-800">
        {statusMessage}
      </p>
    </form>
  );
}
