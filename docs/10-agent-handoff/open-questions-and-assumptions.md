# Assumptions, open decisions and founder review queue

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Founder / CTO |
| Status | Proposed baseline — review required |

| ID | Open decision / assumption | Owner | Required before |
|---|---|---|---|
| Q-01 | Name/trademark/domain availability | founder | commercial launch |
| Q-02 | Actual customer segment, workflow volumes and paid willingness | founder | G0/G3 |
| Q-03 | Freight rate basis, rules, currency and rounding by customer | domain advisor | M4/G2 |
| Q-04 | Supported document layouts, languages, critical fields | AI/domain | M3/G2 |
| Q-05 | Identity provider, email ingestion provider and signature contract | CTO/security | M1/M2 production |
| Q-06 | Model/OCR provider, retention, residency, pricing and evaluation | privacy/AI | G2 |
| Q-07 | Cloud region, deployment topology, budget, backup objectives | CTO/SRE | G2 |
| Q-08 | Tenant roles, separation of duties and staffing in small teams | product/security | G2 |
| Q-09 | Legal agreements, retention, PDPA/other jurisdiction obligations | counsel | G2 |
| Q-10 | SLO targets, support hours and independent security reviewer | CTO/founder | G2/G4 |
| Q-11 | Native mailbox scopes, tracking provider API access and fees | integration | P1 |
| Q-12 | Billing provider, legal entity, taxes, local price and contract | founder/counsel | G3 |

## Decisions made without explicit founder approval
Narrow P0 to forwarding/manual upload and manual export, modular monolith, PostgreSQL RLS, Decimal pricing, distinct reviewer, no live outbound, AWS candidate deployment, proposed retention/limits, 12-week roadmap and pilot targets. These are design recommendations to reduce complexity and risk; review and approve before implementation. All standards references are public summaries, not full conformance audits.

## Evidence gaps
No source code, environment, real customer samples, interviews, API credentials, approved providers, signed contracts, test results, pricing validation or production deployment were provided. This kit cannot establish implementation readiness or security certification. Replace planned values with verified evidence; keep gates closed until then.
