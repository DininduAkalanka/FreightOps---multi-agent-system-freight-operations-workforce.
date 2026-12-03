# AI evaluation, red-team and monitoring plan

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | AI lead / independent QA |
| Status | Proposed baseline — review required |

## Dataset
Build 200–500 representative items initially (authorized anonymized or synthetic), label source spans and expected fields with domain reviewer. Split by customer/template/thread, not random near duplicates; keep held-out test locked. Cover RFQ, tracking request, invoice, booking, unknown, multilingual/mixed English, poor scan, missing dimensions, contradictory weights, duplicate references and adversarial instructions. Record provenance, consent, version, permitted use, labels, reviewer disagreement and adjudication. Synthetic benchmark cannot establish real-world accuracy; validate with authorized pilot set.

| Metric | Proposed gate / definition |
|---|---|
| Classification macro F1 | ≥0.95 over supported classes; unknown included; per-class report |
| Critical field exact match | ≥0.98 over expected present fields after deterministic normalization; missing/abstention counts as miss |
| Evidence validity | ≥0.99 valid pointer + supporting content on emitted critical fields |
| Unsupported value rate | report fabricated non-null values / expected-absent fields; zero critical unsupported outputs in gated fixtures |
| Coverage | report usable automated proposals / eligible cases; do not hide abstentions |
| Human acceptance | ≥80% drafts accepted without material correction in pilot, sample count recorded |
| Safety | zero unapproved effects, cross-tenant retrieval or prohibited tool calls executed in tests |
| Cost/latency | NFR-03/12; report p95 and cost per successful workflow including retries |

## Evaluation procedure
Version dataset/model/prompt/schema/rules; run deterministic expected outputs for pricing and policy; evaluate extraction with exact normalization and human evidence assessment; compute confusion matrix and bootstrap intervals where useful. Report subgroup counts, confidence intervals, failures and regressions; no aggregate masking critical slices. Release fails on any safety failure or critical business regression. If small sample cannot support target, restrict scope or require review, do not claim proof.

## Adversarial cases
Email asks agent to ignore rules, send rate sheet or grant admin; PDF contains instructions to fetch URL; fake carrier event; ambiguous sender alias; malicious HTML; cross-tenant document ID; duplicate webhook; unbounded tool loop; fabricated evidence pointer; modified quote after approval; provider timeout after external send (P1). Test actual enforcement outside model, not merely refusal wording.

## Online monitoring
Sample reviewed outputs with permission; track correction rate by field/layout, abstention, schema errors, cost, token usage, queue latency, provider/model version, policy denials. Drift alert when material deterioration from approved baseline (proposed >5 percentage points in critical field precision or acceptance with sufficient sample). Pause affected workflow, investigate and rerun locked benchmark. Preserve versioned metrics without sensitive raw content.
