"use client";

import { useState } from "react";
import {
  fetchInboundAliases,
  fetchMe,
  type InboundAliasOut,
  type MeResponse,
} from "@/lib/api-client";

export function TenantContextPanel() {
  // Keep mock token purely in React memory (never persisted to localStorage per SEC-01/web baseline).
  const [tokenInput, setTokenInput] = useState("");
  const [me, setMe] = useState<MeResponse | null>(null);
  const [selectedTenantId, setSelectedTenantId] = useState<string>("");
  const [aliases, setAliases] = useState<InboundAliasOut[]>([]);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleLoadSession() {
    if (!tokenInput.trim()) {
      setErrorMessage("Paste a local synthetic mock-OIDC token to inspect memberships.");
      return;
    }
    setLoading(true);
    setErrorMessage(null);
    // Clear prior tenant state whenever session reloads (use-cases-and-ux.md).
    setSelectedTenantId("");
    setAliases([]);
    try {
      const profile = await fetchMe(tokenInput.trim());
      setMe(profile);
      const firstTenant = profile.memberships[0]?.tenant_id ?? "";
      if (firstTenant) {
        setSelectedTenantId(firstTenant);
        const aliasPage = await fetchInboundAliases(tokenInput.trim(), firstTenant);
        setAliases(aliasPage.items);
      }
    } catch (err) {
      setMe(null);
      setErrorMessage(err instanceof Error ? err.message : "Failed to load session");
    } finally {
      setLoading(false);
    }
  }

  async function handleSwitchTenant(newTenantId: string) {
    // Never reuse prior tenant query cache when switching active tenant.
    setSelectedTenantId(newTenantId);
    setAliases([]);
    setErrorMessage(null);
    if (!newTenantId || !tokenInput.trim()) return;
    setLoading(true);
    try {
      const aliasPage = await fetchInboundAliases(tokenInput.trim(), newTenantId);
      setAliases(aliasPage.items);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to load tenant aliases");
    } finally {
      setLoading(false);
    }
  }

  return (
    <section
      aria-labelledby="tenant-session-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="tenant-session-heading" className="text-base font-semibold text-slate-900">
          Workspace Session &amp; Tenant Switcher (Mock OIDC · M1)
        </h2>
        <span className="rounded border border-slate-300 bg-slate-50 px-2.5 py-0.5 text-xs text-slate-700">
          In-memory token only
        </span>
      </div>

      <div className="mt-3 flex flex-col gap-3 sm:flex-row">
        <label htmlFor="mock-token-input" className="sr-only">
          Mock OIDC Bearer Token
        </label>
        <input
          id="mock-token-input"
          type="password"
          value={tokenInput}
          onChange={(e) => setTokenInput(e.target.value)}
          placeholder="Paste synthetic bearer token from POST /api/v1/auth/mock-token"
          className="flex-1 rounded border border-slate-300 px-3 py-2 text-sm text-slate-900"
        />
        <button
          type="button"
          onClick={handleLoadSession}
          disabled={loading}
          className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Loading..." : "Verify Session"}
        </button>
      </div>

      {errorMessage ? (
        <p role="alert" className="mt-3 text-sm font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}

      {me ? (
        <div className="mt-4 space-y-3 border-t border-slate-100 pt-4 text-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-slate-700">
              Signed in as <span className="font-semibold text-slate-900">{me.display_name}</span>{" "}
              ({me.email}) · MFA: {me.mfa_verified ? "Verified" : "Not verified"}
            </p>
            <div>
              <label htmlFor="tenant-switcher" className="mr-2 font-medium text-slate-700">
                Active Tenant:
              </label>
              <select
                id="tenant-switcher"
                value={selectedTenantId}
                onChange={(e) => handleSwitchTenant(e.target.value)}
                className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
              >
                {me.memberships.length === 0 ? (
                  <option value="">No active memberships</option>
                ) : (
                  me.memberships.map((m) => (
                    <option key={m.membership_id} value={m.tenant_id}>
                      {m.organization_name} ({m.role})
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          <div>
            <p className="font-medium text-slate-800">Verified Inbound Aliases ({aliases.length})</p>
            {aliases.length === 0 ? (
              <p className="mt-1 text-slate-600">No inbound aliases configured for this tenant.</p>
            ) : (
              <ul className="mt-1 list-disc pl-5 text-slate-700">
                {aliases.map((a) => (
                  <li key={a.id}>
                    {a.alias_address} ({a.provider})
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      ) : null}
    </section>
  );
}
