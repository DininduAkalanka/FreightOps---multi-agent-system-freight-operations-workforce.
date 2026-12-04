# Multi-Agent System Architecture & Orchestration

**Design Paradigm:** Bounded, stateful multi-agent orchestration backed by deterministic PostgreSQL state machines, strict Pydantic schemas, and mandatory Human-in-the-Loop (HITL) control gates.

---

## 1. Architectural Philosophy: Bounded Agents Over Free-Loop Swarms

Unconstrained multi-agent loops (where autonomous agents share open bash/HTTP tools, rewrite database state directly, or compute commercial pricing in token space) fail catastrophically in multi-tenant B2B logistics:
- Prompt injections embedded inside inbound freight emails or vendor PDFs can trigger rogue tool execution.
- LLM floating-point estimation causes costly margin errors in international tariffs and surcharges.
- Broker crashes or duplicate webhook deliveries risk double-charging quotas or emitting duplicate drafts.

**FreightOps AI** solves this by separating **probabilistic extraction** from **deterministic orchestration, pricing, and authorization**:
1. A deterministic **Workflow Orchestrator** (PostgreSQL transactional outbox + Redis broker + lease-fenced Celery workers) owns every state transition, retry, and lease.
2. **Specialist Bounded Agents** run narrowly scoped tasks (`classification`, `RFQ extraction`, `document parsing`, `discrepancy detection`, `factual drafting`) with **zero arbitrary external tools**.
3. A deterministic **Verification & Policy Gate** validates every agent output before any state mutation or human review surface is populated.

---

## 2. End-to-End Multi-Agent Sequence Flow

```mermaid
sequenceDiagram
    autonumber
    actor Op as Operations Coordinator / Shipper
    participant Mail as Inbound Webhook / Upload
    participant API as FastAPI Policy Gateway
    participant Orch as Workflow Orchestrator (Outbox + Worker)
    participant PG as PostgreSQL 16 (FORCE RLS)
    participant InqAgent as Inquiry & Doc Agents
    participant Verifier as Deterministic Verifier
    participant Engine as Decimal Pricing Engine
    actor Rev as Distinct Reviewer (MFA)

    Mail->>API: POST signed webhook / upload attachment
    API->>API: Validate HMAC, replay window, MIME, EICAR, PDF encryption, XSS scrub
    API->>PG: Persist clean payload + transactional outbox event (Atomic Commit)
    Orch->>PG: Claim lease via CAS fencing_token & set app.current_tenant_id
    Orch->>InqAgent: Dispatch sanitized plain text inside untrusted delimiters
    InqAgent-->>Verifier: Typed JSON proposal + char-offset source spans
    Verifier->>Verifier: Verify exact substring offsets, units & Pydantic extra="forbid"
    alt Ambiguous, Missing Field, or Mismatch
        Verifier->>PG: Leave unresolved fields NULL + open Review Exception
    else Validated Extraction
        Verifier->>PG: Persist immutable InquiryRevision / DocumentExtraction + FieldEvidence
    end
    Op->>API: Review split-source highlights, correct/confirm revision
    Op->>Engine: Request deterministic quote against published RateVersion
    Engine-->>PG: Compute ROUND_HALF_UP Decimal lines + SHA-256 payload_hash
    Op->>API: Submit quote revision for approval
    Rev->>API: Approve/Reject (MFA + distinct actor + exact payload_hash)
    API->>PG: Record Approval + immutable AuditEvent
    API-->>Op: Authorized Manual Export Bundle (POST /send disabled)
```

---

## 3. Agent Inventory, Permissions & Escalation Contracts

| Agent / Engine | Layer | Owned Task | Allowed Tools / Context | Abstention & Escalation Policy |
|---|---|---|---|---|
| **Workflow Orchestrator** | Control Plane (`workers/`, `workflows/`) | Consumes outbox events, claims atomic `fencing_token` leases, manages exponential backoff (`max_attempts=3`), routes DLQ replays. | PostgreSQL authoritative job & outbox state (`freightops_app` RLS). | Exhausted or poisoned tasks move to `dead_letter` queue for operator inspection; broker payloads treated as untrusted IDs. |
| **Inquiry Extraction Agent** | Extraction (`inquiries/`) | Classifies inbound freight mail (`air_rfq`, `ocean_rfq`, `unknown`, etc.) and extracts route, cargo weight/volume, service level, and source spans. | **Zero tools;** strict structured output via `ModelGatewayPort`. | Returns `null` for missing values; rejects unknown fields or invalid char offsets (`1` bounded repair max). |
| **Document Verification Agent** | Document AI (`documents/`) | Extracts fields from quarantined Commercial Invoices, Packing Lists, B/Ls, and AWBs; matches shipments conservatively. | Scoped read of verified clean object only; zero network egress. | Marks multi-shipment ambiguity or uncorroborated routes as `review_required`; never overwrites original files. |
| **Exception Triage Agent** | Semantic QA (`exceptions/`, `documents/extraction.py`) | Compares semantically equivalent cargo fields across attached documents and emails. | Read-only tenant-scoped document snapshots. | Keeps `gross_weight` and `net_weight` strictly distinct; raises audited `Exception` items preserving full resolution/reopen history. |
| **Quotation & Rate Engine** | Financial (`rates/`, `quotations/`) | Matches confirmed inquiries to distinct-reviewer published tariffs and computes charges. | Read-only approved `rate_versions` + pure Python `Decimal` calculator. | Blocks firm quote generation with `422` reason codes if required cargo volume, valid rate, or FX rule is missing. |
| **Customer Draft Generator** | Comms (`quotations/service.py`) | Formats factual quotation summaries or missing-input clarification requests strictly from persisted snapshots. | **Zero external write/send tools.** | Cannot fabricate rates, ETAs, or carrier confirmations; outbound send endpoint returns `403 FEATURE_DISABLED_IN_P0`. |
| **Deterministic Verifier & Policy Gate** | Trust Boundary (`inquiries/verifier.py`, `approvals/`) | Enforces char-span evidence checks, CSV formula guards, `payload_hash` pinning, distinct MFA reviewer checks, and expiry validation. | Pure deterministic validation & DB state gates. | Fails closed (`403` / `409` / `422`) on self-approval, payload tampering, expired tariff, or revoked reviewer membership. |

---

## 4. Failure Modes & Graceful Degradation

| Failure Mode | Built-In Mitigation |
|---|---|
| **Prompt Injection in Email / PDF** | Delimited untrusted input (`P-INQ-001`), zero raw tools, exact substring verification against sanitized source, HTML script/pixel stripping. |
| **Model Provider Outage or Timeout** | Worker retries transiently with jittered backoff; `AI_KILL_SWITCH_ENABLED=true` bypasses model calls cleanly while preserving full manual RFQ, rate, quoting, approval, and export workflows. |
| **Runaway Tenant AI Usage** | Atomic deduplicated metering (`(tenant_id, metric, source_event_id)`) returns `429 AI_QUOTA_EXCEEDED` before model spend while leaving manual workflows unobstructed. |
| **Worker Crash Mid-Execution** | Transactional outbox replays missed publishes; lease `fencing_token` CAS prevents split-brain double execution; `Idempotency-Key` guards duplicate mutations. |
| **Concurrent Human / Worker Edits** | `If-Match` / `expected_version` optimistic concurrency rejects stale edits (`409`); recalculating a quote supersedes pending approvals cleanly. |
