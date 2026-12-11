# REST API Contract & Deterministic Pricing Specification

**Machine-Readable Contract:** [`specs/openapi.generated.json`](../specs/openapi.generated.json) (**79 verified paths**, diff-checked on every test run via `test_tc34_openapi_contract_matches_generated_snapshot`).

---

## 1. API Design & Concurrency Conventions

- **Base Path & Auth:** `/api/v1` with bearer OIDC verification and `X-Tenant-ID` validated strictly against active database memberships (`403`/`404` on mismatch—never trusts unverified headers).
- **RFC 9457 Problem Details (`core/errors.py`):** Structured `application/problem+json` error payloads include `type`, `title`, `status`, `code`, `detail`, `trace_id`, and safe `errors[]` without leaking internal paths, secrets, or cross-tenant existence.
- **Client Error Rendering (`apps/web/src/lib/api-problem.ts`):** The workspace parses every failed response into a typed `ApiProblemError` (`status`, `code`, `detail`, `trace_id`, `Retry-After`) and maps it to UX states (permission denied, conflict, validation, rate-limited, AI quota paused, unavailable). Only JSON problem bodies are read; raw HTML/text is never shown, and details are length-bounded and control-character free.
- **Offline & Unsaved-Change States (`apps/web/src/lib/use-browser-state.ts`):** Requests that fail before any HTTP response (offline, DNS, reset) surface as a typed `network` problem naming the action, and tell the user to reload and confirm state before retrying (a lost response does not prove a write failed). Caller aborts are not reported as outages. A live status banner announces loss of connectivity. Editable drafts (inquiry corrections, unimported rate sheets) register with an unsaved-changes guard: tab, tenant and persona switches ask for confirmation, and page unload triggers the browser's leave-page prompt.
- **Inbox Triage (`GET /api/v1/emails`):** Each row carries `linked_inquiry_id` (latest inquiry extracted from the message, looked up within the caller's tenant) and `review_reasons`, a list of fixed codes (`scan_pending`, `attachment_blocked`, `unclassified`, `unknown_type`, `inquiry_review_required`) derived from stored state only, so no message or model text is echoed. Optional `scan_state` and `classification` query filters are allowlisted; any other value returns RFC 9457 `422`. Pages use signed cursors bound to tenant, route and the active filters; a cursor reused under different filters returns `400 INVALID_CURSOR`. The workspace appends further pages on demand.
- **Document List (`GET /api/v1/documents`):** Newest-first document status and scan metadata for coordinators, pricing officers, reviewers and managers, with an allowlisted `scan_state` filter and signed cursors bound to it. File content and storage keys are never returned.
- **Document Upload (`POST /api/v1/documents`, then `/documents/{id}/complete`):** The workspace registers the file, then sends its bytes with the short-lived `X-Upload-Token`. Browser checks on type, size and name only avoid wasted uploads; the server inspects the actual bytes and blocks unsafe or mislabelled files with a reason code.
- **Document Mismatch Resolution (`POST /api/v1/exceptions/{id}/resolve`):** For `document_mismatch` exceptions, `resolution_evidence` may carry `{"decision": "confirm_value", "document_id": ...}` or `{"decision": "not_comparable"}`. The server copies the confirmed value from its own stored evidence and rejects anything else with `422 INVALID_RESOLUTION_EVIDENCE`. Extraction requires the stored object's scan to be `clean` and the document to be `ready_for_extraction`.
- **Exception Assignment (`POST /api/v1/exceptions/{id}/assign`):** `GET /api/v1/exceptions/assignees` lists the active members who can work on exceptions, without contact details. Anyone who can work on exceptions may assign or reassign an open one, and every change is kept in its history. Once assigned, only that member or a manager can resolve it; others receive `403 EXCEPTION_ASSIGNED_TO_ANOTHER`.
- **Document Processing (`POST /api/v1/documents/{id}/extract`, `/documents/{id}/link-shipment`, `/documents/compare`):** Coordinators, reviewers and managers supply the document's text (files are not read automatically yet), confirm its shipment and compare 2 to 10 distinct documents. Every step requires a passed security scan. Extraction never changes an existing shipment link; a conflicting reference opens a review exception instead. Repeating an unchanged comparison returns the earlier exception in `exceptions_already_recorded`.
- **Admin Workspace (`apps/web/src/lib/admin-workspace.ts`):** Tenant administrators and managers see workspace members (`GET /api/v1/memberships/tenant`), the monthly AI limit (`GET /api/v1/usage`) and the append-only audit trail (`GET /api/v1/audit`), each paged with signed cursors. The view never renders the audit change payload. `used_this_period` totals every event in the period, while `events` lists only the latest 100.
- **Sensitive Actions (recent sign-in):** Role changes (`PATCH /api/v1/memberships/{id}`), invitations, removals, inbound aliases, AI limit changes (`PUT /api/v1/usage/quota`), privacy exports and deletions, and mailbox connections require MFA and an interactive sign-in within `REAUTH_MAX_AGE_SECONDS` (default 900), read from the OIDC `auth_time` claim. Otherwise the API returns `403 REAUTHENTICATION_REQUIRED`. A token without `auth_time` is never treated as recent.
- **Member Invitations (`/api/v1/memberships/invitations`):** Tenant administrators list, create and cancel invitations (`GET`, `POST`, `DELETE /{id}`) and remove members (`DELETE /api/v1/memberships/{id}`). No email is sent: the administrator shares an invitation code, and `POST /{id}/accept` works only for a person signed in with the invited address, which the identity provider must report as verified (OIDC `email_verified`); otherwise the API returns `403 EMAIL_NOT_VERIFIED`. Expired invitations do not block a new one, and removing a member cancels any pending invitation for their address.
- **Workspace List Paging (`apps/web/src/lib/list-paging.ts`):** Every paged list offers "Load more" while the server returns a `next_cursor`. Cursors stay opaque and are never built in the browser. After a change, a list is re-read with a page size large enough to keep the rows already loaded, up to the server maximum of 100.
- **Review Queue Evidence (`apps/web/src/lib/approval-evidence.ts`):** Opening an approval request loads the quote and selects the bound revision by `quote_revision_id` (never by position). The reviewer sees line items, totals, rule version, rate source, requester and expiry; Approve is enabled only for a pending request whose loaded revision matches its `revision_num` and `payload_hash`, while Reject stays available. The decision reason resets per request so a rationale cannot be applied to a different quote. The server still re-checks hash, version, expiry, distinct reviewer and membership.
- **Shipment Detail & Milestone History (`GET /api/v1/shipments/{id}/history`):** Manual milestones are projected from the tenant's append-only audit trail (`shipment.created` / `shipment.updated`). Only allowlisted, format-checked fields are returned (`event`, `from_status`, `to_status`, `version`, `actor_user_id`, `recorded_at`), never the raw audit delta. The response is bounded at 500 events with a `truncated` flag. The workspace detail view adds customer, route, status, ETA (never estimated), owner, linked documents (bounded to 20 lookups) and exceptions raised on the shipment or its linked documents.
- **Quote Recalculation (`POST /api/v1/quotes/{id}/recalculate`):** Coordinators, pricing officers and managers add a revision from the latest confirmed inquiry and a chosen published rate. Earlier revisions are kept, a pending approval is withdrawn, and the new revision needs its own approval. Submission, decision and recalculation lock the quote, so they cannot overlap.
- **Quote Editor Evidence (`apps/web/src/lib/quote-evidence.ts`):** The quote editor shows the rate version, pricing rules, inquiry revision, calculation inputs, line basis and rate source, subtotal, expiry and draft preview of the latest immutable revision. Inputs come from an allowlist of `input_snapshot` keys and are never recalculated in the browser. Clarification revisions list their missing or blocked fields and show "No price" instead of the stored zero placeholder.
- **Idempotency (`core/idempotency.py`):** `POST` mutations accept `Idempotency-Key` bound to `(tenant_id, actor, route, SHA-256 request_hash)`, returning cached identical responses on replay or `409 Conflict` when reused with a different payload.
- **Optimistic Concurrency:** Mutable workflows (`inquiries`, `quotes`, `shipments`) require `If-Match` / `expected_version` (`409` on stale concurrent update).
- **Opaque Signed Cursor Pagination (`core/pagination.py`):** Bounds page sizes and binds pagination cursors with HMAC-SHA256 signatures pinned to active filter parameters.
- **Request Rate Limiting (`core/rate_limit.py`, `SEC-12`):** Token-bucket limits per caller return `429 RATE_LIMITED` (`application/problem+json`) with a `Retry-After` header (exposed to the browser via CORS).
  - **Caller identity:** SHA-256 digest of the bearer token (raw tokens are never stored or logged); anonymous requests fall back to client IP. `X-Forwarded-For` is honoured only for `RATE_LIMIT_TRUSTED_PROXY_HOPS` trusted proxies, so clients cannot spoof their identity.
  - **Scopes:** `default` (`RATE_LIMIT_DEFAULT_PER_MINUTE`, 600) for general traffic; `strict` (`RATE_LIMIT_STRICT_PER_MINUTE`, 30) for `POST` credential issuance (`/auth/*`) and privacy mutations (`/exports`, `/deletion-requests`, `/privacy/*`). Health, readiness, metrics and CORS preflight are exempt.
  - **Operations:** rejections increment `freightops_http_rate_limited_total{scope}` and feed the `FreightOpsRateLimitSurge` alert; staging/production refuse to start with `RATE_LIMIT_ENABLED=false`. Limits are enforced per API process, so multi-replica deployments pair them with edge limits (load balancer / WAF).

---

## 2. Deterministic `Decimal` Pricing Engine (`quotations/pricing.py`)

Financial math **never runs inside an LLM**. Every quote revision computes deterministically using Python `Decimal` (`ROUND_HALF_UP`):

1. **Confirmed Inputs Only:** Requires a `confirmed` inquiry revision (mode, service, origin/destination, units, ready timestamp). Missing required dimensions/volume or unsupported units return `422` reason codes and remain available for factual clarification drafts—never guessed defaults.
2. **Approved Rate Governance (`rates/importer.py`):**
   - Files of up to 5,000 rows; amounts of up to 14 whole digits and 6 decimal places, quantities 12 and 4. A longer value is refused, never rounded. Up to 100 problems are reported by row and column.
   - The workspace publishes a rate version only from its review view, where the reviewer sees the rows.
   - Pricing officers import tariff CSVs (`rate_ref`, `carrier_ref`, `mode`, route codes, `min_qty`/`max_qty`, `currency`, `unit_amount`, `minimum_charge`, effective window).
   - Importer atomically rejects spreadsheet formulas (`=`, `+`, `-`, `@`), unknown currencies/units, negative amounts, and overlapping same-priority bands.
   - Publishing a draft rate version requires a **distinct reviewer** (`403 SELF_APPROVAL_FORBIDDEN` on creator self-publish).
3. **Golden Verification Walkthrough (`test_tc13_golden_1300_usd_air_pricing_fixture` & Live E2E):**
   - **Input:** Confirmed Air RFQ `FRA -> ORD`, `STANDARD`, gross weight `350 kg`, volume `1.5 m³`, volumetric divisor `6000 cm³/kg`.
   - **Chargeable Weight:** $\max(350,\; \frac{1.5 \times 1{,}000{,}000}{6000}) = \max(350, 250) = 350\text{ kg}$.
   - **Line Items (`Decimal` quantized):**
     - Line freight (`350 kg × 3.00 USD/kg`, min `100.00`): **`1050.00 USD`**
     - Handling fee: **`100.00 USD`**
     - Fixed fuel surcharge: **`50.00 USD`**
     - Markup: **`100.00 USD`**
     - Tax (fixture configured `0`): **`0.00 USD`**
   - **Reproducible Quote Total:** **`1300.00 USD`**, persisted with immutable rate row snapshot and SHA-256 `payload_hash`.

---

## 3. Dual-Control Approval & P0 Export Boundary (`approvals/service.py`)

- **Creator vs. Reviewer Separation:** Submitting a quote locks `payload_hash` and `expires_at`. Approving or rejecting requires MFA and a **different active tenant member** (`403` if creator attempts self-approval; `403` if reviewer membership is revoked before export).
- **Automatic Stale Invalidation:** Editing inquiry inputs or recalculating a quote supersedes pending approvals cleanly (`superseded`).
- **Pre-Approval & Expiry Enforcement:** Attempting `GET /api/v1/quotes/{id}/export` on an unapproved or expired revision fails cleanly (`422`).
- **Explicit P0 Outbound Block:** `POST /api/v1/quotes/{id}/send` is registered solely as a fail-closed guard returning `403 FEATURE_DISABLED_IN_P0`.
