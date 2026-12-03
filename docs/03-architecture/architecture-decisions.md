# Architecture decision record register

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

| ADR | Proposed choice | Alternatives / rationale | Consequences / revisit |
|---|---|---|---|
| ADR-001 | Modular monolith + workers | Microservices increase ops and distributed consistency cost | Clear modules; split only at measured bottleneck |
| ADR-002 | PostgreSQL + tenant RLS | DB per tenant costly initially; app filters alone inadequate | Composite keys, pool tests; dedicated DB for contractual isolation later |
| ADR-003 | Celery/Redis + DB job/outbox | Queue-only state loses recoverability; Temporal adds service | At-least-once delivery; durable business state; evaluate Temporal for complex waits |
| ADR-004 | Explicit state machines first | Unbounded multi-agent loop unpredictable; LangGraph optional | Bounded deterministic transitions, typed agents; revisit on real complexity |
| ADR-005 | Model-agnostic gateway | Single SDK lock-in; self-hosting adds ops | Normalize outputs, evaluate approved provider/model; no automatic unapproved failover |
| ADR-006 | Forwarding/manual upload first | Native mail scope and verification friction | Customer-configured routing, provider signature; later OAuth |
| ADR-007 | Decimal pricing and immutable rate snapshot | LLM arithmetic unreliable; dynamic repricing breaks audit | Golden fixtures, strict rules, review on expiry |
| ADR-008 | Object storage quarantine | DB blobs or direct parser expose resource risk | Signed URL, scan, lifecycle, isolated parser |
| ADR-009 | P0 no external send | Autonomous email adds risk and approval complexity | Manual export; P1 executor after security and customer gate |
| ADR-010 | Managed OIDC | Custom passwords create risk | Vendor due diligence and role enforcement in app |
| ADR-011 | pgvector only P1 | Separate vector database premature | Exact tenant/ACL filtering; no vector store needed for P0 |
| ADR-012 | AWS managed pilot proposal | Single VM low cost but restore/availability burden | Region and cost approval needed; no live deployment authorized |

All ADRs proposed. Record reviewer, alternatives, approval date, evidence and reversal trigger before implementation. Security controls are mandatory even if architecture changes. For ADR-012 compare AWS ECS/RDS with simpler managed hosting against DPA, cost and RTO. No cloud resource created by this documentation kit.
