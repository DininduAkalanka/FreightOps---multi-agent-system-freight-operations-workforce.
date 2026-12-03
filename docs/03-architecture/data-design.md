# Logical data model and database design

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Backend lead |
| Status | Proposed baseline — review required |

## Logical ER diagram
```mermaid
erDiagram
  ORGANIZATION ||--o{ MEMBERSHIP : has
  USER ||--o{ MEMBERSHIP : joins
  ORGANIZATION ||--o{ CUSTOMER : owns
  ORGANIZATION ||--o{ EMAIL : receives
  EMAIL ||--o{ DOCUMENT : includes
  EMAIL ||--o{ INQUIRY : originates
  CUSTOMER ||--o{ INQUIRY : requests
  CUSTOMER ||--o{ SHIPMENT : owns
  SHIPMENT ||--o{ DOCUMENT : links
  INQUIRY ||--o{ QUOTE : generates
  QUOTE ||--o{ QUOTE_REVISION : versions
  RATE_VERSION ||--o{ RATE_ROW : contains
  QUOTE_REVISION ||--o{ QUOTE_LINE : contains
  QUOTE_REVISION ||--o{ APPROVAL : reviewed
  DOCUMENT ||--o{ FIELD_EVIDENCE : supports
  SHIPMENT ||--o{ EXCEPTION : raises
  ORGANIZATION ||--o{ JOB : runs
  JOB ||--o{ OUTBOX_EVENT : emits
  ORGANIZATION ||--o{ AUDIT_EVENT : records
```
## Data dictionary
All tenant-owned tables include tenant_id UUID NOT NULL, id UUID, created_at timestamptz; mutable rows include updated_at/version. Composite foreign keys include tenant_id. User identity is global via issuer + subject; membership grants access. Nullability below is business-level guidance; schema migrations need review.

| Entity | Key fields and constraints |
|---|---|
| organization | id, name, status, timezone, retention_policy_id, plan_id |
| membership | tenant_id, user_id, role, status; unique tenant/user |
| customer | name, approved contact fields, external_ref; no global match |
| inbound_alias | tenant, verified routing identifier, enabled, provider account binding |
| email | provider, account_id, provider_event_id, message_id, received_at, sender, subject, raw_object_id, classification, scan_state; unique provider/account/event within tenant |
| stored_object | random object key, sha256, bytes, MIME, scan state, retention deadline; unique tenant/key |
| document | object_id, email_id nullable, shipment_id nullable, type, revision, parse_status |
| inquiry | email_id, customer_id nullable, status, current_revision |
| inquiry_revision | inquiry_id, revision, mode, route codes/namespaces, package count, weights/units, dimensions, incoterm nullable, readiness date, source metadata, confirmer |
| field_evidence | source object or email, field path, page/offset/bbox, raw text, normalized value, extraction run, review status |
| rate_version | source object, approved_by, approved_at, status, immutable content hash |
| rate_row | version_id, mode, origin/destination namespace, service, basis, band min/max, currency, unit amount, effective_from/to, minimum, provider ref |
| quote | inquiry_id, status, current_revision, creator |
| quote_revision | quote_id, revision, input snapshot, rate version, rule version, currency, total, expires_at, payload hash; unique quote/revision |
| quote_line | revision_id, charge_code, basis, quantity, unit price, amount, currency, source rate row |
| approval | action type, revision_id, payload hash, approver, decision, reason, expires_at; immutable |
| shipment | customer_id, external_ref, mode, status, current_eta nullable, owner |
| exception | linked object type/id (validated typed FK or link table), kind, severity, assignee, state, resolution |
| job | workflow_type, subject id, stage, attempts, next_run_at, lease_until, version, last_error_code |
| outbox_event | event_id, job_id, type, payload version, state, attempts, next_run_at |
| audit_event | actor kind/id, action, resource type/id, correlation id, timestamp, redacted delta, policy result |
| usage_event | source event ID, metric, amount, period; unique tenant/metric/source event |
| integration | provider, scope, encrypted credential reference, status; no plaintext token |
| knowledge_chunk (P1) | document_id, text, embedding, ACL scope, model version, index version |
| tracking_event (P1) | provider event id, shipment, event type/time, received time, source, raw reference |

## Storage and isolation
Enable and FORCE RLS on tenant tables; application role cannot own tables or BYPASSRLS. On each transaction set tenant context with parameterized transaction-local settings after authenticated membership check; missing context denies access. Reset pool context and test reused connections. Composite PK/unique (tenant_id,id) and composite FKs prevent cross-tenant links. Separate migration and audited break-glass roles. Object access via short-lived signed URL only after authorization, no public ACLs; object key prefix alone is not authorization. Recheck worker job ownership and active policy.

## Numeric and temporal rules
Money numeric(20,6) internal or Decimal, output currency-specific quantized string. Validate max magnitude, precision, nonnegative rates, ISO currency and explicit unit. Store UTC timestamp, original timezone and source for carrier dates; date-only remains date. No floating point money. Avoid storing raw prompts or full payloads in audit logs.

## Indexing and migration
Indexes tenant_id + received_at/id, tenant_id + status/updated_at, tenant_id + external_ref, tenant_id + workflow state/next_run_at. Partial indexes on open exceptions and pending jobs; unique delivery and metering keys. Use expand/migrate/contract across versions; backfill in chunks, monitor locks, test rollback via compatible code and restore if destructive. Migrations must not bypass RLS for routine requests. Backup DB and object versions consistently; verify hashes and missing-object reconciliation after restore.
