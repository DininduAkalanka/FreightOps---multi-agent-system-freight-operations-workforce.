# FreightOps AI — Implementation Status

| Field | Value |
|---|---|
| Date | 2026-12-03 |
| Active branch | `feat/m1-saas-foundation` (`main` at `f16c2b7`) |
| Current milestone | **M1 — SaaS Foundation** (implementation complete locally; live PostgreSQL RLS verification pending DB runtime) |
| Release gate status | **G0–G4 closed** (synthetic local development only) |

## Milestone Progress

| Milestone | Status | Summary |
|---|---|---|
| **M0 — Engineering foundation** | Complete | Repo layout (`docs/`, `apps/web/`, `backend/`, `workers/`), pinned dependencies, `.env.example`, `compose.yaml`, CI hygiene & test workflows, RFC 9457 error model, structured JSON logging. |
| **M1 — SaaS foundation** | Local unit/API verified; live Postgres RLS pending | SQLAlchemy models + Alembic migration `0001_m1_tenant_foundation` (`organizations`, `users`, `memberships`, `invitations`, `inbound_aliases`, `audit_events`, `idempotency_records`), PostgreSQL `FORCE ROW LEVEL SECURITY` policies & non-owner `freightops_app` role grants, Mock OIDC adapter (`OIDC_MODE=mock`), RBAC + MFA enforcement, last-admin protection, HMAC-signed cursor pagination, `Idempotency-Key` conflict checks, append-only redacted audit service, Next.js in-memory session & tenant-switcher shell. |
| **M2 — Smart logistics inbox** | Pending | Authorized forwarding webhook ingestion, quarantine upload, malware/MIME checks, outbox + Celery state machine. |
| **M3 — Intelligent document processing** | Pending | Email/document classification, evidence-backed extraction, cross-document validation. |
| **M4 — Quotation intelligence** | Pending | Rate CSV import/publish, deterministic `Decimal` pricing engine, golden fixture (`1300.00 USD`). |
| **M5 — Controlled agent orchestration & approvals** | Pending | Distinct reviewer approval, payload hash binding, manual export only. |
| **M6 — Operational workspace** | Pending | Customers, shipments, exceptions, usage metering, analytics. |
| **M7 — Production hardening** | Pending | Privacy export/deletion, load/accessibility/DR verification, G1/G2 evidence. |

## Verification Snapshot (2026-12-03)

- **Backend unit/API tests (`pytest -m "not postgres_rls"`):** **26 passed** (95% statement coverage across `backend/app/`) using in-memory SQLite test engine (`TC-01`, `TC-02` app-layer isolation, `TC-03`, `TC-19` audit redaction, `TC-35` cursor tampering, M0 security/config guards).
- **PostgreSQL 16 RLS integration (`test_m1_postgres_rls.py`):** **Implemented, not run locally** (requires live PostgreSQL 16 via `docker-compose up -d postgres` or GitHub Actions `postgres-rls-integration` service job).
- **Static & security checks:** `ruff` clean, `mypy --strict` clean (35 files), `bandit -ll` clean (0 issues across 2,489 LOC).
- **Frontend (`apps/web/`):** `eslint`, `tsc --noEmit`, and `next build` verified cleanly.

## Known Limitations & Open Blockers

1. **Live PostgreSQL RLS run blocked in current agent sandbox:** `docker-compose up -d postgres` was denied unsandboxed permission; `test_m1_postgres_rls.py` must be executed against PostgreSQL 16 (`compose.yaml` or CI) before closing M1 Gate C/G1.
2. **Mock adapters only:** Authentication uses explicitly labeled `MockOIDCAdapter` (`OIDC_MODE=mock`); real OIDC provider (`Q-05`) and small-team role policy (`Q-08`) remain open human decisions.
3. **Windows host Python 3.15 ergonomics:** Local Windows Application Control blocks unsigned `.exe` script shims and SQLAlchemy C extensions, requiring `python -m <tool>` and `DISABLE_SQLALCHEMY_CEXT=1` (handled automatically in `tests/conftest.py` on `win32`).
