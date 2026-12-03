# Software architecture description (SAD)

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

## Drivers and constraints
Tenant isolation, document confidentiality, evidence-backed AI, auditable financial calculations, small-team operating cost, recoverable jobs and future integrations. Use modular monolith and separate workers; no Kubernetes requirement. Architecture is proposed, not an implemented environment.

## Context view
```mermaid
flowchart LR
  Staff[Freight staff] --> Web[FreightOps web]
  Mail[Approved mail provider] --> API[FreightOps API]
  Web --> API
  API --> DB[(PostgreSQL)]
  API --> Obj[(Private object storage)]
  API --> Worker[Background workers]
  Worker --> AI[Approved AI and OCR gateway]
  Worker --> DB
  Worker --> Obj
  API --> IdP[OIDC identity provider]
  Worker -. P1 only .-> Carrier[Authorized carrier APIs]
```

## Container and deployment view
```mermaid
flowchart TB
  Internet --> ALB[HTTPS load balancer]
  ALB --> UI[Next.js]
  ALB --> API[FastAPI]
  subgraph Private network
    API --> PG[(PostgreSQL)]
    API --> R[(Redis broker)]
    R --> W[Celery workers]
    W --> PG
    W --> G[Model gateway]
    W --> S[Object storage private access]
    O[Outbox relay] --> PG
    O --> R
  end
  G --> Provider[Approved model provider]
```

Web/API routes same origin preferred. API and workers own separate least-privilege identities. Data services have no public exposure. Queue is not authoritative; PostgreSQL stores job state and outbox. Workers treat broker messages as untrusted IDs, rehydrate tenant context from verified jobs and verify state before side effects. Network egress is allowlisted. Production region and providers pending DPA review.

## Module boundaries
| Module | Owns | Depends on |
|---|---|---|
| identity / tenant | membership, policies | OIDC, DB |
| inbox / ingestion | raw messages, attachment registrations | storage, scan, workflow |
| inquiry / documents | normalized fields, evidence, review | model gateway, shipment |
| pricing / quotes | approved rates, pricing, revisions | inquiry, policy |
| shipments / exceptions | lifecycle, assignment | tenant, customers |
| workflows / approvals | execution state, policy, review | outbox, modules |
| audit / metering | events, usage, reporting | append-only DB |
| integration adapters | provider-specific contracts | gateway, secrets |

Domain logic never imports HTTP controllers or vendor SDKs. Use dependency injection; gateway adapters implement typed ports. Cross-module writes through service contracts within a transaction where appropriate. No arbitrary shared model tool access. Separate rate snapshot from AI draft content.

## Quality scenarios
Tenant A supplies tenant B object ID → authorization and RLS deny before storage. Provider unavailable → retry only safe read/AI tasks with capped backoff; show manual queue. Worker crash after DB commit → outbox replays, unique effect prevents duplicate. Rate revision during review → approval compares revision/hash and validity; conflict. See [data](data-design.md), [workflow](../04-ai/workflow-orchestration.md), [threat model](../05-security/threat-model.md).
