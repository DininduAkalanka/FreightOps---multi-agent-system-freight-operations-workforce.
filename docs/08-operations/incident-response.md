# Incident response and AI safety runbook

| Document control | Value |
|---|---|
| Product | FreightOps AI |
| Version | 0.1.0 |
| Date | 2026-12-03 |
| Accountable role | Incident commander / security owner |
| Status | Proposed baseline — review required |

## Severity and responsibilities
SEV1: suspected tenant leak, unapproved external effect, critical pricing integrity loss, credential compromise or core outage affecting all tenants. SEV2: material partial outage, sustained job failures, provider degradation. SEV3: limited bug or low-impact issue. Incident commander coordinates; security leads containment/evidence; SRE restores; privacy/counsel handles legal notification; customer owner communicates. Assign named contacts before pilot. Internal target: acknowledge SEV1 within 30 min during agreed coverage, not a contractual promise.

## Response sequence
1. Detect and open incident with timestamp, severity, scope and commander. Preserve redacted logs, versions, event IDs and audit; restrict access to evidence.
2. Contain: disable affected tenant/AI/external effects or connector; revoke compromised credentials, isolate affected service. Maintain manual workflow where safe; do not delete evidence.
3. Assess impacted tenants, data classes, external effects and timeline; never assume no exposure without evidence. Privacy/counsel determines notification obligations and contractual deadlines.
4. Remediate root cause; test in authorized staging, rerun tenant isolation and AI regressions. Rotate keys and repair state via reviewed scripts.
5. Recover with human approval; canary, monitor, confirm customer-visible state and reconciliation. Communicate facts and uncertainties, not speculation.
6. Postmortem within proposed five business days: timeline, root causes, impact, detection gaps, corrective actions, owners and deadlines. No blame; verify closure.

## Specific playbooks
Cross-tenant exposure: stop affected endpoints/workers; restrict support access; preserve audit; assess object/model/provider transmission; notify according to counsel; verify RLS/ACL and purge unauthorized derived copies where lawful. Prompt injection: isolate input, disable workflow, inspect executed tool audit, test gateway; do not blindly trust model denial. Runaway cost: pause model calls, preserve manual queue, check quotas/loop and provider invoices. Unknown send P1: freeze effect, reconcile with provider/customer, never resend blindly. Incorrect pricing: suspend quote export, identify rate/rule revisions and impacted approvals; notify customer owner, issue corrected draft only with authorization.

## Incident record template
ID, start/detect/contain/recover times, severity, commander, affected services/tenants, evidence, known/unknown impact, legal notification decision, updates, actions, approval to resume, postmortem and corrective owners. Current status: no incident simulated or observed for this kit.
