"use client";

import { useState } from "react";
import {
  completeMailOAuthCallback,
  revokeMailConnection,
  startMailOAuth,
  syncMailConnection,
  type MailOAuthConnectionOut,
} from "@/lib/api-client";

interface NativeMailPanelProps {
  token: string;
  tenantId: string;
  nativeMailEnabled: boolean;
  connections: MailOAuthConnectionOut[];
  onRefresh: () => Promise<void>;
}

export function NativeMailPanel({
  token,
  tenantId,
  nativeMailEnabled,
  connections,
  onRefresh,
}: NativeMailPanelProps) {
  const [provider, setProvider] = useState<"gmail" | "ms_graph">("gmail");
  const [mailboxAddress, setMailboxAddress] = useState("ops-mailbox@client.example.invalid");
  const [accountBinding, setAccountBinding] = useState("acct-oauth-demo");
  const [pendingState, setPendingState] = useState<{ id: string; state: string } | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (!nativeMailEnabled) {
    return (
      <section
        aria-labelledby="native-mail-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-2"
      >
        <h2 id="native-mail-heading" className="text-base font-semibold text-slate-900">
          Native Mailbox OAuth Connectors (Gated Off)
        </h2>
        <p className="text-sm text-slate-600">
          Native OAuth mailbox sync is disabled by configuration (
          <code>ENABLE_NATIVE_MAIL=false</code>). Inbound forwarding aliases remain active above.
        </p>
      </section>
    );
  }

  async function handleStartOAuth() {
    setBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const scopes =
        provider === "gmail"
          ? ["https://www.googleapis.com/auth/gmail.readonly"]
          : ["Mail.Read", "offline_access"];
      const res = await startMailOAuth(token, tenantId, {
        provider,
        mailbox_address: mailboxAddress.trim(),
        account_binding: accountBinding.trim(),
        scopes,
      });
      setPendingState({ id: res.connection_id, state: res.state });
      await onRefresh();
      setStatusMessage("Started OAuth consent flow; confirm callback to activate encrypted token.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "OAuth start failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleCompleteCallback() {
    if (!pendingState) return;
    setBusy(true);
    setErrorMessage(null);
    try {
      await completeMailOAuthCallback(token, tenantId, pendingState.id, {
        state: pendingState.state,
        code: "synthetic-consent-code",
        account_binding: accountBinding.trim(),
      });
      setPendingState(null);
      await onRefresh();
      setStatusMessage("OAuth mailbox connected with Fernet-encrypted token reference.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "OAuth callback failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleSync(connectionId: string) {
    setBusy(true);
    setErrorMessage(null);
    try {
      const res = await syncMailConnection(token, tenantId, connectionId);
      await onRefresh();
      setStatusMessage(
        `Synced ${res.fetched_count} messages (${res.ingested_count} ingested, ${res.deduplicated_count} deduplicated).`,
      );
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Mailbox sync failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleRevoke(connectionId: string) {
    setBusy(true);
    setErrorMessage(null);
    try {
      await revokeMailConnection(token, tenantId, connectionId, "Revoked by tenant administrator");
      await onRefresh();
      setStatusMessage("Revoked OAuth token and disabled mailbox polling.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Revoke failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section
      aria-labelledby="native-mail-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-3"
    >
      <h2 id="native-mail-heading" className="text-base font-semibold text-slate-900">
        Native Mailbox OAuth Connectors ({connections.length})
      </h2>
      {statusMessage ? <p role="status" className="text-xs text-emerald-800">{statusMessage}</p> : null}
      {errorMessage ? <p role="alert" className="text-xs text-rose-800">{errorMessage}</p> : null}
      <div className="flex flex-wrap gap-2 items-end text-xs">
        <div>
          <label htmlFor="oauth-provider-select" className="block font-medium text-slate-700">
            Provider
          </label>
          <select
            id="oauth-provider-select"
            value={provider}
            onChange={(e) => setProvider(e.target.value as "gmail" | "ms_graph")}
            className="mt-1 rounded border border-slate-300 px-2 py-1"
          >
            <option value="gmail">gmail (readonly)</option>
            <option value="ms_graph">ms_graph (Mail.Read)</option>
          </select>
        </div>
        <div>
          <label htmlFor="oauth-mailbox-input" className="block font-medium text-slate-700">
            Mailbox
          </label>
          <input
            id="oauth-mailbox-input"
            type="email"
            value={mailboxAddress}
            onChange={(e) => setMailboxAddress(e.target.value)}
            className="mt-1 rounded border border-slate-300 px-2 py-1"
          />
        </div>
        <div>
          <label htmlFor="oauth-binding-input" className="block font-medium text-slate-700">
            Account Binding
          </label>
          <input
            id="oauth-binding-input"
            type="text"
            value={accountBinding}
            onChange={(e) => setAccountBinding(e.target.value)}
            className="mt-1 rounded border border-slate-300 px-2 py-1"
          />
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={handleStartOAuth}
          className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
        >
          Start OAuth Consent
        </button>
        {pendingState ? (
          <button
            type="button"
            disabled={busy}
            onClick={handleCompleteCallback}
            className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
          >
            Complete Callback
          </button>
        ) : null}
      </div>

      {connections.length > 0 ? (
        <ul className="space-y-2 text-xs">
          {connections.map((c) => (
            <li
              key={c.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 p-2.5"
            >
              <span>
                <strong>{c.mailbox_address}</strong> ({c.provider}) · {c.status} · scopes:{" "}
                {c.granted_scopes.join(", ")}
              </span>
              <span className="flex gap-2">
                {c.status === "active" ? (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleSync(c.id)}
                      className="rounded bg-slate-900 px-2 py-1 text-white"
                    >
                      Sync Mail
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => handleRevoke(c.id)}
                      className="rounded bg-rose-700 px-2 py-1 text-white"
                    >
                      Revoke
                    </button>
                  </>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
