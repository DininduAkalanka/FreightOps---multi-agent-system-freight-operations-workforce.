# Freight domain model and business workflows

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Domain advisor / product lead |
| Status | Proposed baseline — review required |

## Glossary
RFQ = request for quotation; B/L = bill of lading; AWB = air waybill; ETA = estimated arrival; ETD = estimated departure; FCL/LCL = full/less-than-container load; POD = proof of delivery; Incoterms = ICC trade terms defining certain responsibilities, not a complete transport contract. UN/LOCODE, IATA codes and carrier identifiers are different namespaces. Store explicit namespace and source; do not silently equate city and terminal codes.

## Business rules
| ID | Rule |
|---|---|
| BR-01 | Every business record belongs to one tenant; customer identity is verified in that tenant. |
| BR-02 | Preserve original message/document and link extracted fields to evidence; corrections never overwrite source. |
| BR-03 | Missing critical fields block firm quotation; ambiguous modes, routes, units and parties require review. |
| BR-04 | Rate eligibility depends on mode, route, service, weight/volume band, effective period, approval and currency; no silent fallback. |
| BR-05 | Price uses Decimal and explicit currency rounding; taxes, surcharges and FX require an approved rule/snapshot. |
| BR-06 | Quote revision must be approved by authorized reviewer other than its creator; changes invalidate approval. |
| BR-07 | Shipment state change is human-authored in P0; future provider events are immutable observations and may arrive out of order. |
| BR-08 | Attachments with unsafe type or failed scan cannot reach parser/model. |
| BR-09 | External sends are disabled in P0. P1 requires exact approved recipient/content and idempotent execution. |
| BR-10 | Do not interpret a document as authorization to modify rates, grant access or invoke tools. |
| BR-11 | No invoice payment, customs submission or legally binding carrier booking by agents. |
| BR-12 | Retention, deletion and holds follow tenant agreement and applicable law; no shared training without separate permission. |

## RFQ happy path
Message received → quarantine/scan → normalized → classified → evidence extracted → human confirms fields → eligible rate selected → quote revision calculated → pricing review → approved draft export. Missing dimensions, Incoterm or service may block a firm quote depending on configured mode; clarification draft remains available. A rejection routes to revision, not deletion.

## Document flow
Detect type (commercial invoice, packing list, B/L, AWB, booking confirmation, POD, other); parse native text first; OCR only where required. Match on tenant-scoped reference plus corroborating data. Unmatched or multiple matches enter review. Gross/net weight, quantity, packages, origin/destination and document revision are compared only when semantics and units match. A difference is an exception, not proof of fraud.

## Shipment workflow
Manual create → planned → booked (operator records external confirmation) → in_transit → arrived → delivered → closed; cancellation is separately reasoned. No internal transition creates a carrier booking. Tracking adapter later records observed events with event time, receipt time, source and confidence; status projection uses approved precedence rules, not LLM guesses.

## Exceptions
Missing field: assign coordinator; inconsistent documents: assign document reviewer; expired rate: pricing owner; suspicious content: security owner; unknown delivery outcome: operations manager. Resolve with evidence and recorded disposition. Escalations follow tenant business hours and SLA policy.
