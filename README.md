<div align="center">

# FreightOps AI

### Multi-Agent AI Operations Platform for Freight Forwarding & Logistics

**An intelligent, tenant-isolated operations layer that connects with existing shared inboxes, shipping documents, and carrier rate sheets—turning unstructured RFQs and paperwork into verified data, deterministic quotations, and human-approved workflows.**

[![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12%2B-009688?logo=fastapi&logoColor=white)](backend/requirements.txt)
[![Frontend](https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20TypeScript-000000?logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20RLS-336791?logo=postgresql&logoColor=white)](docs/03-architecture/data-design.md)
[![AI Governance](https://img.shields.io/badge/AI%20Safety-Bounded%20Agents%20%2B%20HITL-6E40C9)](docs/05-security/ai-security.md)

[Why FreightOps AI](#why-freightops-ai) · [Multi-Agent Architecture](#multi-agent-ai-architecture) · [Backend Architecture](#backend--worker-architecture) · [Database Architecture](#database-architecture) · [Quick Start](#getting-started) · [Documentation](#documentation-index)

</div>

---

## Overview

Freight forwarders run mission-critical international trade on emails, PDFs, and spreadsheets. **FreightOps AI** does not attempt to replace a company's existing ERP or TMS—instead, it provides a **multi-tenant, bounded multi-agent AI workforce** that automates repetitive intake, document verification, and quotation preparation while enforcing strict financial, security, and human-in-the-loop governance.

---

## Why FreightOps AI?

### Core Problems Facing Freight Forwarders & How We Solve Them

| Industry Problem | Operational Bottleneck | How FreightOps AI Solves It |
|---|---|---|
| **1. Unstructured Email & RFQ Overload** | Operations teams read hundreds of daily emails across shared inboxes and manually copy origin, destination, commodity, weight, and dates into spreadsheets or TMS tools. | **Signed Intake & Inquiry Agent:** Ingests forwarded operations mail securely, strips unsafe HTML/tracking pixels, deduplicates deliveries, and extracts typed RFQ fields with exact character/page source pointers. |
| **2. Slow & Error-Prone Quotation Turnaround** | Delayed quote replies lose commercial deals; manual rate lookups, unit conversions, and margin calculations cause costly financial leakage. | **Quotation Agent + Deterministic Pricing Engine:** The AI identifies shipment facts and candidate rate rows, while a deterministic `Decimal` pricing engine computes chargeable weight, surcharges, and margins from approved rate versions—never LLM math. |
| **3. Cross-Document Discrepancies & Missing Paperwork** | Chasing missing Packing Lists, Commercial Invoices, B/Ls, and AWBs—or catching mismatched gross weights and package counts—consumes hours and risks customs delays. | **Quarantined Document Agent & Verification Engine:** Scans uploads before parsing, extracts structured fields with page references, cross-checks semantically equivalent fields across documents, and flags mismatches for human review without mutating source files. |
| **4. Fragmented Legacy Software** | Small and mid-sized forwarders rely on Excel rate sheets and legacy software that lack clean automation or audit trails. | **API-First Operations Workspace:** Integrates via standard email forwarding, rate CSV imports, and manual export/copy workflows without requiring an expensive ERP migration. |
| **5. Uncontrolled AI & Multi-Tenant Risk** | Unrestricted autonomous AI agents can hallucinate prices, obey prompt injections embedded in vendor PDFs, or leak sensitive carrier rates across customer organizations. | **Bounded Orchestration & Non-Owner RLS:** Uses deterministic state machines, allowlisted scoped tools, PostgreSQL `FORCE ROW LEVEL SECURITY`, and mandatory distinct-reviewer approvals before any export or external action. |

---

## Multi-Agent AI Architecture

FreightOps AI rejects unrestricted, free-looping autonomous agents in favor of **controlled, stateful workflow orchestration with specialized bounded agents** ([agent-specification.md](docs/04-ai/agent-specification.md), [workflow-orchestration.md](docs/04-ai/workflow-orchestration.md)).

### Agent Orchestration & Human-in-the-Loop Flow

```mermaid
flowchart LR
  Inbound["Forwarded Email / Upload"] --> Gate0["Quarantine & Security Scan\n(MIME, Size, Malware, HTML Scrub)"]
  Gate0 -->|Clean| Orch["Deterministic Workflow Orchestrator\n(PostgreSQL State Machine + Outbox)"]

  Orch --> InqAgent["Inquiry Agent\n(Classify & Extract RFQ + Evidence)"]
  Orch --> DocAgent["Document Agent\n(PDF/OCR Extract & Page Refs)"]

  InqAgent --> Verify["Deterministic Verification Gate\n(Strict Schema, Null if Missing)"]
  DocAgent --> Verify

  Verify -->|Discrepancy or Missing| ExcAgent["Exception Agent\n(Flag Severity & Review Queue)"]
  Verify -->|Confirmed by Human| QuoteAgent["Quotation Agent\n(Filter Approved Rate Candidates)"]

  QuoteAgent --> Pricing["Deterministic Decimal Pricing Engine\n(Rate Snapshot + Rules + Rounding)"]
  Pricing --> CustAgent["Customer Draft Agent\n(Evidence-Backed Quote / Clarification)"]
  CustAgent --> Approval["Distinct Human Reviewer Gate\n(Payload Hash + Expiry + RBAC)"]
  Approval -->|Approved Revision| Export["Authorized Manual Export\n(P0) / Gated Send (P1)"]
```

### Specialized Agent Inventory & Trust Boundaries

| Agent | Phase | Role & Responsibility | Tool Access & Trust Boundary | Abstention / Escalation Rule |
|---|---|---|---|---|
| **Workflow Orchestrator** | `P0` | Deterministic software state machine managing transitions, retries, leases, and policy checks. | Authoritative PostgreSQL state & outbox (non-LLM). | Moves exhausted jobs (`max_attempts=3`) to `dead_letter` queue. |
| **Inquiry Agent** | `P0` | Classifies inbound mail and extracts structured RFQ requirements with exact source spans. | **Zero tools;** strict Pydantic `extra="forbid"` schema output only. | Leaves missing fields `null`; flags ambiguities for review. |
| **Document Agent** | `P0` | Extracts structured fields from Commercial Invoices, Packing Lists, B/Ls, AWBs, and PODs. | Scoped read of quarantined clean object only; no network egress. | Abstains on low-quality scans, unknown layouts, or blocked files. |
| **Quotation Agent** | `P0` | Matches confirmed inquiry requirements against approved rate versions. | Read-only `get_eligible_rates(inquiry_revision_id, as_of)` via policy gateway. | Blocks firm quote if rate expired, FX missing, or unit unsupported. |
| **Exception Agent** | `P0` | Classifies cross-document mismatches (e.g., invoice vs. packing list weight) and missing data. | Read-only comparison context; no external write tools. | Opens human review exception; never alters source records. |
| **Customer Agent** | `P0` | Drafts clarification requests or quotation summaries strictly from verified snapshots. | **Zero write tools;** cannot send emails or invent ETAs/rates. | Abstains if recipient or required snapshot facts are unverified. |
| **Verification Engine** | `P0` | Deterministic validation of schemas, source offsets, units, currency, and RBAC rules. | Pure deterministic policy & `Decimal` validation logic. | Rejects invalid evidence pointers or policy mismatches. |
| **Tracking / Knowledge / Finance** | `P1`–`P2` | Carrier event normalization, tenant-ACL SOP RAG, and invoice-vs-quote variance checks. | Scoped carrier adapters / ACL-filtered `pgvector` / read-only finance. | **Disabled in P0**; never authorizes payments or guesses ETAs. |

---

## Backend & Worker Architecture

FreightOps AI is engineered as a **Modular Monolith + Durable Background Workers** (`ADR-001`, `ADR-003`), avoiding premature microservice overhead while maintaining strict domain boundaries and crash-recoverable asynchronous execution.

```mermaid
flowchart TB
  Client["Next.js 15 Workspace (apps/web)"] -->|HTTPS JSON + Bearer + X-Tenant-ID| API["FastAPI Modular Monolith (backend/app)"]
  Webhook["Email Forwarding Webhook"] -->|HMAC-SHA256 + Timestamp| API

  subgraph AppPlane["Modular Monolith Domain Layer"]
    API --> Core["core: Config, Security Guards, RFC 9457 Errors,\nSigned Cursor Pagination, Idempotency"]
    API --> Auth["auth & organizations: OIDC/Mock Adapter,\nRBAC + MFA, Memberships, Aliases"]
    API --> Intake["inbox & documents: Webhook Dedupe, Quarantine\nStorage, Magic-Byte/EICAR/PDF Scan, XSS Scrub"]
    API --> Audit["audit: Append-Only Redacted Event Ledger"]
    API --> WF["workflows: Job State Machine & Outbox"]
  end

  subgraph DataAndAsyncPlane["Durable Persistence & Worker Plane"]
    WF -->|Atomic DB Commit| PG[("PostgreSQL 16 + pgvector\n(Non-Owner NOBYPASSRLS + FORCE RLS)")]
    Intake -->|Quarantined Blobs| Storage[("Private Object Storage\n(MinIO / Local Emulator)")]
    Relay["Outbox Relay"] -->|Poll Pending Events| PG
    Relay -->|Untrusted Job IDs Only| Redis[("Redis 7 Broker")]
    Redis --> Workers["Celery Workers (workers/)"]
    Workers -->|Rehydrate Tenant Context + Fencing-Token CAS Lease| PG
  end
```

### Core Backend Engineering Guarantees
- **Authoritative Outbox & Lease Fencing (`ADR-003`):** Queue messages are untrusted IDs. Every job state lives in PostgreSQL (`jobs` + `outbox_events`), claimed with atomic compare-and-swap `fencing_token` leases and bounded retries (`max_attempts=3`) with jittered exponential backoff and dead-letter recovery.
- **RFC 9457 Problem Details & Idempotency:** All errors return structured `application/problem+json` with `trace_id` correlation and zero internal stack/secret leakage. `POST` mutations honor `Idempotency-Key` with canonical payload hashing (`409` on payload mismatch).
- **Quarantine-First Document Pipeline:** Every upload passes two-step signed-token registration, bounded 20 MB streaming checks, magic-byte sniffing, EICAR malware detection, encrypted PDF (`/Encrypt`) blocking, and HTML `<script>`/tracking-pixel scrubbing before any downstream processing.

---

## Database Architecture

The data layer enforces **defense-in-depth multi-tenant isolation** at both the application boundary and PostgreSQL storage engine (`ADR-002`, [data-design.md](docs/03-architecture/data-design.md)).

### Core Logical Entity-Relationship Model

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

  EMAIL ||--o| INQUIRY : originates_M3
  INQUIRY ||--o{ QUOTE : generates_M4
  RATE_VERSION ||--o{ RATE_ROW : defines_M4
  QUOTE ||--o{ QUOTE_REVISION : versions_M4
  QUOTE_REVISION ||--o{ APPROVAL : reviewed_M5
  ORGANIZATION ||--o{ SHIPMENT : manages_M6
  SHIPMENT ||--o{ EXCEPTION : raises_M6
```

### Database Security & Integrity Design
1. **Non-Owner Runtime Role (`SEC-03`):** Migrations execute via a separate owner role (`MIGRATION_DATABASE_URL`), while the API and Celery workers connect as `freightops_app` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOBYPASSRLS`).
2. **Forced Row-Level Security (`SEC-02`):** Every tenant-owned table has `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with policies checking parameterized transaction-local `current_setting('app.current_tenant_id', true)`. Absent context returns **zero rows**.
3. **Composite Tenant Foreign Keys:** Tenant-owned tables use composite `(tenant_id, id)` primary and foreign keys (e.g., `documents(tenant_id, email_id)` → `emails(tenant_id, id)`), preventing cross-tenant references at the constraint level.
4. **Connection Pool Hygiene:** PostgreSQL pool `checkin` hooks execute `rollback() -> RESET ALL -> commit()` so pooled connections always return cleanly to `IDLE` with zero residual tenant GUCs.
5. **Append-Only Audit Ledger (`SEC-09`):** `freightops_app` holds `SELECT, INSERT` only on `audit_events` (`UPDATE`, `DELETE`, `TRUNCATE` revoked) with recursive redaction of tokens, secrets, and signed URLs.

---

## Technology Stack

| Layer | Technologies | Notes |
|---|---|---|
| **Frontend Workspace** | Next.js 15, React 19, TypeScript (`strict`), Tailwind CSS v4 | CSP headers, in-memory session handling, WCAG-oriented landmarks |
| **Backend API** | Python 3.12+ (3.12 container / 3.15 verified), FastAPI, Pydantic v2 (`extra="forbid"`), Uvicorn | Typed domain modules, correlation IDs, structured JSON logging |
| **Database & Migrations** | PostgreSQL 16 (`pgvector/pgvector:pg16`), SQLAlchemy 2, Alembic | Non-owner RLS, composite FKs, transactional outbox |
| **Workers & Queue** | Celery 5, Redis 7 | Bounded retries, lease fencing, DLQ replay |
| **Object Storage** | MinIO (S3-compatible in Compose) / `LocalQuarantineStorageAdapter` | Private quarantine bucket, SHA-256 verification, short-lived signed tokens |
| **CI/CD & Quality** | GitHub Actions, Pytest, Ruff, Mypy (`strict`), Bandit, ESLint | Automated secret scan, unit/API tests, live Postgres 16 RLS integration |

---

## Repository Structure

```text
freightops-ai/
├── AGENTS.md                       # Mandatory engineering, safety, and milestone governance
├── README.md                       # Architecture, product, and setup documentation
├── compose.yaml                    # Local stack (Postgres 16, Redis 7, MinIO, API, Worker, Web)
├── .env.example                    # Synthetic environment template (never commit .env)
├── .github/
│   ├── PULL_REQUEST_TEMPLATE.md    # PR verification & security review checklist
│   └── workflows/ci.yml            # Hygiene, backend, live Postgres 16 RLS, and frontend CI
├── apps/web/                       # Next.js TypeScript operations workspace
├── backend/
│   ├── app/                        # FastAPI modular monolith domain packages
│   ├── migrations/versions/        # Versioned Alembic migrations (0001_m1, 0002_m2)
│   ├── tests/                      # Unit, API, security, and live PostgreSQL RLS tests
│   ├── pyproject.toml              # Ruff, Mypy, Pytest configuration
│   ├── requirements.txt            # Pinned runtime dependencies
│   └── requirements-dev.txt        # Pinned dev/test/SAST dependencies
├── workers/                        # Celery worker entrypoint & task handlers
├── infrastructure/
│   ├── postgres/init-roles.sh      # Non-owner NOBYPASSRLS runtime role bootstrap
│   └── terraform/                  # Future IaC placeholder (not provisioned)
├── ai-evaluations/                 # Synthetic evaluation corpus & harness (M3+)
├── tests/e2e/                      # Playwright E2E suite placeholder (M5–M7)
└── docs/                           # Complete SRS, SAD, AI, security, QA & RTM baseline
```

---

## Getting Started

> **Environment & Data Policy:** Local development runs strictly with synthetic fixtures (`example.invalid` addresses) and explicitly labeled mock adapters (`MockOIDCAdapter`, `LocalQuarantineStorageAdapter`, `MockMalwareScanner`). Never commit `.env` or use real customer records.

### Option A — Full Stack with Docker Compose

**Prerequisites:** Docker Desktop (Docker Compose v2+).

```powershell
# Windows PowerShell
Copy-Item .env.example .env
docker-compose -f compose.yaml up --build
```

```bash
# Linux / macOS
cp .env.example .env
docker compose up --build
```

Apply database migrations using the **owner migration role**:

```bash
MIGRATION_DATABASE_URL="postgresql+psycopg://freightops_owner:local_synthetic_owner_pw@localhost:5432/freightops" \
  python -m alembic -c backend/alembic.ini upgrade head
```

- **Workspace UI:** `http://localhost:3000`
- **API Docs (local/test only):** `http://localhost:8000/api/docs`
- **Health & Capabilities:** `/health/live`, `/health/ready`, `/api/v1/system/capabilities`

### Option B — Local Backend & Frontend Verification

**Backend (`backend/`):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Unit & API tests (SQLite FK-enforced synthetic suite)
.\.venv\Scripts\python.exe -m pytest -v -m "not postgres_rls" --cov=app --cov-report=term-missing

# Lint, strict typing & SAST
.\.venv\Scripts\python.exe -m ruff check app tests migrations ..\workers
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m bandit -r app migrations ..\workers -ll
```

**Live PostgreSQL 16 Non-Owner RLS Integration (`TC-02`):**

```bash
export TEST_POSTGRES_MIGRATION_URL="postgresql+psycopg://freightops_owner:local_synthetic_owner_pw@localhost:5432/freightops"
export TEST_POSTGRES_APP_URL="postgresql+psycopg://freightops_app:local_synthetic_pw@localhost:5432/freightops"
python -m pytest -v -m postgres_rls
```

**Frontend (`apps/web/`):**

```powershell
cd apps\web
pnpm install --frozen-lockfile
pnpm run typecheck
pnpm run lint
pnpm run build
```

---

## Delivery Roadmap & Verification Status

| Milestone | Scope | Status |
|---|---|---|
| **M0 — Engineering Foundation** | Repo scaffold, pinned deps, Compose, CI pipelines, RFC 9457 errors, JSON logging | **Complete & CI Verified** |
| **M1 — SaaS Foundation** | Mock OIDC + MFA, memberships, RBAC, inbound aliases, audit ledger, PostgreSQL 16 RLS | **Complete & CI Verified** |
| **M2 — Smart Logistics Inbox** | Signed email webhooks, dedupe, quarantine storage, MIME/malware/PDF scan, outbox & job leases | **Complete & CI Verified** |
| **M3 — AI Intelligence** | Email classification, grounded RFQ extraction with source evidence, correction & confirm UI | **Complete & CI Verified** |
| **M4 — Quotation Engine** | Approved rate CSV import/publish, deterministic `Decimal` pricing, golden fixture (`1300.00 USD`) | **Complete & CI Verified** |
| **M5 — Approval Workflows** | Distinct reviewer + MFA approval, immutable payload hash binding, P0 manual export gate | **Complete & CI Verified** |
| **M6 — Operational Workspace** | Doc match/compare, exceptions history, customers, manual shipments, AI quotas & analytics | **Complete & CI Verified** |
| **M7 — Production Hardening** | MFA privacy exports, legal-hold deletion tombstones, restore reconcile, OpenAPI/SBOM, WCAG & G1 packet | **Complete & G1 Verified** |

All pull requests and pushes execute five CI gates in [.github/workflows/ci.yml](.github/workflows/ci.yml): **Repository Hygiene & Secret Guard**, **Backend Lint/Typecheck/SAST/Audit/AI-Eval/Tests**, **PostgreSQL 16 Non-Owner RLS Integration**, **Frontend Lint/Typecheck/Build/A11y-Tests**, and **Container Build & SBOM Supply Chain**.

---

## Documentation Index

| Area | Authoritative Documents |
|---|---|
| **Governance & Planning** | [docs/README.md](docs/README.md) · [Implementation Status](docs/implementation-status.md) · [Implementation Blueprint](docs/10-agent-handoff/implementation-blueprint.md) · [Open Questions](docs/10-agent-handoff/open-questions-and-assumptions.md) |
| **Product & Requirements** | [PRD](docs/01-product/prd.md) · [Domain Workflows](docs/01-product/domain-workflows.md) · [SRS](docs/02-requirements/srs.md) · [NFRs](docs/02-requirements/nonfunctional-requirements.md) |
| **Architecture & Pricing** | [SAD](docs/03-architecture/sad.md) · [Data Design](docs/03-architecture/data-design.md) · [API Contract](docs/03-architecture/api-contract.md) · [Pricing Engine](docs/03-architecture/pricing-engine.md) · [ADRs](docs/03-architecture/architecture-decisions.md) |
| **AI & Security** | [Agent Specification](docs/04-ai/agent-specification.md) · [Workflow Orchestration](docs/04-ai/workflow-orchestration.md) · [AI Security](docs/05-security/ai-security.md) · [Security Architecture](docs/05-security/security-architecture.md) · [Threat Model](docs/05-security/threat-model.md) |
| **Quality & Testing** | [Test Strategy](docs/06-quality/test-strategy.md) · [Test Catalog](docs/06-quality/test-cases.md) · [Requirements Traceability Matrix (RTM)](docs/06-quality/traceability.md) |
| **Agent Rules** | [AGENTS.md](AGENTS.md) |
