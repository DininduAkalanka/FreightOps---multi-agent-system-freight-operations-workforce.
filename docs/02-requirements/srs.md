# Software requirements specification (SRS)

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO / product lead |
| Status | Proposed baseline — review required |

## Scope, assumptions and conventions
The service provides tenant-isolated workflow support via web UI and API. P0 uses authorized forwarding/manual upload and copy/export of approved drafts. P1/P2 are design placeholders until approved. MUST denotes a release-blocking requirement in its phase. Requirements map to tests in the [traceability matrix](../06-quality/traceability.md). Business rules are in the [domain model](../01-product/domain-workflows.md).

## Functional requirements
| ID | Phase | Requirement / acceptance criterion |
|---|---|---|
| FR-01 | P0 | Authenticate through approved OIDC; expired/revoked session cannot access protected routes. |
| FR-02 | P0 | Users select only active memberships; every API, job and storage access enforces tenant and role. |
| FR-03 | P0 | Tenant admin invites/revokes members and configures a verified inbound alias; revocation prevents new actions. |
| FR-04 | P0 | Ingest email via authenticated provider webhook; persist raw source, dedupe delivery and queue scan. Repeated provider event returns same record. |
| FR-05 | P0 | Accept PDF, PNG, JPEG, EML and approved rate CSV via bounded quarantine flow; reject unsupported or unsafe files. |
| FR-06 | P0 | Classify email into known types or unknown, with reason and review status. |
| FR-07 | P0 | Extract RFQ fields, normalized values and source pointers; unresolved required fields are null/flagged. |
| FR-08 | P0 | Operator can correct and confirm RFQ; retain old versions and reviewer identity. |
| FR-09 | P0 | Extract supported document fields and link to a shipment only after deterministic match or confirmation. |
| FR-10 | P0 | Compare semantically equivalent fields and open review exceptions for mismatches. |
| FR-11 | P0 | Authorized pricing officer imports rate CSV, previews validation, publishes immutable approved versions. |
| FR-12 | P0 | Select eligible rate; blocked quote if required input/rate/FX missing; return reason codes. |
| FR-13 | P0 | Calculate quote with Decimal, rate snapshot, charge breakdown and reproducible rounding. |
| FR-14 | P0 | Create clarification/quotation draft using source facts; never fabricate rate/status. |
| FR-15 | P0 | Reviewer other than creator approves/rejects exact quote revision; edits invalidate pending approval. |
| FR-16 | P0 | Export/copy approved quote draft only; no send integration or external writes enabled. |
| FR-17 | P0 | Operator manages tenant customers and manual shipment records with lifecycle and optimistic concurrency. |
| FR-18 | P0 | Assign, resolve and reopen exception with reason and evidence; maintain history. |
| FR-19 | P0 | Show inbox, review queue, shipment and quote status, active time measurement and usage totals. |
| FR-20 | P0 | Record append-only audit entries for access-sensitive changes, approvals, usage and workflow transitions. |
| FR-21 | P0 | Admin exports authorized tenant records and requests deletion; retention/hold checks applied. |
| FR-22 | P0 | Persist job state and retry transient failures; dead-letter exhausted jobs with safe operator replay. |
| FR-23 | P0 | Enforce per-tenant usage caps with unique metering events; pause AI at limit without disabling manual work. |
| FR-24 | P1 | Native email OAuth connectors use approved scopes, encrypted tokens and revocation. |
| FR-25 | P1 | Track shipments using authorized API, display event source/as-of and stale state; no invented ETA. |
| FR-26 | P1 | Send only approved immutable message payload through gated executor; unknown outcomes require reconciliation. |
| FR-27 | P2 | Compare invoice charges against approved quote; present variance, never authorize payment. |
| FR-28 | P1 | Answer tenant-specific SOP queries with citations or abstention; no broad cross-tenant retrieval. |

## Interfaces
Web browser (desktop-first responsive); HTTPS JSON REST API; signed email provider webhook; private object storage; rate CSV import; AI/OCR provider via allowlisted gateway. Provider integration is conditional on terms, credentials, agreements and sandbox validation.

## Data rules and validation
Dates UTC internally, original timezone retained; money currency + decimal string; weight unit explicit; unsupported currency/unit blocks computation; UUID identifiers are not authorization; source documents are untrusted; pagination bounded. No arbitrary URLs or user SQL. A verified field is distinct from AI-extracted value. Statuses and errors follow the API/data contract.

## Acceptance
P0 passes all P0 functional and safety tests, UAT, restore drill, cost review and signed pilot gate. Deferred items are disabled by default. No requirement is implemented or verified merely by appearing here.
