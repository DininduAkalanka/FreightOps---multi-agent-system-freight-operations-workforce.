# Requirements traceability matrix (RTM)

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | QA lead / product lead |
| Status | Proposed baseline — review required |

## Requirements-to-verification mapping
Mapping generated from the planned test catalog; coverage means an identified test, not a passed test. Requirement details: [SRS](../02-requirements/srs.md), [NFR](../02-requirements/nonfunctional-requirements.md), [security controls](../05-security/security-architecture.md). Results must link to versioned execution evidence before release.

| Requirement | Phase | Planned tests | Status |
|---|---|---|---|
| FR-01 | P0 / applicable phases | TC-01 | Pass (synthetic SQLite + MockOIDC; real OIDC pending `Q-05`) |
| FR-02 | P0 / applicable phases | TC-02 | Pass (SQLite + live PostgreSQL 16 non-owner RLS `test_m1_postgres_rls.py` passed in CI) |
| FR-03 | P0 / applicable phases | TC-03 | Pass (synthetic SQLite + PostgreSQL DDL verified) |
| FR-04 | P0 / applicable phases | TC-04 | Pass (signed webhook, replay window, alias binding, dedupe in synthetic tests) |
| FR-05 | P0 / applicable phases | TC-05 | Pass (quarantine upload, size/MIME/EICAR/encrypted-PDF blocking in synthetic tests) |
| FR-06 | P0 / applicable phases | TC-06 | Pass (synthetic `MockModelGatewayAdapter`, typed `EmailClassification`, `ai-evaluations` macro F1 = 1.0) |
| FR-07 | P0 / applicable phases | TC-07 | Pass (exact char-offset evidence verifier, invalid-pointer/unit rejection, bounded repair, null unresolved fields) |
| FR-08 | P0 / applicable phases | TC-08 | Pass (immutable `inquiry_revisions`, optimistic concurrency `If-Match`/`expected_version`, explicit revision confirm, kill-switch manual fallback) |
| FR-09 | P0 / applicable phases | TC-09 | Pass (clean doc extraction, blocked doc denied `422`, ambiguous/uncorroborated shipment match held for review) |
| FR-10 | P0 / applicable phases | TC-10 | Pass (semantic cross-doc comparison keeping `gross_weight` vs `net_weight` distinct; discrepancies open exceptions) |
| FR-11 | P0 / applicable phases | TC-11 | Pass (atomic CSV import, formula/overlap/currency/date rejection, distinct-reviewer publish, self-approval blocked `403`) |
| FR-12 | P0 / applicable phases | TC-12 | Pass (missing volume/inputs, expired rate, draft rate, missing FX blocked with reason codes; clarification draft available) |
| FR-13 | P0 / applicable phases | TC-13 | Pass (deterministic `Decimal` pricing engine, `ROUND_HALF_UP`, FX rules, golden `1300.00 USD` fixture verified) |
| FR-14 | P0 / applicable phases | TC-12 | Pass (factual quotation & clarification draft generation with zero fabricated rates/prices) |
| FR-15 | P0 / applicable phases | TC-14 | Pass (distinct reviewer + MFA required, self-approval `403`, payload hash mismatch `409`, edit/recalc supersedes pending) |
| FR-16 | P0 / applicable phases | TC-15 | Pass (approved non-expired current revision export only; revoked reviewer `403`; expired `422`; `POST /send` disabled `403`) |
| FR-17 | P0 / applicable phases | TC-16 | Pass (tenant-scoped customers & manual shipments with state graph, optimistic `If-Match`/`expected_version`, zero carrier booking) |
| FR-18 | P0 / applicable phases | TC-10, TC-17 | Pass (assign, resolve with rationale/evidence, reopen preserving complete `history_json` & audit trail) |
| FR-19 | P0 / applicable phases | TC-18 | Pass (tenant-scoped reproducible dashboard metrics & actual inquiry-to-quote timestamps; zero invented savings) |
| FR-20 | P0 / applicable phases | TC-17, TC-19 | Pass (M1–M6 audit + redaction + CI Postgres `REVOKE UPDATE/DELETE` verified in synthetic tests) |
| FR-21 | P0 / applicable phases | TC-20 | Pass (MFA admin privacy export, legal-hold deletion guard `409`, tombstone ledger in synthetic tests) |
| FR-22 | P0 / applicable phases | TC-04, TC-21 | Pass (outbox replay, lease fencing, bounded retry/DLQ, operator retry in synthetic tests) |
| FR-23 | P0 / applicable phases | TC-18, TC-22 | Pass (unique `(tenant_id, metric, source_event_id)` usage dedupe, atomic `429` quota cap preserving manual workflows) |
| FR-24 | P1 | TC-23 | Not run |
| FR-25 | P1 | TC-24 | Not run |
| FR-26 | P1 | TC-25 | Not run |
| FR-27 | P2 | TC-26 | Not run |
| FR-28 | P1 | TC-27 | Not run |
| NFR-01 | P0 / applicable phases | TC-28, TC-36 | Partial (TC-36 `ai_kill_switch_enabled` manual P0 continuity Pass; staging load TC-28 pending G2) |
| NFR-02 | P0 / applicable phases | TC-28 | Not run |
| NFR-03 | P0 / applicable phases | TC-29 | Not run |
| NFR-04 | P0 / applicable phases | TC-30 | Partial (TC-30 restore tombstone reconcile Pass in synthetic tests; live DB restore drill pending G2) |
| NFR-05 | P0 / applicable phases | TC-01, TC-02, TC-05, TC-32, TC-35 | Pass in synthetic & CI Postgres RLS tests (TC-01/02/05/32/35; M1–M7 Postgres RLS verified on `main`) |
| NFR-06 | P0 / applicable phases | TC-31 | Partial (automated DOM + live Chrome Playwright + `@axe-core/playwright` WCAG 2.2 AA at `1280px`/`360px` Pass `0` serious/critical violations; manual screen-reader/200% zoom UAT pending G2) |
| NFR-07 | P0 / applicable phases | TC-20 | Pass (tenant privacy export & deletion tombstone lifecycle verified in synthetic tests; legal DPA pending G2) |
| NFR-08 | P0 / applicable phases | TC-08, TC-19 | Pass (M1–M7 audit redaction, immutable inquiry/quote/tombstone records & Postgres `REVOKE UPDATE/DELETE`) |
| NFR-09 | P0 / applicable phases | TC-06, TC-07, TC-29 | Partial (TC-06/TC-07 & M3 eval harness Pass `1.0` macro-F1; staging p95 load TC-29 pending G2) |
| NFR-10 | P0 / applicable phases | TC-13, TC-15, TC-21, TC-25 | Partial (TC-13 `Decimal` golden pricing, TC-15 export gate, TC-21 outbox/idempotency Pass; P1 TC-25 disabled) |
| NFR-11 | P0 / applicable phases | TC-34 | Partial (Ruff, Mypy, Bandit, `pip-audit`, AI eval CI gate, CycloneDX SBOM 33 components, OpenAPI 59-path snapshot, Next build/unit & Playwright E2E Pass; container CVE scan pending G2) |
| NFR-12 | P0 / applicable phases | TC-22, TC-29 | Partial (TC-22 tenant AI quota & dedupe Pass; staging model latency/budget load TC-29 pending G2) |
| NFR-13 | P0 / applicable phases | TC-34 | Partial (live Docker Compose `postgres`+`migrate`+`redis`+`minio`+`api`+`worker`+`web` smoke test & CI 3-image builds verified; registry push pending G2) |
| NFR-14 | P0 / applicable phases | TC-18, TC-28, TC-36 | Partial (correlation IDs, TC-18 metrics & TC-36 kill-switch Pass; alert drill/load TC-28 pending G2) |
| SEC-01 | P0 / applicable phases | TC-01, TC-03 | Pass (MockOIDC + MFA tests; real OIDC pending `Q-05`) |
| SEC-02 | P0 / applicable phases | TC-02, TC-09, TC-27 | Partial (M1–M7 Postgres RLS & TC-09 tenant isolation verified on `main`; P1 RAG TC-27 disabled) |
| SEC-03 | P0 / applicable phases | TC-33 | Partial (`freightops_app` `NOSUPERUSER`/`NOBYPASSRLS` + DDL block in CI; cloud bucket/IAM checks pending G2) |
| SEC-04 | P0 / applicable phases | TC-33 | Partial (private local quarantine storage emulator + signed tokens Pass; S3/KMS infra pending G2) |
| SEC-05 | P0 / applicable phases | TC-04, TC-35 | Pass in synthetic tests (`Cache-Control: no-store`, CSP/XFO headers, HMAC webhook, HTML XSS/SSRF scrub, strict CORS, cursor tamper) |
| SEC-06 | P0 / applicable phases | TC-05 | Pass (quarantine, MIME/magic including ELF/ZIP/HTML disguise, EICAR malware, encrypted PDF blocked) |
| SEC-07 | P0 / applicable phases | TC-23, TC-33 | Partial (config `SecretStr` guards, log redaction & 0-secret scan Pass; cloud secrets manager pending G2) |
| SEC-08 | P0 / applicable phases | TC-11, TC-14, TC-25 | Partial (TC-11 rate self-publish & TC-14 quote approval/hash/expiry/revocation Pass; P1 TC-25 disabled) |
| SEC-09 | P0 / applicable phases | TC-03, TC-19 | Pass (M1–M7 audit redaction, history retention & Postgres `REVOKE UPDATE/DELETE` Pass) |
| SEC-10 | P0 / applicable phases | TC-07, TC-15, TC-27, TC-32 | Partial (M3 TC-07/TC-32 & M5 TC-15 send-disabled Pass; P1 RAG TC-27 disabled) |
| SEC-11 | P0 / applicable phases | TC-34 | Partial (lockfiles, Ruff/Mypy/Bandit, `pip-audit` 0 CVEs & OpenAPI 59-path snapshot Pass; SBOM/container scan pending G2) |
| SEC-12 | P0 / applicable phases | TC-22 | Pass (TC-22 usage deduplication & atomic `429` cap Pass) |
| SEC-13 | P0 / applicable phases | TC-30, TC-36 | Partial (TC-30 tombstone reconcile & TC-36 kill-switch manual P0 continuity Pass in synthetic tests; live DR/load pending G2) |
| SEC-14 | P0 / applicable phases | TC-20 | Pass (MFA admin privacy export, legal-hold `409` block, tombstone PII scrub in synthetic tests) |

Business rules BR-01–12 are verified through the linked FR/SEC cases: isolation (TC-02), source evidence (TC-07/08), missing fields (TC-12), rates/pricing (TC-11/13), approval (TC-14/15/25), lifecycle (TC-16/24), quarantine (TC-05), prohibited actions (TC-15/26/32), privacy (TC-20). See full evidence in [QE Production Readiness Report](qe-production-readiness-report.md). Add individual rule trace links as detailed implementation evolves.
