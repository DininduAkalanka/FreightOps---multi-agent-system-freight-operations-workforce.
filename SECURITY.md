# Security Policy

## Scope & Supported Baseline

This repository contains the **FreightOps AI** synthetic engineering baseline (local/CI evaluation scope only).

- Default adapters (`MockOIDCAdapter`, `MockModelGatewayAdapter`, `LocalQuarantineStorageAdapter`) and `.env.example` use synthetic `.invalid` fixtures with **zero** production credentials, real customer data, or live outbound mail/carrier connections.
- Outbound email dispatch (`POST /api/v1/quotes/{quote_id}/send`), live carrier bookings, customs filing, and payment execution remain disabled (`403 FEATURE_DISABLED_IN_P0`). Customer send, mailbox connections, carrier tracking, guidance search and invoice comparison exist only behind feature flags that are off by default, using labelled mock providers.

## Built-In Security Architecture

| Layer | Security Control |
|---|---|
| **Multi-Tenant Isolation** | PostgreSQL 16 `FORCE ROW LEVEL SECURITY` executed under non-owner runtime role (`freightops_app`, `NOSUPERUSER`, `NOBYPASSRLS`) with composite `(tenant_id, id)` foreign keys and pool connection `RESET ALL` hygiene. |
| **Inbound & File Quarantine** | HMAC-SHA256 signed webhook validation with replay window, bounded `20 MB` streaming uploads, magic-byte inspection, EICAR malware checks, encrypted PDF blocking, and HTML `<script>`/tracking-pixel stripping. |
| **AI & Prompt-Injection Defense** | Delimited untrusted text inputs, strict Pydantic `extra="forbid"` output parsing, exact character-span verification against sanitized sources, zero raw external agent tools, and manual kill-switch continuity (`AI_KILL_SWITCH_ENABLED`). |
| **Financial & Approval Integrity** | Deterministic `Decimal` (`ROUND_HALF_UP`) pricing (zero LLM arithmetic), dual-control distinct-reviewer approval bound to exact `payload_hash`, MFA enforcement, and revision expiry verification. |
| **Repository & Supply-Chain Hygiene** | Automated CI secret scanning, Ruff, strict Mypy, Bandit SAST, `pip-audit`, CycloneDX SBOM verification (`specs/sbom.cdx.json`), OpenAPI schema verification (`specs/openapi.generated.json`), and Next.js CSP / in-memory session storage enforcement. |

## Reporting a Vulnerability

If you discover a security issue in the source code, container setup, or CI configuration:

1. **Do not** open a public GitHub issue containing exploit details or sensitive payloads.
2. Report findings privately via GitHub **Security Advisories** (**Security -> Advisories -> Report a vulnerability** on this repository).
3. Include reproduction steps, affected component/commit SHA, and expected vs. observed behavior.

## Repository Contribution Guardrails

- **Never commit** `.env` files, API keys, private certificates, customer records, real email/PDF samples, or internal company documentation (`docs/`, `company-docs/`, `AGENTS.md`).
- Configure local Git author email using your GitHub noreply address before committing:
  `git config user.email "<id>+<username>@users.noreply.github.com"`
