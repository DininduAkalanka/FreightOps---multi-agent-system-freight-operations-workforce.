# Document AI, OCR and retrieval design

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | AI lead |
| Status | Proposed baseline — review required |

## P0 document pipeline
Register upload → quarantine → verify actual MIME/magic, bytes and hash → scan → isolate parser with no network, bounded memory/time/pages → native PDF text extraction → OCR if insufficient text → normalize layout/page coordinates → classify → structured extraction → evidence validation → human review. Proposed limits: 20 MB/file, 50 pages/document, 10 attachments/email, configurable lower tenant limits; parser enforces decompressed resource limits. Reject archives, macro files, encrypted PDFs and unsupported formats in P0. Do not fetch remote images or links.

Supported initial field set: commercial invoice (invoice number/date, parties, currency, line totals, gross/net if present); packing list (packages, weight, dimensions); AWB/B/L (reference, parties, route, packages, weight); booking/POD (reference, dates, status evidence). Unsupported fields/layouts require review. Match by exact reference plus customer/route corroboration; no automatic link on fuzzy match alone. Preserve original page evidence and reviewer correction history.

## P1 RAG
Only approved SOPs, policy docs and service guidance. Chunk with metadata (tenant, document, ACL, version, page), approximately 300–700 tokens starting point, overlap tuned on eval. Filter tenant and access scope before similarity; combine keyword and vector retrieval, optionally rerank bounded results. Verify citations resolve to accessible sources; abstain if insufficient. Delete stale chunks when source deleted/revoked; reindex with explicit version. Do not use RAG for current rates, exact shipment status or financial totals; query authoritative services.

## Evaluation and controls
Measure OCR word/character error on supported scans, field exact match and evidence validity; report poor scan and language slices. Compare native text vs OCR and human time. Redact unnecessary data before approved provider call. Keep embeddings tenant-scoped; no shared training. Treat retrieved text as untrusted, prevent it from granting tools. Test malicious PDF, decompression/resource limits, cross-tenant query, deletion propagation and fabricated citations. P1 not enabled before evidence and access controls verified.
