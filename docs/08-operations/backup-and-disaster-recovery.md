# Backup, recovery and business continuity plan

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | SRE lead |
| Status | Proposed baseline — review required |

## Recovery objectives
Pilot proposal RPO ≤1 hour and RTO ≤4 hours for core DB and document linkage. Redis is recoverable from durable DB/outbox. Do not promise until measured. Backup scope: database PITR/snapshots, object versions, encrypted configuration references, audit retention and IaC; exclude plaintext secrets from backup exports. Use separate backup access and monitor age/failures.

## Backup design
Enable RDS PITR and encrypted snapshots (proposed 35-day retention, contract/hold dependent). Object versioning and approved lifecycle; protect against accidental deletion; track object hashes and source references in DB. Consider cross-account immutable backup where approved; cross-region replication only after data-transfer approval. Maintain deletion ledger independently so restore does not resurrect deleted data. Document provider-specific restore procedures and tested credentials.

## Restore runbook
1. Incident owner approves recovery point and isolation; pause writers/external effects. Record last known good transaction/time and expected data loss.
2. Restore DB to isolated environment with restricted credentials; restore object versions referenced at recovery point. Reapply deletion tombstones/holds before access.
3. Run schema consistency, tenant RLS, counts, orphan references and hash checks; reconcile outbox/job state. Freeze unknown external effects and compare provider records before replay.
4. Validate synthetic RFQ, rate, approval and read-only customer sample only if authorized. Measure actual RPO/RTO from timestamps; report exceptions.
5. Approve traffic switch, update secrets/connection references, monitor; never overwrite surviving production without explicit approval and rollback plan.

## Continuity
During AI/provider outage, staff may use manual inbox and pricing processes with approved exports. During core outage, customer falls back to existing ERP/mail workflow; communicate status via approved channel. Keep operational contacts and recovery docs accessible independently. Test restore before pilot and at least quarterly thereafter; record scenario, scope, timestamps, results, gaps and owner. No restore test executed yet.
