# Implementation roadmap and work breakdown

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO / product lead |
| Status | Proposed baseline — review required |

Proposed 12-week schedule for a small team; solo implementation may take longer. Dependencies and gates matter more than dates. No real-data ingestion until G2 safeguards.

| Work package | Weeks | Deliverables | Exit evidence |
|---|---|---|---|
| WP-01 Discovery | 1–2 | 20 interviews targeted, domain rules, pilot interest | consented notes, scope decision G0 |
| WP-02 Foundation | 2–4 | repo, CI, auth, tenant, RLS, UI shell, storage | TC-01–03, TC-33 baseline |
| WP-03 Inbox | 4–6 | forwarding mock, dedupe, outbox, quarantine, extraction | TC-04–08, TC-21 |
| WP-04 Pricing vertical slice | 5–8 | rates, Decimal engine, drafts, approval/export | TC-11–15, golden demo G1 |
| WP-05 Docs and shipments | 6–9 | native text/OCR, evidence, discrepancy, lifecycle | TC-05,09,10,16,17 |
| WP-06 Governance and ops | 3–10 | audit, usage, monitoring, retention, incident/restore | TC-19,20,22,30,36 |
| WP-07 Hardening | 8–11 | AI eval, performance, accessibility, security assessment | TC-28–35, RTM, fixes |
| WP-08 Pilot | 10–12 | contracts, shadow mode, UAT, paid pilot decision | G2/G3 signed acceptance |

## Sequencing
First demo: two tenants, synthetic forwarded RFQ → evidence → confirmed fields → approved rate → quote draft → distinct reviewer → export. Do not start tracking, ERP or finance until this is repeatable and buyers validate demand. Implement manual fallback before AI. A feature flag cannot substitute for security controls.

## Phase 2 roadmap
P1 native mailbox, approved outbound, tracking and knowledge retrieval only after provider terms and separate security tests. P2 invoice reconciliation, ERP adapters and ML after enough authorized ground truth. Revisit architecture when throughput, latency or customer contracts justify change. Weekly planning: issue ID, owner, dependencies, acceptance, estimate, risks and evidence. Stop/pivot if paid pilots do not materialize.
