# FreightOps AI

**Multi-tenant, evidence-backed AI operations platform for independent freight forwarders.**

FreightOps AI is an AI-assisted operational layer that connects with the shared operations inboxes, shipping documents, and approved rate sheets logistics teams already use—turning unstructured quotation requests and attachments into verified structured records, deterministic `Decimal` quotations, and human-approved drafts.

> **Current Implementation Status (2026-12-03):** Milestones **M0 (Engineering Foundation)**, **M1 (SaaS Foundation & PostgreSQL 16 Non-Owner RLS)**, and **M2 (Smart Logistics Inbox, Quarantine Security & Durable Outbox)** are implemented on branch `feat/m2-smart-inbox` using synthetic fixtures and explicitly labeled mock adapters. Milestones **M3–M7** are in active roadmap execution. No live carrier/mail integration, outbound send, payment execution, production deployment, or compliance certification exists.

---

## Table of Contents

1. [Why FreightOps AI? (Problem & Solution)](#why-freightops-ai-problem--solution)
2. [Product Scope & Milestone Status](#product-scope--milestone-status)
3. [System Architecture (All Levels)](#system-architecture-all-levels)
4. [Security, Trust & AI Governance Boundaries](#security-trust--ai-governance-boundaries)
5. [Technology Stack](#technology-stack)
6. [Repository Structure](#repository-structure)
7. [Getting Started (Local Synthetic Environment)](#getting-started-local-synthetic-environment)
8. [Using the Implemented M1/M2 Workflows](#using-the-implemented-m1m2-workflows)
9. [Testing, Quality Gates & CI/CD](#testing-quality-gates--cicd)
10. [Documentation Index & Governance](#documentation-index--governance)

---

## Why FreightOps AI? (Problem & Solution)

### The Operational Problem
Independent freight forwarders (typically 5–50 employees handling international air and ocean shipments) spend significant daily staff capacity on repetitive, error-prone manual coordination across disconnected inboxes, PDFs, and spreadsheets:

| Operational Pain Point | Impact on Freight Forwarders | How FreightOps AI Solves It |
|---|---|---|
| **Unstructured RFQ & operations emails** | Staff read every email in shared inboxes and re-type origin, destination, cargo, and weight into spreadsheets or TMS tools. | **Smart Logistics Inbox:** Signed email forwarding ingestion, HTML/XSS sanitization, deduplication, and typed structured extraction (`M2`–`M3`). |
| **Slow or missed quotation responses** | Delayed quotes result in lost commercial opportunities; manual charge calculations risk currency or margin errors. | **Deterministic Quotation Engine:** AI extracts facts with source pointers; a strict `Decimal` pricing engine calculates charges from approved rate versions (`M3`–`M4`). |
| **Document mismatches & missing paperwork** | Weight, package, or route discrepancies between Commercial Invoices, Packing Lists, B/Ls, and AWBs cause costly clearance delays. | **Quarantined Document Intelligence:** Safe ingestion, native PDF/OCR extraction, source page evidence, and cross-document discrepancy flags for human review (`M2`–`M3`, `M6`). |
| **Risk of unreviewed AI errors or data leaks** | Generic autonomous agents can hallucinate prices, leak multi-tenant rate sheets, or obey prompt injections hidden inside inbound emails. | **Bounded Workflows & Human Gate:** Explicit state machines, non-owner PostgreSQL Row-Level Security (RLS), zero unrestricted agent tools, and distinct-reviewer approvals (`M1`–`M5`). |

FreightOps AI **complements rather than replaces** existing ERP/TMS platforms, prioritizing fast onboarding, Excel/CSV compatibility, source-linked evidence, and auditable human control.

---

## Product Scope & Milestone Status

| Phase / Milestone | Capability | Status |
|---|---|---|
| **M0 — Engineering Foundation** | Modular monolith layout, pinned dependencies, Docker Compose, `.env.example`, RFC 9457 errors, structured JSON logging, CI hygiene. | **Implemented & CI Verified** |
| **M1 — SaaS Foundation** | Mock OIDC auth + MFA enforcement, global user identity + tenant memberships, RBAC, last-admin protection, HMAC-signed cursor pagination, `Idempotency-Key` conflict checks, append-only redacted `audit_events`, PostgreSQL 16 `FORCE ROW LEVEL SECURITY` with non-owner `NOBYPASSRLS` role (`freightops_app`), Next.js tenant-switcher shell. | **Implemented & CI Verified (PostgreSQL 16 RLS passed)** |
| **M2 — Smart Logistics Inbox** | HMAC-SHA256 signed email forwarding webhooks + replay window + alias binding + deduplication, private quarantine storage emulator + signed tokens, MIME/magic-byte/size/EICAR-malware/encrypted-PDF scanner, HTML XSS scrubbing, durable PostgreSQL outbox + fencing-token job leases + bounded retries/DLQ + operator replay, Next.js sanitized inbox UI. | **Implemented & Locally Verified** (`34` backend tests, `94%` coverage, `ruff`/`mypy`/`bandit`/`next build` clean; M2 branch CI pending) |
| **M3 — AI Intelligence & Extraction** | Email classification, typed RFQ & document extraction with exact source pointers, mock model gateway, human correction & confirmation UI. | Planned |
| **M4 — Quotation Engine** | Approved rate CSV import/validation/publish, chargeable weight rules, deterministic `Decimal` pricing engine, golden fixture (`1300.00 USD`). | Planned |
| **M5 — Approval Workflows & Export** | Distinct human reviewer approval bound to canonical payload hash, expiry checks, manual copy/export only (no outbound send). | Planned |
| **M6 — Operational Workspace** | Customer directory, manual shipment lifecycle with optimistic concurrency, exception resolution, usage caps, operational metrics. | Planned |
| **M7 — Production Hardening** | Privacy export/deletion/legal holds, load/accessibility/DR restore drills, security & release gate (`G1`/`G2`) evidence. | Planned |
| **P1 / P2 — Deferred Scope** | Native Gmail/Graph OAuth connectors, gated outbound sending, carrier tracking (DCSA/IATA ONE Record), RAG over SOPs, invoice reconciliation, predictive ML. | **Disabled & Blocked in P0** |

> **Mock vs. Real Integrations:** P0 development uses explicitly labeled mock adapters (`MockOIDCAdapter`, `LocalQuarantineStorageAdapter`, `MockMalwareScanner`, and `mock_forwarding` webhook payloads). Production OIDC, S3/MinIO, ClamAV/managed scanning, and LLM/OCR providers require explicit human approval, DPAs, and security review before enabling.

---

## System Architecture (All Levels)

### 1. Container & Deployment Architecture
FreightOps AI is designed as a **modular monolith + separate background workers** (`ADR-001`), keeping operational complexity low while preserving strict module boundaries and durable state in PostgreSQL (`ADR-003`).

```mermaid
flowchart TB
  Users["Freight Operations Staff"] -->|HTTPS| Web["Next.js 15 Workspace UI (apps/web)"]
  Mail["Approved Forwarding Webhook"] -->|HMAC-SHA256 + Timestamp| API["FastAPI Modular Monolith (backend)"]
  Web -->|REST JSON + Bearer + X-Tenant-ID| API

  subgraph PrivateDataPlane["Private Application & Data Plane"]
    API -->|Non-owner NOBYPASSRLS Role + SET LOCAL tenant_id| PG[("PostgreSQL 16 + pgvector\n(Authoritative State, RLS, Outbox)")]
    API -->|Quarantine Upload / Signed Token| Obj[("Private Object Storage\n(MinIO / Quarantine Emulator)")]
    Outbox["Outbox Relay"] -->|Poll Pending Events| PG
    Outbox -->|Untrusted Job IDs Only| Redis[("Redis 7 Broker")]
    Redis --> Workers["Celery Workers (workers/)"]
    Workers -->|Rehydrate Tenant Context & Claim Lease| PG
    Workers -->|Scan / Future Bounded Extraction| Obj
  end
```

### 2. Modular Monolith Domain Boundaries (`backend/app/`)
Domain services never import HTTP controllers or vendor SDKs directly; integrations sit behind typed ports (`ADR-005`).

| Module | Ownership | Current State |
|---|---|---|
| `core` | Typed settings (`SecretStr`, P0/prod safety guards), DB engine + pool `RESET ALL` checkin hook, RFC 9457 error handlers, JSON logging with secret redaction, HMAC-signed cursor pagination, `Idempotency-Key` ledger. | Active (`M0`–`M2`) |
| `auth` | OIDC verifier port, `MockOIDCAdapter` (`local`/`test` only), principal & active-membership tenant resolution, RBAC + MFA enforcement. | Active (`M1`) |
| `organizations` | Organizations, users, memberships, invitations, last-admin protection, verified inbound routing aliases. | Active (`M1`) |
| `audit` | Append-only `audit_events` (`INSERT` + `SELECT` only for runtime role), recursive sensitive-field redaction. | Active (`M1`) |
| `inbox` | Signed webhook authentication, replay window, alias binding, event deduplication, sanitized plain-text inbox views. | Active (`M2`) |
| `documents` | Quarantine object storage port + local emulator, magic-byte MIME/size/EICAR/encrypted-PDF scanning, HTML XSS scrubber, two-step token-bound uploads. | Active (`M2`) |
| `workflows` | Authoritative PostgreSQL `jobs` & `outbox_events`, CAS fencing-token leases, jittered bounded retries (`max_attempts=3`), DLQ & operator replay. | Active (`M2`) |
| `inquiries`, `rates`, `quotations`, `shipments`, `exceptions`, `approvals`, `usage`, `customers`, `integrations` | Domain package boundaries reserved for Milestones `M3`–`M6`. | Scaffolded (`M0`) |

### 3. Multi-Tenant Data & Isolation Model
- Every tenant-owned table carries `tenant_id UUID NOT NULL` and composite primary/foreign keys `(tenant_id, id)` (`ADR-002`).
- PostgreSQL **Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`)** is enforced on all tenant-owned tables (`memberships`, `invitations`, `inbound_aliases`, `audit_events`, `idempotency_records`, `stored_objects`, `emails`, `documents`, `jobs`, `outbox_events`).
- Database migrations run under a dedicated owner identity (`MIGRATION_DATABASE_URL`), while runtime API/worker queries execute under a separate **non-owner, `NOSUPERUSER`, `NOBYPASSRLS`** role (`freightops_app`).
- On every transaction, tenant context is bound via parameterized `SELECT set_config('app.current_tenant_id', :tenant_id, true)` after verifying active membership; missing context returns zero rows. Connection pool `checkin` executes `rollback() -> RESET ALL -> commit()` to guarantee zero state leakage across pooled connections.

---

## Security, Trust & AI Governance Boundaries

FreightOps AI treats all external emails, attachments, OCR text, and queue messages as **untrusted data**:

- **Zero unrestricted AI agency (`SEC-10`):** Models never receive raw shell, SQL, browser, credential, or arbitrary outbound network tools.
- **Zero model-generated pricing (`ADR-007`):** LLMs interpret requests; deterministic `Decimal` pricing rules calculate charges from human-published rate versions.
- **Quarantine before parsing (`SEC-06`):** Attachments exceeding 20 MB, failing magic-byte MIME validation, containing encrypted PDFs (`/Encrypt`), archives/executables, or matching malware test signatures (EICAR) are marked `blocked` and never reach parsers or models.
- **No raw HTML rendering (`SEC-05`):** Inbound email bodies are stripped of `<script>`, `<style>`, tags, and remote tracking URLs into plain text (`sanitized_text_preview`).
- **Fail-closed production config (`SEC-07`):** `Settings` refuses to boot in `staging`/`production` if mock OIDC, mock AI gateway, synthetic seed flags, placeholder secrets, or deferred P1/P2 flags are enabled.
- **No unreviewed external writes in P0 (`ADR-009`):** Outbound email sending, live carrier bookings, customs filings, and payment execution are disabled.

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| **Frontend** | Next.js 15, React 19, TypeScript (strict), Tailwind CSS v4 | Operations SaaS workspace UI with CSP & security headers |
| **Backend API** | Python 3.12+ (3.12 container / 3.15 tested locally), FastAPI, Pydantic v2, Uvicorn | Modular monolith REST API & strict schema validation |
| **Database & Migrations** | PostgreSQL 16 (`pgvector/pgvector:pg16`), SQLAlchemy 2, Alembic | Tenant-isolated relational storage, RLS, transactional outbox |
| **Async Workers** | Celery 5 + Redis 7 | Non-authoritative task transport & lease-fenced job execution |
| **Object Storage** | MinIO (S3-compatible in Compose) / `LocalQuarantineStorageAdapter` | Private quarantined raw emails and document objects |
| **Quality & Security Tooling** | Pytest, pytest-cov, Ruff, Mypy (`strict`), Bandit, ESLint, GitHub Actions | Automated testing, typing, SAST, and secret hygiene |

---

## Repository Structure

```text
freightops-ai/
├── AGENTS.md                       # Mandatory engineering, safety, and milestone rules
├── README.md                       # Project overview, architecture, and setup guide
├── compose.yaml                    # Local synthetic development stack (Postgres, Redis, MinIO, API, Worker, Web)
├── .env.example                    # Synthetic environment template (never commit .env)
├── .github/
│   ├── PULL_REQUEST_TEMPLATE.md    # PR verification & security checklist
│   └── workflows/ci.yml            # Hygiene, backend, live Postgres 16 RLS, and frontend CI jobs
├── apps/web/                       # Next.js TypeScript workspace UI
├── backend/
│   ├── app/                        # FastAPI modular monolith domain packages
│   ├── migrations/versions/        # Versioned Alembic migrations (0001 M1, 0002 M2)
│   ├── tests/                      # Unit, API, security, and live PostgreSQL RLS tests
│   ├── pyproject.toml              # Ruff, Mypy, Pytest configuration
│   ├── requirements.txt            # Pinned runtime dependencies
│   └── requirements-dev.txt        # Pinned dev/test/SAST dependencies
├── workers/                        # Celery worker entrypoint & task handlers
├── infrastructure/
│   ├── postgres/init-roles.sh      # Non-owner NOBYPASSRLS runtime role bootstrap
│   └── terraform/                  # Placeholder for future approved IaC (not provisioned)
├── ai-evaluations/                 # Synthetic AI evaluation harness placeholder (M3+)
├── tests/e2e/                      # Playwright E2E placeholder (M5–M7)
└── docs/                           # Authoritative engineering baseline (SRS, SAD, security, QA, RTM)
```

---

## Getting Started (Local Synthetic Environment)

> **Safety rule:** Only run with synthetic data (`example.invalid` addresses). Never commit `.env`, real credentials, or customer data, and never enable synthetic seeding outside `local`/`test`.

### Option A — Full Stack via Docker Compose (Recommended for PostgreSQL RLS & Services)

**Prerequisites:** Docker Desktop (with Docker Compose v2/v5+).

```powershell
# Windows PowerShell
Copy-Item .env.example .env
docker-compose -f compose.yaml up --build
```

```bash
# Linux / macOS
cp .env.example .env
docker compose -f compose.yaml up --build
```

Apply database migrations using the **migration owner identity** (separate from runtime `freightops_app`):

```bash
# Run migrations against the Compose PostgreSQL container
MIGRATION_DATABASE_URL="postgresql+psycopg://freightops_owner:local_synthetic_owner_pw@localhost:5432/freightops" \
  python -m alembic -c backend/alembic.ini upgrade head
```

Service endpoints once running:
- **Frontend Workspace:** `http://localhost:3000`
- **Backend API & Docs (local/test only):** `http://localhost:8000/api/docs`
- **Liveness / Readiness:** `http://localhost:8000/health/live`, `http://localhost:8000/health/ready`
- **Capabilities Manifest:** `http://localhost:8000/api/v1/system/capabilities`

### Option B — Local Backend & Frontend Tooling (Without Docker)

**Backend (`backend/`):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Run unit & API tests (SQLite FK-enforced synthetic mode)
.\.venv\Scripts\python.exe -m pytest -v -m "not postgres_rls" --cov=app --cov-report=term-missing

# Static analysis, strict typing & SAST
.\.venv\Scripts\python.exe -m ruff check app tests migrations ..\workers
.\.venv\Scripts\python.exe -m mypy app
.\.venv\Scripts\python.exe -m bandit -r app migrations ..\workers -ll
```

*(Note on Windows hosts with Application Control policies: invoke tools via `.\.venv\Scripts\python.exe -m <tool>`, and `tests/conftest.py` automatically sets `DISABLE_SQLALCHEMY_CEXT=1` on `win32`.)*

**Live PostgreSQL 16 RLS Integration Test (`TC-02`):**

```bash
# With PostgreSQL 16 running (e.g., via compose.yaml postgres service):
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

## Using the Implemented M1/M2 Workflows

All authenticated tenant routes derive workspace scope strictly from verified active memberships (`X-Tenant-ID` validated against `memberships`) and return RFC 9457 `application/problem+json` errors on failure.

1. **Obtain a synthetic local token (`local`/`test` mock OIDC only):**
   - `POST /api/v1/auth/mock-token` with `subject`, `email`, `display_name`, and `mfa_verified: true`.
2. **Inspect identity & active memberships:**
   - `GET /api/v1/me` and `GET /api/v1/memberships` (`Cache-Control: no-store`).
3. **Manage tenant invitations, revocations & inbound aliases (`tenant_admin` + MFA):**
   - `POST /api/v1/memberships/invitations` (supports `Idempotency-Key`)
   - `POST /api/v1/memberships/invitations/{id}/accept`
   - `DELETE /api/v1/memberships/{id}` (protects last active `tenant_admin`)
   - `POST /api/v1/inbound-aliases` / `GET /api/v1/inbound-aliases`
   - `GET /api/v1/audit` (scoped append-only audit log with cursor pagination)
4. **Ingest emails via signed forwarding webhook:**
   - `POST /api/v1/webhooks/email/{provider}` with `X-Webhook-Timestamp` + `X-Webhook-Signature` (`HMAC-SHA256` over `{timestamp}.{raw_body}`).
   - Browse sanitized queue: `GET /api/v1/emails` and `GET /api/v1/emails/{id}` (or inspect in the Next.js Workspace UI at `http://localhost:3000`).
5. **Upload & scan documents through quarantine (`coordinator`):**
   - `POST /api/v1/documents` → returns `document_id` and short-lived `upload_token`.
   - `POST /api/v1/documents/{id}/complete` with `X-Upload-Token` and multipart `file` → validates size, magic-byte MIME, malware, and encrypted PDFs before queuing extraction.
   - `GET /api/v1/documents/{id}` and `GET /api/v1/jobs/{id}` / `POST /api/v1/jobs/{id}/retry`.

---

## Testing, Quality Gates & CI/CD

Every push to `main` / `feat/**` and every pull request runs four automated CI jobs in [.github/workflows/ci.yml](.github/workflows/ci.yml):

1. **Repository Hygiene & Secret Guard:** Rejects committed `.env` files and scans tracked files for credential/private-key patterns.
2. **Backend Lint, Typecheck, Security & Tests:** Runs `ruff`, `mypy --strict`, `bandit -ll`, and `pytest --cov=app`.
3. **PostgreSQL 16 Non-Owner RLS Integration:** Spins up `pgvector/pgvector:pg16`, creates non-owner `NOBYPASSRLS` role `freightops_app`, runs Alembic migrations (`0001`–`0002`) as owner, and executes `test_m1_postgres_rls.py` (verifying absent-context denial, tenant isolation, pooled `RESET ALL` reuse, and append-only `audit_events`).
4. **Frontend Lint, Typecheck & Build:** Runs `eslint`, `tsc --noEmit`, and `next build`.

---

## Documentation Index & Governance

The `docs/` directory is the authoritative engineering baseline maintained alongside the codebase:

- **Master Documentation Index:** [docs/README.md](docs/README.md)
- **Live Implementation Tracker:** [docs/implementation-status.md](docs/implementation-status.md)
- **Implementation Blueprint & Milestone Plan:** [docs/10-agent-handoff/implementation-blueprint.md](docs/10-agent-handoff/implementation-blueprint.md) · [docs/10-agent-handoff/implementation-plan.md](docs/10-agent-handoff/implementation-plan.md)
- **Product & Requirements:** [PRD](docs/01-product/prd.md) · [Domain Workflows](docs/01-product/domain-workflows.md) · [SRS](docs/02-requirements/srs.md) · [NFRs](docs/02-requirements/nonfunctional-requirements.md)
- **Architecture & Contracts:** [SAD](docs/03-architecture/sad.md) · [Data Design](docs/03-architecture/data-design.md) · [API Contract](docs/03-architecture/api-contract.md) · [Pricing Engine](docs/03-architecture/pricing-engine.md) · [ADRs](docs/03-architecture/architecture-decisions.md)
- **AI & Security:** [Agent Specification](docs/04-ai/agent-specification.md) · [Workflow Orchestration](docs/04-ai/workflow-orchestration.md) · [AI Security](docs/05-security/ai-security.md) · [Security Architecture](docs/05-security/security-architecture.md) · [Threat Model](docs/05-security/threat-model.md)
- **Quality & Traceability:** [Test Strategy](docs/06-quality/test-strategy.md) · [Test Catalog](docs/06-quality/test-cases.md) · [Traceability Matrix (RTM)](docs/06-quality/traceability.md)
- **Open Decisions & Engineering Rules:** [Open Questions](docs/10-agent-handoff/open-questions-and-assumptions.md) · [AGENTS.md](AGENTS.md)
