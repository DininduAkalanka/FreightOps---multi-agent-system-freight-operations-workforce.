# FreightOps AI — Progress, Roadmap, Integrations & Hosting Blueprint

| Document control | Value |
|---|---|
| Status | Active baseline (updated on `feat/web-jobs-screen`, commit `13709c1` after PR #77) |
| Architecture | **Modular Monolith** (FastAPI API) + **Async Worker Process** (Celery/Redis) + **Thin SPA** (Next.js 15) |
| Schema & Contract | Alembic `0001`–`0013` (PostgreSQL 16 + `pgvector` + `FORCE RLS`) · OpenAPI 3.1 (`82` paths) · CycloneDX SBOM (`36` components) |

> **Safety Boundary:** All local/CI runs use synthetic `.invalid` fixtures and mock adapters. External outbound email, live carrier booking, customs filing, and payment execution remain disabled by default. Never commit `.env` or real credentials.

---

## 1. Architecture: Monolith or Microservices?

FreightOps AI is a **modular monolith with a separate asynchronous worker process and frontend SPA**—not microservices.

| Layer | Process / Deployable | Why |
|---|---|---|
| **Web UI (`apps/web/`)** | Next.js 15 TypeScript SPA | Independent static/CDN deploy; in-memory bearer tokens only |
| **Core API (`backend/app/`)** | Single FastAPI service organized by strict domain modules (`auth`, `organizations`, `inbox`, `documents`, `inquiries`, `rates`, `quotations`, `approvals`, `outbound`, `customers`, `shipments`, `tracking`, `exceptions`, `finance`, `knowledge`, `native_mail`, `usage`, `privacy`, `workflows`, `audit`) | Atomic SQL transactions (data + outbox + audit in one commit), single PostgreSQL RLS boundary, zero distributed tracing tax, lowest hosting cost |
| **Async Workers (`workers/`)** | Celery 5 consumer on Redis 7 | Isolates slow parsing, extraction, retries, and DLQ from HTTP latency |

**When to split into microservices (do not do this early):** Only extract a module when it has genuinely independent scaling/SLO/compliance needs—typically the **document-scanning/OCR worker** (heavy CPU/RAM + strict isolation), **AI extraction gateway** (GPU/provider bursts), or **external connector workers** (webhook spikes) after sustained paying customer load.

---

## 2. Current Build Status (What Is Already Built)

- **P0 Core Platform (`M0`–`M7`):** Complete synthetic vertical slice—OIDC mock + MFA, tenant memberships & RBAC, signed inbound email webhooks, quarantine upload/scan/HTML scrub, evidence-pinned RFQ extraction + manual fallback + kill switch, CSV rate import + dual-control publish, deterministic `Decimal` pricing engine (`1300.00 USD` golden fixture), distinct MFA quote approval (`payload_hash` pinned) + manual export, document matching & exceptions, customers/manual shipments, usage metering & `429` caps, analytics, privacy export/legal hold/tombstones, append-only audit ledger.
- **P1 Capabilities (all default `false`):** Knowledge & SOP RAG (`0009`, `pgvector` HNSW + ACL-before-ranking), flag-gated approved outbound quote dispatch (`0010`, `UNKNOWN_EFFECT` freeze), native mail OAuth connector (`0011`, Fernet-encrypted token ref), carrier tracking ingestion (`0011`, stale detection, zero guessed ETA).
- **P2 Capabilities (default `false`):** Deterministic `Decimal` invoice reconciliation variance engine (`0012`, DB `CHECK payment_authorized = false`).
- **Observability, Security & CI Hardening:**
  - `GET /metrics/prometheus` emitting all `infrastructure/observability/alerts.yml` series with bounded route-template cardinality and pseudonymized tenant IDs.
  - Per-caller rate limiting (`SEC-12`), pre-auth request body size caps (`413`), `REAUTH_MAX_AGE_SECONDS` fresh-session checks.
  - Five CI gates in `.github/workflows/ci.yml`, CodeQL (`.github/workflows/codeql.yml`), build-once digest-promoted `.github/workflows/release.yml` (GHCR + SBOM/provenance), dual-pass Compose Playwright + `@axe-core/playwright` E2E.
- **Recent Reliability & UX Hardening (`#54`–`#77` + `feat/web-jobs-screen`):**
  - Parallel idempotency & row-level locking before version checks (`#54`–`#60`), `0013_inquiry_one_per_email.py`.
  - Frontend stale-response race protection across workspace switches/sign-in (`#62`–`#66`).
  - Retry-safe `Idempotency-Key` creates with 24h TTL cleanup (`#67`–`#73`).
  - Tenant admin privacy deletion requests UI (`#74`–`#75`).
  - Workspace background jobs list (`GET /api/v1/jobs`, `#76`–`#77`) and Background Jobs UI screen with confirmed retry (`13709c1` on `feat/web-jobs-screen`).

---

## 3. What Remains to Build (Before Paid Pilot & Public Production)

1. **Merge & finish current work:** Merge `feat/web-jobs-screen` after CI passes; verify any remaining P1 worker dispatch integration tests on live PG16.
2. **Real Production Adapters (replacing mocks for G2 pilot):**
   - **Identity (OIDC):** Provision real IdP (Auth0 / Clerk / Entra ID / Keycloak) sending `auth_time` and MFA claims (`OIDC_MODE=oidc`, `OIDC_JWKS_URL`).
   - **Model / OCR Gateway:** Connect an enterprise zero-data-retention LLM/OCR endpoint over HTTPS allowlist (`MODEL_GATEWAY_MODE=http`) + run real-document accuracy evals.
   - **Object Storage + Antivirus:** Connect private S3/Cloudflare R2 (`STORAGE_MODE=s3`) and wire real ClamAV (or cloud malware scanning) before parsing untrusted PDFs.
   - **Inbound Email Ingestion:** Wire real email forwarding provider (Postmark / Mailgun / AWS SES / Cloudflare Email Routing) with HMAC webhook signing.
   - **Outbound Email (P1 flag):** Connect SMTP/SES/Resend adapter behind `ENABLE_OUTBOUND_SEND` (only after customer sign-off).
   - **Native Mail OAuth (P1 flag):** Google Gmail API (requires restricted-scope verification/CASA assessment) and Microsoft Graph (`Mail.Read`).
   - **Carrier Tracking (P1 flag):** Contracted DCSA / IATA ONE Record / Project44 / carrier API credentials.
3. **Commercial & Phase 2 Integrations:**
   - **Billing / Subscriptions:** Hosted checkout (Stripe / Paddle / Lemon Squeezy Merchant of Record) with signed webhooks for seat/quota sync (never store raw card data).
   - **ERP / TMS Adapters (P2):** Sandbox-gated read-only invoice/shipment sync feeding `FR-27` variance checks.
4. **Live Staging & Legal Gates (`G2`–`G4`):**
   - Multi-node staging `k6` load test (`TC-28`), real LLM latency/cost audit (`TC-29`), managed PG16 PITR restore drill (`TC-30`), manual screen-reader/200% zoom WCAG UAT (`TC-31`).
   - Independent penetration test, legal DPA/PDPA/GDPR review, Terms of Service, Privacy Policy, and incident on-call runbook drill.

---

## 4. Third-Party Services & Required Environment Variables

| Category | Candidate Providers | Required Env Vars (see `.env.example`) | Current State |
|---|---|---|---|
| **Database** | Neon / Supabase / AWS RDS PG16 (`pgvector`) | `DATABASE_URL`, `MIGRATION_DATABASE_URL` | Compose PG16 (local/CI) |
| **Queue / Cache** | Upstash Redis / AWS ElastiCache | `REDIS_URL` | Compose Redis 7 |
| **Object Storage** | Cloudflare R2 / AWS S3 / MinIO | `STORAGE_MODE=s3`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET_NAME`, `S3_ACCESS_KEY`, `S3_SECRET_KEY` | Local/MinIO emulator |
| **Auth / OIDC** | Auth0 / Clerk / Microsoft Entra ID | `OIDC_MODE=oidc`, `OIDC_ISSUER_URL`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, `REAUTH_MAX_AGE_SECONDS` | `MockOIDCAdapter` |
| **LLM / OCR** | OpenAI / Anthropic / Azure OpenAI / Vertex AI (ZDR paid tier for real data) | `MODEL_GATEWAY_MODE=http`, `MODEL_GATEWAY_URL`, `MODEL_GATEWAY_API_KEY`, `MODEL_GATEWAY_ALLOWED_HOSTS` | `MockModelGatewayAdapter` |
| **App & Webhook Secrets** | Secrets Manager / Vault / PaaS Env | `SECRET_KEY`, `WEBHOOK_SIGNING_SECRET` (high-entropy, ≥24 chars in staging/prod) | Synthetic local placeholders |
| **Email (Outbound / Waitlist)** | Resend / Postmark / AWS SES | `ENABLE_OUTBOUND_SEND`, `OUTBOUND_PROVIDER_MODE`, provider webhook/API secrets | Mock disabled by default |
| **Native Mail OAuth (P1)** | Google Workspace Gmail / MS Graph | `ENABLE_NATIVE_MAIL`, `NATIVE_MAIL_PROVIDER_MODE=oauth`, OAuth client ID/secret | Mock disabled by default |
| **Carrier Tracking (P1)** | Maersk / Hapag / Project44 / DCSA | `ENABLE_CARRIER_TRACKING`, `CARRIER_TRACKING_PROVIDER_MODE=api`, carrier API keys | Mock disabled by default |
| **Observability** | Grafana Cloud / Sentry / BetterStack | Prometheus scrape of `GET /metrics/prometheus` | Endpoint live; alerts defined |

---

## 5. Free-Tier Dev/Demo Hosting (\$0/mo) → Paid Scaling Path

Use this stack **only for synthetic demos, waitlist sites, and pre-revenue testing**. Do not put real customer RFQs on free tiers that train on data or lack DPAs.

| Component | \$0/mo Free-Tier Choice | Key 2026 Limits & Caveats | First Paid Upgrade (When Customers Pay) |
|---|---|---|---|
| **Frontend (`apps/web`)** | **Cloudflare Pages** (commercial use allowed) | Unlimited static bandwidth, 500 builds/mo, 25 MiB/file (note: Vercel Hobby forbids commercial use) | Vercel Pro (\$20/mo) or Cloudflare Workers Paid (\$5/mo) |
| **Backend API (`backend`)** | **Render Free** (or **Koyeb Free**) | 512 MB RAM / 0.1 vCPU; Render sleeps after 15m idle (~60s cold start), Koyeb scales to 0 after 1h | Render Starter (\$7+/mo) / Railway (\$5–\$20/mo) / Fly.io always-on |
| **Database (PG16 + `pgvector`)** | **Neon Free** | 1 GB storage, up to ~8 GB RAM autoscale, 100 CU-hrs/mo, scales to 0 after 5m (better for `pgvector` than Supabase's 500 MB / 0.5 GB RAM + 7-day pause) | Neon Launch/Scale or AWS RDS PG16 (`infrastructure/terraform/`) |
| **Redis / Queue** | **Upstash Redis Free** | 250 MB storage, 500k commands/mo, 10 GB bandwidth/mo | Upstash Pay-As-You-Go or managed Redis |
| **Object Storage** | **Cloudflare R2 Free** | 10 GB/mo storage, 1M writes, 10M reads, **\$0 egress** | R2 Pay-As-You-Go (\$0.015/GB-mo) or AWS S3 + KMS |
| **Transactional Email** | **Resend Free** | 3,000 emails/mo (100/day), 1,000 marketing contacts, 3 domains | Resend Pro (\$20/mo) or AWS SES |
| **Auth / OIDC** | **Auth0 Free** (or **Clerk Hobby**) | Auth0: 25k MAUs + custom domain; Clerk: 50k MRUs (MFA/SSO requires paid Pro) | Paid Auth0/Clerk B2B tier or Entra ID/Keycloak |
| **AI Demo API** | **Google AI Studio (Gemini Free)** *(synthetic demos only!)* | ~5–15 RPM; **may train on free-tier data** — never send real customer documents | Paid ZDR tier (Azure OpenAI / AWS Bedrock / Gemini Paid / Anthropic Commercial) |
