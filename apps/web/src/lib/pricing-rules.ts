/**
 * Pricing rule display rules (FR-11). Dependency-free for `node --test`.
 * Every setting is shown, known or not, so nothing is approved unseen.
 */

export interface PricingRuleLike {
  id: string;
  rule_ref: string;
  rule_version: string;
  rule_kind: string;
  status: string;
  config_json: Record<string, unknown>;
}

const STATUS_LABELS = new Map([
  ["draft", "Waiting for approval"],
  ["approved", "In use"],
  ["superseded", "Replaced"],
]);

export function pricingRuleStatus(status: string): string {
  return STATUS_LABELS.get(status) ?? status;
}

const CHARGE_BASES = new Map([
  ["fixed", "per shipment"],
  ["per_kg", "per chargeable unit"],
  ["percent_of_freight", "% of freight"],
]);

const LINE_KEYS = new Set(["charge_code", "description", "calc_type", "amount", "currency"]);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function plain(value: unknown): string {
  return typeof value === "string" ? value : (JSON.stringify(value) ?? "");
}

function describeCharge(line: unknown): string {
  if (!isRecord(line) || Object.keys(line).some((key) => !LINE_KEYS.has(key))) return plain(line);
  const kind = plain(line.calc_type ?? "fixed");
  const amount = plain(line.amount);
  const basis = CHARGE_BASES.get(kind) ?? kind;
  const price =
    kind === "percent_of_freight"
      ? `${amount}${basis}`
      : [amount, line.currency === undefined ? "" : plain(line.currency), basis].filter(Boolean).join(" ");
  const label = plain(line.charge_code);
  return line.description === undefined
    ? `${label}: ${price}`
    : `${label} (${plain(line.description)}): ${price}`;
}

/** One plain-text entry for each setting of the rule. */
export function describePricingRule(rule: PricingRuleLike): string[] {
  const entries: string[] = [];
  for (const [key, value] of Object.entries(rule.config_json)) {
    if (key === "lines" && Array.isArray(value)) {
      entries.push(...value.map(describeCharge));
    } else if (key === "pairs" && isRecord(value)) {
      entries.push(...Object.entries(value).map(([pair, rate]) => `${pair}: ${plain(rate)}`));
    } else if (key === "divisor_cm3_per_kg") {
      entries.push(`Volumetric divisor: ${plain(value)} cm3 per kg`);
    } else if (key === "tax_rate") {
      entries.push(`Tax rate: ${plain(value)} (1 means 100%)`);
    } else if (key === "expires_on") {
      entries.push(`Expires on: ${plain(value)}`);
    } else if (key === "require_volume") {
      entries.push(value === true ? "Volume is required" : `Volume is required: ${plain(value)}`);
    } else {
      entries.push(`${key}: ${plain(value)}`);
    }
  }
  return entries;
}

/** One line for choosing a currency rule, such as "FX_Q4 (EUR->USD 1.1) until 2026-12-31". */
export function currencyRuleLabel(rule: PricingRuleLike): string {
  const pairs = isRecord(rule.config_json.pairs)
    ? Object.entries(rule.config_json.pairs).map(([pair, rate]) => `${pair} ${plain(rate)}`)
    : [];
  const ends = rule.config_json.expires_on;
  const until = ends === undefined ? "" : ` until ${plain(ends)}`;
  return `${rule.rule_ref} (${pairs.join(", ")})${until}`;
}

/** The kind of the rule already using this reference, if it differs; the API then refuses. */
export function otherKindInUse(
  rule: PricingRuleLike,
  rules: readonly PricingRuleLike[],
): string | null {
  const inUse = rules.find(
    (other) =>
      other.rule_ref === rule.rule_ref &&
      other.status === "approved" &&
      other.rule_kind !== rule.rule_kind &&
      // Quotes never use old standalone tax rules, so they do not hold a reference.
      other.rule_kind !== "tax",
  );
  return inUse?.rule_kind ?? null;
}

/** The version in use that approving this draft would replace. */
export function replacedVersion(
  rule: PricingRuleLike,
  rules: readonly PricingRuleLike[],
): string | null {
  const inUse = rules.find(
    (other) =>
      other.id !== rule.id && other.rule_ref === rule.rule_ref && other.status === "approved",
  );
  return inUse?.rule_version ?? null;
}
