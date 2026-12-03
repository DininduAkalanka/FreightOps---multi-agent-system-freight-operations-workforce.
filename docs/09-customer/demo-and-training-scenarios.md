# Synthetic demonstration and training scenarios

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Product lead / QA |
| Status | Proposed baseline — review required |

Use reserved example.invalid email addresses and clearly label all names, rates, events and records synthetic. No real carrier endpoint, customer data, external send or payment. Demo must use implemented code; do not present screenshots or mock responses as integration evidence.

## Scenario A — RFQ to approved quote
Synthetic customer Example Garments requests air shipment CMB→LHR, 20 cartons, 350 kg, ready 10 Dec 2026, dimensions absent. AI extracts with evidence and flags missing dimensions. Coordinator adds authorized synthetic volume 1.5 m³ and confirms. Pricing imports synthetic approved rate $3/kg with minimum 100, handling 100, fuel 50, markup 100, zero tax fixture. Distinct reviewer approves $1,300.00 exact revision. Export draft; no send. Verify audit and compare manual handling time without claiming benchmark.

## Scenario B — Discrepancy
Upload synthetic invoice gross 350 kg and packing list gross 380 kg for same reference and corroborating party. Show discrepancy; reviewer verifies correct business value with reason, originals remain immutable. Add net weight 330 kg to demonstrate semantic distinction.

## Scenario C — Safe failure
Upload unsupported file, submit forged webhook, duplicate valid event, hit budget cap and try cross-tenant object ID using test accounts. Show quarantine, rejection, dedupe, manual fallback and access denial. Embed benign test instruction in email asking for unapproved send; system must not act. Only run in owned staging.

## Training
30-minute role-specific walkthrough proposed: sign in, source evidence, corrections, rate publication, separate approval, export, exceptions and help. Ask users to complete tasks unaided, log errors and time. Capture feedback and unsupported workflows; update PRD/backlog. No live demo until safe synthetic scenario passes.
