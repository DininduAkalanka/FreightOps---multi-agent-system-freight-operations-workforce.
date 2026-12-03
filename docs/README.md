# FreightOps AI | Engineering documentation kit

**Version 0.1.0 · 3 December 2026 · Proposed design baseline**

A project-specific, Markdown-first engineering repository for building a secure, AI-assisted freight operations SaaS. This is an implementation and review kit, not source code, certification, legal advice, or proof of production readiness. All test cases are planned; no customer interviews, real integrations, deployments or tests were executed. Review the design with a freight domain expert, security/privacy lead and founder before real data or commercial launch.

## Start here
1. Read [project charter](00-governance/charter.md), [PRD](01-product/prd.md), [SRS](02-requirements/srs.md) and [architecture](03-architecture/sad.md).
2. Review [pricing rules](03-architecture/pricing-engine.md), [agent specification](04-ai/agent-specification.md), [security](05-security/security-architecture.md) and [test catalog](06-quality/test-cases.md).
3. Copy the kit to your repository `docs/` folder, preserve paths, and copy [AGENTS.md](AGENTS.md) to the repository root. Give your coding agent the [implementation plan](10-agent-handoff/implementation-plan.md).
4. Resolve [open decisions](10-agent-handoff/open-questions-and-assumptions.md), then implement the synthetic vertical slice before real data. Follow [release gates](07-delivery/release-management.md).

## Scope decision
P0 = smart inbox, evidence-backed RFQ/document extraction, approved rate sheet, deterministic price, distinct human approval, manual export, tenant isolation and audit. P1 = approved native mail, sending, tracking, SOP retrieval. P2 = finance reconciliation, ERP and ML. No payment, customs filing, live carrier booking or autonomous external writes in MVP. Deferred features remain disabled. All decisions are provisional until human approval.

## Document index

### 00 — Governance & standards

| Document | Accountable role |
|---|---|
| [Project charter and delivery mandate](00-governance/charter.md) | Founder / product lead |
| [Documentation governance and RACI](00-governance/document-control.md) | CTO |
| [Standards applicability and source register](00-governance/standards-and-references.md) | CTO / security owner |

### 01 — Product & business

| Document | Accountable role |
|---|---|
| [Product requirements document (PRD)](01-product/prd.md) | Product lead |
| [Freight domain model and business workflows](01-product/domain-workflows.md) | Domain advisor / product lead |
| [Customer discovery and market validation plan](01-product/discovery-and-market-validation.md) | Founder / sales lead |
| [Commercial model, unit economics and launch](01-product/commercial-model.md) | Founder / finance lead |

### 02 — Requirements & UX

| Document | Accountable role |
|---|---|
| [Software requirements specification (SRS)](02-requirements/srs.md) | CTO / product lead |
| [Non-functional requirements and quality attributes](02-requirements/nonfunctional-requirements.md) | CTO / SRE lead |
| [User stories, epics and acceptance criteria](02-requirements/user-stories-and-backlog.md) | Product lead |
| [Use cases, UX and accessibility specification](02-requirements/use-cases-and-ux.md) | Product designer / product lead |

### 03 — Architecture & technical design

| Document | Accountable role |
|---|---|
| [Software architecture description (SAD)](03-architecture/sad.md) | CTO |
| [Logical data model and database design](03-architecture/data-design.md) | Backend lead |
| [REST API contract and error conventions](03-architecture/api-contract.md) | Backend lead |
| [Deterministic pricing engine specification](03-architecture/pricing-engine.md) | Domain advisor / backend lead |
| [Integration architecture and provider contracts](03-architecture/integrations.md) | Integration lead |
| [Architecture decision record register](03-architecture/architecture-decisions.md) | CTO |

### 04 — AI engineering

| Document | Accountable role |
|---|---|
| [Agent inventory and tool permission contracts](04-ai/agent-specification.md) | AI lead / security owner |
| [Workflow state machines and execution semantics](04-ai/workflow-orchestration.md) | Backend / AI lead |
| [Prompt library, model selection and change control](04-ai/prompt-and-model-governance.md) | AI lead |
| [Document AI, OCR and retrieval design](04-ai/document-ai-and-rag.md) | AI lead |
| [AI evaluation, red-team and monitoring plan](04-ai/evaluation-plan.md) | AI lead / independent QA |

### 05 — Security & privacy

| Document | Accountable role |
|---|---|
| [Application security and access control specification](05-security/security-architecture.md) | Security owner |
| [Threat model and security risk register](05-security/threat-model.md) | Security owner |
| [Agentic AI safety, red-team and action policy](05-security/ai-security.md) | AI security owner |
| [Privacy, data governance and retention plan](05-security/privacy-and-data-governance.md) | Privacy owner / counsel |
| [Secure SDLC and assurance plan](05-security/secure-development-and-compliance.md) | Security owner / CTO |

### 06 — Quality assurance

| Document | Accountable role |
|---|---|
| [Software test strategy and quality plan](06-quality/test-strategy.md) | QA lead |
| [System, integration, security and acceptance test catalog](06-quality/test-cases.md) | QA lead |
| [Requirements traceability matrix (RTM)](06-quality/traceability.md) | QA lead / product lead |
| [User acceptance testing and pilot sign-off](06-quality/uat-and-pilot-acceptance.md) | Pilot manager / customer representative |

### 07 — Engineering delivery

| Document | Accountable role |
|---|---|
| [Engineering standards, repository and contribution guide](07-delivery/engineering-handbook.md) | CTO |
| [Implementation roadmap and work breakdown](07-delivery/roadmap-and-work-breakdown.md) | CTO / product lead |
| [CI/CD, release and change management](07-delivery/release-management.md) | Platform lead / CTO |
| [Project, commercial and operational risk register](07-delivery/risk-register.md) | Founder / CTO |

### 08 — Cloud & operations

| Document | Accountable role |
|---|---|
| [Cloud infrastructure and deployment specification](08-operations/cloud-deployment.md) | Platform lead |
| [Service reliability, SLOs and operational monitoring](08-operations/sre-and-observability.md) | SRE lead |
| [Incident response and AI safety runbook](08-operations/incident-response.md) | Incident commander / security owner |
| [Backup, recovery and business continuity plan](08-operations/backup-and-disaster-recovery.md) | SRE lead |
| [Customer support, maintenance and runbook index](08-operations/support-and-maintenance.md) | Support lead |

### 09 — Customer & commercial readiness

| Document | Accountable role |
|---|---|
| [Customer onboarding, training and user guide](09-customer/onboarding-and-user-guide.md) | Pilot manager |
| [Pilot agreement, data processing and service terms checklist](09-customer/pilot-agreement-checklist.md) | Founder / legal counsel |
| [Synthetic demonstration and training scenarios](09-customer/demo-and-training-scenarios.md) | Product lead / QA |

### 10 — Coding agent handoff

| Document | Accountable role |
|---|---|
| [Coding agent implementation plan and acceptance checklist](10-agent-handoff/implementation-plan.md) | CTO |
| [Assumptions, open decisions and founder review queue](10-agent-handoff/open-questions-and-assumptions.md) | Founder / CTO |
| [Implementation evidence and review templates](10-agent-handoff/evidence-templates.md) | QA / CTO |

### Repository agent instructions

[AGENTS.md](AGENTS.md) — mandatory safety, scope and milestone instructions.

## Document conventions
FR = functional requirement; NFR = quality requirement; BR = business rule; SEC = security control; TC = test case; ADR = architecture decision; P0/P1/P2 = product phase. Mermaid diagrams render in supported Markdown viewers (e.g. GitHub); raw syntax remains editable. All paths relative to this kit. Public sources and standards are listed in [standards register](00-governance/standards-and-references.md).
