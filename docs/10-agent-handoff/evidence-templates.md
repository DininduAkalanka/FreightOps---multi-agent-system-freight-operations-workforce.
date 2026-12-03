# Implementation evidence and review templates

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | QA / CTO |
| Status | Proposed baseline — review required |

## Design approval
Decision/requirement ID; version; alternatives; rationale; constraints; threat/privacy impact; cost; owner; reviewers; approval date; open conditions; evidence link. Status proposed until signed.

## Pull request evidence
PR/commit; milestone; linked FR/NFR/SEC/TC; summary; migrations/compatibility; changed prompts/models; security impact; tests actually run and output; skipped/failed tests and reason; screenshots; cost; rollback; reviewer. No fabricated logs.

## Test execution record
Test ID; build digest; environment; dataset/model/prompt/rule versions; inputs (synthetic or redacted); expected; actual; pass/fail/blocked; evidence; tester/date; defect; retest. All baseline tests not run.

## AI model evaluation record
Model/provider/version; approved data processing; corpus split/hash; per-class/field metrics and counts; evidence validity; coverage; false positives/abstention; safety results; latency/cost; known gaps; baseline comparison; decision; reviewer; rollback version.

## Production readiness review
Release tag; G0–G4 evidence; RTM; security findings; privacy/DPA; operational dashboards and alerts; backup and measured restore; migration/rollback; customer UAT; support contacts; budget; outstanding risks and decisions; named approvers. Current state not approved.

## Change request / incident / exception
ID; requester; business reason; scope; impact; owner; risk; evidence; proposed change; tests; approval; due date; completion proof. For incident add timeline, affected tenants, containment and notification decision. For risk exception include expiration and compensating controls; cannot waive critical safety or isolation controls.
