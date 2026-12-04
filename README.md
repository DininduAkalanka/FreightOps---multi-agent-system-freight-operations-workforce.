<div align="center">

# FreightOps AI

### Multi-Tenant Freight Operations SaaS Engineering Platform

**A tenant-isolated SaaS architecture built with FastAPI, PostgreSQL 16 Row-Level Security, Celery/Redis workers, and Next.js 15 TypeScript—turning unstructured freight RFQs and shipping paperwork into evidence-backed data, deterministic Decimal quotations, and dual-control human-approved workflows.**

[![CI Pipeline](https://img.shields.io/badge/CI-GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%7C%20Python%203.12%2B-009688?logo=fastapi&logoColor=white)](backend/requirements.txt)
[![Frontend](https://img.shields.io/badge/Frontend-Next.js%2015%20%7C%20TypeScript-000000?logo=nextdotjs&logoColor=white)](apps/web/package.json)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%2016%20%2B%20RLS-336791?logo=postgresql&logoColor=white)](backend/migrations/versions)
[![Security Policy](https://img.shields.io/badge/Security-Non--Owner%20RLS%20%2B%20HITL-6E40C9)](SECURITY.md)

[Architecture](#architecture-overview) · [Security Guarantees](#security--ai-safety-guarantees) · [Tech Stack](#technology-stack) · [Repository Layout](#repository-structure) · [Getting Started](#getting-started) · [Verification & CI](#verification--ci-gates)

</div>

---

> **Synthetic Development Baseline:** This public repository provides the full-stack application source code, database migrations, container definitions, evaluation harness, and synthetic test suites. Local execution uses explicitly labeled mock adapters (`MockOIDCAdapter`, `MockModelGatewayAdapter`, `LocalQuarantineStorageAdapter`) and synthetic `.invalid` fixtures—no live external mail/carrier integrations, real customer records, or production credentials exist in this codebase.

---

## Architecture Overview

FreightOps AI is structured as a **Modular Monolith + Durable Background Workers** designed to integrate alongside existing freight operations tools without replacing an enterprise ERP/TMS.

### Multi-Agent & Human-in-the-Loop Pipeline

```mermaid
flowchart LR
  Inbound["Signed Email Webhook / Upload"] --> Gate0["Quarantine & Security Scan\n(MIME, Size, Malware, HTML Scrub)"]
  Gate0 -->|Clean| Orch["Transactional Outbox & State Machine\n(PostgreSQL + Lease Fencing)"]

  Orch --> InqAgent["Bounded Inquiry Extraction\n(Structured JSON + Char-Span Evidence)"]
  Orch --> DocAgent["Document Extraction & Match\n(Semantic Field Comparison)"]

  InqAgent --> Verify["Deterministic Verification Gate\n(Strict Schema, Null if Missing)"]
  DocAgent --> Verify

  Verify -->|Discrepancy or Missing| ExcQueue["Exception Queue\n(Human Review & Rationale)"]
  Verify -->|Confirmed Revision| QuoteEngine["Deterministic Decimal Pricing Engine\n(Approved Rate Snapshot + ROUND_HALF_UP)"]

  QuoteEngine --> Approval["Dual-Control Reviewer Gate\n(Distinct Reviewer + MFA + Payload Hash)"]
  Approval -->|Approved Revision| Export["Authorized Manual Export\n(Outbound Send Disabled by Default)"]
```

### Backend & Persistence Plane

```mermaid
flowchart TB
  Client["Next.js 15 Workspace (apps/web)"] -->|HTTPS JSON + Bearer + X-Tenant-ID| API["FastAPI Modular Monolith (backend/app)"]
  Webhook["Inbound Forwarding Webhook"] -->|HMAC-SHA256 + Replay Window| API

  subgraph AppModules["Domain Modules (backend/app)"]
    API --> Core["core: Config, Security Headers, RFC 9457 Errors,\nHMAC Cursors, Idempotency"]
    API --> Auth["auth & organizations: OIDC/Mock Adapter,\nRBAC + MFA, Memberships, Inbound Aliases"]
    API --> Intake["inbox & documents: Quarantine Storage,\nMagic-Byte/EICAR/PDF Scan, XSS Scrub"]
    API --> Pricing["inquiries, rates & quotations:\nEvidence Verifier, CSV Tariff Guard, Decimal Engine"]
    API --> Ops["approvals, shipments, exceptions & privacy:\nDual-Control Approvals, Quota Metering, Tombstones"]
  end

  subgraph DataPlane["Durable Persistence & Async Workers"]
    AppModules -->|Atomic Commit| PG[("PostgreSQL 16 + pgvector\n(Non-Owner NOBYPASSRLS + FORCE RLS)")]
    API -->|Quarantined Objects| Storage[("S3-Compatible MinIO /\nLocal Quarantine Storage")]
    PG -->|Transactional Outbox| Relay["Outbox Relay"]
    Relay -->|Job IDs Only| Redis[("Redis 7 Broker")]
    Redis --> Workers["Celery Workers (workers/)"]
    Workers -->|Rehydrate Tenant RLS + CAS Lease| PG
  end
```

---

## Security & AI Safety Guarantees

- **Non-Owner PostgreSQL Row-Level Security:** Schema migrations run under a dedicated owner role (`MIGRATION_DATABASE_URL`), while the API and Celery workers run as `freightops_app` (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT`, `NOBYPASSRLS`) with `FORCE ROW LEVEL SECURITY`, composite `(tenant_id, id)` foreign keys, and `RESET ALL` connection pool hygiene.
- **Quarantine-First Document Handling:** Uploads pass two-step signed registration, `20 MB` streaming size checks, magic-byte sniffing, EICAR malware checks, encrypted PDF (`/Encrypt`) blocking, HTML script/pixel scrubbing, and CSV formula-injection guards (`=`, `+`, `-`, `@`).
- **Deterministic Pricing & Dual-Control Approvals:** All freight pricing arithmetic uses Python `Decimal` (`ROUND_HALF_UP`) from immutable approved rate snapshots—never LLM arithmetic. Quotes require approval from a distinct MFA-verified reviewer pinned to exact `payload_hash` and `expires_at`. Outbound dispatch (`POST /api/v1/quotes/{quote_id}/send`) returns `403 FEATURE_DISABLED_IN_P0`.
- **Append-Only Audit & Privacy Governance:** `audit_events` grants `SELECT, INSERT` only (`UPDATE`, `DELETE`, `TRUNCATE` revoked in PostgreSQL) with recursive secret redaction, plus MFA-gated tenant privacy exports, legal-hold deletion blocks (`409`), and `DeletionTombstone` restore reconciliation.
- **UI Security & Accessibility:** Next.js sets defensive CSP/frame headers, stores bearer tokens strictly in React memory (`0` `localStorage` / `sessionStorage` writes), and validates WCAG 2.2 AA compliance via `@axe-core/playwright`.

See [SECURITY.md](SECURITY.md) for responsible disclosure and contributor hygiene policy.

---

## Technology Stack

| Layer | Technologies | Notes |
|---|---|---|
| **Frontend Workspace** | Next.js 15, React 19, TypeScript (`strict`), Tailwind CSS v4 | CSP headers, in-memory auth state, Playwright + `@axe-core/playwright` E2E |
| **Backend API** | Python 3.12+ (FastAPI), Pydantic v2 (`extra="forbid"`), Uvicorn | Typed domain modules, RFC 9457 errors, structured JSON logging |
| **Database & Migrations** | PostgreSQL 16 (`pgvector/pgvector:pg16`), SQLAlchemy 2, Alembic | Non-owner RLS (`0001`–`0008`), composite tenant keys, outbox pattern |
| **Workers & Queue** | Celery 5, Redis 7 | Fencing-token leases, bounded retries (`max_attempts=3`), DLQ replay |
| **Object Storage** | MinIO (Compose) / `LocalQuarantineStorageAdapter` | Private quarantine buckets, SHA-256 checksums, short-lived tokens |
| **Contracts & Quality** | OpenAPI 3.1, CycloneDX 1.5 SBOM, Pytest, Ruff, Mypy, Bandit, ESLint | Automated secret/hygiene scanning, `pip-audit`, AI eval harness |

---

## Repository Structure

```text
.
├── .github/workflows/ci.yml        # Hygiene, backend, PG16 RLS, frontend & container CI gates
├── .env.example                    # Synthetic local environment template (never commit .env)
├── compose.yaml                    # Full-stack Compose (PG16, Redis, MinIO, API, Worker, Web)
├── SECURITY.md                     # Security policy, controls & vulnerability reporting
├── specs/
│   ├── openapi.generated.json      # Canonical OpenAPI 3.1 API specification (59 paths)
│   └── sbom.cdx.json               # Deterministic CycloneDX 1.5 SBOM snapshot
├── apps/web/                       # Next.js 15 TypeScript UI + Playwright & a11y test suites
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
└── tests/e2e/                      # E2E documentation pointer
```

---

## Getting Started

> **Synthetic Environment Only:** Run strictly with `.env.example` / synthetic `.invalid` fixtures. Never commit `.env`, API credentials, or real customer data.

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

- **Workspace UI:** `http://localhost:3000`
- **API Docs (local/test only):** `http://localhost:8000/api/docs`
- **Health & Capabilities:** `GET /health/live`, `GET /health/ready`, `GET /api/v1/system/capabilities`

### Option B — Local Verification & Test Suites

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

**PostgreSQL 16 Non-Owner RLS Integration Tests:**

```bash
export TEST_POSTGRES_MIGRATION_URL="postgresql+psycopg://freightops_owner:local_synthetic_owner_pw@localhost:5432/freightops"
export TEST_POSTGRES_APP_URL="postgresql+psycopg://freightops_app:local_synthetic_pw@localhost:5432/freightops"
python -m pytest -v -m postgres_rls
```

**Frontend & Live E2E (`apps/web/`):**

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

## Verification & CI Gates

Every pull request and push executes five automated CI gates in [.github/workflows/ci.yml](.github/workflows/ci.yml):
1. **Repository Hygiene & Secret Guard** — blocks `.env`, secret patterns, internal/private doc directories, and exposed personal emails.
2. **Backend Lint, Typecheck, Security & Tests** — Ruff, strict Mypy, Bandit SAST, `pip-audit`, Pytest, OpenAPI schema diff, and AI extraction/prompt-injection evaluation harness.
3. **PostgreSQL 16 Non-Owner RLS Integration** — verifies cross-tenant isolation, append-only audit grants, and webhook alias policies under non-owner role `freightops_app`.
4. **Frontend Lint, Typecheck, Build & A11y Checks** — TypeScript, ESLint, Next.js standalone production build, and DOM/CSP verification.
5. **Container Build & SBOM Supply Chain** — Compose validation, CycloneDX 1.5 SBOM verification (`specs/sbom.cdx.json`), and immutable multi-stage Docker builds (`api`, `worker`, `web`).
