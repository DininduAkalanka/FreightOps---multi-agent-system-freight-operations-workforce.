# FreightOps AI — Implementation Blueprint (M0–M7)

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO / Founding Engineer |
| Status | M0 baseline established — pending human gate reviews |

## 1. Repository File Tree

```text
freightops-ai/
  AGENTS.md
  README.md
  .gitignore
  .gitattributes
  .env.example
  compose.yaml
  .github/
    workflows/
      ci.yml
  apps/
    web/
      package.json
      pnpm-lock.yaml
      pnpm-workspace.yaml
      tsconfig.json
      next.config.ts
      eslint.config.mjs
      postcss.config.mjs
      Dockerfile
      src/
        app/
          layout.tsx
          page.tsx
          globals.css
        lib/
          api-client.ts
  backend/
    pyproject.toml
    requirements.txt
    requirements-dev.txt
    alembic.ini
    Dockerfile
    app/
      __init__.py
      main.py
      core/
        __init__.py
        config.py
        logging.py
        errors.py
        database.py
      auth/
      organizations/
      customers/
      inbox/
      documents/
      inquiries/
      quotations/
      rates/
      shipments/
      exceptions/
      workflows/
      approvals/
      audit/
      usage/
      integrations/
    migrations/
      env.py
      script.py.mako
      versions/
    tests/
      conftest.py
      test_health.py
      test_config_security.py
      test_worker_stub.py
  workers/
    __init__.py
    celery_app.py
    tasks.py
    Dockerfile
  ai-evaluations/
    README.md
  tests/
    e2e/
      README.md
  infrastructure/
    postgres/
      init-roles.sh
    terraform/
      README.md
  docs/
```

## 2. Pinned Dependencies & Toolchain Strategy

| Layer | Technology | Version / Pinning | Notes |
|---|---|---|---|
| Backend runtime | Python | 3.12 (container) / 3.15 (local host checked) | Container pins `python:3.12-slim-bookworm` for broad C-wheel stability (`psycopg`, `pymupdf`, `cryptography`) |
| Web API | FastAPI + Pydantic v2 + Uvicorn | Exact pinned in `backend/requirements.txt` | Strict `extra="forbid"` schemas on AI/API inputs |
| Persistence | PostgreSQL 16 (`pgvector/pgvector:pg16`) + SQLAlchemy 2 + Alembic | Exact pinned | Non-owner app role with `FORCE ROW LEVEL SECURITY` in M1 |
| Queue / Outbox | Redis 7 + Celery 5 | Exact pinned | Outbox in PostgreSQL is authoritative; Redis is non-authoritative transport |
| Object Storage | MinIO (local S3-compatible mock) | Pinned image tag | Private bucket, quarantine prefix, signed URLs only in M2 |
| Frontend | Next.js + React + TypeScript + Tailwind CSS | Exact pinned via `package.json` + lockfile | Strict TypeScript, CSP headers, no raw email HTML rendering |
| Testing & QA | pytest, httpx, ruff, mypy, bandit/pip-audit, eslint, Playwright | Exact pinned | Automated in `.github/workflows/ci.yml` |

## 3. Risks & Mitigations (M0–M1 Focus)

| ID | Risk | Impact | Mitigation |
|---|---|---|---|
| R-M0-01 | Host Python 3.15 lacks prebuilt C-extension wheels on Windows for some packages | Blocks local non-Docker test execution | Pin Docker container to Python 3.12-slim; test local installability of backend dependencies explicitly |
| R-M0-02 | Docker daemon / named pipe unavailable inside restricted agent sandbox | Prevents running Compose stack from sandboxed test runs | Keep pure-Python unit/API smoke tests runnable without Docker; validate Compose syntax and test Docker when approved outside sandbox |
| R-M0-03 | Accidental secret commit or production flag misuse | Credential leakage or unsafe execution | `.gitignore` blocks `.env*`; `Settings` rejects default placeholder secrets outside `local`/`test` |
| R-M0-04 | Tenant isolation regression in connection pooling | Cross-tenant data leak (`SEC-02`) | Mandatory non-owner DB role + PostgreSQL RLS + composite FKs + pool reset tests in M1 (`TC-02`) |

## 4. Human Approvals & Stage Gates Required

Per `docs/07-delivery/release-management.md` and `docs/10-agent-handoff/open-questions-and-assumptions.md`:

- **G0 (Discovery):** Founder sign-off on target customer segment (`Q-02`), domain advisor on freight pricing rules (`Q-03`), document layouts (`Q-04`).
- **G1 (Synthetic Vertical Slice):** CTO + QA sign-off on M0–M5 synthetic slice, `TC-01`–`TC-22`, `TC-32`, `TC-35`, threat model.
- **G2 (Shadow Pilot):** Security/privacy + CTO + Customer sign-off on OIDC provider (`Q-05`), email ingestion provider (`Q-05`), LLM/OCR DPA (`Q-06`), cloud region & RTO/RPO (`Q-07`), legal retention/PDPA (`Q-09`).
- **G3 / G4:** Paid pilot & public production gates remain closed until verified evidence exists.

## 5. Requirement-to-Test-to-Milestone Map

| Milestone | Scope | Requirements (FR / NFR / SEC) | Planned Test Cases | Exit Criterion |
|---|---|---|---|---|
| **M0** | Repo layout, pinned deps, FastAPI/Next.js/Celery scaffold, Compose, CI, `.env.example` | NFR-11, NFR-13, SEC-07, SEC-11 | `test_health`, `test_config_security`, CI lint/type/build | Clean local build, zero real secrets, P1 routes disabled |
| **M1** | Mock OIDC issuer adapter, tenant/user/membership models, Alembic migrations, PostgreSQL RLS, RBAC | FR-01, FR-02, FR-03, NFR-05, SEC-01, SEC-02, SEC-03 | TC-01, TC-02, TC-03, TC-33 | Two-tenant negative isolation tests pass with non-owner DB role |
| **M2** | Synthetic webhook ingestion, dedupe, MinIO quarantine upload, malware/MIME checks, DB outbox + Celery state machine | FR-04, FR-05, FR-22, NFR-10, SEC-04, SEC-05, SEC-06 | TC-04, TC-05, TC-21, TC-35 | Duplicate/replay safe; unsafe files never reach parser/model |
| **M3** | Typed email classification & RFQ extraction, source evidence spans, human correction UI, mock model gateway | FR-06, FR-07, FR-08, NFR-03, NFR-08, NFR-09, SEC-10 | TC-06, TC-07, TC-08, TC-32 | Missing fields remain null/flagged; prompt injection cannot invoke tools |
| **M4** | Rate CSV import/validation/publish, deterministic `Decimal` pricing engine, immutable quote draft | FR-11, FR-12, FR-13, FR-14, NFR-10, SEC-08 | TC-11, TC-12, TC-13 | Golden fixture (`350 kg` → `1300.00 USD`) exact match; self-publish denied |
| **M5** | Distinct reviewer approval, payload hash binding, expiry checks, export-only endpoint, append-only audit | FR-15, FR-16, FR-20, NFR-08, SEC-08, SEC-09 | TC-14, TC-15, TC-19 | Complete synthetic vertical slice demo (`G1` core); send endpoint disabled |
| **M6** | Document extraction & cross-doc mismatch, manual shipments, exceptions, usage metering & dashboard | FR-09, FR-10, FR-17, FR-18, FR-19, FR-23, NFR-12, NFR-14 | TC-09, TC-10, TC-16, TC-17, TC-18, TC-22 | Discrepancies flagged without altering source; atomic usage caps |
| **M7** | Privacy export/deletion/holds, load & accessibility checks, backup/restore drill, security hardening | FR-21, NFR-01–07, SEC-11–14 | TC-20, TC-28–36 | `G1`/`G2` readiness evidence compiled |
