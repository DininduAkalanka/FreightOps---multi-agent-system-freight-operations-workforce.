# Non-functional requirements and quality attributes

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO / SRE lead |
| Status | Proposed baseline — review required |

Proposed targets for a limited pilot; confirm workload assumptions with design partners and measure before promising externally.

| ID | Attribute | Target / verification |
|---|---|---|
| NFR-01 | Availability | 99.5% monthly core UI/API successful valid requests; exclude client 4xx only; track third-party failures separately without hiding customer impact. |
| NFR-02 | API performance | p95 ≤500 ms for ordinary read/write API endpoints, excluding async workflows/uploads, at 25 concurrent users and 10k shipments/tenant test dataset. |
| NFR-03 | AI latency | p95 ≤30 s for routine text RFQ ≤10k chars without attachments, from accepted ingestion to review-ready; report failure rate separately. |
| NFR-04 | Durability | Target RPO ≤1 h, RTO ≤4 h for core records and object linkage; prove with restoration drill. |
| NFR-05 | Security | Zero known unresolved critical/high exploitable findings at production gate; no tenant isolation test failures. |
| NFR-06 | Accessibility | Target WCAG 2.2 AA for core flows; keyboard, focus, labels, contrast and error announcements tested. |
| NFR-07 | Privacy | Data inventory, retention, deletion workflow and signed processor agreements before real data. |
| NFR-08 | Audit | All approval, rate publication, role change and high-risk action transitions attributable; no raw sensitive content in operational logs. |
| NFR-09 | Accuracy | Classification macro F1 ≥0.95 and critical field exact match ≥0.98 on supported held-out corpus; abstention included in denominator; report coverage. |
| NFR-10 | Reliability | No duplicate financial quote revisions from retries of same request; no unapproved external sends in tested scenarios. |
| NFR-11 | Maintainability | CI required, typed contracts, versioned migrations; ≥80% line coverage target for critical service modules plus branch/case coverage on policy/pricing. |
| NFR-12 | Cost | Per-tenant budgets and provider timeouts; no unbounded retries; cost per completed workflow monitored. |
| NFR-13 | Portability | Reproducible container builds; documented provider adapters; tenant export in common formats. |
| NFR-14 | Observability | Correlation IDs and latency/error/queue metrics for each core flow; alert test during pilot readiness. |

## Measurement rules
Use load test scripts on a production-like staging environment; no external provider load without permission. A failed/timeout result must not be excluded from reliability figures. Report p50/p95, count, workload, cold/warm state, model and deployment versions. Availability SLO is an internal target, not contractual SLA. Missing data yields 'not measured', not pass.
