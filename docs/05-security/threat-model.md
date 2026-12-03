# Threat model and security risk register

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Security owner |
| Status | Proposed baseline — review required |

## Assets and trust boundaries
Assets: customer communications, identities, rates, financial drafts, shipping documents, credentials, prompts, audit, backups. Boundaries: public browser/API; external email webhook; untrusted attachments/parser; tenant data/DB; worker queue; external model/OCR; future carrier/mail providers; operator control plane. Treat all external content and queue payloads as untrusted. Threat model uses STRIDE-inspired categories and AI-specific misuse.

| Threat | Category | Scenario | Control | Residual / owner |
|---|---|---|---|---|
| T-01 | Spoofing | Forged inbound webhook routes to victim tenant | signature + account/alias binding + replay check | Medium / integration |
| T-02 | Elevation/disclosure | IDOR, RLS bypass, pooled context leak | SEC-02, composite FK, negative tests | High until verified / backend |
| T-03 | Tampering | Quote altered after approval | SEC-08, immutable hash/current version | Medium / pricing |
| T-04 | Repudiation | Actor denies rate publication | SEC-09, identity, version and audit | Medium / security |
| T-05 | Disclosure | Model gets another tenant's docs or unnecessary PII | scoped gateway, DPA, minimal input | High until provider review / privacy |
| T-06 | DoS | Oversized file, decompression bomb, queue flood | SEC-06/12, backpressure, resource cap | Medium / platform |
| T-07 | Elevation | Email/PDF prompt injection asks to exfiltrate or send | SEC-10, no external write tool, evidence checks | High until red-team / AI |
| T-08 | Tampering | Untrusted CSV formula or malformed rate | sanitize export, strict validation, approval | Medium / pricing |
| T-09 | Disclosure | Signed URL or token leaked in logs | short TTL, redaction, secrets manager | Medium / security |
| T-10 | Tampering | Duplicate job creates multiple effects | idempotency, outbox, state CAS | Medium / backend |
| T-11 | Supply chain | Compromised dependency/build image | SEC-11, pinned versions, provenance | Medium / platform |
| T-12 | DoS/cost | Runaway model calls | per-tenant budgets, circuit breakers | Medium / AI |
| T-13 | Tampering | Tracking provider returns stale/forged data | approved adapter, source/as-of, no invented status | Medium P1 / integration |
| T-14 | Disclosure | Support/admin misuses privileged access | JIT, customer consent, audit, independent review | High until controls / security |
| T-15 | Recovery | Backup unusable or deletion resurrected | restore drill, tombstone reapply, object reconciliation | Medium / SRE |

## Risk evaluation and review
Likelihood and impact rated 1–5 by accountable owner during threat workshop; score L×I. Treat impact 5 or high exploitable issues as release blockers regardless of score. Current residual ratings are qualitative assumptions because controls do not exist yet. For every risk record test evidence, residual decision, owner, review date. Update on new adapter, data class, model or external effect. Do not accept safety/privacy-critical risk merely to meet a deadline.

## Abuse cases to exercise
Attempt cross-tenant access through API, queue replay, exports, signed URL and retrieval; forge provider events; modify approved draft; embed malicious instructions; revoke reviewer before action; exhaust quota; restore deleted records. Run only in owned or expressly authorized synthetic staging systems. See [test cases](../06-quality/test-cases.md).
