# Engineering standards, repository and contribution guide

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

## Repository layout (proposed)
```text
freightops-ai/
  AGENTS.md
  apps/web/                 # Next.js TypeScript UI
  backend/app/              # FastAPI domain modules and API
  backend/migrations/       # Alembic
  backend/tests/            # unit/integration/contract
  workers/                  # Celery entry points and handlers
  ai-evaluations/           # approved datasets and harness
  tests/e2e/                # Playwright
  infrastructure/terraform/
  docs/                     # this kit
  .github/workflows/
  compose.yaml
  .env.example
```
## Engineering practices
Python typed interfaces, Pydantic validation, Ruff/formatting and mypy (or equivalent); TypeScript strict, ESLint and formatting. Pin supported runtime/dependency versions after compatibility review; commit lockfiles. Async I/O where appropriate, no blocking OCR in HTTP handlers. Service boundaries enforce authorization and transaction ownership; test policy and pricing independent of HTTP. No hardcoded secrets, undocumented feature flags, broad exception swallowing or raw model output rendering.

Use small feature branches, issue ID in PR, descriptive commits, protected main, CI required. Independent reviewer on security, pricing, AI policies, migrations and deployment. PR checklist: requirement/test IDs, design impact, security/privacy, migration/backward compatibility, observability, cost and rollback, screenshots for UI, updated docs. No merging generated code without human review.

## Local setup contract (commands are target interface, not existing code)
After scaffold implements them: copy `.env.example` to `.env` with synthetic credentials, run `docker compose up --build`, apply migrations with documented `alembic upgrade head`, seed explicit demo tenant, run `pytest` and `npm run test` / Playwright. Provide Windows PowerShell and Linux instructions in implementation README. Never run demo seed in production; environment guard and explicit flag. If dependencies or tooling missing, stop and report rather than invent success.

## Definition of done
Feature works end-to-end in local/staging, tests pass with evidence, accessibility and tenant controls verified, metrics and errors defined, rollback considered, no mock presented as real integration. Document supported and unsupported behavior. Test findings and deferred risks are tracked, not hidden.
