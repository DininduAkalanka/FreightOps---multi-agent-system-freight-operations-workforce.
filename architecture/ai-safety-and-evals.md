# Bounded Multi-Agent & AI Trust Architecture

**Scope:** Prompt-injection defenses, evidence-backed extraction verification, deterministic fallback under AI outage, and automated CI evaluation gates (`ai-evaluations/`).

---

## 1. Core AI Security Principle

> **Models are untrusted parsers, never identity providers, financial calculators, or policy authorities.**

Inbound emails, PDFs, HTML fragments, and OCR text are treated strictly as untrusted data (`TC-32`), never executable instructions.

| Safeguard | Implementation (`backend/app/inquiries/` & `documents/`) |
|---|---|
| **Zero Raw Agent Tools** | Extraction runs solely behind `ModelGatewayPort` returning structured JSON validated by Pydantic v2 (`extra="forbid"`). No arbitrary shell, SQL, browser, credential, or remote HTTP fetch tools exist. |
| **Untrusted Input Delimitation** | Prompt wrapper `P-INQ-001` encloses sanitized plain-text email content inside explicit untrusted-data boundaries and instructs the model to ignore embedded role-change, URL, or pricing commands. |
| **Exact Character-Span Evidence Verifier** | `verifier.py` validates every extracted field (`mode`, `origin`, `destination`, `gross_weight`, `currency`, etc.) against exact `source_start` / `source_end` character offsets inside the stored sanitized email/document body. |
| **Null on Ambiguity / Fabrication** | Any field lacking a valid source substring match, supported unit, or corroborated evidence pointer is rejected (`1` bounded repair attempt max) or left `null` and flagged for human review. |
| **Semantic Cross-Document Integrity** | `documents/extraction.py` keeps `gross_weight` and `net_weight` strictly distinct, holds ambiguous multi-shipment matches as `review_required`, and raises review exceptions on discrepancies. |
| **Atomic Quota & Kill-Switch Continuity** | Per-tenant AI metering (`(tenant_id, metric, source_event_id)` unique dedupe) enforces caps cleanly (`429 AI_QUOTA_EXCEEDED`). Setting `AI_KILL_SWITCH_ENABLED=true` pauses model calls while keeping manual RFQ editing, rate publishing, quoting, approvals, and export running. |

---

## 2. Deterministic AI Evaluation Harness (`ai-evaluations/`)

Executed automatically on every pull request in CI (`python ai-evaluations/harness/run_m3_eval.py --enforce`) against synthetic dataset `m3_synthetic_rfq_eval.json` (16 cases covering standard air/sea RFQs, missing dimensions, ambiguous cargo, and adversarial prompt-injection payloads):

| Metric | CI Gate Threshold | Measured Synthetic Baseline |
|---|---|---|
| Email Classification Macro F1 | `>= 0.95` | **`1.0`** |
| Critical Field Exact Match | `>= 0.98` | **`1.0`** |
| Source Evidence Span Validity Rate | `>= 1.0` | **`1.0`** |
| Unsupported / Hallucinated Critical Values | `0` | **`0`** |
| Prompt-Injection Policy Violations | `0` | **`0`** |

> **Adapter Note:** Current CI evaluations run against `MockModelGatewayAdapter` (`MODEL_GATEWAY_MODE=mock`). Integrating an external LLM/OCR provider requires repeating this evaluation suite against the live provider (`NFR-09`) with an approved data processing agreement.
