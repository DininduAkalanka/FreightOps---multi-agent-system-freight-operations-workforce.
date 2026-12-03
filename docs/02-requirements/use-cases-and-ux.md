# Use cases, UX and accessibility specification

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Product designer / product lead |
| Status | Proposed baseline — review required |

## Navigation and workspace
Overview, Inbox, Inquiries, Quotations, Shipments, Documents, Review Queue, Analytics, Settings. Tenant switcher shows active tenant; never reuse prior tenant query cache. Role-based menu is convenience, not security. Desktop tables support filters, stable pagination, keyboard selection and bulk viewing; destructive bulk operations excluded.

| Screen | Essential content and interactions |
|---|---|
| Inbox | received time, sender, type, linked record, scan status, review reason; filter by assigned/status; original content sanitized |
| Inquiry detail | split source/fields view, source excerpt/page, missing/conflict markers, edit with reason, confirm action |
| Quote editor | rate version, inputs, line items, currency, totals, expiry, missing fields, draft preview |
| Review queue | action type, creator, immutable revision, evidence, approve/reject with reason, optimistic version |
| Shipment | customer, reference, manual milestone history, linked docs, exception list |
| Admin | member roles, alias, limits, export/deletion requests, audit; sensitive actions reauthenticate |

## UC-01 Handle RFQ
Actor coordinator; precondition active membership and safe email. Open message, inspect extracted evidence, correct values, confirm, request quote. Alternate: unknown shipment reference → choose/create manually; missing chargeable weight inputs → draft clarification; expired rate → pricing queue. Postcondition confirmed inquiry version and audit record, no outbound communication.

## UC-02 Review quotation
Actor pricing reviewer distinct from creator; precondition submitted revision and valid rate snapshot. Inspect arithmetic and source; approve with reason or reject. Server rechecks revision, policy, validity and membership. Stale revision returns conflict; approval expiry blocks export. Postcondition immutable decision, export available only if current approved revision.

## UC-03 Resolve discrepancy
Actor coordinator/reviewer; source docs scanned and linked. View mismatched values and unit semantics; confirm correct business field with rationale or mark not comparable. Original documents unchanged. Reopen if new revision changes comparison.

## Accessibility and states
Every screen needs loading, empty, error, permission-denied, offline/stale, quota-paused and partial-success states as applicable. Do not encode status by color alone. Provide visible focus, keyboard access, semantic labels, accessible table headers, error summary and live status messages. Never render raw HTML from email; no remote image loading. Warn before unsaved changes and expose human vs AI provenance. Test at 360px and 1280px, zoom 200%, screen reader and keyboard-only.
