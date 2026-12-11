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

/** One unit of `from` is worth `rate` units of `to`. */
export interface CurrencyPairDraft {
  id: number;
  from: string;
  to: string;
  rate: string;
}

export interface PricingRuleDraft {
  ref: string;
  version: string;
  kind: string;
  divisor: string;
  requireVolume: boolean;
  taxRate: string;
  charges: readonly ChargeDraft[];
  pairs: readonly CurrencyPairDraft[];
  /** Last day the currency rates may be used, as an ISO date. */
  expiresOn: string;
}

export interface PricingRuleRequest {
  rule_ref: string;
  rule_version: string;
  rule_kind: string;
  config_json: Record<string, unknown>;
}

/** Also the most currency pairs in one rule. */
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
  pairs: [],
  expiresOn: "",
};

export function newCharge(id: number): ChargeDraft {
  return { id, code: "", description: "", basis: "fixed", amount: "", currency: "" };
}

export function newPair(id: number): CurrencyPairDraft {
  return { id, from: "", to: "", rate: "" };
}

const REFERENCE = /^[A-Za-z0-9_.-]{2,64}$/;
// Plain digits only: "1,50" or "1e3" would be misread.
const ISO_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;
const NUMBER = /^[0-9]{1,10}(\.[0-9]{1,6})?$/;

type Built = { request: PricingRuleRequest; error: null } | { request: null; error: string };

const fail = (error: string): Built => ({ request: null, error });

/** The request to send, or the first thing to fix. */
export function buildPricingRule(
  draft: PricingRuleDraft,
  today: string = new Date().toISOString().slice(0, 10),
): Built {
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
  } else if (draft.kind === "fx") {
    if (!ISO_DATE.test(draft.expiresOn)) return fail("Choose the last day for these currency rates.");
    if (draft.expiresOn < today) return fail("The last day for these currency rates has passed.");
    if (draft.pairs.length === 0) return fail("Add a currency rate.");
    const pairs: Record<string, string> = {};
    for (const [index, pair] of draft.pairs.entries()) {
      const name = `Currency rate ${index + 1}`;
      const rate = pair.rate.trim();
      if (pair.from === "" || pair.to === "") return fail(`${name}: choose both currencies.`);
      if (pair.from === pair.to) return fail(`${name}: choose two different currencies.`);
      if (!NUMBER.test(rate) || Number(rate) === 0) {
        return fail(`${name}: enter the rate as a number, such as 1.0850.`);
      }
      const key = `${pair.from}->${pair.to}`;
      if (pairs[key] !== undefined) return fail(`${name}: this pair is already listed.`);
      pairs[key] = rate;
    }
    config = { pairs, expires_on: draft.expiresOn };
  } else {
    return fail("Choose what the rule is for.");
  }
  return {
    request: { rule_ref: ref, rule_version: version, rule_kind: draft.kind, config_json: config },
    error: null,
  };
}
