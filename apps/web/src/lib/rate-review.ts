/**
 * Rate review display rules (FR-11). Dependency-free for `node --test`.
 */

const ROW_FIELD = /^row\[([0-9]{1,7})\]\.([a-z_]{1,40})$/;

/** "row[3].unit_amount" becomes "Row 3, unit amount". Row numbers count the header as row 1. */
export function describeRateImportError(problem: { field: string; reason: string }): string {
  const match = ROW_FIELD.exec(problem.field);
  const row = match?.[1];
  const column = match?.[2];
  return row && column
    ? `Row ${row}, ${column.replaceAll("_", " ")}: ${problem.reason}`
    : problem.reason;
}

export type RateValidity = "current" | "future" | "expired";

/** Compares ISO dates, both bounds inclusive. */
export function rateValidity(from: string, to: string, today: string): RateValidity {
  if (to < today) return "expired";
  return from > today ? "future" : "current";
}
