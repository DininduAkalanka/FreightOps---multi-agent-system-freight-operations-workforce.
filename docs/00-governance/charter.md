# Project charter and delivery mandate

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Founder / product lead |
| Status | Proposed baseline — review required |

## Mandate
Build a secure, multi-tenant freight operations assistant for independent freight forwarders, initially reducing the work required to turn inbound email and attachments into a reviewed quotation. The application complements, rather than replaces, an ERP/TMS. The first outcome is a paid pilot using a single authorized operations inbox and a customer-approved rate sheet.

| Item | Baseline |
|---|---|
| Sponsor | Founder (appointment pending) |
| Delivery lead | CTO / founding engineer |
| Design partners | 3–5 target companies; none confirmed |
| Initial geography | Sri Lanka; international expansion after validation |
| Schedule | 12-week planning hypothesis for a small team, not a commitment |
| Financial guardrail | Set monthly infrastructure/AI limits before any paid deployment |
| Success | At least 3 paid pilots targeted; measured handling-time reduction ≥40%; no unapproved external actions |

## Scope and boundaries
P0: tenant membership, inbox ingestion, RFQ extraction, document evidence, approved rate import, deterministic quote draft, human review, audit, usage and pilot metrics. P1: native email connectors, approved send, tracking, exception handling. P2: invoice matching, ML, ERP adapters. P0 includes local mock delivery and manual copying of approved drafts, not automatic outbound delivery. Payments, customs filing, issuance of legally binding transport documents, carrier bookings and autonomous external writes are excluded.

## Governance
Founder owns scope and budget; CTO owns architecture and release; security/privacy owner may stop unsafe releases; domain advisor approves freight rules; pilot manager owns onboarding; QA lead owns independent acceptance evidence. One person may hold several roles, but approval and independent review of high-risk changes must not be self-attested. Appoint a second reviewer before production.

## Stage gates
G0: interviews and signed design-partner data agreement; G1: synthetic vertical slice with security tests; G2: shadow-mode authorized pilot with documented safeguards; G3: controlled paid pilot following acceptance; G4: production expansion only after operational, legal and commercial review. No gate is currently passed.

## Change control
Record scope changes as issue + impact assessment + decision + updated requirements/tests. Stop development if a proposed action needs unapproved external access. Every milestone must have a reproducible demo, tagged source revision and evidence of test outcomes. See [release gates](../07-delivery/release-management.md).
