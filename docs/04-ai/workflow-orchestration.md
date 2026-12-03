# Workflow state machines and execution semantics

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Backend / AI lead |
| Status | Proposed baseline — review required |

## RFQ state machine
```mermaid
stateDiagram-v2
  [*] --> Received
  Received --> Quarantined
  Quarantined --> Extracting: scan pass
  Quarantined --> Blocked: unsafe
  Extracting --> NeedsReview: output ready
  Extracting --> Failed: retry exhausted
  NeedsReview --> Confirmed: operator validates
  Confirmed --> Clarification: missing required data
  Clarification --> NeedsReview: new evidence
  Confirmed --> QuoteDraft: valid approved rate
  QuoteDraft --> PendingApproval
  PendingApproval --> Approved: distinct reviewer
  PendingApproval --> QuoteDraft: rejected or changed
  Approved --> Exported: valid current revision
  Approved --> QuoteDraft: expired or edited
  Failed --> NeedsReview: manual recovery
```

## Workflow transition table
| Stage | Guard | Atomic effect |
|---|---|---|
| receive | valid provider identity/alias, dedupe | persist message and job + outbox |
| quarantine | verified file, scan pass | mark safe, schedule parse |
| extract | active tenant, within budget | store typed proposal + evidence and run version |
| confirm | authorized human, current revision | write confirmed revision, audit |
| calculate | confirmed required fields, valid rates | immutable quote revision + lines |
| submit | current draft and valid rules | pending approval bound to hash |
| approve | different authorized reviewer, current hash | append decision, change state |
| export | approved current revision, not expired | generate deterministic export; audit access |
| P1 send | exact approved payload, feature flag, current authorization | durable effect record then provider call |

## Durable execution
DB transaction writes business state + outbox. Relay publishes event ID, acknowledges only after broker publish, duplicates expected. Worker uses claim/lease with fencing token or version compare-and-swap; locks only short transactions, never across external call. Store stage attempts, next_run_at, correlation id, input hash, output refs. Retry transient reads/AI max 3 attempts (initial + 2 retries), jittered exponential backoff, respect provider Retry-After within budget; validation/permission errors not retried. Failed jobs go to DLQ/review. Replay creates explicit attempt and rechecks current tenant/permission/state; no repeat side effect.

## External effects (P1, disabled)
Persist effect ID and immutable payload hash; use provider idempotency if available. On response loss after send, mark UNKNOWN_EFFECT; do not blindly retry. Reconcile with provider sent records or manual verification before any repeat. Approval includes recipient, body/attachments hash, expiry, tenant, reviewer, policy version and action type. Recheck reviewer membership, approval validity, quotas and feature flag immediately before execution. Distinguish approved, dispatched and confirmed. No distributed exactly-once claim.

## Failure matrix
Provider outage → manual queue; worker crash → lease expiry and replay; scan timeout → remain quarantined; conflicting update → 409 and refresh; quota exhausted → pause AI/manual mode; membership revoked → deny pending privileged action; provider unknown send → freeze effect; duplicate event → return original job. Every transition emits redacted audit event.
