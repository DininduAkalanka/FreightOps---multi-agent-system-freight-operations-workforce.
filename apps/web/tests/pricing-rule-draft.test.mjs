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

test("currency rates need an end date, real pairs and exact numbers", () => {
  const pair = (changes) => ({ id: 1, from: "EUR", to: "USD", rate: "1.0850", ...changes });
  const build = (changes) =>
    buildPricingRule(
      draft({ kind: "fx", expiresOn: "2026-12-31", pairs: [pair({})], ...changes }),
      "2026-12-31",
    );
  assert.deepEqual(build({}).request?.config_json, {
    pairs: { "EUR->USD": "1.0850" },
    expires_on: "2026-12-31",
  });
  assert.match(build({ expiresOn: "" }).error, /last day/);
  assert.match(build({ expiresOn: "2026-12-30" }).error, /has passed/);
  assert.match(build({ pairs: [] }).error, /Add a currency rate/);
  assert.match(build({ pairs: [pair({ to: "" })] }).error, /both currencies/);
  assert.match(build({ pairs: [pair({ to: "EUR" })] }).error, /different/);
  assert.match(build({ pairs: [pair({ rate: "0" })] }).error, /as a number/);
  assert.match(build({ pairs: [pair({}), pair({})] }).error, /^Currency rate 2: this pair/);
});
