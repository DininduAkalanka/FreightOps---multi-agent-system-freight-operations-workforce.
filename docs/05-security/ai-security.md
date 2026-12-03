# Agentic AI safety, red-team and action policy

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | AI security owner |
| Status | Proposed baseline — review required |

## Trust model
The model is not an identity provider, policy engine or financial authority. Email, OCR, retrieved text, tool output and model output are data, not instructions. Never expose general shell, SQL, browser, credential or outbound network tools. A tool gateway checks tenant, purpose, role, resource, schema, quota and allowlist independently of the model. Deny by default; no prompt-based bypass.

| Action class | P0 policy | Future policy |
|---|---|---|
| Read current authorized evidence | Allowed via scoped service | Same |
| Classify/extract/draft | Allowed, review required | Selective automation after evidence |
| Read approved rates | Allowed via typed service | Same |
| Publish rates, confirm critical fields | Human only | Human only |
| Export approved quotation | Human-initiated, current valid revision | Same |
| External send | Disabled | Exact approval + gated executor |
| Booking/customs/payment | Prohibited | Separate product/legal approval; not planned automation |
| Change roles, secrets, retention | Admin workflow only | Never model tool |

## Controls against injection and leakage
Delimit untrusted input, minimize data, validate outputs, no arbitrary remote URL fetch, scrub raw HTML, allowlist connectors, enforce ACL before retrieval, verify evidence and deny tool call parameters that do not match current object. Do not reveal system prompt, credentials, hidden tenant records or internal tool outputs. Rate-limit and flag suspicious activity; avoid retaining raw attack content in operational logs. No reliance on second model as independent security guarantee.

## Approval binding
Canonical JSON payload, action type, tenant, revision, recipient and attachment hashes where relevant, expiry, policy version, approver ID and decision. Server computes hash; client/model cannot supply trusted hash. Check membership and separation of duties at decision and action time, recheck current revision, revoke stale approvals. Approval cannot be reused for a different action.

## Emergency controls
Global and tenant-specific flags disable model calls, external effects and ingestion independently. Preserve manual operations where safe. Security owner can suspend affected connector and revoke token. Do not automatically resume after incident; owner reviews evidence, fixes, regression and approval. Drill prompt injection, data leak, runaway cost and unknown effect. Record model/prompt version and policy result for investigation without chain-of-thought.
