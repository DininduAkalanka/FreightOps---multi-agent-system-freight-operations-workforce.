# Privacy, data governance and retention plan

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Privacy owner / counsel |
| Status | Proposed baseline — review required |

## Roles and legal review
FreightOps is expected to act as processor for tenant business data and potentially controller for account/billing/security data; actual roles depend on contract and processing. Sri Lanka DPA states key PDPA provisions (sections 2, 3, Parts I and III) are scheduled for 2027-01-01. Confirm current applicable law, cross-border transfer mechanisms, data subject rights, incident deadlines and jurisdiction before real pilot. This is an engineering plan, not legal advice or compliance certification.

| Data class | Examples | Access / purpose | Proposed pilot retention (subject to agreement) |
|---|---|---|---|
| Confidential business | email, rates, invoices, shipment docs | tenant authorized operations; approved processors only | 180 days raw source, 365 days structured records |
| Personal data | contacts, recipients, user identity | necessary operations/auth only | business record schedule; account lifecycle |
| Sensitive secrets | OAuth token, API key | integration identity only | until revocation, then remove promptly |
| Security audit | actor ID, action, resource, time | restricted security/admin | 365 days, minimized content |
| Operational telemetry | latency, error codes, token counts | SRE/AI monitoring | 30 days detailed, aggregated longer if approved |
| Backups | encrypted snapshots and object versions | recovery role only | 35 days rolling, subject to holds |

Defaults are proposals, not legal retention mandates; tenant contract may differ. Freight records may have statutory retention needs. No indiscriminate deletion on contract termination if legal hold applies. Inventory records source, fields, purpose, lawful basis (counsel), processors, region, retention, access and owner. Never use tenant content for shared model training without separate explicit authorization.

## Data subject / tenant request workflow
Authenticate requester and scope; ticket with deadline and legal basis; collect tenant-scoped records and redact unrelated data; counsel checks exceptions/holds; provide encrypted expiring export or approved correction/deletion; delete object, derived text, embeddings, caches, provider copies where supported; record tombstone and completion evidence. Backups expire naturally under approved schedule; restore re-applies deletion ledger before availability. Document limitations and communicate them. Test with synthetic data.

## Subprocessor and transfer review
Before provider use: contract/DPA, processing location and support access, retention, training policy, security controls, incident notice, deletion/export, transfer basis, availability and exit plan. Record approved provider/model/region; prohibit silent provider fallback. List subprocessors in customer documentation and maintain change notification process.

## DPIA / assessment starter
Describe data flows, purpose/necessity, categories/volume, affected individuals, foreseeable risks (misrouting, cross-tenant exposure, inference, inaccurate record), mitigations, residual risk, consultation, legal review and approval. Actual DPIA pending. No production data before G2 approval. Reference: https://www.dpa.gov.lk/Background and https://www.dpa.gov.lk/guidelines.
