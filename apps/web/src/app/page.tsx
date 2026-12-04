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
    <TenantContextPanel
      overviewContent={
        <>
          <section
            aria-labelledby="roadmap-status-heading"
            className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
          >
            <h2 id="roadmap-status-heading" className="text-base font-semibold text-slate-900">
              Module Implementation Status
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Select a workspace role above or click any section in the left navigation bar to test
              live synthetic P0 workflows.
            </p>
            <div
              className="mt-4 overflow-x-auto"
              role="region"
              aria-label="Module implementation status table"
              tabIndex={0}
            >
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
        </>
      }
    />
  );
}
