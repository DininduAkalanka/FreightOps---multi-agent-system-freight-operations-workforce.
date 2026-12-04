<div align="center">

# FreightOps AI

### Multi-Agent AI Operations Platform for Freight Forwarding & Logistics

**An intelligent, tenant-isolated operations layer that connects with existing shared inboxes, shipping paperwork, and carrier rate sheets—turning unstructured RFQs and logistics documents into evidence-backed data, deterministic Decimal quotations, and dual-control human-approved workflows.**

[![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12%2B-009688?logo=fastapi&logoColor=white)](backend/requirements.txt)
[![Frontend](https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20TypeScript-000000?logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20RLS-336791?logo=postgresql&logoColor=white)](backend/migrations/versions)
[![OpenAPI 3.1](https://img.shields.io/badge/API-OpenAPI%203.1-6BA539?logo=openapiinitiative&logoColor=white)](specs/openapi.generated.json)
[![Security Policy](https://img.shields.io/badge/Security-Non--Owner%20RLS%20%2B%20HITL-6E40C9)](SECURITY.md)

[What It Is](#what-is-freightops-ai) · [Problems Solved](#problems-solved--how-it-works) · [Who Uses It](#who-needs-freightops-ai) · [Why FreightOps AI](#why-use-freightops-ai) · [Architecture & Diagrams](#system-architecture) · [Database Model](#database-architecture) · [Security](#security--ai-safety-guarantees) · [Quick Start](#getting-started) · [Engineering Docs](#engineering--architecture-documentation) · [CI & Verification](#verification--ci-gates)

</div>

---

> **Engineering Scope Notice:** This repository hosts the full-stack FreightOps AI synthetic baseline (`apps/web`, `backend`, `workers`, `ai-evaluations`, `specs`). Local execution uses explicitly labeled mock adapters (`MockOIDCAdapter`, `MockModelGatewayAdapter`, `LocalQuarantineStorageAdapter`) and synthetic `.invalid` test fixtures. Outbound email dispatch (`POST /api/v1/quotes/{quote_id}/send`), live carrier bookings, customs submissions, and payment execution remain explicitly disabled (`403 FEATURE_DISABLED_IN_P0`).

---

## What Is FreightOps AI?

International freight forwarders run high-stakes commercial operations across unstructured email threads, PDF attachments, packing lists, commercial invoices, bills of lading, air waybills, and multi-tab carrier rate spreadsheets. **FreightOps AI** does not force forwarders to replace their existing ERP or TMS—instead, it provides a **multi-tenant, bounded multi-agent AI operations workforce** that automates intake triage, document verification, and quotation preparation while enforcing strict financial precision, multi-tenant database isolation, and human-in-the-loop governance.

---

## Problems Solved & How It Works

| Freight Industry Problem | Operational Bottleneck | How FreightOps AI Solves It |
|---|---|---|
| **1. Unstructured Email & RFQ Overload** | Operations teams read hundreds of daily emails across shared inboxes and manually copy mode, origin, destination, cargo weight, and service levels into spreadsheets or TMS tools. | **Signed Intake & Bounded Inquiry Agent:** Ingests forwarded operations mail via HMAC-SHA256 verified webhooks, scrubs unsafe HTML/tracking pixels, deduplicates deliveries, and extracts typed RFQ fields with exact character-span source evidence—leaving missing fields `null` instead of guessing. |
| **2. Slow & Error-Prone Quotation Turnaround** | Delayed quote replies lose deals; manual rate lookups, volumetric weight conversions, rounding errors, and ad-hoc formulas cause margin leakage. | **Rate Governance & Deterministic `Decimal` Engine:** Pricing officers import and validate carrier rate CSVs (with spreadsheet formula-injection protection) and require a separate reviewer to publish immutable rate versions. All quote totals compute deterministically with Python `Decimal` (`ROUND_HALF_UP`), never LLM arithmetic. |
| **3. Cross-Document Discrepancies & Compliance Risk** | Catching mismatched weights (`gross_weight` vs. `net_weight`), package counts, or route details across Commercial Invoices, Packing Lists, and Waybills wastes hours and risks customs holds. | **Quarantine-First Document Pipeline & Exception Engine:** Scans attachments (size, magic bytes, EICAR malware, encrypted PDFs) before parsing, matches documents to shipments only on corroborated criteria, compares semantic fields without conflating gross/net weights, and routes mismatches to an audited exception queue. |
| **4. Fragmented Legacy Tooling** | Small and mid-sized forwarders rely on legacy systems and spreadsheets that lack structured review queues, approval histories, or handling-time analytics. | **Role-Based Operations Workspace:** Provides a clean Next.js TypeScript workspace with split source-to-field review, immutable inquiry/quote revisions (`If-Match` concurrency), manual shipment lifecycle tracking, and tenant-scoped operational metrics. |
| **5. Uncontrolled AI & Multi-Tenant Leakage Risk** | General autonomous AI agents can hallucinate prices, obey prompt injections hidden in vendor PDFs, execute unintended writes, or expose one shipper's rates to another tenant. | **Zero-Tool Extraction, Policy Gateways & Non-Owner RLS:** Replaces unbounded loops with deterministic state machines, isolates runtime queries behind PostgreSQL `FORCE ROW LEVEL SECURITY` (`NOBYPASSRLS`), requires distinct MFA-verified reviewers bound to immutable payload hashes, and isolates bearer tokens in memory. |

---

## Who Needs FreightOps AI?

| Role / Persona | Operational Responsibilities in FreightOps AI | Built-In Guardrails |
|---|---|---|
| **Operations Coordinator** | Triages sanitized inbox messages, reviews AI-extracted RFQ fields against highlighted source text, corrects missing cargo details with audit rationale, generates draft quotes, and tracks manual shipments & exceptions. | Cannot self-approve quotes or import/publish carrier tariffs; stale concurrent edits rejected cleanly (`409`). |
| **Pricing Officer** | Imports carrier rate sheets from CSV, validates overlaps, currencies, and validity windows, and manages rate drafts. | Formula-injection characters (`=`, `+`, `-`, `@`) rejected; cannot self-publish their own imported rate sheets (`403`). |
| **Approver / Reviewer (MFA)** | Publishes validated rate tariffs and approves or rejects submitted quote revisions after inspecting deterministic charge breakdowns. | Mandatory MFA, active tenant membership verification, distinct-actor rule (`403` self-approval block), and exact `payload_hash` + `expires_at` validation. |
| **Tenant Administrator (MFA)** | Manages tenant organization memberships, revokes access immediately, configures signed inbound aliases, exports tenant privacy records, and reconciles legal-hold deletion tombstones. | Last-admin protection prevents lockout; legal holds block premature erasure (`409`), and restore reconciliation reapplies deletion tombstones automatically. |

---

## Why Use FreightOps AI?

1. **Zero LLM Financial Hallucinations:** LLMs extract candidate shipment facts only; all monetary math runs in pure deterministic `Decimal` rules pinned to approved rate versions.
2. **Evidence Over Guesswork:** Every extracted field carries an exact character-span pointer to the sanitized source message, allowing coordinators to verify in seconds. Unresolved fields remain explicitly `null`.
3. **Graceful Continuity Under AI Outage (`AI_KILL_SWITCH_ENABLED`):** Disabling model calls or hitting per-tenant AI quotas (`429`) pauses automated extraction cleanly while keeping manual RFQ entry, rate publishing, deterministic quoting, approvals, and manual export 100% operational.
4. **Hardened Multi-Tenancy at the Database Engine:** Tenant isolation is enforced by PostgreSQL 16 itself under a non-owner, `NOBYPASSRLS` runtime role—never trusting `WHERE tenant_id = ...` filters alone.
5. **Dual-Control Everything That Matters:** Both tariff publication and customer quotation export require a separate human reviewer, cryptographic payload hash matching, and full append-only audit trails.

---

## System Architecture

### 1. Bounded Multi-Agent & Human-in-the-Loop Workflow

FreightOps AI rejects unconstrained, free-looping autonomous agents in favor of **deterministic workflow state machines orchestrating specialized, tightly bounded agents**:

```mermaid
flowchart LR
  Inbound["Forwarded Email / Manual Upload"] --> Gate0["Quarantine & Security Scan\n(MIME, 20 MB Cap, EICAR, PDF Decrypt Check, HTML Scrub)"]
  Gate0 -->|Clean| Orch["Deterministic Workflow Orchestrator\n(PostgreSQL State Machine + Outbox)"]

  Orch --> InqAgent["Inquiry Extraction Adapter\n(Typed JSON + Exact Char-Span Evidence)"]
  Orch --> DocAgent["Document Extraction & Matcher\n(Semantic Field Compare)"]

  InqAgent --> Verify["Deterministic Verifier\n(Strict Pydantic Schema, Null if Unresolved)"]
  DocAgent --> Verify

  Verify -->|Missing / Mismatch| ExcQueue["Exception & Human Review Queue\n(Mandatory Rationale + Full History)"]
  Verify -->|Human Confirmed Revision| QuoteAgent["Rate Selector & Decimal Engine\n(Immutable Rate Snapshot + ROUND_HALF_UP)"]

  QuoteAgent --> Draft["Factual Draft / Clarification Generator\n(Zero Fabricated Rates or ETAs)"]
  Draft --> Approval["Distinct Reviewer Gate (MFA)\n(Payload Hash + Expiry + RBAC Check)"]
  Approval -->|Approved Revision| Export["Authorized Manual Export Bundle\n(Live Outbound Send Disabled)"]
```

### 2. Modular Monolith, Storage & Async Worker Plane

```mermaid
flowchart TB
  Client["Next.js 15 Workspace (apps/web)"] -->|HTTPS JSON + Bearer + X-Tenant-ID| API["FastAPI Modular Monolith (backend/app)"]
  Webhook["Email Forwarding Webhook"] -->|HMAC-SHA256 + Timestamp Replay Check| API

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
    Workers -->|Rehydrate Tenant RLS + CAS Fencing Lease| PG
  end
```

### Agent & Component Trust Boundaries

| Component | Responsibility | Tool & Network Boundary | Abstention / Safety Behavior |
|---|---|---|---|
| **Workflow Orchestrator** | Drives durable job states, retries (`max_attempts=3`), exponential backoff, and DLQ replay. | Authoritative PostgreSQL state & outbox (non-LLM). | Moves exhausted jobs to `dead_letter` queue for operator inspection. |
| **Inquiry Extractor** | Classifies inbound mail and extracts RFQ requirements with character-offset pointers. | **Zero external tools**; Pydantic `extra="forbid"` schema parsing only. | Leaves uncorroborated fields `null`; rejects invalid evidence pointers (`1` bounded repair max). |
| **Document Verifier** | Extracts structured shipping doc fields and cross-checks semantic equivalents. | Scoped clean-object read only; no network egress. | Marks ambiguous shipment matches as `review_required`; keeps `gross_weight` vs `net_weight` separate. |
| **Decimal Pricing Engine** | Selects approved rates and calculates charges, volumetric weights, minimums, and FX rules. | Pure deterministic Python `Decimal` math (`ROUND_HALF_UP`). | Blocks firm quote with explicit reason codes when inputs, valid rates, or FX rules are missing. |
| **Approval & Export Gate** | Enforces submission, MFA decision, and manual bundle export. | Server-computed canonical SHA-256 `payload_hash`. | Blocks self-approval (`403`), stale hash (`409`), expired quote (`422`), and outbound `/send` (`403`). |

---

## Database Architecture

The data layer enforces **defense-in-depth multi-tenant isolation** directly inside PostgreSQL 16 across migrations `0001`–`0008`:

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

### Database Integrity Controls
1. **Non-Owner Runtime Privilege Separation:** Alembic migrations execute via `MIGRATION_DATABASE_URL`, while API/Celery runtime queries connect as `freightops_app` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOBYPASSRLS`) with DDL blocked.
2. **Forced Row-Level Security (`FORCE ROW LEVEL SECURITY`):** Every tenant-owned table enforces transaction-local `current_setting('app.current_tenant_id', true)`. Unbound sessions return **zero rows**, and post-commit/pool `checkin` hooks execute `rollback() -> RESET ALL -> commit()` so connections return cleanly to `IDLE`.
3. **Composite Tenant Foreign Keys:** Child tables reference `(tenant_id, id)` compound keys (e.g., `documents(tenant_id, email_id)` -> `emails(tenant_id, id)`), preventing cross-tenant object linking at the SQL constraint level.
4. **Append-Only Audit & Deletion Ledger:** `freightops_app` holds `SELECT, INSERT` only on `audit_events` and `deletion_tombstones` (`UPDATE`, `DELETE`, `TRUNCATE` revoked), with recursive secret/URL redaction and backup-restore tombstone reapplication (`POST /api/v1/privacy/restore-reconcile`).

---

## Security & AI Safety Guarantees

- **Inbound & Attachment Defense:** Signed webhooks (`HMAC-SHA256` + timestamp replay window), bounded `20 MB` streaming uploads, magic-byte sniffing, EICAR malware blocking, encrypted PDF rejection, HTML XSS/SSRF sanitization, and spreadsheet formula injection checks.
- **Prompt-Injection Isolation:** Untrusted text is wrapped in explicit delimiters; extraction outputs undergo deterministic schema and substring/offset verification with zero arbitrary tool calls or URL fetches.
- **UI Security & Accessibility:** Next.js sets strict CSP/frame/content-type headers, keeps bearer tokens **exclusively in React memory** (`0` `localStorage` / `sessionStorage` writes), and passes `@axe-core/playwright` WCAG 2.2 AA checks across desktop (`1280px`) and mobile (`360px`) viewports.

See [SECURITY.md](SECURITY.md) for full security architecture details and responsible vulnerability reporting.

---

## Technology Stack

| Layer | Technologies | Notes |
|---|---|---|
| **Frontend Workspace** | Next.js 15, React 19, TypeScript (`strict`), Tailwind CSS v4 | In-memory auth, CSP headers, Playwright + `@axe-core/playwright` E2E |
| **Backend API** | Python 3.12+ (FastAPI), Pydantic v2 (`extra="forbid"`), Uvicorn | Modular monolith, RFC 9457 errors, correlation IDs, JSON logging |
| **Database & Migrations** | PostgreSQL 16 (`pgvector/pgvector:pg16`), SQLAlchemy 2, Alembic | Non-owner `FORCE RLS` (`0001`–`0008`), composite keys, outbox pattern |
| **Workers & Queue** | Celery 5, Redis 7 | Lease fencing, bounded retries (`max_attempts=3`), DLQ replay |
| **Object Storage** | MinIO (`cgr.dev/chainguard/minio`) / Local Quarantine Emulator | Private quarantine buckets, SHA-256 verification, signed upload tokens |
| **Contracts & Quality** | OpenAPI 3.1, CycloneDX 1.5 SBOM, Pytest, Ruff, Mypy, Bandit, ESLint | Automated secret/hygiene CI guard, `pip-audit`, AI evaluation harness |

---

## Repository Structure

```text
.
├── .github/workflows/ci.yml        # 5-gate CI: hygiene, backend, PG16 RLS, frontend & containers
├── .githooks/pre-commit            # Local commit guard (blocks protected paths & personal emails)
├── .env.example                    # Synthetic environment template (never commit .env)
├── compose.yaml                    # Multi-container stack (PG16, Redis, MinIO, API, Worker, Web)
├── SECURITY.md                     # Security architecture summary & vulnerability reporting policy
├── architecture/                   # Technical architecture, RLS, AI trust, API & QA specs
│   ├── system-architecture.md      # Modular monolith SAD, context view & ADR summary
│   ├── database-and-rls.md         # Multi-tenant PostgreSQL 16 FORCE RLS & tombstone design
│   ├── ai-safety-and-evals.md      # Prompt-injection defenses, span verification & eval harness
│   ├── api-and-pricing-spec.md     # RFC 9457 REST conventions & Decimal golden fixture
│   └── quality-and-testing.md      # CI gates, Playwright E2E, SAST & defect root-cause summary
├── specs/
│   ├── openapi.generated.json      # Canonical OpenAPI 3.1 schema snapshot (59 paths)
│   └── sbom.cdx.json               # Deterministic CycloneDX 1.5 SBOM (33 components)
├── apps/web/                       # Next.js 15 TypeScript UI + Playwright E2E & WCAG test suites
├── backend/
│   ├── app/                        # Modular FastAPI domain services & RLS enforcement
│   ├── migrations/versions/        # Alembic schema & RLS migrations (0001–0008)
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
└── tests/e2e/                      # Playwright role-journey test documentation
```

---

## Getting Started

> **Synthetic Environment Only:** Local development uses `.env.example` and synthetic `.invalid` fixtures. Never commit `.env`, credentials, or real customer data.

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

---

## Verification & CI Gates

Every pull request and push executes five automated CI gates in [.github/workflows/ci.yml](.github/workflows/ci.yml):
1. **Repository Hygiene & Secret Guard** — blocks `.env`, secret patterns, private doc directories, and exposed personal emails in commit metadata.
2. **Backend Lint, Typecheck, Security & Tests** — Ruff, strict Mypy, Bandit SAST, `pip-audit`, Pytest suite (`91%` coverage baseline), OpenAPI contract diff (`specs/openapi.generated.json`), and AI extraction/prompt-injection evaluation gate.
3. **PostgreSQL 16 Non-Owner RLS Integration** — verifies cross-tenant isolation, append-only audit grants, and webhook alias policies under non-owner role `freightops_app`.
4. **Frontend Lint, Typecheck, Build & A11y Checks** — TypeScript, ESLint, Next.js standalone production build, and DOM/CSP checks (plus local live Playwright + `@axe-core/playwright` cross-role E2E).
5. **Container Build & SBOM Supply Chain** — Compose configuration validation, CycloneDX 1.5 SBOM verification (`specs/sbom.cdx.json`), and multi-stage Docker builds (`api`, `worker`, `web`).

---

## Engineering & Architecture Documentation

| Area | Technical Document | Highlights Covered |
|---|---|---|
| **System Architecture** | [architecture/system-architecture.md](architecture/system-architecture.md) | Modular monolith boundaries, outbox/worker topology, trust boundaries & `ADR-001`–`ADR-012` |
| **Database & Tenancy** | [architecture/database-and-rls.md](architecture/database-and-rls.md) | PostgreSQL 16 `FORCE RLS`, `freightops_app` `NOBYPASSRLS`, composite keys & deletion tombstones |
| **AI Trust & Evals** | [architecture/ai-safety-and-evals.md](architecture/ai-safety-and-evals.md) | Zero-tool extraction, char-span verifier, kill-switch degradation & CI eval thresholds |
| **API & Pricing Spec** | [architecture/api-and-pricing-spec.md](architecture/api-and-pricing-spec.md) | RFC 9457 errors, idempotency, `Decimal` `ROUND_HALF_UP` pricing & dual-control approvals |
| **Quality & E2E Evidence** | [architecture/quality-and-testing.md](architecture/quality-and-testing.md) | Multi-layer test matrix, Playwright/`axe-core` role journeys & live-stack defect root causes |
| **Contracts & Policy** | [specs/openapi.generated.json](specs/openapi.generated.json) · [specs/sbom.cdx.json](specs/sbom.cdx.json) · [SECURITY.md](SECURITY.md) | Canonical 59-path OpenAPI 3.1 schema, CycloneDX 1.5 SBOM & disclosure policy |
