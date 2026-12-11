/**
 * Turns the pricing rule form into a request (FR-11). Dependency-free for `node --test`.
 * The server checks every value again.
 */

export interface ChargeDraft {
  id: number;
  code: string;
  description: string;
  basis: string;
  amount: string;
  /** "" until chosen, "quote" for the currency of each quote, or a currency code. */
  currency: string;
}

export interface PricingRuleDraft {
  ref: string;
  version: string;
  kind: string;
  divisor: string;
  requireVolume: boolean;
  taxRate: string;
  charges: readonly ChargeDraft[];
}

export interface PricingRuleRequest {
  rule_ref: string;
  rule_version: string;
  rule_kind: string;
  config_json: Record<string, unknown>;
}

export const MAX_CHARGES = 50;

export const CHARGE_CURRENCIES = ["USD", "EUR", "GBP", "SGD", "CNY", "JPY"] as const;

export const EMPTY_RULE_DRAFT: PricingRuleDraft = {
  ref: "",
  version: "1.0.0",
  kind: "",
  divisor: "",
  requireVolume: true,
  taxRate: "0",
  charges: [],
};

export function newCharge(id: number): ChargeDraft {
  return { id, code: "", description: "", basis: "fixed", amount: "", currency: "" };
}

const REFERENCE = /^[A-Za-z0-9_.-]{2,64}$/;
// Plain digits only: "1,50" or "1e3" would be misread.
const NUMBER = /^[0-9]{1,10}(\.[0-9]{1,6})?$/;

type Built = { request: PricingRuleRequest; error: null } | { request: null; error: string };

const fail = (error: string): Built => ({ request: null, error });

/** The request to send, or the first thing to fix. */
export function buildPricingRule(draft: PricingRuleDraft): Built {
  const ref = draft.ref.trim();
  const version = draft.version.trim();
  if (!REFERENCE.test(ref)) {
    return fail("Reference: use 2 to 64 letters, digits, dots, dashes or underscores.");
  }
  if (version === "" || version.length > 32) return fail("Version: enter up to 32 characters.");

  let config: Record<string, unknown>;
  if (draft.kind === "volumetric") {
    const divisor = draft.divisor.trim();
    if (!NUMBER.test(divisor) || Number(divisor) < 1) {
      return fail("Volumetric divisor: enter a number of 1 or more, such as 6000.");
    }
    config = { divisor_cm3_per_kg: divisor, require_volume: draft.requireVolume };
  } else if (draft.kind === "surcharge") {
    const taxRate = draft.taxRate.trim();
    if (!NUMBER.test(taxRate) || Number(taxRate) > 1) {
      return fail("Tax rate: enter a number from 0 to 1. For example, 0.18 means 18%.");
    }
    if (draft.charges.length === 0 && Number(taxRate) === 0) {
      return fail("Add a charge or a tax rate.");
    }
    const lines: Record<string, string>[] = [];
    for (const [index, charge] of draft.charges.entries()) {
      const name = `Charge ${index + 1}`;
      const code = charge.code.trim();
      const description = charge.description.trim();
      const amount = charge.amount.trim();
      if (code === "" || code.length > 64) return fail(`${name}: enter a code up to 64 characters.`);
      if (description.length > 200) return fail(`${name}: the description is over 200 characters.`);
      if (!NUMBER.test(amount)) return fail(`${name}: enter the amount as a number, such as 100.00.`);
      const line: Record<string, string> = { charge_code: code, calc_type: charge.basis, amount };
      if (description !== "") line.description = description;
      // A percentage has no currency of its own.
      if (charge.basis !== "percent_of_freight") {
        if (charge.currency === "") return fail(`${name}: choose a currency.`);
        if (charge.currency !== "quote") line.currency = charge.currency;
      }
      lines.push(line);
    }
    config = { tax_rate: taxRate, lines };
  } else {
    return fail("Choose what the rule is for.");
  }
  return {
    request: { rule_ref: ref, rule_version: version, rule_kind: draft.kind, config_json: config },
    error: null,
  };
}
