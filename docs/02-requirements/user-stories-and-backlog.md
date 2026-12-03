# User stories, epics and acceptance criteria

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Product lead |
| Status | Proposed baseline — review required |

| Story | Epic / priority | As a… I want… so that… | Acceptance / dependency |
|---|---|---|---|
| US-01 | Foundation P0 | admin, isolated workspace, to protect company data | FR-01–03; negative tenant access tests |
| US-02 | Inbox P0 | coordinator, automatic intake, to avoid repeated copying | FR-04–06; same event twice → one email |
| US-03 | Inquiry P0 | coordinator, extracted fields with evidence, to verify quickly | FR-07–08; missing field shown as unknown |
| US-04 | Docs P0 | coordinator, safe document upload, to read attachments | FR-05,09; malware quarantine; source page |
| US-05 | Docs P0 | reviewer, discrepancies, to correct before quotation | FR-10,18; comparable units and unresolved mismatch |
| US-06 | Pricing P0 | pricing officer, publish reviewed rate sheet, to use valid prices | FR-11–13; invalid rows blocked and version retained |
| US-07 | Quote P0 | coordinator, draft quote, to respond faster | FR-14; rate unavailable → clarification, no firm price |
| US-08 | Approval P0 | reviewer, approve exact revision, to prevent unauthorized pricing | FR-15–16; creator cannot approve; edited revision invalidates |
| US-09 | Shipment P0 | coordinator, link customers and jobs, to organize work | FR-17–18; concurrent edits conflict safely |
| US-10 | Admin P0 | manager, audit and workload, to understand results | FR-19–21; export scoped, counts reproducible |
| US-11 | Reliability P0 | operator, retry failed jobs, to recover safely | FR-22–23; capped retries and deduped usage |
| US-12 | Integration P1 | admin, native mailbox, to avoid forwarding | FR-24; provider approval and revocation test |
| US-13 | Tracking P1 | coordinator, reliable status, to inform customer | FR-25; stale status labeled |
| US-14 | Communication P1 | reviewer, approved sending, to reduce handling | FR-26; ambiguous send stops retry |
| US-15 | Finance P2 | finance officer, charge comparison, to spot overbilling | FR-27; no payment action |
| US-16 | Knowledge P1 | coordinator, cited SOP answers, to avoid searching files | FR-28; abstain when no evidence |

## Definition of ready
Story has owner, scope, acceptance tests, required data and threat assessment, dependency/access approval and design decision where needed.

## Definition of done
Code reviewed, migration reversible or roll-forward plan tested, tests linked, security/privacy impact reviewed, observability and docs updated, accessibility checked, feature flags safe, demo evidence captured. 'Done' is not release approval.

## Delivery order
US-01 → US-02 → US-03 → US-06 → US-07 → US-08 (vertical RFQ slice), then US-04/05/09/10/11. Security and QA are cross-cutting, not a final sprint. Deferred stories must not be exposed as working integrations.
