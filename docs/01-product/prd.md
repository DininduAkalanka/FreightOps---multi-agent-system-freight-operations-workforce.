# Product requirements document (PRD)

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Product lead |
| Status | Proposed baseline — review required |

## Problem and target user
A freight coordinator receives RFQs and shipping documents, copies information into spreadsheets or a TMS, verifies details, checks rates, prepares replies and follows up. The pain is repetitive handling, incomplete information, duplicated work and inconsistent quote response time. Target: independent forwarders with 5–50 staff, authorized shared inbox, air/ocean cargo, customer-managed rates. This segment and willingness to pay are hypotheses.

## Jobs to be done
| Persona | Job | Success signal |
|---|---|---|
| Operations clerk | Turn a message into a usable inquiry | Correct fields, evidence, fewer manual steps |
| Pricing officer | Produce a quote using approved rates | Reproducible price, no expired rates |
| Operations manager | Review exceptions and workload | Prioritized queue, clear owners |
| Tenant admin | Connect authorized data and control access | No unauthorized users or connections |
| Finance (later) | Detect invoice variance | Reviewable discrepancy with source |

## MVP experience
1. Admin creates tenant, invites users and configures a forwarding address. 2. Coordinator opens an inbound message with linked attachments. 3. AI extracts fields with source pointers; missing and conflicting fields remain unresolved. 4. User corrects and confirms the RFQ. 5. Rate engine selects eligible approved rates; employee checks calculations. 6. Reviewer approves an immutable quote revision; employee can copy/export draft for manual sending. 7. System records timestamps and outcomes. No automated send in P0.

| Capability | Priority | Exit criterion |
|---|---|---|
| Tenant / RBAC | P0 | Negative cross-tenant tests pass |
| Smart inbox | P0 | Deduplicated, quarantined inputs, review queue |
| RFQ and document extraction | P0 | Evidence and field-level review |
| Approved rates / quote | P0 | Decimal pricing tests pass; no missing/expired rates silently used |
| Approval / audit | P0 | Immutable revisions and attributable decisions |
| Shipment workspace | P0 | Manual create/link and exception notes |
| Native connectors, tracking, outbound | P1 | Provider agreements, scopes, release approval |
| Invoice reconciliation, predictive ML | P2 | Ground-truth validation, finance review |

## Non-goals and UX principles
No ERP replacement, unrestricted agent, customs filing, payments, live booking or fake integrations. Distinguish source facts, AI suggestions and operator-confirmed data. Use review rather than hiding ambiguity; show reason for every blocked action; allow keyboard workflows.

## Metrics and guardrails
Primary: median active handling time per valid RFQ, compared with baseline by workflow mix. Secondary: time to first human-approved quote, field acceptance, missed inquiries and rework. Countermetrics: incorrect critical fields, security events, external action violations, costs per successful RFQ and reviewer workload. Pilot goal ≥40% reduction, not an achieved claim. Do not count time waiting on customers as handling time.

## Open product questions
Which rate sheets dominate? Who can approve pricing? Which languages and document layouts are common? Which customer data can be used with external model providers? What price and integration burden are acceptable? Validate before expanding scope.
