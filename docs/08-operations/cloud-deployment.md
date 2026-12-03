# Cloud infrastructure and deployment specification

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Platform lead |
| Status | Proposed baseline — review required |

## Proposed pilot topology
AWS is a candidate based on managed infrastructure, not a commitment. Choose region after residency, transfer, latency and cost review; ap-southeast-1 is a candidate only. Separate development, staging and production accounts/projects, credentials, domains and data. Use budget alarms before provisioning. No deployment has been performed.

| Component | Proposed AWS implementation | Control |
|---|---|---|
| Edge | Route 53 / ACM / ALB; WAF as warranted | TLS, restricted ingress, request limits |
| Web/API | ECS Fargate services | private subnets; only ALB ingress; task roles |
| Workers | ECS Fargate service | no public ingress; bounded scaling and egress |
| Database | RDS PostgreSQL | encryption, private subnet, backups, separate roles |
| Queue | ElastiCache Redis | private, encrypted, auth; queue non-authoritative |
| Objects | S3 | block public access, encryption, versioning/lifecycle, quarantine prefix |
| Secrets | Secrets Manager / KMS | per-service IAM, rotation, no values in Terraform outputs |
| Registry | ECR | immutable tags/digest, scanning, lifecycle |
| Monitoring | CloudWatch + OpenTelemetry | redacted structured logs, alarms, dashboards |
| Infrastructure | Terraform | remote encrypted state + locking, least privilege, reviewed plan |

## Network and deployment
VPC with public ingress subnets and private app/data subnets across zones where justified. Security groups: ALB→web/API, API/worker→DB/Redis, no internet DB. Private endpoints where feasible, controlled egress via NAT/proxy for approved providers; assess NAT and multi-AZ cost. Use separate quarantine parser task with no egress and resource cap. Object access via authorized short-lived URLs. Deploy via reviewed Terraform plan, never auto-apply broad changes. Production state access restricted; state may contain sensitive values.

## Environment configuration contract
| Name | Purpose / example |
|---|---|
| APP_ENV | local/staging/production |
| DATABASE_URL | secret reference; non-owner runtime role |
| REDIS_URL | secret reference |
| OIDC_ISSUER, OIDC_AUDIENCE | approved identity config |
| SESSION_SECRET | secrets manager, generated high entropy |
| OBJECT_BUCKET, QUARANTINE_BUCKET | environment-specific private names |
| MODEL_PROVIDER, MODEL_ID | approved provider/model ID |
| MODEL_API_KEY | secret reference if required |
| AI_ENABLED | false by default until environment approval |
| EXTERNAL_SEND_ENABLED | false in P0, immutable deployment policy |
| TRACKING_ENABLED | false in P0 |
| DEMO_SEED_ENABLED | false except local synthetic |
| TENANT_DEFAULT_MONTHLY_AI_BUDGET | founder-approved limit |
| WEBHOOK_SIGNING_SECRET | provider-specific secret reference |
| LOG_LEVEL | info; no raw content |

Validate configuration at boot, fail closed on unsafe production flags. Use `/health/live` for process liveness and `/health/ready` for core dependencies; AI provider degraded must not kill manual path. No sensitive details on public health endpoints. Run migrations as dedicated one-shot task; worker drain/rollback planned.

## Cost controls
Tag environment/owner, budgets and cost anomaly alerts, autoscaling ceilings, queue concurrency, per-tenant AI cap, lifecycle old images/objects under retention. Review actual spend weekly. Pilot estimate $110–400/month is prior planning only, excluding taxes, NAT/multi-AZ, security assessment, paid providers and support; get actual region-specific estimate before launch. Never create paid resources without explicit human approval.
