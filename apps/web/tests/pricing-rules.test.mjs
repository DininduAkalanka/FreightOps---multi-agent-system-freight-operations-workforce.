import assert from "node:assert/strict";
import test from "node:test";

import {
  currencyRuleLabel,
  describePricingRule,
  otherKindInUse,
  pricingRuleStatus,
  replacedVersion,
} from "../src/lib/pricing-rules.ts";

const rule = (changes) => ({
  id: "1",
  rule_ref: "SUR",
  rule_version: "1.0.0",
  rule_kind: "surcharge",
  status: "draft",
  config_json: {},
  ...changes,
});

test("every setting of a rule is shown, including ones this page does not know", () => {
  assert.deepEqual(
    describePricingRule(
      rule({
        config_json: {
          tax_rate: "0.18",
          lines: [
            { charge_code: "HANDLING", amount: "100.00", currency: "USD" },
            { charge_code: "FUEL", calc_type: "percent_of_freight", amount: "5" },
            { charge_code: "X", amount: "1", hidden: "y" },
            "odd",
          ],
          mystery: { a: 1 },
        },
      }),
    ),
    [
      "Tax rate: 0.18 (1 means 100%)",
      "HANDLING: 100.00 USD per shipment",
      "FUEL: 5% of freight",
      '{"charge_code":"X","amount":"1","hidden":"y"}',
      "odd",
      'mystery: {"a":1}',
    ],
  );
  assert.deepEqual(
    describePricingRule(rule({ config_json: { pairs: { "EUR->USD": "1.1" }, expires_on: "2026-12-31" } })),
    ["EUR->USD: 1.1", "Expires on: 2026-12-31"],
  );
});

test("a draft names the version it would replace", () => {
  const draft = rule({ id: "2", rule_version: "2.0.0" });
  assert.equal(replacedVersion(draft, [draft, rule({ status: "approved" })]), "1.0.0");
  assert.equal(replacedVersion(draft, [draft, rule({ status: "superseded" })]), null);
  assert.equal(replacedVersion(draft, [draft, rule({ rule_ref: "B", status: "approved" })]), null);
});

test("a draft is flagged when another kind of rule uses its reference", () => {
  const draft = rule({ id: "2", rule_version: "2.0.0" });
  const other = (changes) => [draft, rule({ rule_kind: "volumetric", status: "approved", ...changes })];
  assert.equal(otherKindInUse(draft, other({})), "volumetric");
  assert.equal(otherKindInUse(draft, other({ status: "draft" })), null);
  assert.equal(otherKindInUse(draft, other({ rule_ref: "B" })), null);
  assert.equal(otherKindInUse(draft, other({ rule_kind: "surcharge" })), null);
  assert.equal(otherKindInUse(draft, other({ rule_kind: "tax" })), null);
});

test("statuses are in plain words", () => {
  assert.equal(pricingRuleStatus("draft"), "Waiting for approval");
  assert.equal(pricingRuleStatus("approved"), "In use");
  assert.equal(pricingRuleStatus("other"), "other");
});

test("a currency rule is described on one line", () => {
  assert.equal(
    currencyRuleLabel(
      rule({ rule_ref: "FX", config_json: { pairs: { "EUR->USD": "1.1" }, expires_on: "2026-12-31" } }),
    ),
    "FX (EUR->USD 1.1) until 2026-12-31",
  );
  assert.equal(currencyRuleLabel(rule({ rule_ref: "FX" })), "FX ()");
});
