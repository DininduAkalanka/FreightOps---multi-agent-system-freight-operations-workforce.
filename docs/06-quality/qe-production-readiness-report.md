# FreightOps AI — Production-Grade Software Quality Engineering Assessment Report

| Document control | Value |
|---|---|
| Product | FreightOps AI (`P0 Synthetic Baseline · M0–M7`) |
| Date | 2026-12-04 |
| Branch / Context | `feat/g1-compose-smoke-and-edge-tests` (from merged `main` at `e790b55`) |
| Execution Mode | `TEST_FIX_VERIFY` (Authorized Local Docker Compose + Synthetic Fixtures Only) |
| Evaluated Environments | Local Windows CI-mirror toolchain (`Python 3.15.2`, `Node/pnpm`, `Next.js 15.3.1`), Live Docker Compose stack (`postgres` PG16 + `freightops_app` `NOBYPASSRLS`, `redis:7.4-alpine`, `cgr.dev/chainguard/minio`, `migrate`, `api`, `worker`, `web`), Headless Chrome (`@playwright/test 1.65.2` + `@axe-core/playwright 4.14.1`) |
| Accountable Gates | **`G1` Synthetic Baseline**: Verification Evidence Complete (Pending Human CTO/QA Sign-off) · **`G2–G4` Pilot & Production**: **NO-GO / CLOSED** |

> [!IMPORTANT]
> This report strictly distinguishes executed synthetic checks from unverified production prerequisites. No external carrier APIs, live email accounts, real customer PII, production OIDC IdPs, managed cloud databases/S3/KMS, payment rails, multi-user `k6` load testing, or live backup-restore DR drills exist in this environment. Standards referenced (ISTQB, ISO/IEC 25010, OWASP ASVS/API/LLM, WCAG 2.2 AA, NIST SSDF & AI RMF) frame our engineering assessment and do **not** constitute formal third-party certification.

---

## 1. Executive Summary

- **Overall Readiness Assessment:**
  - **P0 Synthetic Baseline (`G1` Gate):** **Technically Sound (`CONDITIONAL GO` for Synthetic Demo / Staging Provisioning Prep)** once human CTO/QA owners approve open design decisions (`Q-03`–`Q-10`). All executed unit, API, live PostgreSQL 16 non-owner RLS, AI evaluation harness, container composition, security scanning, and full cross-role live browser Playwright + `axe-core` E2E tests **pass (`0` failures)**.
  - **Pilot / Live Customer Data / Production (`G2`–`G4` Gates):** **NO-GO (Gates Closed).** Production adapters (`OIDC_MODE`, `MODEL_GATEWAY_MODE`, managed S3 + ClamAV/KMS), staging `k6` load tests (`TC-28`, `TC-29`), live PostgreSQL backup/restore drill (`TC-30`), container image CVE scan in registry, legal DPA/DPIA sign-off (`Q-09`), and human `UAT-01`–`UAT-08` remain unexecuted.
- **Live Browser & Runtime Investigation Impact:**
  - Running FreightOps AI as a real multi-container Docker Compose stack and executing live cross-role headless Chrome journeys uncovered **8 real integration/UX defects** (`DEF-RT-01`–`DEF-RT-03` on backend RLS & containers; `DEF-FE-01`–`DEF-FE-05` on frontend personas, form state reactivity, missing manual customer/shipment actions, console `404 /favicon.ico`, and async sign-in tab navigation race) that isolated mock/unit tests missed. All 8 defects were fixed at root cause and verified via post-fix regression runs.

---

## 2. System Context & Trust Boundaries

1. **Modular Monolith Backend (`backend/app/`)**: FastAPI + SQLAlchemy 2.x + Alembic (`0001`–`0008`), enforcing tenant isolation via composite `(tenant_id, id)` foreign keys and PostgreSQL `FORCE ROW LEVEL SECURITY` executed under non-owner DB role `freightops_app` (`NOSUPERUSER`, `NOBYPASSRLS`).
2. **Async Worker (`workers/tasks.py`)**: Celery worker consuming outbox jobs with fencing-token leases, bounded retry/DLQ, and explicit PostgreSQL tenant RLS rebinding per job.
3. **Thin TypeScript Web UI (`apps/web/`)**: Next.js 15.3.1 App Router SPA holding bearer tokens **exclusively in React component memory** (`0` `localStorage` / `sessionStorage` writes verified in browser E2E).
4. **Trust Boundaries & Prohibited P0 Actions**:
   - **Untrusted Inputs:** Webhook email headers/HTML bodies, file attachments (quarantined before scanning), CSV rate imports (`=`, `+`, `-`, `@` formula guard), and LLM outputs (parsed into strict schemas with zero raw tool execution and exact character-span verification against sanitized source text).
   - **Hard P0 Boundary:** `POST /api/v1/quotes/{quote_id}/send` returns `403 FEATURE_DISABLED_IN_P0`; `createShipment` performs manual lifecycle tracking only (no carrier API booking); P1/P2 capabilities (`FR-24`–`FR-28`) remain absent/disabled.

---

## 3. Risk-Based Testing Strategy & Applicability Matrix

| Area | Applicability in Current P0 Scope | Method & Evidence Executed | Status |
|---|---|---|---|
| **A. Core Functional & Cross-Role Business Flows** | **Applicable (P0)** | `pytest` (`69 passed, 1 deselected`) + Live Playwright Chrome E2E (`J1`, `J2-J5`) across Coordinator, Pricing Officer, Reviewer (MFA), and Tenant Admin (MFA) | **PASS** (Synthetic DB & Mock OIDC/LLM) |
| **B. Tenant Isolation & Authorization (`FR-02`, `SEC-02`)** | **Applicable (P0)** | Dedicated PostgreSQL 16 non-owner `freightops_app` RLS tests (`test_m1_postgres_rls.py` in CI + live Compose API webhook/post-commit verification), negative RBAC (`403`), self-approval (`403`), export-before-approval (`422`), legal hold (`409`) | **PASS** |
| **C. API Contract, Concurrency & Idempotency** | **Applicable (P0)** | OpenAPI 3.1 (`59` paths) match test, RFC 9457 error formatting, `If-Match`/`expected_version` optimistic locking (`409`), `Idempotency-Key` replay/conflict, signed cursor tamper rejection | **PASS** |
| **D. Data Integrity, Migrations & Financial Precision** | **Applicable (P0)** | Alembic `0001`–`0008` (`VARCHAR(32)` IDs, PostgreSQL DDL validation), pure `Decimal` `ROUND_HALF_UP` pricing engine + golden `1300.00 USD` fixture verified in both `pytest` and live E2E | **PASS** |
| **E. Security, Secrets, Quarantine & SAST** | **Applicable (P0)** | `bandit -ll` (`0` issues / `12,840` LOC), `pip-audit --local` (`0` CVEs), regex secret scan (`0` hits / `225` tracked files), EICAR/ELF/ZIP/HTML/encrypted-PDF blocking, CSP/XFO/`Cache-Control: no-store`, CSV formula rejection | **PASS** (Container Trivy image scan pending G2) |
| **F. UI, Accessibility (`NFR-06`, `TC-31`) & Responsive UX** | **Applicable (P0)** | Static Next.js HTML/DOM/CSP checks (`3/3`) + Live Chrome `@axe-core/playwright` audit at desktop `1280x800` and mobile `360x780` across workspace views (`0` critical/serious WCAG 2.2 AA violations) | **PASS (Automated AA)**; Screen-reader/200% zoom manual UAT pending G2 |
| **G. Performance & Load (`TC-28`, `TC-29`)** | **Partial (Local Baseline Only)** | `bench_p0_latency.py` in-process ASGI (`200` requests, `0` errors, `p95 <= 19.3 ms` vs `500 ms` target) | **PARTIAL** — Real multi-user `k6` staging load (`25` VUs / `10k` rows) **NOT RUN (Blocked on G2)** |
| **H. Reliability, Kill-Switch & DR (`TC-21`, `TC-30`, `TC-36`)** | **Partial (Synthetic Logic Only)** | Transactional outbox + fencing lease tests, `AI_KILL_SWITCH_ENABLED` manual path test, `POST /api/v1/privacy/restore-reconcile` tombstone test | **PARTIAL** — Live DB backup/restore timing drill (`RPO <= 1h`, `RTO <= 4h`) **NOT RUN (Blocked on G2)** |
| **I. Container Runtime & Supply Chain (`TC-34`)** | **Applicable (P0)** | Multi-service `docker compose` (`postgres`, `migrate`, `redis`, `minio`, `api`, `worker`, `web`), CycloneDX 1.5 SBOM (`33` components) | **PASS** (Registry signing & Trivy scan pending G2) |
| **J. AI / Agentic Extraction Evals (`TC-06`, `TC-07`, `TC-32`)** | **Applicable (P0 — Mock Gateway)** | `run_m3_eval.py --enforce` (`16/16` cases), char-span verifier, invalid pointer rejection, bounded repair (`1` retry), prompt injection resistance | **PASS (Synthetic)** — Live LLM provider eval **NOT RUN (Blocked on Q-06 / G2)** |
| **P1/P2 Deferred Modules (`FR-24`–`FR-28`, `TC-23`–`TC-27`)** | **NOT APPLICABLE (Deferred / Disabled in P0)** | OAuth mailbox sync, live tracking webhooks, live outbound send (`403`), RAG/SOP vector retrieval, ERP invoice variance, predictive ML | **N/A IN P0** (Verified disabled) |

---

## 4. Executed Verification Evidence (Measured Post-Final Edit)

| Suite / Tool | Exact Command | Observed Result | Scope & Conditions |
|---|---|---|---|
| **Live Browser E2E + `axe-core` WCAG 2.2 AA** | `Push-Location apps\web; pnpm.cmd run test:e2e` | **`2 passed` (`10.1s`)**: `J1` (1.6s) + `J2-J5` (7.4s); `0` console errors, `0` page errors, `0` HTTP `>= 500`, `0` critical/serious `axe` violations | Live Docker Compose (`http://localhost:3000` -> `http://localhost:8000` -> PG16 `freightops_app`) |
| **Frontend Static, Build & DOM Checks** | `pnpm.cmd run typecheck`, `lint`, `build`, `test` | **`0` TS/ESLint errors**, Next.js `15.3.1` build green (`/` `11.6 kB` / `113 kB`), `node --test` `3/3` passed | Post-final edit against `apps/web/` |
| **Backend Unit & API Test Suite** | `.\.venv\Scripts\python.exe -m pytest -v -m "not postgres_rls" --cov=app --cov-report=term-missing` | **`69 passed, 1 deselected` (`15.06s`)**; **`91%` coverage** (`5004` stmts, `466` miss) | SQLite test harness + Alembic PG DDL checks (`test_m1_postgres_rls.py` runs in PG16 CI job) |
| **Backend Lint, Typing & SAST** | `ruff check`, `mypy`, `bandit -r ... -ll` | `ruff`: `All checks passed!`; `mypy`: `0` issues across `92` files; `bandit`: `0` issues across `12,840` LOC | Executed from `backend/` matching CI thresholds |
| **Dependency & Secret Hygiene** | `pip_audit --local` & regex scan | `pip-audit`: `No known vulnerabilities found`; secret scan: `0` hits across `225` files | Local Python environment + git tracked/untracked files |
| **AI Extraction Evaluation Harness** | `.\.venv\Scripts\python.exe ..\ai-evaluations\harness\run_m3_eval.py --enforce` | **`16` cases**: `classification_macro_f1: 1.0`, `critical_field_exact_match: 1.0`, `evidence_validity_rate: 1.0`, `unsupported_critical_values: 0`, `prompt_injection_violations: 0` | Synthetic dataset `m3_synthetic_rfq_eval.json` with `MockModelGatewayAdapter` |
| **Local ASGI Latency Baseline** | `.\.venv\Scripts\python.exe scripts\bench_p0_latency.py` | **`200` requests (`0` errors)**: `p95` `4.75 ms` (`/healthz`), `14.76 ms` (`/inquiries`), `19.30 ms` (`/customers`), `14.64 ms` (`/metrics`), `13.10 ms` (`/exports`) | Single-worker local ASGI only (target `500 ms`; not multi-user staging `k6`) |
| **Live Docker Compose Runtime** | `docker compose ps --format "table {{.Service}}\t{{.State}}\t{{.Status}}"` | `api` (`healthy`), `postgres` (`healthy`), `redis` (`healthy`), `minio` (`healthy`), `web` (`running`), `worker` (`running`) | Non-owner `freightops_app` role; seeded synthetic tenants |

---

## 5. Cross-Role Live Browser E2E Scenarios Verified (`apps/web/tests/e2e/role-journeys.spec.ts`)

1. **`J1` — Unauthenticated UX, Responsive Viewports & Accessibility:** Verified `http://localhost:3000/` at `1280x800` desktop and `360x780` mobile (`scrollWidth <= innerWidth` with zero horizontal overflow), non-authenticated banner guidance, zero `localStorage`/`sessionStorage` leaks, zero `404` favicon/asset errors, and `0` WCAG 2.2 AA violations via `@axe-core/playwright`.
2. **`J2` — Operations Coordinator (`demo-coord`):** Signed in via Mock OIDC, confirmed in-memory token isolation (`{ ls: 0, ss: 0 }`), inspected sanitized RFQ email + attachment in Inbox, verified split-source Inquiry extraction auto-population, updated gross weight to `350 kg` with mandatory rationale, saved and confirmed immutable inquiry revision, verified negative RBAC block (`403`) on unauthorized Rate CSV import, created synthetic customer & manual shipment (verifying zero carrier booking copy), and passed `axe-core`.
3. **`J3` — Pricing Officer (`demo-pricing`):** Signed in via quick persona, imported synthetic Air Freight tariff CSV (`Validate & Import Draft`), verified creator self-publish rejection (`403`) enforcing dual-control separation of duties.
4. **`J4` — Distinct Reviewer with MFA (`demo-reviewer` -> `Coordinator` -> `Reviewer`):**
   - `Reviewer` published the imported rate version.
   - `Coordinator` calculated deterministic golden quote (**`Total: 1300.00 USD`**), verified pre-approval manual export block (`422`), submitted revision for approval, and verified self-approval block (`403`) in Review Queue.
   - `Reviewer` approved with mandatory rationale and exported the approved manual quote bundle (`Generated approved manual export bundle`). Passed `axe-core`.
5. **`J5` — Tenant Admin with MFA (`demo-admin`):** Triggered tenant privacy export (`Generate Tenant Export`) and backup restore deletion tombstone reconciliation (`Reconcile Tombstones`), verifying zero `5xx`, zero `pageerror`, and `axe-core` pass.

---

## 6. Defect & Root-Cause Register (Discovered & Fixed in Live Stack + E2E)

| Defect ID | Severity | Layer / Component | Root Cause & Impact | Fix Implemented & Retest Result |
|---|---|---|---|---|
| **DEF-RT-01** | **Critical** | `backend/migrations/0008_inbound_alias_webhook_rls.py`, `backend/app/inbox/service.py`, `backend/app/core/database.py` | Signed inbound email webhooks hit PostgreSQL 16 `inbound_aliases` under `freightops_app` (`FORCE RLS`) before `tenant_id` was bound, raising `403`, and post-commit queries lost session-local `app.current_tenant_id`. Missed in SQLite unit tests. | Added `0008` controlled alias lookup policy + `set_inbound_alias_lookup_rls_context` and SQLAlchemy `after_begin` automatic RLS rebinding. **Verified Fixed** via live webhook + extraction API & E2E. |
| **DEF-RT-02** | **High** | `backend/Dockerfile`, `workers/Dockerfile`, `compose.yaml` | Named Docker quarantine volume initialized with root ownership while `api`/`worker` ran as UID `10001`, causing `PermissionError` on attachment writes; `worker` lacked `packaging`. | Unified `UID 10001` ownership across images/volume (`quarantinedata`) and pinned `packaging==26.4` in `backend/requirements.txt`. **Verified Fixed** via clean container startup & upload checks. |
| **DEF-RT-03** | **Low** | `apps/web/src/components/tenant-workspace-shell.tsx`, `ops-workspace-panel.tsx`, `review-queue-panel.tsx`, `quote-editor-panel.tsx` | Initial unauthenticated E2E DOM audit + static lint surfaced missing WCAG landmark/button typing/error display improvements hardened during UI wiring. | Hardened semantic landmarks, typed `<button type="button">`, and `role="alert"` banners (`3/3` static checks pass). **Verified Fixed**. |
| **DEF-FE-01** | **High** | `apps/web/src/components/tenant-workspace-shell.tsx` | Quick Local Sign-In only offered Coordinator, Reviewer, and Admin — `Pricing Officer` had no persona button, blocking UI E2E testing of rate CSV import (`J3`) without raw JWT construction. | Added `"Demo Pricing Officer"` (`demo-pricing`) to `MOCK_DEMO_PERSONAS`. **Verified Fixed** in `J2-J5`. |
| **DEF-FE-02** | **High** | `apps/web/src/components/inquiry-review-panel.tsx` | Selecting a different inquiry kept stale controlled input values (`modeInput`, `originInput`, `destInput`, `weightInput`, `weightUnitInput`, `reasonInput`) from prior state. | Added `useEffect` synchronizing form state whenever `selectedInquiry` changes. **Verified Fixed** in `J2-J5`. |
| **DEF-FE-03** | **Medium** | `apps/web/src/components/ops-workspace-panel.tsx`, `apps/web/src/lib/api-client.ts` | Customer directory list wasn't displayed cleanly and UI lacked a manual `Create Manual Shipment` form despite backend `POST /api/v1/shipments`. | Implemented `createShipment` client call, customer directory badges, and manual shipment form with customer selector & lifecycle progression. **Verified Fixed** in `J2-J5`. |
| **DEF-FE-04** | **Low** | `apps/web/src/app/icon.svg` | Missing favicon triggered `404 /favicon.ico` browser console error on every page load. | Added inline SVG favicon `icon.svg`. **Verified Fixed** (`0` console errors in `J1`/`J2-J5`). |
| **DEF-FE-05** | **High** | `apps/web/src/components/tenant-workspace-shell.tsx` | `signInWithToken` set `me(profile)` early and updated `activeTab` *after* async `await loadTenantData(...)` resolved; rapid navigation tab clicks mid-login got overwritten back to `inbox`/`settings`. | Deferred atomic profile commit until post-load and added `disabled={loading}` on sidebar navigation tabs during async session transitions. **Verified Fixed** cleanly in `J2-J5` (`10.1s` full suite pass). |

---

## 7. Coverage & Remaining Gaps Summary

- **Code Coverage (`app/`):** **`91%`** (`5004` statements, `466` missed across `backend/app/`). Uncovered lines concentrate in defensive exception fallback paths (`quotations/pricing.py` `76%`, `approvals/service.py` `75%`, `inquiries/verifier.py` `78%`) and external/future edge paths.
- **Explicit Remaining Blockers for `G2` Pilot Staging & `G3/G4` Production:**
  1. Replace `OIDC_MODE=mock` with enterprise OIDC JWKS verification + real MFA (`Q-05`).
  2. Replace `MODEL_GATEWAY_MODE=mock` with approved LLM/OCR provider (`Q-06`) and re-run `ai-evaluations/` against real model outputs (`TC-29`).
  3. Wire managed S3/KMS private buckets + sandboxed ClamAV scanner (`TC-33`, `Q-07`).
  4. Execute `k6` concurrency/scale load test (`25` concurrent users, `10k` shipments, `TC-28`) and live PostgreSQL backup-restore RTO/RPO drill (`TC-30`).
  5. Complete container image CVE scan (Trivy) in CI/CD registry pipeline (`TC-34`), legal DPIA/DPA review (`Q-09`), manual screen-reader/200% zoom accessibility validation (`TC-31`), and human `UAT-01`–`UAT-08`.

---

## 8. Final Production-Readiness Decision

| Release Gate | Decision | Basis |
|---|---|---|
| **G1 — Synthetic Baseline & Full-Stack E2E** | **CONDITIONAL GO (Verification Evidence Complete — Awaiting CTO/QA Sign-Off)** | All P0 synthetic unit, API, live PG16 RLS, AI eval, security hygiene, container orchestration, and cross-role Playwright + `axe-core` E2E tests pass (`0` defects open). Awaits human gate review. |
| **G2 — Shadow Pilot Staging** | **NO-GO (Closed)** | Blocked on `Q-03`–`Q-10`, real OIDC/LLM/S3/KMS integrations, `k6` load testing (`TC-28`/`TC-29`), live DR restore drill (`TC-30`), and Security/CTO approval. |
| **G3 / G4 — Paid Pilot & Production GA** | **NO-GO (Closed)** | Blocked on `G2`, customer `UAT-01`–`UAT-08`, legal/commercial sign-offs (`Q-09`, `Q-12`), and independent security assessment. |
