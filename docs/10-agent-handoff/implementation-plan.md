# Coding agent implementation plan and acceptance checklist

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

## How to use this kit
Copy the Markdown kit into `docs/` of a new repository (preserve paths). Copy root `AGENTS.md` to repository root and adjust document links if required; keep docs copy for reference. Start with charter, SRS, SAD, pricing, AI security, tests and release gates. Do not assume code exists. First create implementation plan with file tree, dependencies, risks, human approvals and test map.

## Incremental milestones
| Milestone | Implementation | Required validation |
|---|---|---|
| M0 | inspect repo, scaffold, pinned tools, Compose, CI, env template | clean build, no secrets, local only |
| M1 | OIDC mock/dev adapter, tenant models, migrations, RLS, roles | TC-01–03, two-tenant negative tests |
| M2 | inbox synthetic adapter, storage quarantine, outbox, job state | TC-04/05/21, duplicate and crash replay |
| M3 | typed inquiry extraction, evidence, correction UI, mock model gateway | TC-06–08, TC-32, manual fallback |
| M4 | rate import and publish, deterministic pricing, quote draft | TC-11–13, golden fixture, no model arithmetic |
| M5 | distinct reviewer, immutable approval, export, audit | TC-14/15/19, synthetic vertical slice |
| M6 | docs, shipment/exception, usage, dashboard | TC-09/10/16–18/22 |
| M7 | privacy, load, accessibility, restore and security review | TC-20/28–36, G1/G2 evidence |

## Agent work contract
For each milestone: read relevant documents, propose minimal change, identify tests and security impact, implement locally using synthetic fixtures, execute available tests, report actual output and blockers, update docs/RTM, stop for human review. Never deploy, buy services, connect real accounts, run destructive migrations, access secrets or use unauthorized data without explicit approval. Do not mark tests pass without execution. If blocked by credential/provider, use a labeled mock and document missing real integration. Never weaken a safety gate for convenience.

## Acceptance checklist for first vertical slice
- [ ] Two tenants with RLS and role tests.
- [ ] Signed/mock inbound event persists once and scans attachments before extraction.
- [ ] Missing fields remain unresolved with evidence and manual correction.
- [ ] Synthetic approved rate reproduces Decimal golden quote total 1300.00 USD.
- [ ] Different reviewer approves immutable revision; edit/expiry blocks export.
- [ ] No outbound send, tracking, booking, customs or payment endpoints enabled.
- [ ] Job retries bounded; audit and quota events deduplicated.
- [ ] Clean local setup, CI evidence, known limitations and rollback documented.

All items unchecked until implementation evidence exists. First commit target is documentation and scaffold, not production launch.
