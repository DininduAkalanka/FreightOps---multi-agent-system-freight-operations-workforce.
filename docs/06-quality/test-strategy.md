# Software test strategy and quality plan

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | QA lead |
| Status | Proposed baseline — review required |

## Test layers
Unit: pricing, schemas, state machine, policy, normalization; integration: actual PostgreSQL RLS, Redis/outbox, object storage emulator, signed webhook, provider mocks; contract: OpenAPI and adapters; E2E: browser workflows with synthetic tenants; security: authorized staging negative tests; performance: load and resource limits; AI eval: locked corpus; UAT: signed customer review; resilience: retry, restore and provider outage. Test environment isolated from production, no real customer data or live external writes by default.

## Environments and test data
Local uses Docker Compose and fake provider, deterministic fixtures and two tenants. CI uses ephemeral database with migrations and seed; tests run non-owner app role. Staging mirrors production config but separate account/keys/domains. Pilot data only with agreement. All test emails use reserved example.invalid addresses; mocked outbound delivery sink. Golden rate fixture is synthetic, not usable for real pricing.

## Quality gates
PR: formatting, lint, type checks, unit, integration, schema/migration, secret/SCA scans. Main: E2E, security regression, image and IaC scan, SBOM, reproducible artifact digest. Release: full traceability, AI regression, performance target evidence, restore, UAT, risk and privacy sign-off. Critical/high exploitable security findings block release. Failed or skipped critical tests cannot be recorded as pass. Flaky tests require root cause and cannot mask safety controls.

## Reporting
Record test ID, requirement IDs, build SHA, environment, dataset/model/prompt versions, actual result, evidence link, tester, time and defects. Status Not run/Pass/Fail/Blocked. No tests executed for this documentation delivery. [Test catalog](test-cases.md) and [traceability](traceability.md) define the initial baseline. Expand with boundary cases and actual provider sandbox tests after implementation.
