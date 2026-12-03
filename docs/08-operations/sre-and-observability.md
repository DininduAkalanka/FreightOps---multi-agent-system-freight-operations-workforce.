# Service reliability, SLOs and operational monitoring

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | SRE lead |
| Status | Proposed baseline — review required |

## Service level indicators
| SLI | Formula / target |
|---|---|
| Core availability | successful valid UI/API requests / valid requests, 99.5% monthly target |
| Core latency | p95 ≤500 ms at specified pilot workload |
| RFQ processing | p95 ≤30 s eligible text-only requests; failure rate separate |
| Queue lag | oldest runnable job age; warn >2 min, page >10 min sustained (proposed) |
| Error budget | 0.5% valid requests monthly; freeze nonessential changes if exhausted |
| Data recovery | RPO ≤1 h, RTO ≤4 h demonstrated in drill |

Use Prometheus-compatible metrics/OpenTelemetry as appropriate, structured logs with timestamp, service, environment, request/job ID, event code, duration and safe tenant pseudonym. Do not log raw email/document text, rate payload, tokens, prompts or signed URLs. Avoid unbounded metric cardinality; tenant cost ledger in DB, not public metric labels. Trace parent correlation through outbox and workers. Audit is a separate security data store/stream.

## Dashboards and alerts
Core request success/p95; DB connections/CPU/storage/locks; worker concurrency/lag/DLQ; parser scan failure; model schema errors, latency, correction rate and spend; quota denials; unauthorized attempts; backup age and restore test age. Page on suspected tenant leak, policy violation, unknown external effect (P1), critical error spike, failed backups or sustained queue lag. Warn on budget 80%, rate-limit, storage and certificate expiry. Set alert routing, owner and runbook; test delivery monthly.

## Operations cadence
Daily pilot queue and errors; weekly cost, quality sample and backup status; monthly SLO, dependency patches, capacity and restore drill schedule; quarterly access and threat review. On-call roster, escalation contacts and business-hour support agreed before G2. No 24/7 contractual SLA without staffing. When error budget depleted, prioritize reliability, disable risky feature and communicate actual impact.
