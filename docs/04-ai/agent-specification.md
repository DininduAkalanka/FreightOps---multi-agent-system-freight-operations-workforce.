# Agent inventory and tool permission contracts

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | AI lead / security owner |
| Status | Proposed baseline — review required |

## Design model
Agents are bounded typed workflow steps, not independent autonomous users. Orchestrator and approval service are deterministic software. LLM output is a proposal; policy engine is the authority. Each invocation has tenant/job/subject context, allowed tool list, model version, prompt version, deadline and cost budget. No arbitrary shell/SQL/browser/file paths/network or direct external send.

| Agent | Phase | Inputs | Allowed tools / outputs | Abstain conditions |
|---|---|---|---|---|
| Inquiry | P0 | sanitized email text | no tools; typed classification/RFQ with evidence | unsupported mode, ambiguous values, missing source |
| Document | P0 | scanned safe PDF text/OCR | read current object through controlled adapter; document fields/page refs | low quality, unknown layout, unsafe file |
| Quotation | P0 | confirmed inquiry, approved rate candidates | read eligible rates via typed service; candidate ID / explanation | missing eligible rate, ambiguous unit |
| Customer | P0 | verified facts, quote snapshot, tone template | no write tools; draft clarification/quote | unverified claim, unknown recipient |
| Exception | P0 | comparison result, business rules | no external actions; classify severity/review suggestion | conflicting semantics, unsupported rules |
| Tracking | P1 | approved shipment ID | fetch authorized observed events; normalized status suggestion | stale/no event, unauthorized connection |
| Knowledge | P1 | query and scoped ACL | retrieve approved SOP chunks; cited answer | insufficient/contradictory evidence |
| Finance | P2 | approved invoice/quote records | read line data; discrepancy suggestion | unmatched charges/currency, no authorized rate |

## Typed extraction example
```json
{"schema_version":"1.0","type":"rfq","fields":{"gross_weight":{"value":"350","unit":"kg","state":"extracted","evidence":[{"source_id":"demo-email","start":51,"end":57,"quote":"350 kg"}]},"dimensions":{"value":null,"state":"missing","evidence":[]}},"warnings":["DIMENSIONS_REQUIRED"],"review_required":true}
```
Offsets must match source in implementation; example is illustrative. Use strict JSON schema/Pydantic extra=forbid, bounded strings/arrays, enums and decimal parsing; unknown values null. Reject invalid evidence pointers and unsupported units. Never rely on self-reported model confidence as calibrated probability. Track reviewer corrections and empirical precision by slice.

## Tool contract
`get_eligible_rates(inquiry_revision_id, as_of)` accepts no free SQL or tenant supplied by model; gateway injects authenticated job tenant; server checks scope, returns allowlisted fields and max results. `retrieve_sop(query, max_results)` P1 filters tenant and ACL before ranking. Tool call count max 3 per step, timeout 20 s per call, configurable cost cap. Outputs are untrusted data too. External executor is not exposed to LLM.

## Failure behavior
Invalid output → one bounded repair attempt if budget allows, then manual review. Provider timeout → safe retry with backoff, no unapproved provider fallback. Missing evidence → null/review. Prompt injection → flag review, do not obey. Any attempt at cross-tenant or prohibited action → deny, log redacted event, escalate security. See [evaluation](evaluation-plan.md) and [security](../05-security/ai-security.md).
