"use client";

import { useEffect, useState, type ReactNode } from "react";
import {
  createCustomer,
  createShipment,
  fetchExceptionAssignees,
  reopenException,
  resolveException,
  syncShipmentTracking,
  updateShipmentStatus,
  type CustomerOut,
  type DashboardMetricsOut,
  type ExceptionAssigneeOut,
  type ExceptionOut,
  type ShipmentOut,
  type ShipmentTrackingTimelineOut,
  type UsageSummaryOut,
} from "@/lib/api-client";
import { DiscrepancyPanel } from "@/components/discrepancy-panel";
import { ExceptionAssignmentPanel } from "@/components/exception-assignment-panel";
import { ShipmentDetailPanel } from "@/components/shipment-detail-panel";
import { parseMismatch } from "@/lib/discrepancy";
import { memberDisplayName } from "@/lib/exception-assignment";
import { confirmWorkspaceNavigation } from "@/lib/use-browser-state";

interface OpsWorkspacePanelProps {
  token: string;
  tenantId: string;
  trackingEnabled?: boolean;
  customers: CustomerOut[];
  shipments: ShipmentOut[];
  exceptions: ExceptionOut[];
  usage: UsageSummaryOut | null;
  metrics: DashboardMetricsOut | null;
  onRefresh: () => Promise<void>;
  customersLoadMore?: ReactNode;
  shipmentsLoadMore?: ReactNode;
  exceptionsLoadMore?: ReactNode;
}

const NEXT_STAGE_MAP: Record<string, string | null> = {
  planned: "booked",
  booked: "in_transit",
  in_transit: "arrived",
  arrived: "delivered",
  delivered: "closed",
  closed: null,
  cancelled: null,
};

export function OpsWorkspacePanel({
  token,
  tenantId,
  trackingEnabled = false,
  customers,
  shipments,
  exceptions,
  usage,
  metrics,
  onRefresh,
  customersLoadMore,
  shipmentsLoadMore,
  exceptionsLoadMore,
}: OpsWorkspacePanelProps) {
  const [custName, setCustName] = useState("");
  const [custRef, setCustRef] = useState("");
  const [custEmail, setCustEmail] = useState("");
  const [shipCustId, setShipCustId] = useState("");
  const [shipRef, setShipRef] = useState("");
  const [shipMode, setShipMode] = useState<"air" | "ocean" | "road" | "rail">("air");
  const [shipOrigin, setShipOrigin] = useState("");
  const [shipDest, setShipDest] = useState("");
  const [excReason, setExcReason] = useState("");
  const [selectedTimeline, setSelectedTimeline] = useState<ShipmentTrackingTimelineOut | null>(null);
  const [detailShipmentId, setDetailShipmentId] = useState<string | null>(null);
  const [detailRefreshKey, setDetailRefreshKey] = useState(0);
  const [openMismatchId, setOpenMismatchId] = useState<string | null>(null);
  const [openAssignmentId, setOpenAssignmentId] = useState<string | null>(null);
  const [assignees, setAssignees] = useState<ExceptionAssigneeOut[]>([]);
  const [assigneesError, setAssigneesError] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setAssignees([]);
    setAssigneesError(null);
    fetchExceptionAssignees(token, tenantId)
      .then((rows) => {
        if (!cancelled) setAssignees(rows);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setAssigneesError(err instanceof Error ? err.message : "Failed to load assignees");
      });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId]);

  async function handleCreateShipment() {
    const cid = shipCustId || customers[0]?.id || "";
    if (!cid || !shipRef.trim() || !shipOrigin.trim() || !shipDest.trim()) {
      setErrorMessage("Select customer and enter shipment reference, origin, and destination.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await createShipment(token, tenantId, {
        customer_id: cid,
        external_ref: shipRef.trim(),
        mode: shipMode,
        origin_code: shipOrigin.trim().toUpperCase(),
        destination_code: shipDest.trim().toUpperCase(),
      });
      await onRefresh();
      setShipRef("");
      setShipOrigin("");
      setShipDest("");
      setStatusMessage("Created manual shipment (no carrier API booking in P0).");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to create shipment");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCreateCustomer() {
    if (!custName.trim() || !custRef.trim() || !custEmail.trim()) {
      setErrorMessage("Provide customer name, external_ref, and synthetic contact email.");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await createCustomer(token, tenantId, {
        name: custName.trim(),
        external_ref: custRef.trim(),
        contact_email: custEmail.trim(),
      });
      await onRefresh();
      setCustName("");
      setCustRef("");
      setCustEmail("");
      setStatusMessage("Created tenant-scoped customer record.");
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to create customer");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAdvanceShipment(sh: ShipmentOut) {
    const nextStatus = NEXT_STAGE_MAP[sh.status];
    if (!nextStatus) return;
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await updateShipmentStatus(token, tenantId, sh.id, nextStatus, sh.version);
      await onRefresh();
      if (sh.id === detailShipmentId) setDetailRefreshKey((key) => key + 1);
      setStatusMessage(`Transitioned ${sh.external_ref} to ${nextStatus} (manual P0 milestone).`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Shipment transition failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleExceptionAction(exc: ExceptionOut, action: "resolve" | "reopen") {
    if (excReason.trim().length < 3) {
      setErrorMessage("Provide an exception reason (minimum 3 characters).");
      return;
    }
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      if (action === "resolve") {
        await resolveException(token, tenantId, exc.id, excReason.trim(), exc.version);
      } else {
        await reopenException(token, tenantId, exc.id, excReason.trim(), exc.version);
      }
      await onRefresh();
      setExcReason("");
      setStatusMessage(`Recorded exception ${action} transition.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : `Exception ${action} failed`);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      aria-labelledby="ops-workspace-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ops-workspace-heading" className="text-base font-semibold text-slate-900">
          Operational Workspace, Exceptions &amp; Analytics (M6)
        </h2>
        <span className="text-xs text-slate-600">
          {customers.length} customer(s) · {shipments.length} shipment(s) · {exceptions.length}{" "}
          exception(s)
        </span>
      </div>

      {errorMessage ? (
        <p role="alert" className="text-xs font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      {statusMessage ? (
        <p aria-live="polite" className="text-xs font-medium text-emerald-700">
          {statusMessage}
        </p>
      ) : null}

      {metrics && usage ? (
        <div className="grid gap-3 sm:grid-cols-4 rounded border border-slate-200 bg-slate-50 p-3 text-xs">
          <div>
            <p className="font-medium text-slate-600">Ingested Emails</p>
            <p className="mt-0.5 text-base font-semibold text-slate-900">{metrics.emails_total}</p>
          </div>
          <div>
            <p className="font-medium text-slate-600">Open Exceptions</p>
            <p className="mt-0.5 text-base font-semibold text-slate-900">
              {metrics.open_exceptions}
            </p>
          </div>
          <div>
            <p className="font-medium text-slate-600">Avg Inquiry-to-Quote</p>
            <p className="mt-0.5 text-base font-semibold text-slate-900">
              {metrics.avg_inquiry_to_quote_seconds !== null
                ? `${metrics.avg_inquiry_to_quote_seconds}s`
                : "N/A"}
            </p>
          </div>
          <div>
            <p className="font-medium text-slate-600">AI Quota ({usage.period_ym})</p>
            <p className="mt-0.5 text-base font-semibold text-slate-900">
              {usage.used_this_period} / {usage.monthly_ai_limit}
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded border border-slate-200 p-4 text-xs">
          <h3 className="text-sm font-semibold text-slate-900">
            Customers &amp; Manual Shipments (No Carrier Booking)
          </h3>
          <div className="mt-2 grid gap-2 sm:grid-cols-3">
            <input
              aria-label="Customer Name"
              value={custName}
              onChange={(e) => setCustName(e.target.value)}
              placeholder="Acme Freight Ltd"
              className="rounded border border-slate-300 px-2 py-1"
            />
            <input
              aria-label="Customer Reference"
              value={custRef}
              onChange={(e) => setCustRef(e.target.value)}
              placeholder="CUST-101"
              className="rounded border border-slate-300 px-2 py-1"
            />
            <input
              aria-label="Customer Email"
              value={custEmail}
              onChange={(e) => setCustEmail(e.target.value)}
              placeholder="ops@acme.example.invalid"
              className="rounded border border-slate-300 px-2 py-1"
            />
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={handleCreateCustomer}
            className="mt-2 rounded border border-slate-300 px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-50"
          >
            Add Customer
          </button>

          {customers.length > 0 ? (
            <ul className="mt-2 flex flex-wrap gap-1.5">
              {customers.map((c) => (
                <li
                  key={c.id}
                  className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700"
                >
                  {c.name} ({c.external_ref})
                </li>
              ))}
            </ul>
          ) : null}
          {customersLoadMore}

          <div className="mt-3 grid gap-2 border-t border-slate-100 pt-3 sm:grid-cols-5">
            <select
              aria-label="Shipment Customer"
              value={shipCustId || customers[0]?.id || ""}
              onChange={(e) => setShipCustId(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2 py-1"
            >
              {customers.length === 0 ? (
                <option value="">Add customer first</option>
              ) : (
                customers.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.external_ref}
                  </option>
                ))
              )}
            </select>
            <input
              aria-label="Shipment Reference"
              value={shipRef}
              onChange={(e) => setShipRef(e.target.value)}
              placeholder="SHP-202"
              className="rounded border border-slate-300 px-2 py-1"
            />
            <select
              aria-label="Shipment Mode"
              value={shipMode}
              onChange={(e) =>
                setShipMode(e.target.value as "air" | "ocean" | "road" | "rail")
              }
              className="rounded border border-slate-300 bg-white px-2 py-1"
            >
              <option value="air">air</option>
              <option value="ocean">ocean</option>
              <option value="road">road</option>
              <option value="rail">rail</option>
            </select>
            <input
              aria-label="Shipment Origin"
              value={shipOrigin}
              onChange={(e) => setShipOrigin(e.target.value)}
              placeholder="FRA"
              className="rounded border border-slate-300 px-2 py-1"
            />
            <input
              aria-label="Shipment Destination"
              value={shipDest}
              onChange={(e) => setShipDest(e.target.value)}
              placeholder="ORD"
              className="rounded border border-slate-300 px-2 py-1"
            />
          </div>
          <button
            type="button"
            disabled={submitting || customers.length === 0}
            onClick={handleCreateShipment}
            className="mt-2 rounded bg-slate-900 px-2.5 py-1 font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Create Manual Shipment
          </button>

          <ul className="mt-3 space-y-1.5">
            {shipments.map((sh) => {
              const nextSt = NEXT_STAGE_MAP[sh.status];
              return (
                <li
                  key={sh.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 px-2.5 py-1.5"
                >
                  <span>
                    <strong className="text-slate-900">{sh.external_ref}</strong> ({sh.mode}{" "}
                    {sh.origin_code}→{sh.destination_code}) · {sh.status} (v{sh.version})
                  </span>
                  <span className="flex flex-wrap gap-1.5">
                    {trackingEnabled ? (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={async () => {
                          setSubmitting(true);
                          setErrorMessage(null);
                          try {
                            const tl = await syncShipmentTracking(token, tenantId, sh.id);
                            setSelectedTimeline(tl);
                            setStatusMessage(
                              `Synced tracking for ${sh.external_ref}: ${tl.events.length} observed milestone(s).`,
                            );
                          } catch (err) {
                            setErrorMessage(
                              err instanceof Error ? err.message : "Tracking sync failed",
                            );
                          } finally {
                            setSubmitting(false);
                          }
                        }}
                        className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                      >
                        Sync Tracking
                      </button>
                    ) : null}
                    <button
                      type="button"
                      aria-expanded={detailShipmentId === sh.id}
                      onClick={() =>
                        setDetailShipmentId((current) => (current === sh.id ? null : sh.id))
                      }
                      className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                    >
                      {detailShipmentId === sh.id ? "Hide Details" : "View Details"}
                    </button>
                    {nextSt ? (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleAdvanceShipment(sh)}
                        className="rounded bg-slate-900 px-2 py-0.5 text-white hover:bg-slate-800"
                      >
                        Mark {nextSt}
                      </button>
                    ) : null}
                  </span>
                </li>
              );
            })}
          </ul>
          {shipmentsLoadMore}
          {(() => {
            const detailShipment = shipments.find((sh) => sh.id === detailShipmentId);
            return detailShipment ? (
              <ShipmentDetailPanel
                token={token}
                tenantId={tenantId}
                shipment={detailShipment}
                customers={customers}
                exceptions={exceptions}
                refreshKey={detailRefreshKey}
                onClose={() => setDetailShipmentId(null)}
              />
            ) : null;
          })()}
          {selectedTimeline ? (
            <div className="mt-3 rounded border border-slate-200 bg-slate-50 p-3 space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong>Tracking Timeline · {selectedTimeline.external_ref}</strong>
                <span className={selectedTimeline.is_stale ? "text-amber-800 font-semibold" : "text-emerald-800"}>
                  {selectedTimeline.is_stale
                    ? `STALE (> ${selectedTimeline.stale_threshold_hours}h)`
                    : "Observed Fresh"}
                </span>
              </div>
              <p className="text-slate-700">
                As-of: {selectedTimeline.last_as_of_at ?? "-"} · Observed ETA:{" "}
                {selectedTimeline.observed_eta ?? "None (not guessed)"}
              </p>
              <ul className="space-y-1">
                {selectedTimeline.events.map((ev) => (
                  <li key={ev.id} className="rounded bg-white px-2 py-1 border border-slate-200">
                    {ev.event_code} ({ev.normalized_status}) @ {ev.location_code ?? "-"} ·{" "}
                    {ev.event_timestamp} [{ev.provider_name}]
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>

        <div className="rounded border border-slate-200 p-4 text-xs">
          <h3 className="text-sm font-semibold text-slate-900">
            Exceptions &amp; Discrepancy Queue
          </h3>
          <input
            aria-label="Exception Transition Reason"
            value={excReason}
            onChange={(e) => setExcReason(e.target.value)}
            placeholder="Confirmed actual gross weight 380 kg via shipper packing list"
            className="mt-2 w-full rounded border border-slate-300 px-2.5 py-1.5"
          />
          <ul className="mt-3 space-y-1.5">
            {exceptions.map((exc) => {
              const mismatch = parseMismatch(exc);
              return (
                <li
                  key={exc.id}
                  className="rounded border border-slate-200 px-2.5 py-2 space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {exc.kind} [{exc.state}]
                    </span>
                    <span className="text-slate-500">
                      history: {exc.history_json.length} · v{exc.version}
                    </span>
                  </div>
                  <p className="text-slate-700">{exc.summary}</p>
                  <p className="text-slate-600">
                    Assigned to:{" "}
                    {exc.assigned_to_user_id
                      ? memberDisplayName(exc.assigned_to_user_id, assignees)
                      : "nobody"}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      aria-expanded={openAssignmentId === exc.id}
                      onClick={() => {
                        if (confirmWorkspaceNavigation()) {
                          setOpenAssignmentId((current) => (current === exc.id ? null : exc.id));
                        }
                      }}
                      className="rounded border border-slate-300 px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                    >
                      {openAssignmentId === exc.id ? "Hide Assignment" : "Assign & History"}
                    </button>
                    {mismatch ? (
                      <button
                        type="button"
                        aria-expanded={openMismatchId === exc.id}
                        onClick={() => {
                          if (confirmWorkspaceNavigation()) {
                            setOpenMismatchId((current) => (current === exc.id ? null : exc.id));
                          }
                        }}
                        className="rounded border border-slate-300 px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                      >
                        {openMismatchId === exc.id ? "Hide Mismatch" : "Review Mismatch"}
                      </button>
                    ) : null}
                    {exc.state !== "resolved" ? (
                      // A mismatch is resolved by choosing a value, never by a reason alone.
                      mismatch ? null : (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleExceptionAction(exc, "resolve")}
                        className="rounded bg-slate-900 px-2 py-0.5 text-white hover:bg-slate-800"
                      >
                        Resolve
                      </button>
                      )
                    ) : (
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleExceptionAction(exc, "reopen")}
                        className="rounded border border-slate-300 px-2 py-0.5 text-slate-800 hover:bg-slate-50"
                      >
                        Reopen
                      </button>
                    )}
                  </div>
                  {openAssignmentId === exc.id ? (
                    <ExceptionAssignmentPanel
                      key={`${exc.id}-${exc.version}`}
                      token={token}
                      tenantId={tenantId}
                      exception={exc}
                      assignees={assignees}
                      assigneesError={assigneesError}
                      onAssigned={async (name) => {
                        await onRefresh();
                        setErrorMessage(null);
                        setStatusMessage(`Assigned the exception to ${name}.`);
                      }}
                    />
                  ) : null}
                  {mismatch && openMismatchId === exc.id ? (
                    <DiscrepancyPanel
                      token={token}
                      tenantId={tenantId}
                      exception={exc}
                      mismatch={mismatch}
                      onResolved={async () => {
                        await onRefresh();
                        setStatusMessage("Recorded the mismatch decision.");
                      }}
                    />
                  ) : null}
                </li>
              );
            })}
          </ul>
          {exceptionsLoadMore}
        </div>
      </div>
    </section>
  );
}
