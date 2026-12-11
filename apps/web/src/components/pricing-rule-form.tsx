"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { createPricingRule, type PricingRuleOut } from "@/lib/api-client";
import { ApiProblemError } from "@/lib/api-problem";
import {
  buildPricingRule,
  CHARGE_CURRENCIES,
  EMPTY_RULE_DRAFT,
  MAX_CHARGES,
  newCharge,
  newPair,
  type ChargeDraft,
  type CurrencyPairDraft,
  type PricingRuleDraft,
} from "@/lib/pricing-rule-draft";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface PricingRuleFormProps {
  token: string;
  tenantId: string;
  onCreated: (rule: PricingRuleOut) => Promise<void>;
  onDirtyChange: (dirty: boolean) => void;
}

const FIELD = "mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900";
const LABEL = "block font-medium text-slate-700";
const SMALL_BUTTON =
  "rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50";

/** Saves a draft rule; it changes no quote until another person approves it. */
export function PricingRuleForm({
  token,
  tenantId,
  onCreated,
  onDirtyChange,
}: PricingRuleFormProps) {
  const savingRef = useRef(false);
  const nextRowId = useRef(1);
  const [draft, setDraft] = useState<PricingRuleDraft>(EMPTY_RULE_DRAFT);
  const [saving, setSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const dirty = draft !== EMPTY_RULE_DRAFT;
  useUnsavedChangesGuard(dirty);
  useEffect(() => {
    onDirtyChange(dirty);
    return () => onDirtyChange(false);
  }, [dirty, onDirtyChange]);

  function change(changes: Partial<PricingRuleDraft>) {
    setDraft((current) => ({ ...current, ...changes }));
  }

  function changeCharge(id: number, changes: Partial<ChargeDraft>) {
    change({
      charges: draft.charges.map((charge) =>
        charge.id === id ? { ...charge, ...changes } : charge,
      ),
    });
  }

  function addCharge() {
    change({ charges: [...draft.charges, newCharge(nextRowId.current)] });
    nextRowId.current += 1;
  }

  function changePair(id: number, changes: Partial<CurrencyPairDraft>) {
    change({
      pairs: draft.pairs.map((pair) => (pair.id === id ? { ...pair, ...changes } : pair)),
    });
  }

  function addPair() {
    change({ pairs: [...draft.pairs, newPair(nextRowId.current)] });
    nextRowId.current += 1;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (savingRef.current) return;
    const built = buildPricingRule(draft);
    if (built.request === null) {
      setErrorMessage(built.error);
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    try {
      const created = await createPricingRule(token, tenantId, built.request);
      setDraft(EMPTY_RULE_DRAFT);
      await onCreated(created);
    } catch (err) {
      const reason = err instanceof ApiProblemError ? err.fieldErrors[0]?.reason : undefined;
      const message = err instanceof Error ? err.message : "Failed to save the rule";
      setErrorMessage(reason ? `${message} ${reason}` : message);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void handleSubmit(event)}
      aria-label="New pricing rule"
      className="mb-3 rounded border border-slate-200 bg-white p-3"
    >
      <fieldset disabled={saving} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="rule-ref" className={LABEL}>
              Rule reference (as used in rate files)
            </label>
            <input
              id="rule-ref"
              autoComplete="off"
              value={draft.ref}
              onChange={(e) => change({ ref: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="rule-version" className={LABEL}>
              Rule version
            </label>
            <input
              id="rule-version"
              autoComplete="off"
              value={draft.version}
              onChange={(e) => change({ version: e.target.value })}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="rule-kind" className={LABEL}>
              What the rule is for
            </label>
            <select
              id="rule-kind"
              value={draft.kind}
              onChange={(e) => change({ kind: e.target.value })}
              className={FIELD}
            >
              <option value="">Choose</option>
              <option value="surcharge">Extra charges and tax</option>
              <option value="volumetric">Volumetric weight</option>
              <option value="fx">Currency rates</option>
            </select>
          </div>
        </div>

        {draft.kind === "volumetric" ? (
          <div>
            <label htmlFor="rule-divisor" className={LABEL}>
              Volumetric divisor (cm3 per kg)
            </label>
            <input
              id="rule-divisor"
              inputMode="decimal"
              autoComplete="off"
              value={draft.divisor}
              onChange={(e) => change({ divisor: e.target.value })}
              className={FIELD}
            />
            <label className="mt-2 flex items-center gap-2 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={draft.requireVolume}
                onChange={(e) => change({ requireVolume: e.target.checked })}
              />
              Do not price a shipment without its volume
            </label>
          </div>
        ) : null}

        {draft.kind === "surcharge" ? (
          <>
            <div>
              <label htmlFor="rule-tax" className={LABEL}>
                Tax rate, from 0 to 1 (0.18 means 18%)
              </label>
              <input
                id="rule-tax"
                inputMode="decimal"
                autoComplete="off"
                value={draft.taxRate}
                onChange={(e) => change({ taxRate: e.target.value })}
                className={FIELD}
              />
            </div>
            {draft.charges.map((charge, index) => {
              const name = `Charge ${index + 1}`;
              return (
                <fieldset key={charge.id} className="rounded border border-slate-200 p-2">
                  <legend className="px-1 font-medium text-slate-700">{name}</legend>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <label className={LABEL}>
                      Code
                      <input
                        autoComplete="off"
                        value={charge.code}
                        onChange={(e) => changeCharge(charge.id, { code: e.target.value })}
                        className={FIELD}
                      />
                    </label>
                    <label className={LABEL}>
                      Description (optional)
                      <input
                        autoComplete="off"
                        value={charge.description}
                        onChange={(e) => changeCharge(charge.id, { description: e.target.value })}
                        className={FIELD}
                      />
                    </label>
                    <label className={LABEL}>
                      Charged
                      <select
                        value={charge.basis}
                        onChange={(e) => changeCharge(charge.id, { basis: e.target.value })}
                        className={FIELD}
                      >
                        <option value="fixed">Per shipment</option>
                        <option value="per_kg">Per chargeable unit</option>
                        <option value="percent_of_freight">Percent of freight</option>
                      </select>
                    </label>
                    <label className={LABEL}>
                      {charge.basis === "percent_of_freight" ? "Percent" : "Amount"}
                      <input
                        inputMode="decimal"
                        autoComplete="off"
                        value={charge.amount}
                        onChange={(e) => changeCharge(charge.id, { amount: e.target.value })}
                        className={FIELD}
                      />
                    </label>
                    {charge.basis === "percent_of_freight" ? null : (
                      <label className={LABEL}>
                        Charge currency
                        <select
                          value={charge.currency}
                          onChange={(e) => changeCharge(charge.id, { currency: e.target.value })}
                          className={FIELD}
                        >
                          <option value="">Choose</option>
                          <option value="quote">Same as each quote</option>
                          {CHARGE_CURRENCIES.map((code) => (
                            <option key={code} value={code}>
                              {code}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                  </div>
                  <button
                    type="button"
                    aria-label={`Remove charge ${index + 1}`}
                    onClick={() =>
                      change({ charges: draft.charges.filter((other) => other.id !== charge.id) })
                    }
                    className={`mt-2 ${SMALL_BUTTON}`}
                  >
                    Remove
                  </button>
                </fieldset>
              );
            })}
            <button
              type="button"
              disabled={draft.charges.length >= MAX_CHARGES}
              onClick={addCharge}
              className={SMALL_BUTTON}
            >
              Add a charge
            </button>
          </>
        ) : null}

        {draft.kind === "fx" ? (
          <>
            <div>
              <label htmlFor="rule-expires" className={LABEL}>
                Last day these rates may be used
              </label>
              <input
                id="rule-expires"
                type="date"
                value={draft.expiresOn}
                onChange={(e) => change({ expiresOn: e.target.value })}
                className={FIELD}
              />
            </div>
            {draft.pairs.map((pair, index) => (
              <fieldset key={pair.id} className="rounded border border-slate-200 p-2">
                <legend className="px-1 font-medium text-slate-700">
                  Currency rate {index + 1}
                </legend>
                <div className="grid gap-2 sm:grid-cols-3">
                  {(["from", "to"] as const).map((side) => (
                    <label key={side} className={LABEL}>
                      {side === "from" ? "One unit of" : "In"}
                      <select
                        value={pair[side]}
                        onChange={(e) => changePair(pair.id, { [side]: e.target.value })}
                        className={FIELD}
                      >
                        <option value="">Choose</option>
                        {CHARGE_CURRENCIES.map((code) => (
                          <option key={code} value={code}>
                            {code}
                          </option>
                        ))}
                      </select>
                    </label>
                  ))}
                  <label className={LABEL}>
                    Is worth
                    <input
                      inputMode="decimal"
                      autoComplete="off"
                      value={pair.rate}
                      onChange={(e) => changePair(pair.id, { rate: e.target.value })}
                      className={FIELD}
                    />
                  </label>
                </div>
                <button
                  type="button"
                  aria-label={`Remove currency rate ${index + 1}`}
                  onClick={() =>
                    change({ pairs: draft.pairs.filter((other) => other.id !== pair.id) })
                  }
                  className={`mt-2 ${SMALL_BUTTON}`}
                >
                  Remove
                </button>
              </fieldset>
            ))}
            <button
              type="button"
              disabled={draft.pairs.length >= MAX_CHARGES}
              onClick={addPair}
              className={SMALL_BUTTON}
            >
              Add a currency rate
            </button>
          </>
        ) : null}

        {errorMessage ? (
          <p role="alert" className="font-medium text-red-700">
            {errorMessage}
          </p>
        ) : null}
        <button
          type="submit"
          className="rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          Save draft rule
        </button>
        <p className="text-slate-600">Another person must approve it before any quote uses it.</p>
      </fieldset>
    </form>
  );
}
