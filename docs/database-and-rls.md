# Multi-Tenant PostgreSQL 16 & Row-Level Security Design

**Scope:** Physical isolation, least-privilege role separation, connection pool hygiene, append-only auditing, `pgvector` SOP isolation, immutable outbound locks, OAuth mail/tracking isolation, invoice variance non-payment constraints, and deletion tombstone integrity one inquiry per source email (`0013`) across migrations `0001`–`0013`.

---

## 1. Logical Entity-Relationship Model

```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : contains
  USER ||--o{ MEMBERSHIP : holds
  ORGANIZATION ||--o{ INBOUND_ALIAS : routes
  ORGANIZATION ||--o{ STORED_OBJECT : owns
  ORGANIZATION ||--o{ EMAIL : receives
  STORED_OBJECT ||--o{ EMAIL : backs_raw
  EMAIL ||--o{ DOCUMENT : includes
  STORED_OBJECT ||--o{ DOCUMENT : backs_file
  ORGANIZATION ||--o{ JOB : schedules
  JOB ||--o{ OUTBOX_EVENT : emits
  ORGANIZATION ||--o{ AUDIT_EVENT : records
  ORGANIZATION ||--o{ IDEMPOTENCY_RECORD : tracks

  EMAIL ||--o| INQUIRY : originates
  INQUIRY ||--o{ INQUIRY_REVISION : versions
  INQUIRY ||--o{ QUOTE : generates
  RATE_VERSION ||--o{ RATE_ROW : defines
  QUOTE ||--o{ QUOTE_REVISION : versions
  QUOTE_REVISION ||--o{ APPROVAL : reviewed_by

  ORGANIZATION ||--o{ CUSTOMER : manages
  CUSTOMER ||--o{ SHIPMENT : owns
  SHIPMENT ||--o{ DOCUMENT : links
  SHIPMENT ||--o{ EXCEPTION : raises
  ORGANIZATION ||--o{ PRIVACY_EXPORT : generates
  ORGANIZATION ||--o{ DELETION_TOMBSTONE : retains
  ORGANIZATION ||--o{ KNOWLEDGE_DOCUMENT : stores
  KNOWLEDGE_DOCUMENT ||--o{ KNOWLEDGE_CHUNK : indexes
  QUOTE_REVISION ||--o{ OUTBOUND_EFFECT : dispatches
  ORGANIZATION ||--o{ MAIL_OAUTH_CONNECTION : connects
  SHIPMENT ||--o{ TRACKING_EVENT : observes
  QUOTE ||--o{ INVOICE_RECONCILIATION : audits
```

---

## 2. Four-Layer Multi-Tenant Isolation Model

| Layer | Enforcement Mechanism | Why It Matters |
|---|---|---|
| **1. Least-Privilege DB Roles** | `infrastructure/postgres/init-roles.sh` provisions `freightops_app` with `NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS`. | Application code physically cannot alter schema, bypass RLS, or truncate audit/tombstone tables even under SQL injection. |
| **2. `FORCE ROW LEVEL SECURITY`** | Every tenant-owned table enables `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` keyed on `tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid`. | Missing or empty tenant context evaluates to `NULL` and returns **zero rows** (`fail closed`). |
| **3. Composite `(tenant_id, id)` Keys** | Child tables (e.g., `documents`, `inquiry_revisions`, `quote_lines`, `approvals`, `shipments`) use composite foreign keys referencing parent `(tenant_id, id)`. | Prevents cross-tenant IDOR/reference bugs at the PostgreSQL foreign-key constraint level. |
| **4. Pool & Transaction Hygiene** | SQLAlchemy pool `checkin` hook runs `rollback() -> RESET ALL -> commit()`, paired with an `after_begin` listener re-binding `SET LOCAL app.current_tenant_id` across sequential transactions in one request. | Eliminates stale tenant GUC leaks across pooled connections *and* prevents silent `INQUIRY_NOT_FOUND` failures after mid-request commits (resolved in `0008`). |

---

## 3. Controlled Pre-Tenant Webhook Lookup (`0008`)

Inbound email webhooks arrive before an authenticated user JWT exists:
1. The webhook handler first validates HMAC-SHA256 signatures and timestamp replay windows on the raw request.
2. Within an explicit short lookup transaction, `set_inbound_alias_lookup_rls_context` sets `app.inbound_alias_lookup = 'on'` (migration `0008_inbound_alias_webhook_rls.py`), granting narrow `SELECT` visibility on active `inbound_aliases` by alias address.
3. Once resolved, the session switches strictly to `set_tenant_rls_context(tenant_id)` for durable email/outbox persistence—never leaking alias ownership across tenants.

---

## 4. Append-Only Audit & Deletion Tombstones

- **Immutable Audit Ledger (`audit_events`):** PostgreSQL grants `SELECT, INSERT` only to `freightops_app` (`UPDATE`, `DELETE`, `TRUNCATE` explicitly revoked). `audit/service.py` recursively scrubs bearer tokens, `secret=`, `password=`, and signed query parameters before persistence.
- **Privacy Erasure & Backup Restore Reconciliation:**
  - `POST /api/v1/deletion-requests/{id}/execute` enforces MFA + `tenant_admin` membership and checks `legal_hold` (`409 LEGAL_HOLD_ACTIVE`).
  - When approved, PII in `emails`/`documents` is scrubbed to `[REDACTED_BY_DELETION_REQUEST]` and an immutable row is written to `deletion_tombstones` (`UPDATE`/`DELETE` revoked in Postgres).
  - After restoring an earlier database snapshot (`POST /api/v1/privacy/restore-reconcile`), the service replays active `deletion_tombstones` so previously deleted personal data is deterministically re-scrubbed and never resurrected.
