# Application security and access control specification

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Security owner |
| Status | Proposed baseline — review required |

## Control objectives
Protect tenant confidentiality and integrity, prevent unauthorized actions, detect abuse and recover safely. Target applicable OWASP ASVS 5.0 Level 2 controls; map individually before production. Use NIST SSDF practices. No compliance claim until verified.

| ID | Mandatory control | Evidence required |
|---|---|---|
| SEC-01 | OIDC issuer/audience/signature/expiry verification, secure sessions, MFA for privileged roles | auth negative tests, provider config review |
| SEC-02 | Default deny authorization on every route, job, object and retrieval; tenant RLS + composite FKs | two-tenant tests, SQL policy review |
| SEC-03 | Least privilege runtime identities; separate migration, backup and break-glass credentials | IAM review, access log |
| SEC-04 | Private storage, encrypted transit/at rest, signed object access and key rotation plan | infra tests, storage access tests |
| SEC-05 | Webhook signature/replay checks, input validation, CSRF, XSS and SSRF defenses | integration and adversarial tests |
| SEC-06 | Quarantine, actual MIME and size validation, malware scan, isolated parser with no egress | unsafe file tests, sandbox configuration |
| SEC-07 | Secrets manager, no secrets in repo/client/log, rotation/revocation process | secret scan, rotation drill |
| SEC-08 | Immutable approvals with exact payload hash, expiry and separation of duties | modified payload and revoked reviewer tests |
| SEC-09 | Append-only audit, redaction, restricted access, integrity monitoring and retention | audit completeness tests, log review |
| SEC-10 | Model tools allowlisted and scoped, no raw tools or prohibited external writes | policy enforcement and injection tests |
| SEC-11 | Dependency lockfiles, SBOM, SAST/SCA/container/IaC scans, signed artifacts where supported | CI evidence and vulnerability register |
| SEC-12 | Rate limits, quotas, bounded retries and provider timeout; abuse alerts | load tests, budget limit test |
| SEC-13 | Backup/restore, incident response, emergency kill switches | restore and tabletop evidence |
| SEC-14 | Approved subprocessors, tenant retention, data export/deletion and incident notification workflow | privacy review and deletion test |

## Permission matrix (server-side; roles can be combined explicitly)
| Action | Tenant admin | Coordinator | Pricing officer | Reviewer | Manager | Support |
|---|---|---|---|---|---|---|
| Manage members/alias | Yes | No | No | No | No | No |
| Read assigned/allowed business records | If separately granted | Yes | Scoped | Scoped | Scoped | No |
| Edit inquiry / shipment | If granted | Yes | No | No | No | No |
| Import rate draft | No unless granted | No | Yes | No | No | No |
| Publish rate / approve quote | No unless granted | No | No by default | Yes, not own work | No unless granted | No |
| Create quote | If granted | Yes | Yes | No | No | No |
| Export approved draft | If granted | Yes | Yes | Scoped | Scoped | No |
| Audit / metrics | Tenant admin | Own activity | Scoped | Scoped | Yes | No |
| Request tenant export/deletion | Yes, reauth | No | No | No | No | No |

Support access is disabled by default; time-limited ticket-bound break-glass only after customer authorization and independent approval. Global service operator has no routine tenant business access. Prevent last active tenant admin removal without transfer; role changes audited; recheck role and membership on privileged actions.

## Secure web baseline
TLS, HSTS after validation, secure HttpOnly SameSite cookies, bounded session lifetimes, CSRF token/origin check, CSP, escaped rendering, no raw email HTML, no remote tracking pixels, restrictive CORS, upload scanning, rate limiting per tenant/IP/account. Do not store refresh tokens in browser storage. Reauthenticate role changes, exports and integrations. Disable debug routes and redact errors. Independent penetration test before public launch.
