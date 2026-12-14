"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { createManualInquiry, type InquiryDetailOut } from "@/lib/api-client";
import { ApiProblemError } from "@/lib/api-problem";
import {
  buildManualInquiry,
  EMPTY_INQUIRY_DRAFT,
  LOCATION_TYPES,
  TRANSPORT_MODES,
  WEIGHT_UNITS,
  type ManualInquiryDraft,
} from "@/lib/manual-inquiry-draft";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface ManualInquiryFormProps {
  token: string;
  tenantId: string;
  onCreated: (created: InquiryDetailOut) => void;
  onCancel: () => void;
  onDirtyChange: (dirty: boolean) => void;
}

const FIELD = "mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900";
const LABEL = "block font-medium text-slate-700";

/** Saves a request typed in by hand. It calls no AI and must still be reviewed and confirmed. */
export function ManualInquiryForm({
  token,
  tenantId,
  onCreated,
  onCancel,
  onDirtyChange,
}: ManualInquiryFormProps) {
  const savingRef = useRef(false);
  const [draft, setDraft] = useState<ManualInquiryDraft>(EMPTY_INQUIRY_DRAFT);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const dirty = draft !== EMPTY_INQUIRY_DRAFT;
  useUnsavedChangesGuard(dirty);
  useEffect(() => {
    onDirtyChange(dirty);
    return () => onDirtyChange(false);
  }, [dirty, onDirtyChange]);

  function change(changes: Partial<ManualInquiryDraft>) {
    setDraft((current) => ({ ...current, ...changes }));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    const built = buildManualInquiry(draft);
    if (built.request === null) {
      setErrorMessage(built.error);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      const created = await createManualInquiry(token, tenantId, built.request);
      setDraft(EMPTY_INQUIRY_DRAFT);
      onCreated(created);
    } catch (err) {
      const reason = err instanceof ApiProblemError ? err.fieldErrors[0]?.reason : undefined;
      const message = err instanceof Error ? err.message : "Failed to save the request";
      setErrorMessage(reason ? `${message} ${reason}` : message);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void handleSubmit(event)}
      aria-label="New request entered by hand"
      className="mt-3 rounded border border-slate-200 bg-slate-50 p-4 text-xs"
    >
      <p className="text-slate-700">
        Type the details from the customer. No AI is used. Leave a field empty if you do not know
        it: the review will list it as missing. The request still needs review and confirmation
        before a quote.
      </p>
      <fieldset disabled={saving} className="mt-3 space-y-3">
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="manual-mode" className={LABEL}>
              Transport mode
            </label>
            <select
              id="manual-mode"
              value={draft.mode}
              onChange={(e) => change({ mode: e.target.value })}
              className={FIELD}
            >
              <option value="">Not known</option>
              {TRANSPORT_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {mode}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="manual-commodity" className={LABEL}>
              Commodity
            </label>
            <input
              id="manual-commodity"
              autoComplete="off"
              value={draft.commodity}
              onChange={(e) => change({ commodity: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="manual-ready" className={LABEL}>
              Ready date
            </label>
            <input
              id="manual-ready"
              type="date"
              value={draft.readinessDate}
              onChange={(e) => change({ readinessDate: e.target.value })}
              className={FIELD}
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="manual-origin-type" className={LABEL}>
              Origin code type
            </label>
            <select
              id="manual-origin-type"
              value={draft.originType}
              onChange={(e) => change({ originType: e.target.value })}
              className={FIELD}
            >
              {LOCATION_TYPES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <label htmlFor="manual-origin" className={`${LABEL} mt-2`}>
              Origin code
            </label>
            <input
              id="manual-origin"
              autoComplete="off"
              value={draft.originCode}
              onChange={(e) => change({ originCode: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="manual-destination-type" className={LABEL}>
              Destination code type
            </label>
            <select
              id="manual-destination-type"
              value={draft.destinationType}
              onChange={(e) => change({ destinationType: e.target.value })}
              className={FIELD}
            >
              {LOCATION_TYPES.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <label htmlFor="manual-destination" className={`${LABEL} mt-2`}>
              Destination code
            </label>
            <input
              id="manual-destination"
              autoComplete="off"
              value={draft.destinationCode}
              onChange={(e) => change({ destinationCode: e.target.value })}
              className={FIELD}
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-4">
          <div>
            <label htmlFor="manual-weight" className={LABEL}>
              Gross weight
            </label>
            <input
              id="manual-weight"
              inputMode="decimal"
              autoComplete="off"
              value={draft.grossWeight}
              onChange={(e) => change({ grossWeight: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="manual-weight-unit" className={LABEL}>
              Weight unit
            </label>
            <select
              id="manual-weight-unit"
              value={draft.weightUnit}
              onChange={(e) => change({ weightUnit: e.target.value })}
              className={FIELD}
            >
              {WEIGHT_UNITS.map((unit) => (
                <option key={unit} value={unit}>
                  {unit}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="manual-volume" className={LABEL}>
              Volume (cubic metres)
            </label>
            <input
              id="manual-volume"
              inputMode="decimal"
              autoComplete="off"
              value={draft.volume}
              onChange={(e) => change({ volume: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="manual-packages" className={LABEL}>
              Packages
            </label>
            <input
              id="manual-packages"
              inputMode="numeric"
              autoComplete="off"
              value={draft.packageCount}
              onChange={(e) => change({ packageCount: e.target.value })}
              className={FIELD}
            />
          </div>
        </div>

        <div className="sm:w-1/4">
          <label htmlFor="manual-incoterm" className={LABEL}>
            Incoterm
          </label>
          <input
            id="manual-incoterm"
            autoComplete="off"
            value={draft.incoterm}
            onChange={(e) => change({ incoterm: e.target.value })}
            className={FIELD}
          />
        </div>

        {errorMessage ? (
          <p role="alert" className="font-medium text-red-700">
            {errorMessage}
          </p>
        ) : null}

        <div className="flex flex-wrap gap-2">
          <button
            type="submit"
            className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save Request"}
          </button>
          <button
            type="button"
            onClick={onCancel}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 font-medium text-slate-800 hover:bg-slate-50"
          >
            Cancel
          </button>
        </div>
      </fieldset>
    </form>
  );
}
