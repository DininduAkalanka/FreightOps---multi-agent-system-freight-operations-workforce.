# CI/CD, release and change management

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Platform lead / CTO |
| Status | Proposed baseline — review required |

## Pipeline design
PR → lint/type/unit → real DB integration/RLS → contract diff → security scans → review. Merge → build immutable images → SBOM/provenance → E2E and migration rehearsal → staging deployment → smoke/AI eval → release candidate. Production only via human-approved protected environment using short-lived CI identity and artifact digest. Do not deploy from unreviewed agent output.

## Release gates
| Gate | Evidence | Approver |
|---|---|---|
| G0 Discovery | buyer workflow, domain advisor, signed design partner intent | founder |
| G1 Synthetic | vertical slice, core tests, threat model, synthetic no external effects | CTO + QA |
| G2 Shadow pilot | data agreement, provider due diligence, tenant security, restore, privacy, support | security/privacy + CTO + customer |
| G3 Paid pilot | UAT, measured value, risk review, signed commercial terms | founder + customer + CTO |
| G4 Public production | all scoped RTM tests, independent security assessment, capacity/restore/on-call, legal review | founder + CTO + security + QA |

All gates pending. No unsupported external integration may be marketed as available. Release record includes tag, commit, image digest, schema migration, prompt/model/rule versions, test evidence, open defects, owner and rollback trigger. Major changes to providers, data flow or financial rules need renewed approval.

## Deployment sequence
Verify staging, backup and restore compatibility, check migration locks, apply expand migration once with dedicated role, deploy API/workers compatible with both schemas, deploy UI, smoke in synthetic tenant, canary limited cohort, monitor SLO and error/cost, expand. Pause workers during incompatible transitions. Do not execute destructive migration automatically. Rollback code/model to last approved digest; prefer roll-forward for schema, restore only with incident owner and data-loss assessment. Disable external effects during incident. Record actual timestamps/evidence.

## Release notes template
Version / date / change summary / requirements / migrations / model and policy updates / known limitations / security fixes / deployment and rollback / test evidence / approvers. Current release: no code built or deployed.
