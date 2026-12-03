# REST API contract and error conventions

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Backend lead |
| Status | Proposed baseline — review required |

## Conventions
Base `/api/v1`; JSON UTF-8; OIDC-authenticated session or scoped access token. Tenant from verified active membership, never trust arbitrary client tenant header. Use request/correlation ID, CSRF for cookie-authenticated mutations, strict schema, rate limits and bounded cursor pagination (default 25, max 100). POST mutation accepts Idempotency-Key; store request hash, tenant, actor, route and response; same key/different payload → 409. Update requires If-Match/version. Async operations return 202 + job ID. No provider secrets in responses.

| Method / route | Purpose | Actor / phase |
|---|---|---|
| GET /me, /memberships | Identity and tenant context | member P0 |
| POST /memberships/invitations | Invite authorized role | admin P0 |
| DELETE /memberships/{id} | Revoke membership | admin P0 |
| POST /inbound-aliases | Configure verified routing | admin P0 |
| POST /webhooks/email/{provider} | Verify provider signature, dedupe and persist | provider P0 |
| GET /emails, /emails/{id} | Inbox and sanitized details | coordinator P0 |
| POST /documents | Register quarantined upload | coordinator P0 |
| POST /documents/{id}/complete | Verify uploaded content, queue scan | coordinator P0 |
| GET /documents/{id} | Document state and authorized evidence | member with access P0 |
| GET /inquiries/{id} | Current revision and evidence | coordinator P0 |
| PATCH /inquiries/{id} | Create corrected revision | coordinator P0 |
| POST /inquiries/{id}/confirm | Confirm exact revision | coordinator P0 |
| POST /rate-imports | Validate CSV into draft | pricing P0 |
| POST /rate-versions/{id}/publish | Approve rate version | distinct reviewer P0 |
| POST /quotes | Calculate draft from confirmed inquiry | coordinator/pricing P0 |
| GET /quotes/{id} | Quote revisions and totals | authorized member P0 |
| POST /quotes/{id}/submit | Submit current revision | creator P0 |
| POST /approvals/{id}/decision | Approve/reject exact revision | distinct reviewer P0 |
| GET /quotes/{id}/export | Approved draft only | authorized member P0 |
| GET/POST /customers, /shipments | List/create | coordinator P0 |
| PATCH /shipments/{id} | Manual state edit | coordinator P0 |
| GET /exceptions | Review list | coordinator P0 |
| POST /exceptions/{id}/resolve | Evidence and resolution | assigned authorized member P0 |
| GET /jobs/{id} | Job status | authorized member P0 |
| POST /jobs/{id}/retry | Safe retry after failure review | operator P0 |
| GET /audit, /usage, /metrics | Scoped reporting | admin/manager P0 |
| POST /exports, /deletion-requests | Privacy workflow | admin P0 |
| POST /integrations, /quotes/{id}/send | OAuth and approved send | P1 disabled |
| GET /shipments/{id}/tracking | Observed events and staleness | P1 disabled |

## Example: quote creation
```json
{"inquiry_id":"00000000-0000-4000-8000-000000000001","inquiry_revision":2,"rate_version_id":"00000000-0000-4000-8000-000000000002","currency":"USD"}
```
201 example: `{"id":"00000000-0000-4000-8000-000000000003","revision":1,"status":"draft","currency":"USD","total":"1300.00","version":1}`. Example synthetic only. If critical field missing return 422, not guessed value. Exact rate and line item data are part of quote GET response. API implementation must publish generated OpenAPI and run contract diffs; this Markdown is the logical contract, not a complete machine-readable OpenAPI spec.

## Error model (RFC 9457 style)
```json
{"type":"https://example.invalid/problems/rate-unavailable","title":"No eligible approved rate","status":422,"code":"RATE_UNAVAILABLE","detail":"Select a valid rate for the confirmed route and weight.","trace_id":"demo-trace","errors":[{"field":"rate_version_id","reason":"expired"}]}
```
400 malformed; 401 not authenticated; 403 role denied; 404 missing/not visible cross-tenant resource; 409 conflict or stale version; 413 too large; 415 unsupported MIME; 422 business validation; 429 limit (Retry-After when applicable); 503 degraded provider. Never reveal internal paths, prompts, credentials or another tenant's existence. Paginated response `items`, `next_cursor` (opaque signed/filter-bound), `has_more`.

## Webhook contract
Verify signature on raw body and timestamp, replay window, provider account and alias mapping before accepting. Return 2xx after durable persistence, not after AI work. Reject unknown tenant/alias without disclosure. Duplicate → 2xx no duplicate job. Protect raw MIME and scan files before parsing. Provider-specific format remains pending vendor selection.
