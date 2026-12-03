# Deterministic pricing engine specification

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Domain advisor / backend lead |
| Status | Proposed baseline — review required |

## Boundary
AI extracts shipment facts and suggests eligible rate candidates; the pricing engine alone produces charges. All published rate rows and rules are versioned and approved by a reviewer distinct from importer. No live market rates inferred by LLM. Firm quote blocked until required fields and all configured charges are resolved.

## Rate import contract
CSV columns: rate_ref, carrier_ref, mode, origin_namespace, origin_code, destination_namespace, destination_code, service, basis, min_qty, max_qty, currency, unit_amount, minimum_charge, effective_from, effective_to. Optional surcharge_rule_ref and volumetric_divisor_ref are separate approved configuration. Reject formulas/executable payloads, unknown codes, negative rates, overlapping same-priority bands, invalid interval and currency, missing rules. Preview row-level errors; publish atomically or reject; store source hash and mapping version.

## Calculation steps
1. Validate confirmed inquiry revision, mode, service, route, units, ready date and timezone. Normalize to approved basis; no default unit from LLM.
2. Determine chargeable basis with versioned rule: air may use max(gross kg, volumetric kg) with configured divisor and rounding; FCL per container type; LCL weight/measure rules customer-specific. Unsupported basis → block. Do not assume universal divisor.
3. Filter approved rates for mode/route/service/band, effective period and quote validity; if several eligible candidates, present them or use explicit configured ranking. No silent tie selection.
4. Apply approved minimum, surcharges, handling, markup or margin rule (distinct definitions), approved FX snapshot and tax rules. Missing mandatory rule → block. No unapproved currency conversion.
5. Calculate using Decimal, quantize each charge to currency minor unit under configured rounding, sum displayed lines; include rate row IDs, inputs, rule version, FX/tax source, timestamp and expiry. Revalidate expiry on approval/export.

## Synthetic golden test (not commercial freight rate)
Confirmed air cargo gross 350 kg, volume 1.5 m³; synthetic rule divisor 6000 cm³/kg gives volumetric 250 kg → chargeable 350 kg. Approved USD rate 3.00/kg, min 100, handling 100, fixed fuel 50, markup 100, tax explicitly 0 for this synthetic fixture. Freight 1,050; total 1,300.00. Actual carrier pricing may differ. Golden assertions: 350 kg; line totals 1050,100,50,100; total 1300.00; immutable hash. Missing dimensions with rule requiring volume blocks firm quote. Expired rate blocks export. Half-cent rounding test and currency mismatch test required.

## Financial controls
No self-approval; price edits create new revision; quote approval references exact hash and expiry. Store financial numbers as Decimal strings on API. Quote is a draft commercial offer, not booking or payment. Reviewer confirms commercial terms, validity and recipient before manual export/send. Real rate rules require domain advisor sign-off.
