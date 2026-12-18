# System Architecture Description (SAD)

**Scope:** FreightOps AI — Modular Monolith + Lease-Fenced Workers (`P0 Synthetic Engineering Baseline`)

---

## 1. Architectural Drivers & Constraints

- **Strict Multi-Tenant Confidentiality:** One forwarder's RFQs, carrier tariffs, customer margins, and shipping paperwork must be isolated at both the application boundary and PostgreSQL storage engine.
- **Evidence-Backed AI Without Autonomous Risk:** LLMs normalize messy emails and documents into strict schemas anchored to exact source offsets, while deterministic software state machines and `Decimal` rules govern money, approvals, and state transitions.
- **Operational Resilience & Cost Efficiency:** Modular monolith + durable PostgreSQL outbox + Celery/Redis workers eliminate premature microservice sprawl while preserving crash recovery and clean service boundaries (`ADR-001`, `ADR-003`).
- **Explicit P0 Operational Boundary:** Inbound ingestion, quarantined scanning, extraction, rate governance, deterministic quoting, dual-control approvals, and manual export are implemented against synthetic/local adapters; live outbound send (`POST /api/v1/quotes/{quote_id}/send`), live carrier bookings, customs submissions, and payments remain disabled (`403 FEATURE_DISABLED_IN_P0`).

---

## 2. System Context & Runtime Topology

```mermaid
flowchart LR
  Staff["Freight Operations Staff"] -->|HTTPS / CSP UI| Web["Next.js 15 Workspace (apps/web)"]
  Mail["Inbound Forwarding Provider"] -->|HMAC-SHA256 Signed Webhook| API["FastAPI API (backend/app)"]
  Web -->|JSON REST + Bearer + X-Tenant-ID| API
  API -->|"Non-Owner freightops_app (FORCE RLS)"| DB[("PostgreSQL 16 + pgvector")]
  API -->|Quarantined Blobs| Obj[("Private Object Storage (MinIO / Local)")]
  API -->|Outbox Relay -> Untrusted Job IDs| Redis[("Redis 7 Broker")]
  Redis --> Workers["Celery Workers (workers/)"]
  Workers -->|Rehydrate Tenant RLS + Fencing Lease| DB
  Workers --> Obj
  Workers -->|Typed Gateway Port| AI["Model / Extraction Gateway"]
```

### Runtime Boundary Rules
- **Unprivileged App & Worker Identities:** Database schema migrations execute under `MIGRATION_DATABASE_URL` (owner role), whereas `api` and `worker` services connect exclusively as `freightops_app` (`NOSUPERUSER`, `NOBYPASSRLS`) and run inside containers as non-root UID `10001`.
- **Queue Non-Authority:** Redis carries untrusted job identifiers only. Authoritative job state, retry counters, lease tokens, and tenant context live inside PostgreSQL (`jobs` and `outbox_events`).
- **Port-and-Adapter Decoupling:** Identity (`OIDCVerifierPort`), model invocation (`ModelGatewayPort`), and quarantine storage (`QuarantineStoragePort`) sit behind typed interfaces so local mock/synthetic implementations swap cleanly for managed staging providers without altering domain logic.

---

### Job Scheduler (optional, off by default)

Queued jobs run by themselves only when the scheduler is started: `docker compose --profile jobs up`, or `celery beat` with `ENABLE_JOB_SCHEDULER=true`. Every `JOB_SCHEDULER_INTERVAL_SECONDS` (default `10`, allowed `2`-`300`) it relays each active tenant's due outbox events, one tenant per transaction under that tenant's RLS context. It reads only tenant IDs without a tenant context. Run one scheduler per deployment; a second only causes duplicate deliveries, which the job lease absorbs. `GET /api/v1/jobs` lists the workspace's jobs newest first, optionally by `stage` (for example `dead_letter`), with signed cursors bound to the filter; any workspace role can read it, and `POST /api/v1/jobs/{id}/retry` replays a failed or dead-lettered job for coordinators, managers and tenant admins. With it running, new emails are extracted automatically within the tenant's AI limit, and once an hour it deletes saved `Idempotency-Key` records older than 24 hours, for every tenant, each under that tenant's RLS context.

## 3. Modular Monolith Domain Boundaries

| Module (`backend/app/`) | Owned Responsibilities | Key Downstream Dependencies |
|---|---|---|
| `core/` | Fail-closed config (`SecretStr`), SSRF/allowlist outbound validator (`network.py`), RFC 9457 errors, redacted JSON logging, signed cursors, `Idempotency-Key` ledger, SQLAlchemy RLS hooks | PostgreSQL session lifecycle |
| `auth/` & `organizations/` | Bearer verification (`MockOIDCAdapter` & `JWKS_OIDCAdapter` RS256/ES256 JWKS), RBAC + MFA checks, memberships, last-admin guard, signed aliases | `audit/` |
| `inbox/` & `documents/` | HMAC webhook ingestion, replay protection, two-step quarantine upload (`LocalQuarantineStorageAdapter` & `S3QuarantineStorageAdapter` AWS SigV4), malware/PDF/XSS scan, doc matching | Storage port, `workflows/` |
| `inquiries/` | Prompt delimiter wrapping, extraction gateway (`MockModelGatewayAdapter` & `HttpModelGatewayAdapter`), deterministic char-span verifier, immutable revisions, kill-switch fallback | `usage/`, `audit/` |
| `rates/` & `quotations/` | Atomic CSV tariff import, formula-injection guard, distinct-reviewer rate publish, pure `Decimal` pricing calculator, factual clarification drafts | `inquiries/`, `audit/` |
| `approvals/` | Quote submission, MFA-gated distinct-reviewer approve/reject bound to immutable `payload_hash` & expiry, approved manual export gate (`403` send disabled) | `quotations/`, `audit/` |
| `shipments/`, `customers/`, `exceptions/` | Tenant customer directory, manual shipment lifecycle (`If-Match` version concurrency), cross-doc semantic discrepancy queue with full state history | `documents/`, `audit/` |
| `usage/` & `privacy/` | Unique `(tenant_id, metric, source_event_id)` AI metering, atomic `429` quota enforcement preserving manual work, MFA privacy exports, legal-hold deletion tombstones & restore reconciliation | `audit/` |

---

## 4. Key Architecture Decisions (`ADR-001` – `ADR-012`)

| ADR | Architectural Decision | Engineering Rationale |
|---|---|---|
| `ADR-001` | Modular monolith + Celery workers | Clear domain boundaries and transactional consistency without distributed RPC/tracing overhead. |
| `ADR-002` | PostgreSQL 16 + `FORCE ROW LEVEL SECURITY` | Engine-enforced tenant isolation (`NOBYPASSRLS`) plus composite `(tenant_id, id)` FKs protect against missing app `WHERE` clauses. |
| `ADR-003` | Transactional outbox + Redis + lease-fenced jobs | Prevents lost jobs on broker/worker crashes; atomic compare-and-swap `fencing_token` blocks stale duplicate execution. |
| `ADR-004` | Deterministic state machines over open loops | Predictable, testable state transitions across extraction, pricing, approvals, and exceptions. |
| `ADR-005` | Model-agnostic gateway interface | Normalizes typed structured outputs and prevents SDK lock-in or unapproved silent provider failover. |
| `ADR-006` | Signed webhook forwarding & manual upload first | Avoids heavy OAuth mailbox permissions and verification scope in initial release. Later: read-only mailbox connections behind `ENABLE_NATIVE_MAIL`, off by default. |
| `ADR-007` | Pure `Decimal` pricing & immutable rate snapshots | Eliminates LLM arithmetic errors and preserves exact reproducible quote auditability. |
| `ADR-008` | Quarantine-first object storage pipeline | Isolates untrusted attachments before scanning or parsing; blocks malicious files prior to model execution. |
| `ADR-009` | P0 manual export only (`POST /send` returns `403`) | Zero risk of unapproved outbound customer emails before external send executor gates exist. Later: a gated send behind `ENABLE_OUTBOUND_SEND`, off by default. |
| `ADR-010` | External OIDC identity boundary | Avoids custom password storage; enforces issuer, audience, expiry, and `amr` MFA claims. |
| `ADR-011` | `pgvector` deferred until future RAG phase | Keeps P0 data plane simple while supporting future ACL-filtered document retrieval cleanly. Later: guidance search on `pgvector` (migration `0009`) behind `ENABLE_KNOWLEDGE_RAG`, off by default. |
| `ADR-012` | Containerized deployment ready for managed cloud | Multi-stage API, Celery worker, and Next.js standalone containers run identically in local Compose and staging CI. |
