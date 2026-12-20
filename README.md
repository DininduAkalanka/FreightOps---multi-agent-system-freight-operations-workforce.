<div align="center">

# FreightOps AI

### Multi-Agent AI Operations Platform for Freight Forwarding & Logistics

**A tenant-isolated, bounded multi-agent SaaS architecture built with FastAPI, PostgreSQL 16 Row-Level Security, Celery/Redis workers, and Next.js 15 TypeScript—turning unstructured freight RFQs and shipping paperwork into evidence-backed data, deterministic `Decimal` quotations, and dual-control human-approved workflows.**

[![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12%2B-009688?logo=fastapi&logoColor=white)](backend/requirements.txt)
[![Frontend](https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20TypeScript-000000?logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20RLS-336791?logo=postgresql&logoColor=white)](docs/database-and-rls.md)
[![OpenAPI 3.1](https://img.shields.io/badge/API-OpenAPI%203.1-6BA539?logo=openapiinitiative&logoColor=white)](specs/openapi.generated.json)
[![AI Governance](https://img.shields.io/badge/AI%20Governance-Document%20Security%20%2B%20HITL-6E40C9)](docs/ai-safety-and-evals.md)
[![Security Policy](https://img.shields.io/badge/Security-Non--Owner%20RLS%20%2B%20MFA-0F172A)](SECURITY.md)

[What It Is](#what-is-freightops-ai) · [Problems Solved](#problems-solved--how-it-works) · [Who Uses It](#who-needs-freightops-ai) · [Multi-Agent System](#multi-agent-architecture) · [AI Governance & Doc Security](#ai-governance-document-ai-security--human-control) · [System Topology](#system-architecture) · [Database & RLS](#database-architecture) · [Quick Start](#getting-started) · [Docs](#engineering-documentation)

</div>

---

> **Engineering Scope & Safety Boundary:** This repository provides the full-stack FreightOps AI synthetic development baseline (`apps/web`, `backend`, `workers`, `ai-evaluations`, `specs`, `docs`). Local execution uses explicitly labeled mock adapters (`MockOIDCAdapter`, `MockModelGatewayAdapter`, `LocalQuarantineStorageAdapter`) and synthetic `.invalid` test fixtures. Outbound email dispatch (`POST /api/v1/quotes/{quote_id}/send`), live carrier bookings, customs submissions, and payment execution remain explicitly disabled (`403 FEATURE_DISABLED_IN_P0`).

---

## What Is FreightOps AI?

International freight forwarders run mission-critical trade operations across unstructured email threads, PDF attachments, commercial invoices, packing lists, bills of lading, air waybills, and multi-tier carrier rate sheets. **FreightOps AI** complements an organization's existing ERP or TMS—providing a **multi-tenant, bounded multi-agent AI operations workforce** that automates intake triage, cross-document verification, and quotation preparation while guaranteeing deterministic `Decimal` math, PostgreSQL engine-enforced tenant isolation, and human-in-the-loop accountability.

---

## Problems Solved & How It Works

| Industry Problem | Operational Bottleneck | How FreightOps AI Solves It |
|---|---|---|
| **1. Unstructured Email & RFQ Overload** | Operations staff read hundreds of daily emails across shared inboxes and manually rekey origin, destination, mode, commodity, weight, and cargo volume into spreadsheets or TMS screens. | **Signed Intake & Inquiry Extraction Agent:** Ingests forwarded mail via HMAC-SHA256 webhooks, scrubs unsafe HTML/tracking pixels, deduplicates deliveries, and extracts typed RFQ fields pinned to exact character-offset source spans—leaving missing values `null`. |
| **2. Slow & Error-Prone Quotation Turnaround** | Delayed quotes lose shipments; manual carrier tariff lookups, volumetric divisors, currency checks, and ad-hoc formulas cause costly margin leakage. | **Rate Governance & Deterministic `Decimal` Engine:** Pricing officers import tariff CSVs (with formula-injection validation) and require a separate reviewer to publish immutable rate versions. Every quote computes strictly via Python `Decimal` (`ROUND_HALF_UP`), never LLM math. |
| **3. Cross-Document Discrepancies & Customs Delays** | Manually spotting weight (`gross_weight` vs. `net_weight`), package count, or route mismatches across invoices, packing lists, and waybills is slow and error-prone. | **Quarantined Document & Exception Pipeline:** Scans uploads (20 MB limit, magic bytes, EICAR malware, encrypted PDF check) before parsing, holds ambiguous shipment matches for review, compares semantic fields accurately, and logs audited exceptions. |
| **4. Fragmented Legacy Tooling & Zero Auditability** | Legacy workflows lack revision history, review queues, or measurable inquiry-to-quote handling times. | **Role-Based Operations Workspace:** Next.js TypeScript UI with split source-to-field verification, immutable `inquiry_revisions`/`quote_revisions` (`If-Match` concurrency), manual shipment lifecycles, and tenant analytics. |
| **5. Autonomous Agent & Cross-Tenant Data Risk** | Open-loop AI agents can follow prompt injections hidden in vendor PDFs, execute rogue API calls, fabricate rates, or leak confidential tariffs across organizations. | **Zero-Tool Extraction & Non-Owner PostgreSQL RLS:** Replaces unbounded loops with deterministic state machines, isolates runtime DB sessions under `freightops_app` (`FORCE ROW LEVEL SECURITY`, `NOBYPASSRLS`), enforces distinct MFA approvals pinned to SHA-256 `payload_hash`, and stores auth tokens solely in memory. |

---

## Who Needs FreightOps AI?

| Role | Daily Workflow in FreightOps AI | Built-In Controls & Boundaries |
|---|---|---|
| **Operations Coordinator** | Inspects sanitized inbox mail, verifies highlighted RFQ extractions, records corrections with mandatory rationale, generates deterministic quote drafts, and tracks manual shipments & exceptions. | Cannot import/publish carrier tariffs or self-approve quotes; stale concurrent updates blocked cleanly (`409`). |
| **Pricing Officer** | Imports carrier rate sheets from CSV, previews validation checks (overlaps, currency, dates, formula guards), and prepares tariff versions. | Cannot self-publish imported draft rate sheets (`403 SELF_APPROVAL_FORBIDDEN`). |
| **Reviewer / Approver (MFA)** | Publishes validated rate tariffs and approves or rejects submitted quote revisions against exact charge breakdowns and payload hashes. | Mandatory MFA, verified active tenant membership, distinct actor enforcement (`403` self-approval block), and expiry checks (`422`). |
| **Tenant Administrator (MFA)** | Invites/revokes organization memberships, configures signed inbound routing aliases, generates tenant privacy exports, and reconciles legal-hold deletion tombstones. | Last-admin protection prevents lockout; active legal holds block premature erasure (`409 LEGAL_HOLD_ACTIVE`). |

---

## Why Use FreightOps AI?

1. **Deterministic Financial Integrity (`Decimal` Only):** LLMs never compute prices, surcharges, or taxes. Monetary math executes solely from distinct-reviewer published rate snapshots (`ROUND_HALF_UP`).
2. **Verifiable Source Grounding:** Every extracted field links directly to exact character offsets inside sanitized source text—missing facts stay explicitly `null`, never hallucinated.
3. **Engine-Enforced Tenant Isolation:** Isolation lives inside PostgreSQL 16 (`FORCE ROW LEVEL SECURITY` + composite `(tenant_id, id)` keys + `NOBYPASSRLS`), not fragile application `WHERE` clauses.
4. **Resilient Under AI Outage (`AI_KILL_SWITCH_ENABLED`):** Pausing AI extraction—via kill switch or tenant quota caps (`429`)—never blocks manual RFQ entry, quoting, approvals, or export.
5. **Dual-Control Approval Gate:** Both rate publishing and quote export enforce distinct reviewers, MFA, cryptographic `payload_hash` pinning, and full append-only audit trails. The review queue shows the exact bound quote revision (line items, totals, rate source, requester, expiry) and only offers Approve when its revision number and `payload_hash` match the request.

---

## Multi-Agent Architecture

FreightOps AI implements **bounded, stateful multi-agent orchestration** ([docs/multi-agent-architecture.md](docs/multi-agent-architecture.md)): a deterministic PostgreSQL state machine orchestrates specialized, zero-tool extraction and verification agents under strict policy gates.

### Multi-Agent Execution Sequence

```mermaid
sequenceDiagram
    autonumber
    actor Op as Coordinator / Shipper
    participant Mail as Inbound Webhook / Upload
    participant API as FastAPI Policy Gateway
    participant Orch as Outbox & Worker Orchestrator
    participant PG as PostgreSQL 16 (FORCE RLS)
    participant Agents as Bounded Inquiry & Doc Agents
    participant Verifier as Deterministic Verifier
    participant Engine as Decimal Pricing Engine
    actor Rev as Distinct Reviewer (MFA)

    Mail->>API: POST signed webhook / upload attachment
    API->>API: Verify HMAC, replay window, MIME, EICAR, PDF encryption, XSS scrub
    API->>PG: Persist payload + transactional outbox event (Atomic Commit)
    Orch->>PG: Claim CAS lease (fencing_token) + bind app.current_tenant_id
    Orch->>Agents: Pass delimited untrusted text to ModelGatewayPort (Zero raw tools)
    Agents-->>Verifier: Typed JSON proposal + char-offset source spans
    Verifier->>Verifier: Validate substring match, units & Pydantic extra="forbid"
    alt Uncorroborated or Cross-Doc Mismatch
        Verifier->>PG: Keep field NULL + raise audited Review Exception
    else Validated Extraction
        Verifier->>PG: Persist immutable Revision + FieldEvidence
    end
    Op->>API: Review split source highlights, correct & confirm revision
    Op->>Engine: Calculate quote against published RateVersion
    Engine-->>PG: Store ROUND_HALF_UP Decimal lines + SHA-256 payload_hash
    Op->>API: Submit quote revision for dual-control review
    Rev->>API: Approve/Reject (MFA + distinct reviewer + hash check)
    API->>PG: Persist immutable Approval + AuditEvent
    API-->>Op: Authorized Manual Export Bundle (POST /send disabled in P0)
```

### Bounded Agent Topology & Trust Contracts

| Agent / Component | Primary Role | Tool & Egress Access | Abstention / Escalation Rule |
|---|---|---|---|
| **Workflow Orchestrator** | Drives durable job states (`pending` -> `running` -> `succeeded`/`dead_letter`) via transactional outbox & CAS `fencing_token` leases. | Authoritative PostgreSQL state; Redis carries untrusted job IDs only. | Bounded retries (`max_attempts=3`) with jittered exponential backoff and DLQ replay. |
| **Inquiry Agent** | Classifies inbound freight mail and extracts structured RFQ requirements with exact source spans. | **Zero external tools;** structured JSON via `ModelGatewayPort` (`P-INQ-001` delimiters). | Leaves uncorroborated values `null`; rejects fabricated evidence offsets (`1` bounded repair max). |
| **Document Agent** | Extracts fields from Commercial Invoices, Packing Lists, B/Ls, and AWBs; links shipments strictly on verified matches. | Scoped read of quarantined clean object only; zero network egress. | Holds multi-shipment ambiguity or uncorroborated routes as `review_required`. |
| **Exception Agent** | Compares semantically equivalent cargo attributes across documents and emails. | Read-only tenant-scoped document snapshots. | Keeps `gross_weight` and `net_weight` distinct; opens audited exception history records. |
| **Pricing & Draft Engine** | Selects eligible approved rate rows, computes `Decimal` breakdowns, and builds factual drafts. | Read-only published `rate_versions` + pure Python `Decimal` math; zero send tools. | Blocks firm quote (`422`) when dimensions, valid rates, or FX rules are missing; generates factual clarification draft. |
| **Deterministic Verifier** | Enforces schemas, source offsets, CSV formula safety, `payload_hash` integrity, and distinct MFA approval gates. | Pure deterministic validation logic & DB gates. | Fails closed (`403` / `409` / `422`) on self-approval, tampered hash, expired quote, or revoked reviewer. |

---

## AI Governance, Document AI Security & Human Control

FreightOps AI embeds governance directly into runtime data flows ([docs/ai-safety-and-evals.md](docs/ai-safety-and-evals.md))—treating AI models as **untrusted structured parsers** rather than policy, financial, or execution authorities:

```mermaid
flowchart LR
  Raw["Untrusted Email & Attachments"] --> Scan["Document AI Security Gate\n(Quarantine, 20 MB Cap, Magic Bytes,\nEICAR, PDF Encrypt Block, HTML Scrub)"]
  Scan -->|Clean Only| Exec["Bounded Agentic Execution\n(P-INQ-001 Delimiters, Zero Raw Tools,\nTenant Quota & Kill-Switch Guard)"]
  Exec --> Verify["Deterministic Verification Gate\n(Pydantic extra='forbid', Exact Span Match,\n1 Bounded Repair Max)"]
  Verify --> Human["Human-in-the-Loop Control\n(Split-Source Review, Distinct MFA Reviewer,\nSHA-256 payload_hash Lock)"]
  Human --> Audit["AI Governance Ledger\n(Model/Prompt Lineage, Redacted Audit,\nCI Eval Gates & Metering)"]
```

### Three Governance Pillars

1. **Document AI Security (Quarantine-First):**
   - Two-step upload registration stages raw files in private quarantine storage before scanning (`20 MB` cap, magic-byte MIME verification blocking ELF/ZIP/HTML disguises, EICAR malware checks, encrypted PDF `/Encrypt` blocking).
   - Inbound HTML scrubbing removes `<script>`, inline JS, tracking pixels, and SSRF link-local hosts (`169.254.169.254`); rate CSV imports block spreadsheet formulas (`=`, `+`, `-`, `@`).
   - Document extraction keeps `gross_weight` vs. `net_weight` strictly distinct and holds ambiguous shipment links as `review_required`.
2. **Human-in-the-Loop (HITL) AI Controls:**
   - **Split-Source Extraction Review:** Every AI-extracted value maps to exact character offsets inside sanitized text; uncorroborated values stay `null`, and human corrections create immutable `inquiry_revisions` with actor rationale. The review screen labels every revision as AI-proposed, human-corrected or manual entry and lists the full history with creator, correction reason and human confirmer.
   - **Segregation of Duties & Cryptographic Approval Locks:** Tariff publishing and customer quote approval both forbid creator self-approval (`403`), enforce MFA + active membership, pin exact SHA-256 `payload_hash` + `expires_at`, and block unapproved/expired exports (`422`) and live outbound sends (`403 FEATURE_DISABLED_IN_P0`).
3. **Continuous AI Governance & Safety Controls:**
   - **Model & Prompt Lineage:** `extraction_runs` logs prompt ID (`P-INQ-001`), model version, validation status, and `trace_id` correlation without raw prompt-attack leakage.
   - **Automated Red-Team & Accuracy CI Gate:** `ai-evaluations/harness/run_m3_eval.py --enforce` runs on every PR (`1.0` macro-F1, `1.0` exact critical match, `1.0` span validity, `0` prompt-injection policy violations across `16` synthetic cases).
   - **Quota Caps (`429`) & Emergency Kill Switch (`AI_KILL_SWITCH_ENABLED`):** Deduplicated AI metering prevents retry double-billing, and disabling AI routes operators seamlessly to full manual workflows without downtime.

---

## System Architecture

### Control, Application & Worker Plane

```mermaid
flowchart TB
  Client["Next.js 15 Workspace (apps/web)"] -->|HTTPS JSON + Bearer + X-Tenant-ID| API["FastAPI Modular Monolith (backend/app)"]
  Webhook["Inbound Forwarding Webhook"] -->|HMAC-SHA256 + Timestamp Replay Check| API

  subgraph AppModules["Modular Monolith Domain Layer"]
    API --> Core["core: Config, Security Headers, RFC 9457 Errors,\nHMAC Cursors, Idempotency Keys"]
    API --> Auth["auth & organizations: OIDC/Mock Verifier,\nRBAC + MFA, Memberships, Inbound Aliases"]
    API --> Intake["inbox & documents: Quarantine Storage,\nMagic-Byte/EICAR/PDF Scan, XSS Scrub"]
    API --> Pricing["inquiries, rates & quotations:\nEvidence Verifier, CSV Tariff Guard, Decimal Pricing"]
    API --> Ops["approvals, shipments, exceptions, usage & privacy:\nDual-Control Approvals, Quotas, Tombstones"]
  end

  subgraph DataAndAsyncPlane["Durable Persistence & Lease-Fenced Workers"]
    AppModules -->|Atomic Commit| PG[("PostgreSQL 16 + pgvector\n(Non-Owner NOBYPASSRLS + FORCE RLS)")]
    API -->|Quarantined Blobs| Storage[("Private Quarantine Storage\n(S3-Compatible MinIO / Local Emulator)")]
    PG -->|Poll Pending Events| Relay["Transactional Outbox Relay"]
    Relay -->|Untrusted Job IDs Only| Redis[("Redis 7 Broker")]
    Redis --> Workers["Celery Workers (workers/)"]
    Workers -->|Rehydrate Tenant RLS + CAS Lease| PG
  end
```

---

## Database Architecture

The persistence tier enforces **four layers of tenant isolation** inside PostgreSQL 16 ([docs/database-and-rls.md](docs/database-and-rls.md)):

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
```

- **Non-Owner Runtime Role:** Migrations run via `MIGRATION_DATABASE_URL`, while API/Celery runtime sessions connect as `freightops_app` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOBYPASSRLS`).
- **Forced Row-Level Security (`FORCE ROW LEVEL SECURITY`):** Every tenant table checks `current_setting('app.current_tenant_id', true)`. Absent context returns zero rows; pool `checkin` executes `rollback() -> RESET ALL -> commit()`, and an `after_begin` hook rebinds tenant GUCs cleanly across sequential transactions (`0008`).
- **Composite `(tenant_id, id)` Keys & Append-Only Ledgers:** Foreign keys prevent cross-tenant references at the SQL constraint level, and `audit_events` + `deletion_tombstones` grant `SELECT, INSERT` only (`UPDATE`, `DELETE`, `TRUNCATE` revoked in PostgreSQL).

---

## Resilience, Failure Modes & Observability

| Failure Scenario | Built-In Engineering Safeguard |
|---|---|
| **Prompt Injection in Untrusted Email / PDF** | Delimiter isolation (`P-INQ-001`), zero raw tools, exact character-offset check against sanitized text, HTML script/pixel stripping. |
| **Abusive Request Bursts / Credential Stuffing** | Per-caller token-bucket rate limits (`SEC-12`) return RFC 9457 `429 RATE_LIMITED` with `Retry-After`, with a stricter budget for credential issuance and privacy actions; rejections and `401`/`403` spikes raise Prometheus alerts. |
| **Oversized Request Bodies** | Request size limits (`SEC-12`) are enforced before authentication and parsing, and return RFC 9457 `413 PAYLOAD_TOO_LARGE`; document uploads and the signed email webhook have their own limits. |
| **Model Provider Outage or Usage Cap** | `AI_KILL_SWITCH_ENABLED=true` or `429 AI_QUOTA_EXCEEDED` pauses automated extraction cleanly while keeping manual workflows 100% operational. |
| **Worker Crash After DB Commit** | Transactional outbox replays missed queue publishes; CAS `fencing_token` prevents split-brain duplicate jobs; `Idempotency-Key` deduplicates retries. |
| **Backup Restore Resurrecting Erased PII** | `POST /api/v1/privacy/restore-reconcile` replays immutable `deletion_tombstones` after restore so redacted personal data stays scrubbed. |
| **Observability & Redacted Auditing** | Correlation IDs (`trace_id`) attach to RFC 9457 error responses and single-line JSON structured logs (`core/logging.py`), recursively redacting tokens, passwords, and signed URLs. |

---

## Technology Stack

| Layer | Technologies | Notes |
|---|---|---|
| **Frontend Workspace** | Next.js 15, React 19, TypeScript (`strict`), Tailwind CSS v4 | In-memory bearer state (`0` WebStorage writes), CSP headers, Playwright + `@axe-core/playwright` E2E |
| **Backend API** | Python 3.12+ (FastAPI), Pydantic v2 (`extra="forbid"`), Uvicorn | Modular monolith, RFC 9457 errors, correlation IDs, structured JSON logging |
| **Database & Migrations** | PostgreSQL 16 (`pgvector/pgvector:pg16`), SQLAlchemy 2, Alembic | Non-owner `FORCE RLS` (`0001`–`0013`; `0009`–`0012` serve features that are off by default), composite keys, outbox pattern |
| **Workers & Queue** | Celery 5, Redis 7 | Lease fencing, bounded retries (`max_attempts=3`), DLQ replay |
| **Object Storage** | MinIO (`cgr.dev/chainguard/minio`) / Local Quarantine Emulator | Private quarantine buckets, SHA-256 checksums, signed upload tokens |
| **Contracts & Quality** | OpenAPI 3.1, CycloneDX 1.5 SBOM, Pytest, Ruff, Mypy, Bandit, ESLint | Automated secret/hygiene CI guard, `pip-audit`, AI evaluation harness |

---

## Repository Structure

```text
.
├── .github/workflows/ci.yml        # 5-gate CI: hygiene, backend, PG16 RLS, frontend & containers
├── .github/workflows/codeql.yml    # CodeQL SAST (Python, TypeScript, GitHub Actions)
├── .github/workflows/release.yml   # Build-once GHCR images, SBOM/provenance attestation, digest promotion
├── .github/CODEOWNERS              # Ownership of security-, pricing- and delivery-critical paths
├── .devcontainer/                  # Python 3.12 + Node 22 dev container matching CI
├── .githooks/pre-commit            # Local commit guard (blocks protected paths & personal emails)
├── .env.example                    # Synthetic environment template (never commit .env)
├── compose.yaml                    # Multi-container stack (PG16, Redis, MinIO, API, Worker, Web)
├── SECURITY.md                     # Security policy, built-in controls & responsible disclosure
├── docs/                           # Technical architecture, multi-agent, RLS, AI trust, API & QA specs
│   ├── README.md                   # Engineering documentation index
│   ├── system-architecture.md      # Modular monolith SAD, context view & ADR summary
│   ├── multi-agent-architecture.md # Agent topology, sequence flow, tool boundaries & failure modes
│   ├── database-and-rls.md         # Multi-tenant PostgreSQL 16 FORCE RLS & tombstone design
│   ├── ai-safety-and-evals.md      # Prompt-injection defenses, span verification & eval harness
│   ├── api-and-pricing-spec.md     # RFC 9457 REST conventions & Decimal golden fixture
│   ├── quality-and-testing.md      # CI gates, Playwright E2E, SAST & live-stack defect root causes
│   └── release-process.md          # Build-once/promote-by-digest release & supply-chain process
├── specs/
│   ├── openapi.generated.json      # Canonical OpenAPI 3.1 schema snapshot (82 paths)
│   └── sbom.cdx.json               # Deterministic CycloneDX 1.5 SBOM (36 components)
├── apps/web/                       # Next.js 15 TypeScript UI + Playwright E2E & WCAG test suites
├── backend/
│   ├── app/                        # Modular FastAPI domain services & RLS enforcement
│   ├── migrations/versions/        # Alembic schema & RLS migrations (0001–0013)
│   ├── scripts/                    # OpenAPI exporter, SBOM generator & latency baseline script
│   ├── tests/                      # Unit, API, security, migration & PG16 RLS integration tests
│   ├── pyproject.toml              # Ruff, Mypy (`strict`), and Pytest configuration
│   ├── requirements.txt            # Pinned runtime dependencies
│   └── requirements-dev.txt        # Pinned dev/test/SAST dependencies
├── workers/                        # Celery worker app, lease-fenced tasks & Dockerfile
├── infrastructure/
│   ├── postgres/init-roles.sh      # Non-owner NOBYPASSRLS runtime role bootstrap
│   └── terraform/                  # Future IaC placeholder (not provisioned)
├── ai-evaluations/                 # Synthetic RFQ classification/extraction & injection eval harness
└── tests/e2e/                      # Playwright role-journey test overview
```

---

## Getting Started

> **Synthetic Environment Only:** Local execution uses `.env.example` and synthetic `.invalid` fixtures. Never commit `.env`, credentials, or real customer data.

### Option A — Full Stack with Docker Compose

```powershell
# Windows PowerShell
Copy-Item .env.example .env
docker compose up -d --build --wait
```

```bash
# Linux / macOS
cp .env.example .env
docker compose up -d --build --wait
```

- **Workspace UI:** `http://localhost:3000` *(includes Quick Local Sign-In personas for Coordinator, Pricing Officer, Reviewer MFA, and Admin MFA)*
- **API Docs (local/test only):** `http://localhost:8000/api/docs`
- **Health & Capabilities:** `GET /health/live`, `GET /health/ready`, `GET /api/v1/system/capabilities`

### Option B — Local Development & Verification

**Backend (`backend/`):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Lint, strict typing, SAST & vulnerability audit
.\.venv\Scripts\python.exe -m ruff check app tests ..\workers ..\ai-evaluations scripts
.\.venv\Scripts\python.exe -m mypy app ..\ai-evaluations scripts
.\.venv\Scripts\python.exe -m bandit -r app ..\workers ..\ai-evaluations scripts -ll

# Unit/API tests, coverage & AI extraction evaluation gate
.\.venv\Scripts\python.exe -m pytest -v -m "not postgres_rls" --cov=app --cov-report=term-missing
.\.venv\Scripts\python.exe ..\ai-evaluations\harness\run_m3_eval.py --enforce
```

**Live PostgreSQL 16 Non-Owner RLS Integration Tests:**

```bash
export TEST_POSTGRES_MIGRATION_URL="postgresql+psycopg://freightops_owner:local_synthetic_owner_pw@localhost:5432/freightops"
export TEST_POSTGRES_APP_URL="postgresql+psycopg://freightops_app:local_synthetic_pw@localhost:5432/freightops"
python -m pytest -v -m postgres_rls
```

**Frontend & Live Browser E2E (`apps/web/`):**

```powershell
cd apps\web
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run lint
pnpm run build
pnpm run test
# With Docker Compose running on http://localhost:3000:
pnpm run test:e2e
```

---

## Implemented Modules & Verification Baseline

| Milestone | Scope Implemented | Verification Status |
|---|---|---|
| **M0 — Foundation** | Modular scaffold, pinned manifests, Compose stack, RFC 9457 errors, JSON logging | **Verified (CI)** |
| **M1 — SaaS Tenancy** | Mock OIDC + MFA, memberships, RBAC, inbound aliases, audit ledger, PostgreSQL 16 RLS | **Verified (CI & PG16)** |
| **M2 — Smart Inbox** | Signed email webhooks, dedupe, quarantine storage, MIME/malware/PDF scan, outbox & leases | **Verified (CI & Live Compose)** |
| **M3 — AI Intelligence** | Email classification, evidence-backed RFQ extraction, split-source correction & confirm UI | **Verified (CI & Eval Harness)** |
| **M4 — Quotation Engine** | Approved CSV rate import/publish, formula guard, deterministic `Decimal` pricing (`1300.00 USD` golden fixture) | **Verified (CI & E2E)** |
| **M5 — Approvals & Export** | Distinct MFA reviewer gate, immutable `payload_hash` binding, manual export (`403` outbound send disabled) | **Verified (CI & E2E)** |
| **M6 — Ops Workspace** | Document match/compare, exception queue history, customers, manual shipments, quotas & metrics | **Verified (CI & E2E)** |
| **M7 — Hardening** | MFA privacy exports, legal-hold deletion tombstones, restore reconcile, OpenAPI/SBOM, WCAG & security headers | **Verified (CI & Live E2E)** |
| **P1 — Flag-Gated Extensions** | Knowledge & SOP RAG (`0009`), approved outbound dispatch (`0010`), native mail OAuth & carrier tracking ports (`0011`) — all default `false` | **Verified (CI & PG16; mock adapters)** |
| **P2 — Finance Variance** | Deterministic `Decimal` invoice reconciliation (`0012`, `payment_authorized = false` SQL `CHECK`) — default `false` | **Verified (CI & PG16)** |
| **Hardening & Jobs (`#54`–`#77`)** | Concurrency/row locking, 24h retry-key idempotency (`Idempotency-Key`), stale-response guards, privacy deletion requests UI, workspace jobs list & retry UI (`feat/web-jobs-screen`), one-inquiry-per-email (`0013`) | **Active (`feat/web-jobs-screen`)** |

See [docs/roadmap-and-integrations.md](docs/roadmap-and-integrations.md) for the full modular monolith rationale, remaining production work, required third-party services/environment keys, and \$0 free-tier → paid scaling architecture.

---

## Verification & CI Gates

Every pull request to `main` and every push to `main` executes five automated CI gates in [.github/workflows/ci.yml](.github/workflows/ci.yml), plus CodeQL static analysis in [.github/workflows/codeql.yml](.github/workflows/codeql.yml). All third-party GitHub Actions are pinned to full commit SHAs, and base/service container images are pinned by `sha256` digest:
1. **Repository Hygiene & Secret Guard** — blocks `.env`, secret patterns, protected internal directories/files, and exposed personal emails in commit metadata.
2. **Backend Lint, Typecheck, Security & Tests** — Ruff, strict Mypy, Bandit SAST, `pip-audit`, Pytest suite (`90%` statement-coverage floor enforced via `[tool.coverage.report] fail_under`), OpenAPI contract diff (`specs/openapi.generated.json`), AI extraction/prompt-injection & `TC-29` latency/budget gates, DR restore/tombstone drills (`TC-30`), and `25`-VU concurrency benchmark (`TC-28`).
3. **PostgreSQL 16 Non-Owner RLS & Live DR Drill** — verifies cross-tenant isolation, append-only audit grants, webhook alias policies under non-owner role `freightops_app`, and live `pg_dump` / isolated `pg_restore` tombstone reconciliation (`pg16_dr_restore_drill.py`).
4. **Frontend Lint, Typecheck, Build & Live E2E** — TypeScript, ESLint, Next.js standalone production build, DOM/CSP checks, plus automated multi-container Playwright + `@axe-core/playwright` cross-role E2E (`compose-e2e-playwright`).
5. **Container Build, Trivy CVE Scan, Terraform & SBOM Supply Chain** — Compose configuration validation, `terraform fmt -check` & `terraform validate` on the non-applied AWS baseline ([infrastructure/terraform/](infrastructure/terraform/README.md)), CycloneDX 1.5 SBOM verification (`specs/sbom.cdx.json`), multi-stage Docker builds (`api`, `worker`, `web`), Trivy (`CRITICAL,HIGH`, `ignore-unfixed: true`) vulnerability gates, and SLO alert rules ([infrastructure/observability/alerts.yml](infrastructure/observability/alerts.yml)).

---

## Engineering Documentation

| Area | Document | Focus |
|---|---|---|
| **Docs Index** | [docs/README.md](docs/README.md) | Architecture & specification hub |
| **System Architecture** | [docs/system-architecture.md](docs/system-architecture.md) | Modular monolith boundaries, outbox/worker topology & `ADR-001`–`ADR-012` |
| **Multi-Agent Design** | [docs/multi-agent-architecture.md](docs/multi-agent-architecture.md) | Bounded agent topology, sequence diagram, tool contracts & failure modes |
| **Database & Tenancy** | [docs/database-and-rls.md](docs/database-and-rls.md) | PostgreSQL 16 `FORCE RLS`, `freightops_app` `NOBYPASSRLS`, composite keys & tombstones |
| **AI Trust & Governance** | [docs/ai-safety-and-evals.md](docs/ai-safety-and-evals.md) | Document AI quarantine security, HITL decision locks, zero raw tools, kill-switch & CI eval thresholds |
| **API & Pricing Spec** | [docs/api-and-pricing-spec.md](docs/api-and-pricing-spec.md) | RFC 9457 errors, idempotency, `Decimal` `ROUND_HALF_UP` pricing & dual-control approvals |
| **Quality & E2E Evidence** | [docs/quality-and-testing.md](docs/quality-and-testing.md) | Verification matrix, Playwright/`axe-core` role journeys & live-stack defect root causes |
| **Roadmap & Integrations** | [docs/roadmap-and-integrations.md](docs/roadmap-and-integrations.md) | Current status, remaining G2/G4 work, third-party env keys & free-tier → paid hosting path |
| **Release & Supply Chain** | [docs/release-process.md](docs/release-process.md) | Build-once GHCR images, SBOM + Sigstore provenance, digest promotion & rollback (no deployment) |
| **Contracts & Policy** | [specs/openapi.generated.json](specs/openapi.generated.json) · [specs/sbom.cdx.json](specs/sbom.cdx.json) · [SECURITY.md](SECURITY.md) | OpenAPI 3.1 schema (82 paths), CycloneDX 1.5 SBOM (36 components) & disclosure policy |
