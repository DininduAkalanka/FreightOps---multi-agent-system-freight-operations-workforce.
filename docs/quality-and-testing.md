# Quality Engineering, Security & E2E Verification Summary

**Scope:** Automated CI gates, security verification, live multi-container Playwright + `@axe-core/playwright` E2E evidence, and honest baseline vs. staging readiness boundaries.

---

## 1. Automated Verification Matrix

| Layer / Check | Tooling | Verified Result (Synthetic Baseline) |
|---|---|---|
| **Backend Unit & API Suite** | `pytest -v -m "not postgres_rls"` | **80 passed, 1 deselected**, **90%** statement coverage across `backend/app/` (includes `G2` OIDC JWKS, S3 SigV4, HTTP Model Gateway & SSRF tests) |
| **Live PostgreSQL 16 Non-Owner RLS** | `pytest -v -m postgres_rls` (CI PG16 service + local Compose) | Verified cross-tenant isolation, `FORCE RLS`, append-only audit grants, and pre-tenant webhook alias lookup under `freightops_app` (`NOBYPASSRLS`) |
| **Static Analysis & Security SAST** | `ruff check`, `mypy` (strict), `bandit -ll`, `pip-audit` | `0` Ruff errors, `0` Mypy errors across `94` files, `0` Bandit medium/high findings across `13,435` LOC, `0` known PyPI CVEs |
| **AI Extraction & Prompt Injection** | `ai-evaluations/harness/run_m3_eval.py --enforce` | **16/16** cases passing (`1.0` macro-F1, `1.0` exact match, `1.0` evidence span validity, `0` prompt-injection violations) |
| **Frontend Static & Security Checks** | `tsc --noEmit`, `eslint .`, `next build`, `node --test` | `0` TypeScript/ESLint errors, clean Next.js `15.3.1` production build, `3/3` DOM/CSP/in-memory token checks |
| **Live Browser E2E + WCAG 2.2 AA** | `@playwright/test` + `@axe-core/playwright` against Docker Compose | **2/2** end-to-end specs passing (`J1` unauthenticated + `1280px`/`360px` responsive + `J2-J5` Coordinator -> Pricing Officer -> Reviewer MFA -> Admin MFA) with `0` console/page/5xx errors and `0` critical/serious `axe` violations |
| **Supply Chain & API Contract Sync** | `export_openapi.py`, `generate_sbom.py`, multi-stage Docker builds | [`specs/openapi.generated.json`](../specs/openapi.generated.json) (`59` paths) & [`specs/sbom.cdx.json`](../specs/sbom.cdx.json) (`35` components) verified exact; `api`, `worker`, and `web` Docker images build cleanly |

---

## 2. Notable Engineering Bugs Caught & Resolved in Live Testing

1. **PostgreSQL 16 Webhook Alias RLS & Post-Commit Session Loss:** Unit tests on SQLite did not catch that signed inbound webhooks arrive before `tenant_id` is resolved—failing under PostgreSQL `FORCE RLS`—or that SQLAlchemy clears transaction-local `SET LOCAL` settings across commits. Resolved via migration `0008_inbound_alias_webhook_rls.py`, scoped alias lookup context, and an `after_begin` RLS rebinding listener (`backend/app/core/database.py`).
2. **Non-Root Container Volume Ownership:** Named Docker quarantine volumes defaulted to `root` ownership while `api` and `worker` containers ran as non-root UID `10001`. Unified UID/GID `10001` ownership across Dockerfiles and Compose shared volume initialization.
3. **React Async Sign-In / Navigation Race (`DEF-FE-05`):** Rapid tab clicks while switching demo personas could have their tab selection overwritten once background fetches resolved. Resolved via atomic post-fetch state updates and disabling sidebar navigation transitions while `loading`.
4. **Controlled Form Stale State (`DEF-FE-02`):** Switching inquiries in split-source review preserved stale weight/origin inputs until synced cleanly via `useEffect`.

---

## 3. Scope Boundaries & Staging Prerequisites

This repository proves the **synthetic development & CI baseline**. Moving to managed staging/production requires:
- Replacing mock/local adapters (`OIDC_MODE=mock`, `MODEL_GATEWAY_MODE=mock`, local quarantine filesystem) with enterprise OIDC JWKS, approved LLM/OCR vendors, and private SSE-KMS object storage + sandboxed malware scanning.
- Executing multi-user `k6` concurrency load tests (`25` VUs / `10k` records), live PostgreSQL backup/restore timing drills (`RPO <= 1h`, `RTO <= 4h`), registry container CVE scanning, manual assistive-technology UAT, and legal DPA review.
