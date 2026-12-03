# Secure SDLC and assurance plan

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Security owner / CTO |
| Status | Proposed baseline — review required |

## Lifecycle checkpoints
Design: requirement IDs, threat model, data classification, approved ADR, misuse cases. Build: least privilege, peer review, secret scanning, locked dependencies, safe test fixtures. Verify: static analysis, SCA, SBOM, image/IaC scan, unit/integration/E2E, tenant isolation, AI eval, authorized penetration test. Release: signed approval, artifact digest, migration and rollback plan, risk review. Operate: alerts, patching, vulnerability disclosure, incidents, backups and periodic access reviews.

## Control evidence register
| Area | Required artifact | Status |
|---|---|---|
| ASVS target Level 2 | Applicable control-by-control mapping, test evidence and exceptions | Pending |
| SSDF | Repo protection, build provenance, review and vulnerability response evidence | Pending |
| AI RMF | Risk inventory, model evaluations, incident/rollback evidence | Pending |
| Privacy | Data inventory, contracts, DPIA assessment, deletion and transfer review | Pending |
| Operational readiness | Restore, monitoring, incident tabletop, on-call roster | Pending |
| Independent assessment | Authorized penetration test and remediation | Pending |

Do not use ISO, SOC 2 or other certification marks without proper certification. A published policy alone is not evidence of operation.

## Vulnerability management
Track finding severity, affected component/version, exploitability, tenant impact, owner, mitigation and verification. Critical exploitable: triage immediately, contain/disable, no release; high: remediate before production unless independently approved exception that does not compromise isolation or safety; medium/low: time-bound remediation (proposed 30/90 days). Scan each PR and scheduled dependency updates; rotate exposed credentials and investigate use. Maintain software inventory and supported versions. Publish coordinated disclosure contact when launched; no real address invented.

## Access and review
Quarterly privileged access review and immediate offboarding; MFA; no shared identities. Protect default branch, signed/verified commits where feasible, required CI, independent reviewer for security/financial modules. CI uses short-lived OIDC credentials rather than permanent cloud keys. Secret values never in build logs or Terraform state access without protection.
