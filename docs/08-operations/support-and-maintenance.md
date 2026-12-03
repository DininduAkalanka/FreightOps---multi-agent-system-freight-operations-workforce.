# Customer support, maintenance and runbook index

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Support lead |
| Status | Proposed baseline — review required |

## Support model
Pilot coverage and channels agreed in writing; proposed business-hour support, emergency escalation for security. Do not claim 24/7 until staffed. Ticket includes tenant, authorized requester, correlation/job ID, observed issue, expected result, severity and redacted evidence. Never request passwords or unredacted files via insecure channels. Support access default deny; JIT ticket-bound access with customer consent and independent approval.

| Symptom | Operator steps | Escalate when |
|---|---|---|
| Email missing | Check alias status, provider event, signature result, dedupe and job | Unknown routing or suspected cross-tenant issue → security |
| Document stuck | Check quarantine/scan and parser state; never bypass scan | Scan timeout/repeated parser failure |
| AI invalid output | Inspect schema error and budget, offer manual review | Repeated critical field error → AI lead |
| Quote blocked | Show missing/expired rate reason, route pricing officer | Business rule unclear or calculation wrong |
| Queue backlog | Inspect oldest job, worker health, provider status, budget | Sustained threshold → SRE |
| Quota reached | Explain usage ledger, continue manual mode, approved plan change | Metering inconsistency → engineering |
| Cannot access | Verify membership/role, active session; no role bypass | Suspected compromise → security |

## Maintenance
Announce planned windows through agreed channels; review backups and rollback before migrations. Patch based on severity and supported versions. Track dependencies, certificates, provider scope changes, model deprecations, schema versions and technical debt. Model updates require eval gate. Publish release notes and known limitations. Offboard with export, revoke connector, disable users, execute retention/deletion under contract and provide evidence.

## Runbooks
[Incident response](incident-response.md), [backup/DR](backup-and-disaster-recovery.md), [SLO monitoring](sre-and-observability.md), [deployment](cloud-deployment.md), [customer onboarding](../09-customer/onboarding-and-user-guide.md). Keep actual commands and dashboards in versioned as-built runbooks after deployment; this is planned procedure only.
