"use client";

import { useEffect, useRef, useState } from "react";
import { PricingRuleForm } from "@/components/pricing-rule-form";
import { approvePricingRule, fetchPricingRules, type PricingRuleOut } from "@/lib/api-client";
import {
  describePricingRule,
  otherKindInUse,
  pricingRuleStatus,
  replacedVersion,
} from "@/lib/pricing-rules";

interface PricingRulesPanelProps {
  token: string;
  tenantId: string;
  role: string;
  onDirtyChange: (dirty: boolean) => void;
  onApproved: () => void;
}

const CREATOR_ROLES = ["pricing_officer", "manager"];
const APPROVER_ROLES = ["reviewer", "manager"];

/** Shows every setting of a rule, so a reviewer approves only what they have seen. */
export function PricingRulesPanel({
  token,
  tenantId,
  role,
  onDirtyChange,
  onApproved,
}: PricingRulesPanelProps) {
  const savingRef = useRef(false);
  const [rules, setRules] = useState<PricingRuleOut[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchPricingRules(token, tenantId)
      .then((loaded) => {
        if (!cancelled) setRules(loaded);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setErrorMessage(err instanceof Error ? err.message : "Failed to load the pricing rules");
      });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId]);

  async function handleCreated(rule: PricingRuleOut) {
    setErrorMessage(null);
    setStatusMessage(`Saved draft rule '${rule.rule_ref}' version ${rule.rule_version}.`);
    try {
      setRules(await fetchPricingRules(token, tenantId));
    } catch (err) {
      setRules(null);
      setErrorMessage(err instanceof Error ? err.message : "Failed to load the pricing rules");
    }
  }

  async function handleApprove(rule: PricingRuleOut) {
    if (savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setErrorMessage(null);
    setStatusMessage(null);
    let approved = false;
    try {
      await approvePricingRule(token, tenantId, rule.id);
      approved = true;
      onApproved();
      setStatusMessage(`Approved pricing rule '${rule.rule_ref}' version ${rule.rule_version}.`);
      setRules(await fetchPricingRules(token, tenantId));
    } catch (err) {
      // The list on screen is out of date once the approval went through.
      if (approved) setRules(null);
      setErrorMessage(err instanceof Error ? err.message : "Approval failed");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return (
    <section aria-label="Pricing rules" className="mt-2 text-xs">
      {CREATOR_ROLES.includes(role) ? (
        <PricingRuleForm
          token={token}
          tenantId={tenantId}
          onCreated={handleCreated}
          onDirtyChange={onDirtyChange}
        />
      ) : null}
      {errorMessage ? (
        <p role="alert" className="mb-2 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="font-medium text-emerald-700">
        {statusMessage}
      </p>
      {rules === null ? (
        errorMessage ? null : <p className="text-slate-600">Loading pricing rules...</p>
      ) : rules.length === 0 ? (
        <p className="text-slate-600">No pricing rules yet.</p>
      ) : (
        <ul className="space-y-2">
          {rules.map((rule) => {
            const replaces = replacedVersion(rule, rules);
            const otherKind = otherKindInUse(rule, rules);
            const canBeApproved =
              rule.status === "draft" && rule.rule_kind !== "tax" && otherKind === null;
            return (
              <li key={rule.id} className="rounded border border-slate-200 bg-white px-3 py-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="break-words font-semibold text-slate-900">
                    {rule.rule_ref} version {rule.rule_version} · {rule.rule_kind} ·{" "}
                    {pricingRuleStatus(rule.status)}
                  </p>
                  {canBeApproved && APPROVER_ROLES.includes(role) ? (
                    <button
                      type="button"
                      disabled={saving}
                      aria-label={`Approve ${rule.rule_ref} version ${rule.rule_version}`}
                      onClick={() => void handleApprove(rule)}
                      className="rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                    >
                      Approve
                    </button>
                  ) : null}
                </div>
                {describePricingRule(rule).map((entry, index) => (
                  <p key={index} className="break-words text-slate-700">
                    {entry}
                  </p>
                ))}
                {rule.rule_kind === "tax" ? (
                  <p className="text-slate-700">
                    Quotes do not use this kind of rule. Set the tax rate in a surcharge rule.
                  </p>
                ) : null}
                {rule.status === "draft" && rule.rule_kind !== "tax" && otherKind ? (
                  <p className="text-slate-700">
                    This cannot be approved: {rule.rule_ref} is in use as a {otherKind} rule. Save
                    it again with a different reference.
                  </p>
                ) : null}
                {canBeApproved && replaces ? (
                  <p className="text-slate-700">
                    Approving this replaces version {replaces}.
                  </p>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
