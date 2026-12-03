# Customer onboarding, training and user guide

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Pilot manager |
| Status | Proposed baseline — review required |

## Onboarding checklist
Confirm authorized legal entity and sponsor; sign pilot/data terms; document data region and providers; identify mailbox and role owners; agree supported document/rate types, limits and retention; set up tenant/admin MFA; invite least-privilege users; configure forwarding from approved inbox to dedicated alias; verify routing with synthetic test; import approved sample rate sheet and review; run synthetic RFQ and UAT; enable authorized shadow pilot only after G2. Never forward unrelated mail or personal inbox without scope approval.

## Daily workflow (proposed UI)
1. Sign in and choose correct company. Open Inbox and filter Needs review. Inspect safe source and extracted fields.
2. Correct missing/incorrect values with reason, confirm inquiry. If critical information absent, prepare clarification draft; do not invent values.
3. Select approved eligible rate and inspect chargeable basis, currency, expiry and lines. Submit quote to distinct reviewer.
4. Reviewer compares source and terms, approves or rejects exact revision. Export/copy current approved draft for manual send using company process. FreightOps does not send in P0.
5. Link confirmed shipment and documents, review discrepancies, assign exceptions. Use Dashboard to see review queue and measured activity.

## Admin operations
Invite/revoke users, configure approved aliases, inspect usage and audit, review retention/export requests. Separate coordinator and reviewer role where possible; minimum two distinct users for quote approval. Use approved rate sheet and domain rules; never paste credentials into documents or prompts. Do not upload prohibited/unsafe data. Contact support with job ID and redacted description, not secrets.

## Known limitations
AI extraction can be wrong; verify source evidence. No live booking, customs filing, automated sending, payments, tracking or RAG in P0. Unsupported documents and rate rules require manual work. A status copied from a document is not live tracking. Manual fallback remains available. UI labels and instructions are proposed until implementation and UAT confirm them.

## Offboarding
Agree cutoff; disable forwarding and access; export authorized data in agreed format; revoke tokens; apply deletion/retention and legal holds; confirm derived data and backup lifecycle; issue completion record. No automatic renewal or data reuse beyond agreement.
