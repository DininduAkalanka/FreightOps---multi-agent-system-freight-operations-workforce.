# User acceptance testing and pilot sign-off

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Pilot manager / customer representative |
| Status | Proposed baseline — review required |

## Preconditions
Signed pilot agreement and privacy review; approved synthetic demo, staging security tests, named customer contacts, permissioned forwarding address, approved rate data and fallback manual process. Shadow mode first. No production activation from this document alone.

| UAT | Task | Acceptance |
|---|---|---|
| UAT-01 | Review RFQ with missing dimensions | Correct values and source; clarification draft; no price guessed |
| UAT-02 | Import approved customer rate sheet | Errors visible; domain reviewer verifies basis/currency/expiry |
| UAT-03 | Calculate and approve synthetic quote | Reproduces golden fixture and customer-approved cases; no self approval |
| UAT-04 | Compare invoice and packing list | Mismatch visible, source retained, correction audited |
| UAT-05 | Manage manual shipment and exceptions | Owner and history visible; no external booking |
| UAT-06 | Handle provider outage and cap | Manual workflow available, review queue and alert visible |
| UAT-07 | Tenant privacy and export | Only own records, revocation effective, deletion request logged |
| UAT-08 | Measure workflow benefit | Baseline and pilot matched samples, human review time included |

## Pilot operating rules
Week 1 shadow mode, employee uses original process; compare outputs. Enable approved draft export only after safety gate. Weekly check-in, user feedback, correction log and measured handling time. Stop for any unauthorized effect, suspected cross-tenant access, critical pricing error or unsafe data transfer. Notify customer per agreement and investigate. Pilot may be extended or ended; no automatic conversion without agreement.

## Acceptance record (unexecuted)
Customer/legal entity: pending. Tenant: pending. Build/model/rules: pending. UAT results: not run. Baseline/sample counts: pending. Security/privacy/restore evidence: pending. Open defects/accepted residual risks: pending. Outcome: Not approved. Sign-off: customer operations owner, founder, CTO, QA and security/privacy owner. Date and evidence links required. See [release gates](../07-delivery/release-management.md).
