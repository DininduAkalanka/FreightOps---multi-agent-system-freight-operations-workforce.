# Documentation governance and RACI

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

## Document management
This kit is the initial design baseline, not an as-built system record. Maintain it in Git alongside source. Use stable IDs (FR, NFR, BR, SEC, AI, TC, ADR, RISK); never reuse an ID for a different requirement. Mark superseded material and link its replacement. Owners update documents when code, models, provider terms or policies change. Every production release carries a versioned documentation snapshot.

| Artifact | Responsible | Accountable | Consulted |
|---|---|---|---|
| PRD, scope, pricing | Product lead | Founder | Domain advisor, sales |
| SRS, API, data, ADR | Engineering | CTO | QA, security |
| AI prompts, model evaluations | AI engineer | CTO | Domain advisor, privacy |
| Threat model, privacy, access | Security/privacy owner | Founder | Counsel, CTO |
| Tests and UAT | QA lead | CTO | Pilot customer |
| Deployments and incidents | Platform engineer | CTO | Security, support |
| Commercial terms | Founder | Founder | Legal counsel, finance |

Roles are not assigned to named individuals. Pilot approval requires documented signatures or approved electronic records from accountable owners and customer representative. A code-generation agent cannot approve its own release.

## Review policy
Pull requests touching requirements must update traceability. Security and privacy review on new scopes, external actions, data transfers and AI providers. Review threat model quarterly and at significant changes; runbooks after incidents; SLOs monthly; legal and commercial terms before each pilot/territory.

## Document status vocabulary
Proposed → In review → Approved → Implemented → Verified → Superseded. 'Approved' means a human signed the design; 'Verified' means evidence of an implemented control is linked. This kit is Proposed throughout. Templates remain unexecuted until completed.

## Decision record template
- ID, title, status, date, decision owner and reviewers.
- Context, options, constraints, trade-offs and chosen option.
- Impact on security, cost, migration, tests and rollback.
- Evidence, follow-up owner and review date.
