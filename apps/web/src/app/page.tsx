import { TenantContextPanel } from "@/components/tenant-workspace-shell";

const WORKSPACE_MODULES = [
  { name: "Overview", milestone: "M0/M7", status: "Active (M0–M7 P0 synthetic baseline)" },
  { name: "Inbox", milestone: "M2", status: "Active (signed webhook + sanitized queue)" },
  { name: "Inquiries", milestone: "M3", status: "Active M3 (evidence-backed RFQ extraction)" },
  { name: "Quotations", milestone: "M4/M5", status: "Active M4/M5 (Decimal pricing + approval)" },
  { name: "Shipments", milestone: "M6", status: "Active M6 (manual lifecycle)" },
  { name: "Documents", milestone: "M2/M6", status: "Active M2/M6 (quarantine + match/compare)" },
  { name: "Review Queue", milestone: "M5", status: "Active M5 (distinct reviewer gate)" },
  { name: "Analytics", milestone: "M6", status: "Active M6 (usage quota + handling metrics)" },
  { name: "Settings", milestone: "M1/M7", status: "Active M1/M7 (privacy, holds & aliases)" },
] as const;

const P0_SAFETY_CONTROLS = [
  "Tenant isolation via PostgreSQL non-owner RLS + composite foreign keys (M1)",
  "No outbound email send, live booking, customs filing, or payment execution in P0",
  "Evidence-backed extraction only; unresolved fields remain null and require review",
  "Deterministic Decimal pricing with immutable rate snapshots and distinct reviewer approval",
] as const;

export default function HomePage() {
  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      <aside
        aria-label="Primary workspace navigation"
        className="w-full border-b border-slate-200 bg-slate-900 text-slate-100 md:w-64 md:border-b-0 md:border-r"
      >
        <div className="border-b border-slate-800 px-5 py-4">
          <p className="text-base font-semibold tracking-tight">FreightOps AI</p>
          <p className="mt-0.5 text-xs text-slate-300">P0 Synthetic Baseline · M7</p>
        </div>
        <nav className="p-3">
          <ul className="space-y-1">
            {WORKSPACE_MODULES.map((mod) => (
              <li
                key={mod.name}
                className="flex items-center justify-between rounded px-3 py-2 text-sm text-slate-200"
              >
                <span>{mod.name}</span>
                <span className="rounded bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                  {mod.milestone}
                </span>
              </li>
            ))}
          </ul>
        </nav>
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="border-b border-slate-200 bg-white px-6 py-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-semibold text-slate-900">
                FreightOps AI — Operations Workspace
              </h1>
              <p className="text-sm text-slate-600">
                P0 synthetic workspace (M0–M7) — mock OIDC + MFA auth, tenant RLS context,
                grounded extraction, Decimal pricing, dual-control approvals &amp; privacy
                governance.
              </p>
            </div>
            <span className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-3 py-1 text-xs font-medium text-amber-900">
              Mode: Synthetic P0 / Mock Adapters
            </span>
          </div>
        </header>

        <main id="main-content" className="flex-1 space-y-6 p-6">
          <TenantContextPanel />

          <section
            aria-labelledby="roadmap-status-heading"
            className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 id="roadmap-status-heading" className="text-base font-semibold text-slate-900">
              Module Implementation Status
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Modules unlock incrementally across Milestones M0–M7 with verification evidence.
            </p>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-700">
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Module
                    </th>
                    <th scope="col" className="py-2 pr-4 font-medium">
                      Target Milestone
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Current State
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {WORKSPACE_MODULES.map((mod) => (
                    <tr key={mod.name} className="border-b border-slate-100 last:border-b-0">
                      <td className="py-2.5 pr-4 font-medium text-slate-900">{mod.name}</td>
                      <td className="py-2.5 pr-4 text-slate-700">{mod.milestone}</td>
                      <td className="py-2.5 text-slate-600">{mod.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section
            aria-labelledby="safety-guardrails-heading"
            className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 id="safety-guardrails-heading" className="text-base font-semibold text-slate-900">
              Mandatory P0 Safety &amp; Governance Guardrails
            </h2>
            <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
              {P0_SAFETY_CONTROLS.map((rule) => (
                <li key={rule}>{rule}</li>
              ))}
            </ul>
          </section>
        </main>
      </div>
    </div>
  );
}
