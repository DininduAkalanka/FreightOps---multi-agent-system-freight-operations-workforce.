# FreightOps AI — Engineering & Architecture Documentation

This directory provides the technical architecture, multi-agent orchestration design, PostgreSQL multi-tenant RLS model, AI trust & evaluation specification, deterministic pricing rules, and automated verification evidence for **FreightOps AI**.

| Document | Domain Covered | Key Topics |
|---|---|---|
| [system-architecture.md](system-architecture.md) | System & Runtime Architecture | Modular monolith boundaries, outbox + Redis + Celery worker plane, non-owner runtime identities, `ADR-001`–`ADR-012` |
| [multi-agent-architecture.md](multi-agent-architecture.md) | Multi-Agent System Design | Supervisor/worker topology, end-to-end sequence diagram, deterministic state machine, tool boundaries, failure & kill-switch modes |
| [database-and-rls.md](database-and-rls.md) | Data & Tenant Isolation | PostgreSQL 16 `FORCE ROW LEVEL SECURITY`, `freightops_app` `NOBYPASSRLS`, composite `(tenant_id, id)` keys, `RESET ALL` & deletion tombstones |
| [ai-safety-and-evals.md](ai-safety-and-evals.md) | AI Governance, Document AI Security & Evals | Quarantine-first scanning, HITL decision locks, zero raw tools, kill-switch & quota governance, CI eval gates (`16/16`) |
| [api-and-pricing-spec.md](api-and-pricing-spec.md) | REST API & Deterministic Pricing | RFC 9457 errors, idempotency, HMAC cursors, pure `Decimal` `ROUND_HALF_UP` rules, `1300.00 USD` golden fixture, dual-control approval |
| [quality-and-testing.md](quality-and-testing.md) | Quality Engineering & E2E | Test pyramid (more than 350 backend tests, PG16 RLS CI, `bandit`, `pip-audit`, Playwright + `@axe-core/playwright` E2E), resolved live defects |
| [roadmap-and-integrations.md](roadmap-and-integrations.md) | Progress, Roadmap & Integrations | Current build status through PR #77 (`0001`–`0013`), modular monolith rationale, third-party services/env keys, and \$0 free-tier → paid scaling path |
| [release-process.md](release-process.md) | Release & Supply Chain | Build-once GHCR images, SBOM + Sigstore provenance, digest promotion & rollback |

## Related Machine-Readable Specifications

- **API Contract:** [`specs/openapi.generated.json`](../specs/openapi.generated.json) (OpenAPI 3.1, 82 verified paths)
- **Software Bill of Materials:** [`specs/sbom.cdx.json`](../specs/sbom.cdx.json) (CycloneDX 1.5, 36 components)
- **Security Policy:** [`SECURITY.md`](../SECURITY.md)
