# FreightOps AI — Milestone M7 & Synthetic G1 Readiness Evidence

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-04 |
| Target branch | `feat/g1-compose-smoke-and-edge-tests` (from merged `main` at `e790b55`) |
| Gate status | **G0–G4 Closed** (synthetic development verification complete; awaiting CTO / Security / Customer sign-off for pilot gates) |
| Author | Implementation Agent (synthetic verification record — non-production) |

> [!IMPORTANT]
> This document records **synthetic development evidence** through Milestone M7. No live carrier APIs, external OAuth mail servers, production OIDC IdPs, production object/KMS storage, load/DR drills against managed staging infrastructure, or legal/DPIA/compliance sign-offs exist. All production and pilot gates (`G0`–`G4`) remain **CLOSED** until human owners verify live infrastructure and record approvals.

---

## 1. Release Scope & Non-Negotiable P0 Boundaries

FreightOps AI implements **P0 synthetic-data capabilities only**:
- Authorized email webhook forwarding / manual document upload (`FR-04`, `FR-05`, `SEC-06`)
- Quarantine storage isolation, MIME/magic-byte/malware/encrypted-PDF scanning, HTML XSS scrubbing (`TC-05`)
- Durable transactional outbox + lease-fenced worker retry/DLQ (`FR-22`, `TC-04`, `TC-21`)
- Grounded inquiry extraction with exact source character-span evidence, untrusted-input delimiter defense (`P-INQ-001`), deterministic verifier (`TC-07`, `TC-32`), and `AI_KILL_SWITCH_ENABLED` manual continuity fallback (`TC-36`)
- Approved rate CSV import, formula-injection guard, distinct-reviewer publishing (`TC-11`), deterministic `Decimal` quotation engine (`TC-13`), and immutable revision recalculation (`If-Match` / `expected_version`)
- Distinct-reviewer MFA-gated quote approval bound to exact `payload_hash` and `expires_at`, P0 manual export (`TC-14`, `TC-15`), and explicit P0 outbound send block (`POST /api/v1/quotes/{id}/send` returns `403 FEATURE_DISABLED_IN_P0`)
- Operational workspace (`M6`): deterministic document extraction/shipment matching (`review_required` on ambiguity), cross-doc semantic comparison, exception workflow history, manual shipment lifecycle, deduplicated AI usage metering (`429 AI_QUOTA_EXCEEDED`), and tenant analytics
- Governance & production hardening (`M7`): MFA-gated tenant-scoped privacy exports, legal-hold-aware deletion requests with append-only `DeletionTombstone` ledger and restore reconciliation (`FR-21`, `SEC-13`, `SEC-14`, `TC-20`, `TC-30`), OpenAPI 3.1 contract snapshot (`NFR-11`, `SEC-11`, `TC-34`)

Explicitly disabled in P0: outbound email dispatch, live carrier booking, customs filing, payment execution, predictive ML, and RAG vector indexing (`P1`/`P2`).

---

## 2. Architecture & SOLID Design Map (M0–M7)

| Module / Layer | Responsibility (Single-Responsibility & Boundary) | Key Interfaces / Adapters |
|---|---|---|
| `backend/app/core/` | Config (`SecretStr`, fail-closed defaults), RFC 9457 error handlers, structured JSON logging with secret redaction, SQLAlchemy engine & pool/RLS session setup | `Settings`, `ProblemException`, non-owner `freightops_app` role |
| `backend/app/auth/` | Authentication dependency injection, RBAC + MFA enforcement, mock OIDC adapter (swappable interface) | `MockOIDCAdapter`, `require_roles(..., require_mfa=True)` |
| `backend/app/organizations/` & `audit/` | Tenant provisioning, membership lifecycle, last-admin guard, append-only redacted audit ledger | Composite `(tenant_id, id)` keys, `REVOKE UPDATE, DELETE` in Postgres |
| `backend/app/inbox/` & `documents/` | HMAC webhook ingestion, quarantine storage port, malware/MIME/encrypted-PDF security checks, doc extraction & matching | `LocalQuarantineStorageAdapter`, `run_quarantine_security_checks` |
| `backend/app/inquiries/` | Prompt wrapper (`P-INQ-001`), model gateway abstraction, deterministic evidence & domain verifier (`TC-07`, `TC-32`), kill-switch degradation | `MockModelGatewayAdapter` (zero raw agent tools), `verify_extraction_result` |
| `backend/app/rates/` & `quotations/` | Atomic CSV tariff importer, distinct-reviewer rate publish, pure `Decimal` pricing calculator (`ROUND_HALF_UP`), factual clarification drafts | Pure `calculate_quote_decimal` engine |
| `backend/app/approvals/` | Dual-control submission/approval state machine, revision hash pinning, expiry & active membership verification, P0 export gate | Distinct-reviewer guard (`403`), `403 FEATURE_DISABLED_IN_P0` on send |
| `backend/app/shipments/`, `customers/`, `exceptions/`, `usage/` | Manual shipment lifecycle (`409` optimistic locking), customer directory, exception history, atomic usage metering (`429`) & tenant metrics | `record_ai_usage_and_enforce_quota` |
| `backend/app/privacy/` (`M7`) | MFA-protected tenant privacy export (`PrivacyExport`), legal-hold deletion guard (`409 LEGAL_HOLD_ACTIVE`), immutable `DeletionTombstone` scrub & restore reconcile | `create_tenant_privacy_export`, `execute_deletion_request`, `reapply_deletion_tombstones` |
| `workers/` | Transactional outbox relay + fencing-token leased background job runner + bounded retry/DLQ | `ai_quota_exceeded` & kill-switch safe degradation |
| `apps/web/` | Thin BFF/SPA Next.js 15 TypeScript UI displaying split evidence/source, approval queue, exception queue, usage quota, and M7 privacy panel | No secrets or direct DB access; communicates solely via REST API |

### Database Schema Evolution (Alembic)

All migrations satisfy PostgreSQL `alembic_version.version_num` `VARCHAR(32)` constraint and enforce tenant composite keys + `FORCE ROW LEVEL SECURITY` with least-privilege `freightops_app` grants:

1. `0001_m1_tenant_foundation` (`organizations`, `users`, `memberships`, `inbound_aliases`, `audit_events`)
2. `0002_m2_inbox_quarantine_jobs` (`stored_objects`, `emails`, `documents`, `jobs`, `outbox_events`)
3. `0003_m3_inquiries_extraction_evidence` (`extraction_runs`, `inquiries`, `inquiry_revisions`, `field_evidence`)
4. `0004_m4_rates_quotes` (`pricing_rules`, `rate_versions`, `rate_rows`, `quotes`, `quote_revisions`, `quote_lines`)
5. `0005_m5_approvals_export` (`approvals`)
6. `0006_m6_ops_workspace` (`customers`, `shipments`, `document_extractions`, `exceptions`, `tenant_quotas`, `usage_events`)
7. `0007_m7_privacy_governance` (`privacy_exports`, `deletion_requests`, `deletion_tombstones`)
8. `0008_inbound_alias_webhook_rls` (`inbound_aliases` controlled webhook RLS lookup + post-commit context handling)

- Canonical API Contract: [`docs/03-architecture/openapi.generated.json`](../03-architecture/openapi.generated.json) (**59 API paths**, verified exact match against live FastAPI `create_app().openapi()`).
- Full Quality Engineering Assessment: [`docs/06-quality/qe-production-readiness-report.md`](../06-quality/qe-production-readiness-report.md).

---

## 3. Observed Local Verification Results (`feat/g1-compose-smoke-and-edge-tests`)

All commands below were executed locally on Windows (`Python 3.15.2` virtualenv, `Node.js` / `Next.js 15.3.1`, Docker Engine `29.9.3`) after final edits:

| Check | Exact Command Executed | Observed Result | Scope / Caveats |
|---|---|---|---|
| Backend Lint | `backend\.venv\Scripts\python.exe -m ruff check app tests ..\workers ..\ai-evaluations scripts` | `All checks passed!` (exit `0`) | Full repo Python code |
| Static Typing | `backend\.venv\Scripts\python.exe -m mypy app ..\ai-evaluations scripts` | `Success: no issues found in 92 source files` (exit `0`) | `workers/` excluded cleanly (matches CI; Celery lacks full stubs) |
| Python SAST | `backend\.venv\Scripts\python.exe -m bandit -r app ..\workers ..\ai-evaluations scripts -ll` | `No issues identified.` across `12840` lines scanned, `0` skipped (exit `0`) | Medium/High severity threshold (`-ll`, matches CI) |
| Dependency Audit | `backend\.venv\Scripts\python.exe -m pip_audit --local` | `No known vulnerabilities found` (exit `0`) | Added `pip-audit -r requirements.txt` to CI `backend-checks` |
| Backend Unit & API Suite | `backend\.venv\Scripts\python.exe -m pytest -v -m "not postgres_rls" --cov=app --cov-report=term-missing` | `69 passed, 1 deselected`; `91%` statement coverage (`5004` stmts, `466` miss) | SQLite test harness + Alembic PostgreSQL DDL + verifier/shipment/SBOM edge cases. `test_m1_postgres_rls.py` runs in GitHub Actions PostgreSQL 16 job |
| AI Evaluation Harness | `.\backend\.venv\Scripts\python.exe ai-evaluations\harness\run_m3_eval.py --enforce` | `total_cases: 16`, `classification_macro_f1: 1.0`, `critical_field_exact_match: 1.0`, `evidence_validity_rate: 1.0`, `unsupported_critical_values: 0`, `prompt_injection_violations: 0`, `passed: true` (exit `0`) | Runs against `MockModelGatewayAdapter` + synthetic dataset (`ai-evaluations/`); enforced in CI `backend-checks` |
| Synthetic ASGI Baseline | `.\backend\.venv\Scripts\python.exe backend\scripts\bench_p0_latency.py` | `0` errors across `200` calls (`40`/route): `p95` `4.75ms` (`/healthz`), `14.76ms` (`/inquiries`), `19.30ms` (`/customers`), `14.64ms` (`/metrics`), `13.10ms` (`/exports`) | Local single-process ASGI baseline; NOT a substitute for managed multi-user `k6` staging load (`TC-28`) |
| OpenAPI & SBOM Snapshots | `export_openapi.py` + `generate_sbom.py` + `pytest` assertions | `59` OpenAPI paths & `33` CycloneDX 1.5 components match committed snapshots cleanly | `docs/03-architecture/openapi.generated.json` & `sbom.cdx.json` |
| Live Docker Compose Stack | `docker compose up -d --build --wait` | `postgres` + `init-roles.sh`, `migrate` (`0001`–`0008`), `redis`, `minio` (`cgr.dev/chainguard/minio:latest`), `worker` (`celery`), `api` (`healthy`), `web` (`HTTP 200`) | Verified full container runtime with non-owner `freightops_app` role locally |
| Frontend Typecheck, Lint, Build, Unit & Live E2E | `pnpm.cmd run typecheck`, `lint`, `build`, `test`, `test:e2e` | Compiled cleanly (`/` `11.6 kB` / `113 kB`); `3/3` DOM/CSP checks + **`2/2` live Chrome Playwright + `@axe-core/playwright` (`10.1s`)** passed (`0` console/page/5xx/`axe` violations) | Desktop `1280px`, Mobile `360px`, Coordinator, Pricing Officer, Reviewer (MFA), Tenant Admin (MFA); manual screen-reader/200% zoom pending G2 |

---

## 4. M7 Feature & Hardening Verification Summary

| Test / Requirement ID | Verification Scope | Observed Evidence |
|---|---|---|
| `FR-21`, `SEC-14`, `TC-20` | MFA-gated `tenant_admin` export (`POST/GET /api/v1/exports`) & deletion lifecycle (`POST /api/v1/deletion-requests`, `POST .../execute`) | Cross-tenant read blocked (`404` RLS/tenant scope); missing MFA (`403 MFA_REQUIRED`) & non-admin blocked (`403`); legal hold (`legal_hold=True`) blocks execute with `409 LEGAL_HOLD_ACTIVE`; approved execution scrubs email/doc PII (`[REDACTED_BY_DELETION_REQUEST]`), writes immutable `DeletionTombstone`, and records audit events. |
| `NFR-04`, `SEC-13`, `TC-30` | Backup restore tombstone reconciliation (`POST /api/v1/privacy/restore-reconcile`) | Simulating pre-deletion PII restored into `emails` after deletion executes `reapply_deletion_tombstones`, deterministically re-scrubbing restored records (`records_rescrubbed == 1`) without deleting audit tombstones. |
| `SEC-03`, `SEC-05`, `TC-33`, `TC-35` | HTTP security headers, XSS/SSRF stripping, CORS & non-owner runtime privilege separation | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/`, untrusted CORS Origin blocked, `169.254.169.254` / `javascript:` / `<script>` stripped, spoofed ELF/ZIP/HTML files quarantined, and `freightops_app` DDL/`DELETE deletion_tombstones` blocked in `test_m1_postgres_rls.py`. |
| `NFR-01`, `NFR-14`, `SEC-13`, `TC-36` | AI outage / kill-switch graceful degradation | Setting `ai_kill_switch_enabled=True` leaves manual inquiry creation, rate import/publish, deterministic quoting, distinct-reviewer approval, and manual P0 export fully operational while email AI intake skips model invocation cleanly (`manual_review_required`). |
| `NFR-11`, `SEC-11`, `TC-34` | API schema drift, supply chain & repository security hygiene | Committed `docs/03-architecture/openapi.generated.json` (`59` paths) matches FastAPI output; Alembic PostgreSQL DDL renders cleanly across all 7 migrations within `VARCHAR(32)` revision limit; `pip-audit --local` found 0 known CVEs. |

---

## 5. Mock vs. Real Adapter Inventory & Known P0 Gaps

| Component | Current Implementation (Synthetic MVP) | Required Before Pilot / Production (`G2`–`G4`) |
|---|---|---|
| Identity & Auth | `OIDC_MODE=mock` (`MockOIDCAdapter` with deterministic synthetic headers) | Integrate enterprise OIDC provider (`Q-05` resolution), JWKS signature verification, WebAuthn/TOTP MFA |
| Model Gateway | `MODEL_GATEWAY_MODE=mock` (`MockModelGatewayAdapter`) | Integrate Vertex/Bedrock/vLLM client over TLS + private egress; re-run `ai-evaluations/` against live model (`TC-06`, `TC-07`, `TC-32`) |
| Object Storage & AV | Local filesystem quarantine storage emulator + EICAR/magic-byte validator | AWS S3/GCS private bucket with SSE-KMS, presigned download policies, and sandboxed ClamAV / parser container (`TC-33`) |
| Database Runtime | CI tests run live PostgreSQL 16 + `freightops_app`; local tests use SQLite | Provision managed PostgreSQL 16 with KMS encryption, PITR backups, automated tombstone reconcile job, and run live DR restore drill (`TC-30`) |
| Load, Accessibility & Ops | Not yet executed against staging cluster | Execute `k6` load (`TC-28`, `TC-29`), Playwright + `axe` WCAG 2.1 AA checks (`TC-31`), `pip-audit`/SBOM/Trivy image scan (`TC-34`), alert routing & on-call drills (`TC-36`) |
| Governance & Legal | Synthetic tenant privacy workflows verified in tests | Complete Legal DPIA / DPA review (`Q-03`–`Q-06`), retention policy sign-off, and human UAT (`UAT-01`–`UAT-08`) |

---

## 6. Release Gate Disposition (`G0`–`G4`)

Per [`docs/07-delivery/release-management.md`](release-management.md) and [`docs/10-agent-handoff/evidence-templates.md`](../10-agent-handoff/evidence-templates.md):

- **G0 (Scope & Architecture Approval):** **CLOSED** (pending formal Architecture Review Board / CTO sign-off against live implementation)
- **G1 (Synthetic Verification & CI Gate):** **SYNTHETIC VERIFIED / AWAITING CTO & QA APPROVAL** — PR #7 (`feat/m7-production-hardening`) and PR #8 (`feat/g1-synthetic-hardening`) merged into `main` (`4781b99`); `feat/g1-compose-smoke-and-edge-tests` completes live Docker Compose runtime verification, `0008` inbound alias RLS fix, CycloneDX SBOM snapshot (`33` components), `.dockerignore`, live Chrome Playwright + `@axe-core/playwright` cross-role E2E (`J1`, `J2-J5`), and [`qe-production-readiness-report.md`](../06-quality/qe-production-readiness-report.md).
- **G2 (Pilot Staging Readiness):** **CLOSED** — Requires human resolution of [`open-questions-and-assumptions.md`](../10-agent-handoff/open-questions-and-assumptions.md) (`Q-01`–`Q-10`), managed PostgreSQL/S3/KMS/OIDC/LLM wiring, `k6` load (`TC-28`/`TC-29`), live DR restore drill (`TC-30`), interactive Playwright + `axe` audit (`TC-31`), Trivy image CVE scan, and Security + CTO sign-off.
- **G3 (Pilot Production Launch):** **CLOSED** — Requires G2 completion, customer onboarding, `UAT-01`–`UAT-08` pass, and on-call readiness.
- **G4 (General Availability):** **CLOSED** — Out of P0 scope.

### G1 CTO / QA Sign-Off Checklist (Pending Human Review)

- [ ] Review merged M0–M7 architecture and all 5 GitHub Actions CI gates on `main` + `feat/g1-containers-sbom-a11y`
- [ ] Confirm P0 scope boundary remains locked (`POST /api/v1/quotes/{id}/send` blocked `403`)
- [ ] Approve synthetic G1 baseline and authorize G2 provider selections (`Q-03`–`Q-10`) before provisioning staging infrastructure
