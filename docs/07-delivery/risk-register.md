# Project, commercial and operational risk register

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Founder / CTO |
| Status | Proposed baseline — review required |

Likelihood/impact are provisional 1–5 estimates; score product, not measured probability. Review weekly in pilot and at every gate.

| ID | Risk | L | I | Score | Mitigation / trigger | Owner |
|---|---|---:|---:|---:|---|---|
| RISK-01 | Buyers already satisfied with competitors | 4 | 4 | 16 | interview, compare actual alternatives; pivot if no paid pilots | founder |
| RISK-02 | Bespoke rate formats and rules | 4 | 4 | 16 | one approved template, domain advisor; defer unsupported modes | product |
| RISK-03 | AI critical field error | 4 | 5 | 20 | evidence, human review, eval gate; pause affected workflow | AI lead |
| RISK-04 | Cross-tenant exposure | 3 | 5 | 15 | RLS, scoped objects, independent tests; stop and incident | security |
| RISK-05 | Mail or carrier API access denied | 4 | 3 | 12 | forwarding/manual P0, contracts first | integration |
| RISK-06 | Poor margins / support burden | 4 | 4 | 16 | per-tenant cost, cap, standard onboarding; reprice or narrow | founder |
| RISK-07 | Data transfer restrictions | 3 | 5 | 15 | provider DPA, counsel, region approval; block data transfer | privacy |
| RISK-08 | Provider outage / lock-in | 3 | 4 | 12 | manual fallback, approved gateway, budget and exit plan | platform |
| RISK-09 | Financial calculation error | 3 | 5 | 15 | Decimal rules, approved snapshots, golden tests; stop quotes | pricing |
| RISK-10 | Founder capacity and missing advisor | 4 | 4 | 16 | narrow vertical slice, appoint independent reviewer and domain lead | founder |
| RISK-11 | Backup or deletion failure | 3 | 5 | 15 | restore drills, deletion ledger, hold review | SRE |
| RISK-12 | Trademark/domain conflict | 2 | 3 | 6 | clearance before launch | founder |

All risks open; controls proposed. Impact 5 requires explicit independent review regardless of score. No acceptance of unauthorized access, unapproved effects or known critical security flaws. Add due date, actual evidence, residual rating, decision and reviewer during execution.
