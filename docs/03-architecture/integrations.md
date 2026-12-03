# Integration architecture and provider contracts

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Integration lead |
| Status | Proposed baseline — review required |

| Integration | Phase | Contract / boundary |
|---|---|---|
| Email forwarding | P0 | Customer configures approved alias; provider signed webhook; no direct mailbox credentials |
| Manual document upload | P0 | Authenticated short-lived upload registration; size/type checks and quarantine |
| Rate CSV | P0 | User imports and approves immutable rate version |
| OIDC | P0 | Approved identity provider, issuer/audience checks, MFA for privileged roles |
| Model/OCR | P0 | Approved region/provider, DPA, structured response, budget, no arbitrary tools |
| Gmail | P1 | Least scopes; verification and possible security assessment before launch |
| Microsoft Graph | P1 | Approved tenant admin consent; mailbox-scoped access; shared notification permission reviewed |
| Carrier track & trace | P1 | Contracted API credentials, rate limits, event source/as-of; DCSA/IATA where supported |
| ERP/TMS | P2 | Authorized sandbox, field mapping, reconciliation, write approval separate |
| Billing | P1 | Approved hosted checkout provider; no raw card data; signed events |

## Adapter contract
Typed `fetch`, `normalize`, `health`, `revoke` where relevant; outbound actions separate executor. Adapter request includes tenant, correlation ID, scoped connection reference and timeout. Return typed result/error (`AUTH_REVOKED`, `RATE_LIMITED`, `UNAVAILABLE`, `INVALID_PAYLOAD`, `UNKNOWN_EFFECT`), provider event ID and retrieval timestamp. No unvalidated URLs; allowlist host and defend redirects/DNS rebinding. Store secret references encrypted and separate tenant connections. Audit connection creation, scope changes and revocation. Provider calls must be mockable and contract-tested.

## Native email considerations
Gmail restricted scopes can trigger verification/security assessment; use official [scope guide](https://developers.google.com/workspace/gmail/api/auth/scopes). Microsoft shared mail access differs from subscriptions; consult [Graph guide](https://learn.microsoft.com/en-us/graph/outlook-change-notifications-overview). Use OAuth state/PKCE where supported, encrypted refresh tokens, narrow consent, revoke/reconnect UX, subscription renewals and gap recovery. Do not use personal mailbox passwords, browser scraping or unapproved access. Provider selection remains open.

## Tracking and stale data
DCSA and IATA ONE Record are standards, not free universal tracking APIs. Preserve raw provider event reference, mode, timezone, event and ingestion timestamp. Handle duplicates and late events; mark unknown/stale after configured threshold (proposed 24h for pilot, provider-dependent). Never overwrite observed ETA with generated text. No carrier calls in P0; all demonstrations use explicitly labeled synthetic events.
