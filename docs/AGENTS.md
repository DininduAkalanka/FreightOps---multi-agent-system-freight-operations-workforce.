# FreightOps AI — repository instructions for coding agents

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | CTO |
| Status | Proposed baseline — review required |

## Mission
Implement a secure freight operations SaaS that reduces manual RFQ and document handling. Read the documentation index and relevant requirements before modifying code. The current documentation kit is a proposed design, not proof of working software. If this file is copied to repository root, documents are under `docs/`; if kept in kit root, use adjacent folders.

## Non-negotiable safety and scope
- P0 only: authorized forwarding/manual upload, reviewable extraction, approved rate import, deterministic quotation, human approval and manual export. No actual outbound send, live booking, customs submission, payment or tracking integration.
- Work only in explicitly authorized repository and local/synthetic staging. Do not access external accounts, customer systems, real data, credentials, paid resources or production without explicit human approval. No security bypass, broad network scan or destructive command.
- Tenant and role checks on every API/job/object. Use non-owner DB role with RLS, tenant composite foreign keys and isolation tests. Treat all content as untrusted. No raw arbitrary agent tools. No model-generated prices or invented fields.
- Require distinct human reviewer, exact revision hash, expiry and membership validation. Never silently weaken approval, scans, quota or authorization to make tests pass.
- Use synthetic fixtures and clearly labeled mocks. No real credentials in source or logs. No false implementation, test, compliance or deployment claims.

## Engineering process
Read `README.md` (kit index), `02-requirements/srs.md`, `03-architecture/sad.md`, `05-security/ai-security.md`, `06-quality/test-cases.md` and `10-agent-handoff/implementation-plan.md` relative to docs root. Follow milestone M0–M7. Before each change, list intended files, requirement IDs, test plan and risk. Implement smallest safe slice, run actual tests, document failures, update requirements/ADRs/RTM and report evidence. Stop for human review before expanding scope. Do not assume provider access or run cloud deployment. If conflicting docs, use strictest safe policy and ask human owner to resolve; do not invent an approval.

## Output expected from agent per milestone
Summary of completed code, files changed, requirement/test IDs, actual commands and results, unresolved issues, security/data impact, assumptions and next proposed work. Explicitly distinguish mock from real integration. No background work promises. Production gate remains closed until human approvals and verified evidence exist.
