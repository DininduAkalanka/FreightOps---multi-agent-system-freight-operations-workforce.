# AI Governance, Document AI Security & Human Control

**Scope:** Agentic workflow trust boundaries, Document AI quarantine & semantic verification, Human-in-the-Loop (HITL) decision locks, prompt/model lineage, economic quota caps, and CI evaluation gates (`ai-evaluations/`).

---

## 1. Agentic AI Governance Principle

> **Models are untrusted structured parsers—never identity authorities, policy engines, pricing calculators, or autonomous external writers.**

Every inbound email, PDF, image, CSV row, and model output is treated as untrusted input (`TC-32`). Autonomous agent loops are explicitly replaced by deterministic state machines enforcing strict capability boundaries before, during, and after every model invocation.

```mermaid
flowchart LR
  Input["Untrusted Mail & Docs"] --> DocSec["Document AI Security Gate\n(Quarantine, 20 MB Cap, Magic Bytes,\nEICAR, PDF Encrypt Block, HTML Scrub)"]
  DocSec -->|Clean Only| Agent["Bounded Agent Invocation\n(P-INQ-001 Delimiters, Zero Raw Tools,\nQuota & Kill-Switch Checked)"]
  Agent --> Verifier["Deterministic Verifier\n(Pydantic extra='forbid', Char-Span Match,\n1 Bounded Repair Retry Max)"]
  Verifier --> HITL["Human-in-the-Loop Control\n(Split-Source Review, Distinct MFA Reviewer,\nSHA-256 payload_hash Pinning)"]
  HITL --> Gov["AI Governance Ledger\n(Prompt/Model Lineage, Redacted Audit,\nCI Eval Gates & Cost Metering)"]
```

---

## 2. Document AI Security Pipeline (`inbox/`, `documents/`, `rates/`)

No parser, OCR layer, or AI model can touch unverified files or raw HTML:

| Security Gate | Control Implemented | Rejected Threat |
|---|---|---|
| **Signed Webhook Ingress** | HMAC-SHA256 body verification, timestamp replay window, provider account + alias binding (`0008`). | Spoofed tenant emails, replay attacks (`TC-04`). |
| **Two-Step Quarantine Storage** | `POST /api/v1/documents` -> `POST /api/v1/documents/{id}/complete` stages files in private storage (`LocalQuarantineStorageAdapter` / MinIO) prior to scanning. | Unscanned attachment reads or public bucket exposure (`TC-05`, `TC-33`). |
| **Pre-Parse Malware & MIME Checks** | `20 MB` streaming size cap, magic-byte inspection, EICAR malware signature rejection, and `/Encrypt` PDF detection. | Polyglot/disguised ELF, ZIP, HTML uploads, malware payloads, encrypted PDF bombs. |
| **HTML & Spreadsheet Neutralization** | Strips `<script>`, inline handlers, `javascript:` URLs, SSRF/link-local targets (`169.254.169.254`), and tracking pixels; rejects CSV formula prefixes (`=`, `+`, `-`, `@`). | Stored XSS, SSRF callbacks, CSV spreadsheet formula injection (`TC-11`, `TC-35`). |
| **Conservative Shipment Matching & Semantic Compare** | Links documents to shipments only on corroborated tenant-scoped criteria; separates `gross_weight` vs `net_weight` cleanly. | Silent cross-shipment mislinking or false discrepancy masking (`TC-09`, `TC-10`). |

---

## 3. Human-in-the-Loop (HITL) AI Controls & Authority Boundaries

| Action Class | AI / System Authority | Mandatory Human Control |
|---|---|---|
| **Email Classification & RFQ Extraction** | Proposes structured JSON with character-offset pointers (`null` when uncorroborated). | Coordinator inspects split-source highlights and explicitly confirms or saves corrected immutable `inquiry_revisions` with rationale. Each revision is labeled with its provenance (AI-proposed, human-corrected, manual entry) alongside creator, reason and confirmer. |
| **Tenant SOP & Guidance RAG (`FR-28`, `ENABLE_KNOWLEDGE_RAG`)** | Feature-flagged (`false` by default); ACL-before-ranking `pgvector` + keyword retrieval with verified chunk citations and deterministic abstention on missing, revoked, contradictory, or live-rate queries. | Authoring requires distinct MFA reviewer approval (`SEPARATION_OF_DUTIES_VIOLATION` on self-approval) bound to `doc_version` + `source_sha256`; revoking an SOP immediately deletes all vector chunks. |
| **Ambiguous Docs & Discrepancies** | Flags `review_required` matches and cross-document weight/route mismatches. | Human assigns, resolves with evidence/reason, or reopens exceptions (full `history_json` retained). |
| **Rate Sheets & Financial Quotes** | Pure Python `Decimal` (`ROUND_HALF_UP`) computes totals; LLM never calculates prices. | Pricing officer imports tariff; **distinct** reviewer publishes (`403` self-publish blocked). Quotes require **distinct MFA reviewer** pinned to `payload_hash` & `expires_at`. |
| **Customer Send (`FR-26`, `ENABLE_OUTBOUND_SEND`)** | Feature-flagged (`false` by default -> `403 FEATURE_DISABLED_IN_P0`); gated executor re-checks approval/payload hashes, line totals, active MFA reviewer & expiry before dispatching via mock/SSRF-guarded allowlisted webhook (`UNKNOWN_EFFECT` freezes blind retries). | Requires distinct MFA-approved quote revision & MFA human reconciliation (`confirmed_sent` / `confirmed_not_sent`) if an ambiguous provider timeout occurs. |
| **Booking / Customs / Payments** | **Strictly Prohibited / Disabled.** | Never delegated to AI agents or unapproved connectors. |
| **Invoice Variance Reconciliation (`FR-27`, `ENABLE_INVOICE_RECONCILIATION`)** | **Flag-Gated (`false` default) + Deterministic `Decimal` Math + MFA Ack.** | Read-only quote-vs-invoice audit (`payment_authorized = false` enforced by DB `CHECK`); unmatched charges and currency mismatches abstain and raise exceptions; never authorizes payment. |
| **Roles, Legal Holds & Privacy Erasure** | Never exposed to AI agents. | MFA-verified `tenant_admin` workflow only with last-admin protection and `409 LEGAL_HOLD_ACTIVE` enforcement. |

---

## 4. Runtime AI Governance & Continuous Evaluation

- **Prompt & Model Lineage (`extraction_runs`):** Every extraction run records prompt template ID (`P-INQ-001`), model adapter/version, validation outcome, and correlation `trace_id` without exposing chain-of-thought or secrets.
- **Economic & Token Quota Governance (`usage/`):** Atomic usage reservations keyed by `(tenant_id, metric, source_event_id)` prevent duplicate charges on retries and enforce tenant AI caps cleanly (`429 AI_QUOTA_EXCEEDED`), while manual freight workflows remain fully functional. Reservations are checked one at a time per tenant and saved before the model call, so requests that arrive together cannot pass the cap. A failed call stays counted; its retry is free.
- **Emergency AI Kill Switch (`AI_KILL_SWITCH_ENABLED`):** Setting `ai_kill_switch_enabled=true` immediately halts model calls during provider outages, security incidents, or cost spikes while keeping manual RFQ entry, quoting, approvals, and exports online.
- **Redacted Audit Logging (`audit/`):** Append-only `audit_events` (`UPDATE`/`DELETE` revoked in Postgres) scrub tokens, credentials, and raw attack payloads from operational logs.

### Automated CI Evaluation & Red-Team Harness (`ai-evaluations/`)

Executed automatically on every pull request (`python ai-evaluations/harness/run_m3_eval.py --enforce`) against synthetic corpus `m3_synthetic_rfq_eval.json` (`16` cases including standard RFQs, missing fields, and adversarial prompt-injection payloads):

| Metric | CI Gate Threshold | Measured Synthetic Baseline |
|---|---|---|
| Email Classification Macro F1 | `>= 0.95` | **`1.0`** |
| Critical Field Exact Match | `>= 0.98` | **`1.0`** |
| Source Evidence Span Validity Rate | `>= 1.0` | **`1.0`** |
| Unsupported / Hallucinated Critical Values | `0` | **`0`** |
| Prompt-Injection Policy Violations (`TC-32`) | `0` | **`0`** |

> **Adapter Note:** CI evaluations execute against `MockModelGatewayAdapter` (`MODEL_GATEWAY_MODE=mock`). Enabling a live external LLM/OCR vendor requires repeating this evaluation suite against the real provider (`NFR-09`) under an approved DPA.
