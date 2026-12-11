import assert from "node:assert/strict";
import test from "node:test";

import { buildPricingRule, EMPTY_RULE_DRAFT, newCharge } from "../src/lib/pricing-rule-draft.ts";

const draft = (changes) => ({ ...EMPTY_RULE_DRAFT, ref: "SUR_1", ...changes });
const charge = (changes) => ({ ...newCharge(1), code: "FUEL", amount: "25.00", currency: "USD", ...changes });
const errorOf = (changes) => buildPricingRule(draft(changes)).error;

test("a complete draft becomes a request with amounts kept as exact text", () => {
  assert.deepEqual(
    buildPricingRule(
      draft({
        ref: " SUR_1 ",
        kind: "surcharge",
        taxRate: "0.18",
        charges: [
          charge({ description: "Fuel" }),
          charge({ currency: "quote", basis: "per_kg", amount: "0.100" }),
          charge({ currency: "EUR", basis: "percent_of_freight", amount: "5" }),
        ],
      }),
    ).request,
    {
      rule_ref: "SUR_1",
      rule_version: "1.0.0",
      rule_kind: "surcharge",
      config_json: {
        tax_rate: "0.18",
        lines: [
          { charge_code: "FUEL", calc_type: "fixed", amount: "25.00", description: "Fuel", currency: "USD" },
          { charge_code: "FUEL", calc_type: "per_kg", amount: "0.100" },
          { charge_code: "FUEL", calc_type: "percent_of_freight", amount: "5" },
        ],
      },
    },
  );
  assert.deepEqual(
    buildPricingRule(draft({ kind: "volumetric", divisor: "6000" })).request?.config_json,
    { divisor_cm3_per_kg: "6000", require_volume: true },
  );
});

test("the first problem is named", () => {
  assert.match(errorOf({ ref: "a b" }), /Reference/);
  assert.match(errorOf({ version: " " }), /Version/);
  assert.match(errorOf({}), /Choose what/);
  for (const divisor of ["", "0", "-1", "6,000", "1e3", "NaN"]) {
    assert.match(errorOf({ kind: "volumetric", divisor }), /divisor/);
  }
  for (const taxRate of ["", "18", "1.01", "-0.1", "18%"]) {
    assert.match(errorOf({ kind: "surcharge", taxRate }), /Tax rate/);
  }
  assert.match(errorOf({ kind: "surcharge" }), /Add a charge/);
  const second = (changes) => errorOf({ kind: "surcharge", charges: [charge({}), charge(changes)] });
  assert.match(second({ code: " " }), /^Charge 2: enter a code/);
  assert.match(second({ amount: "1,50" }), /^Charge 2: enter the amount/);
  assert.match(second({ amount: "-5" }), /^Charge 2/);
  assert.match(second({ currency: "" }), /^Charge 2: choose a currency/);
  assert.match(second({ description: "x".repeat(201) }), /^Charge 2: the description/);
});
