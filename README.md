# FreightOps AI

Multi-tenant, evidence-backed AI operations platform for independent freight forwarders (P0 synthetic-data MVP foundation).

> **Important status notice:** This repository is under incremental engineering implementation starting from Milestone M0. No production deployment, live carrier/mail integration, payment execution, or compliance certification exists. All P0 development and verification run against synthetic fixtures and explicitly labeled mock adapters.

## Architecture & Scope Baseline

- **Baseline documentation:** [docs/README.md](docs/README.md)
- **Mandatory agent/engineering rules:** [AGENTS.md](AGENTS.md)
- **Implementation plan & checklist:** [docs/10-agent-handoff/implementation-plan.md](docs/10-agent-handoff/implementation-plan.md) and [docs/10-agent-handoff/implementation-blueprint.md](docs/10-agent-handoff/implementation-blueprint.md)
- **P0 scope:** Authorized forwarding / manual upload, quarantine & attachment security, reviewable RFQ/document extraction with source evidence, approved rate CSV import & publishing, deterministic `Decimal` pricing, distinct human approval, manual export, tenant RLS isolation, and append-only audit.
- **Deferred (disabled in P0):** Outbound email send, native OAuth mail connectors, live carrier tracking, customs filing, carrier booking, payments, and predictive ML.

## Repository Layout

```text
freightops-ai/
  AGENTS.md                 # Mandatory repository engineering and safety instructions
  apps/web/                 # Next.js (TypeScript) SaaS workspace UI
  backend/app/              # FastAPI modular monolith domain modules & API
  backend/migrations/       # Alembic database migrations
  backend/tests/            # Pytest unit, integration, contract, and isolation tests
  workers/                  # Celery worker entry points and background task handlers
  ai-evaluations/           # Synthetic evaluation datasets and harness
  tests/e2e/                # Playwright end-to-end test suite
  infrastructure/terraform/ # IaC baseline placeholders (not provisioned)
  docs/                     # Authoritative engineering documentation kit
  .github/workflows/        # CI verification pipelines
  compose.yaml              # Local synthetic-data development stack
  .env.example              # Synthetic environment variable template (no real secrets)
```

## Local Setup (Synthetic Development Environment)

Copy the environment template first (never commit `.env` or put real credentials in it):

### Windows PowerShell

```powershell
Copy-Item .env.example .env
# Start infrastructure + services via Docker Compose (requires Docker Desktop running)
docker-compose up --build
```

For local backend checks without Docker (Python virtual environment):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
pytest
```

For local frontend checks:

```powershell
cd apps\web
pnpm install --frozen-lockfile
pnpm run lint
pnpm run typecheck
pnpm run build
```

### Linux / macOS

```bash
cp .env.example .env
docker compose up --build
```

> **Safety rule:** Never run demo/synthetic data seeds in a production environment. Synthetic seed commands require `APP_ENV=local` (or `test`) and explicit opt-in flags.
