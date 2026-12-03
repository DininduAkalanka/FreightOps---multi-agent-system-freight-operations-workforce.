# FreightOps AI — Implementation Status

| Field | Value |
|---|---|
| Date | 2026-12-03 |
| Active branch | `feat/m4-quotation-engine` (branched from `main` at `31e9468`) |
| Current milestone | **M4 — Quotation Intelligence & Deterministic `Decimal` Pricing** (local unit/API/build verified; CI PostgreSQL RLS pending push) |
| Release gate status | **G0–G4 closed** (synthetic local development only) |

## Milestone Progress

| Milestone | Status | Summary |
|---|---|---|
| **M0 — Engineering foundation** | Complete (CI verified) | Repo layout (`docs/`, `apps/web/`, `backend/`, `workers/`), pinned dependencies, `.env.example`, `compose.yaml`, CI hygiene & test workflows, RFC 9457 error model, structured JSON logging. |
| **M1 — SaaS foundation** | Complete (CI & PostgreSQL 16 RLS verified) | SQLAlchemy models + Alembic migration `0001_m1_tenant_foundation`, PostgreSQL `FORCE ROW LEVEL SECURITY` + non-owner `freightops_app` role (`test_m1_postgres_rls.py` passed in CI), Mock OIDC adapter (`OIDC_MODE=mock`), RBAC + MFA, last-admin protection, signed cursor pagination, `Idempotency-Key` conflict checks, append-only redacted audit service, Next.js tenant-switcher shell. |
| **M2 — Smart logistics inbox** | Complete (CI & PostgreSQL 16 RLS verified) | Alembic migration `0002_m2_inbox_quarantine_jobs` (`stored_objects`, `emails`, `documents`, `jobs`, `outbox_events` with composite FKs + `FORCE ROW LEVEL SECURITY`), HMAC-SHA256 webhook verification + replay window + alias binding + deduplication, quarantine storage emulator + signed tokens, MIME/magic-byte/size/EICAR/encrypted-PDF scanner, HTML XSS scrubbing, durable outbox relay + fencing-token job leases + bounded retries/DLQ + operator replay, Next.js sanitized inbox UI. |
| **M3 — Intelligent document processing** | Complete (CI & PostgreSQL 16 RLS verified) | Alembic migration `0003_m3_inquiries_evidence` (`extraction_runs`, `inquiries`, `inquiry_revisions`, `field_evidence` with composite FKs + `FORCE ROW LEVEL SECURITY`), explicitly labeled `MockModelGatewayAdapter` (`P-INQ-001` untrusted delimiters, zero raw tools), deterministic character-span evidence & domain verifier (`TC-07`, `TC-32`), 1 bounded schema repair retry, `AI_KILL_SWITCH_ENABLED` manual fallback, immutable revision `PATCH` (`If-Match`) & explicit `POST /confirm`, worker `email_intake` dispatch, Next.js split source/evidence review UI, synthetic AI evaluation harness (`ai-evaluations/`). |
| **M4 — Quotation intelligence** | Local unit/API/build verified; CI Postgres RLS pending push | Alembic migration `0004_m4_rates_quotes` (`pricing_rules`, `rate_versions`, `rate_rows`, `quotes`, `quote_revisions`, `quote_lines` with composite FKs + `FORCE ROW LEVEL SECURITY`), atomic CSV rate import with formula-injection/overlap/currency/date guards, distinct-reviewer publish (`403 SELF_APPROVAL_FORBIDDEN`), deterministic `Decimal` pricing engine (`ROUND_HALF_UP`, volumetric divisors, FX rules, golden `1300.00 USD` fixture), `Idempotency-Key` & immutable quote recalculation (`If-Match`/version), factual clarification drafts (`TC-12`), Next.js M4 rate import & quote editor UI. |
| **M5 — Controlled agent orchestration & approvals** | Pending | Distinct reviewer approval, payload hash binding, manual export only. |
| **M6 — Operational workspace** | Pending | Customers, shipments, exceptions, usage metering, analytics. |
| **M7 — Production hardening** | Pending | Privacy export/deletion, load/accessibility/DR verification, G1/G2 evidence. |
