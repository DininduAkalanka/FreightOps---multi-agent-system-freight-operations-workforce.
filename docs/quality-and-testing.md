# Quality Engineering, Security & E2E Verification Summary

**Scope:** Automated CI gates, security verification, live multi-container Playwright + `@axe-core/playwright` E2E evidence, and honest baseline vs. staging readiness boundaries.

---

## 1. Automated Verification Matrix

| Layer / Check | Tooling | Verified Result (Synthetic Baseline) |
|---|---|---|
| **Backend Unit & API Suite** | `pytest --cov=app --cov-report=term-missing -m "not postgres_rls"` | **103 passed, 2 deselected**, **91%** statement coverage across `backend/app/` (`7,230` stmts; includes `GET /metrics/prometheus` SLO exposition, `P2` Invoice Variance Reconciliation, `P1` Knowledge RAG, Outbound Dispatch, Native Mail OAuth, Carrier Tracking, `G2` OIDC JWKS, S3 SigV4, HTTP Model Gateway, SSRF, `TC-26`/`TC-28`/`TC-29`/`TC-30`/`TC-33`/`TC-36`) |
| **Live PostgreSQL 16 Non-Owner RLS & DR** | `pytest -v -m postgres_rls` + `pg16_dr_restore_drill.py --enforce` (CI PG16 service + local Compose) | Verified cross-tenant isolation, `FORCE RLS`, append-only audit grants, pre-tenant webhook alias lookup under `freightops_app` (`NOBYPASSRLS`), PG16 `pgvector` HNSW RAG (`0009`), `outbound_effects` partial lock (`0010`), `mail_oauth_connections` & `tracking_events` (`0011`), `invoice_reconciliations` (`0012`), and automated live PG16 `pg_dump` / `pg_restore` + `DeletionTombstone` reconcile (`TC-30`) |
| **Static Analysis & Security SAST** | `ruff check`, `mypy` (strict), `bandit -ll`, `pip-audit`, Trivy | `0` Ruff errors, `0` Mypy errors (CI Linux strict check), `0` Bandit medium/high findings across `19,933` LOC, `0` known PyPI CVEs; CI scans `api`/`worker`/`web` images with Trivy (`CRITICAL,HIGH`, `ignore-unfixed: true`) |
| **AI Extraction & Prompt Injection** | `ai-evaluations/harness/run_m3_eval.py --enforce` | **16/16** cases passing (`1.0` macro-F1, `1.0` exact match, `1.0` evidence span validity, `0` prompt-injection violations) |
| **AI Latency, Token Cost & Budget Gate (`TC-29`)** | `backend/scripts/bench_tc29_ai_budget.py --enforce` | Held-out RFQs via `HttpModelGatewayAdapter`: **`p50 = 0.001 s`**, **`p95 = 0.001 s`** (`<= 30.0 s` target), **`1.0`** exact match & evidence validity, `1,657` in / `7,201` out tokens (`$0.004569` est.), deduplicated usage, `429 AI_QUOTA_EXCEEDED` cutoff & `201` manual continuity |
| **10k-Row / 25-VU Concurrency (`TC-28`)** | `backend/scripts/run_g2_concurrent_bench.py --enforce --shipments-per-tenant 10000` (`+ tests/load/tc28_k6_load.js`) | `25` VUs across `20,000` seeded shipments (`250` requests): **`0` errors (`0.0%`)**, **`p50 = 142.51 ms`**, **`p95 = 203.41 ms`** (`max = 250.03 ms`, target `p95 <= 500 ms`); CI enforces a `1k`-row `25`-VU gate |
| **DR Backup, Restore & Reconcile (`TC-30`)** | `backend/scripts/dr_restore_drill.py --enforce` | Automated online backup (`SHA-256` verified), post-backup PII erasure tombstone, isolated DB restore demonstrating resurrected PII, and deterministic `reapply_deletion_tombstones` re-scrub (`1` tombstone, `1` record re-scrubbed) in **`0.2427 s`** RTO (target `<= 14,400 s` / 4h) |
| **Infrastructure & Observability (`TC-33` / `TC-36`)** | Non-applied [`infrastructure/terraform/`](../infrastructure/terraform/README.md) (`terraform fmt`/`validate`), [`alerts.yml`](../infrastructure/observability/alerts.yml), & `GET /metrics/prometheus` | Verified `terraform fmt -check` & `terraform validate` (`Success!`), S3 public-access block/KMS/TLS, private RDS PG16 encryption & deletion protection, immutable/scanned ECR, zero plaintext secrets in outputs, log secret redaction, live Prometheus `0.0.4` exposition matching all `alerts.yml` SLO/security rules (`route`-bounded cardinality + tenant pseudonyms), and `201` manual inquiry continuity under `AI_KILL_SWITCH_ENABLED=true` |
| **Frontend Static & Security Checks** | `tsc --noEmit`, `eslint .`, `next build`, `node --test` | `0` TypeScript/ESLint errors, clean Next.js `15.5.29` production build, `3/3` DOM/CSP/in-memory token checks |
| **Live Browser E2E + WCAG 2.2 AA** | `@playwright/test` + `@axe-core/playwright` against Docker Compose | **2 P0 specs** (`J1` + `J2-J5`) + **P1/P2 E2E spec** (`p1-p2-journeys.spec.ts` covering `FR-24`–`FR-28` under CI Compose flags) with `0` console/page/5xx errors and `0` critical/serious `axe` violations |
| **API Rate Limiting (`SEC-12`, `TC-35`)** | `tests/test_sec12_rate_limiting.py` | Token-bucket burst/refill/LRU bounds, spoof-resistant `X-Forwarded-For` handling, hashed bearer identity, end-to-end `429 RATE_LIMITED` + `Retry-After` with CORS/security headers, health/metrics exemption, strict vs default scopes, `freightops_http_rate_limited_total` exposition and staging/production fail-closed config |
| **CI Supply-Chain Hardening & CodeQL** | `.github/workflows/codeql.yml`, SHA-pinned Actions, digest-pinned images, committed `.terraform.lock.hcl`, `fail_under = 90` | CodeQL `security-extended` on `python`, `javascript-typescript` and `actions`; checkouts run with `persist-credentials: false`; local Python 3.12 container run: **105 passed, 2 deselected**, **90.75%** coverage (`7,288` stmts) |
| **Supply Chain & API Contract Sync** | `export_openapi.py`, `generate_sbom.py`, multi-stage Docker builds | [`specs/openapi.generated.json`](../specs/openapi.generated.json) (`77` paths) & [`specs/sbom.cdx.json`](../specs/sbom.cdx.json) (`36` components) verified exact; `api`, `worker`, and `web` Docker images build cleanly |

---

## 2. Notable Engineering Bugs Caught & Resolved in Live Testing

1. **PostgreSQL 16 Webhook Alias RLS & Post-Commit Session Loss:** Unit tests on SQLite did not catch that signed inbound webhooks arrive before `tenant_id` is resolved—failing under PostgreSQL `FORCE RLS`—or that SQLAlchemy clears transaction-local `SET LOCAL` settings across commits. Resolved via migration `0008_inbound_alias_webhook_rls.py`, scoped alias lookup context, and an `after_begin` RLS rebinding listener (`backend/app/core/database.py`).
2. **Non-Root Container Volume Ownership:** Named Docker quarantine volumes defaulted to `root` ownership while `api` and `worker` containers ran as non-root UID `10001`. Unified UID/GID `10001` ownership across Dockerfiles and Compose shared volume initialization.
3. **React Async Sign-In / Navigation Race (`DEF-FE-05`):** Rapid tab clicks while switching demo personas could have their tab selection overwritten once background fetches resolved. Resolved via atomic post-fetch state updates and disabling sidebar navigation transitions while `loading`.
4. **Controlled Form Stale State (`DEF-FE-02`):** Switching inquiries in split-source review preserved stale weight/origin inputs until synced cleanly via `useEffect`.
5. **10k-Row / 25-VU N+1 Query & ORM Metrics Hydration Bottleneck (`TC-28`):** The initial `25`-VU benchmark over `20,000` seeded shipments recorded `p95 = 9,295.93 ms` against the `500 ms` SLI. Profiling revealed two root causes: `compute_dashboard_metrics` (`backend/app/usage/service.py`) loaded all `10,000` `Shipment` ORM objects into Python memory instead of executing SQL `GROUP BY` `func.count()` aggregates and `(id, created_at)` column projections, and `list_shipments_endpoint` (`backend/app/shipments/router.py`) executed N+1 `Document.id` queries per page. Replacing both with batched `IN (...)` queries and SQL aggregations (paired with connection pooling and `WAL` optimizations in the runner) cut `p95` by over `44x` to `208.74 ms`.

---

## 3. Scope Boundaries & Staging Prerequisites

This repository proves the **synthetic development & CI baseline**. Moving to managed staging/production requires:
- Replacing mock/local adapters (`OIDC_MODE=mock`, `MODEL_GATEWAY_MODE=mock`, local quarantine filesystem) with enterprise OIDC JWKS, approved LLM/OCR vendors, and private SSE-KMS object storage + sandboxed malware scanning.
- Executing live staging-network `k6` concurrency runs (`tests/load/tc28_k6_load.js` at `25` VUs / `10k` records), live provider `TC-29` LLM latency checks, human-gated Terraform deployment (`infrastructure/terraform/`), managed PostgreSQL 16 `pg_dump`/`pg_restore` PITR drills (`RPO <= 1h`, `RTO <= 4h`), manual assistive-technology UAT, and legal DPA review.
