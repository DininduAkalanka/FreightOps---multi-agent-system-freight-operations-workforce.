"use client";

import { useEffect, useState } from "react";
import {
  fetchLinkedDocument,
  fetchShipmentHistory,
  type CustomerOut,
  type ExceptionOut,
  type LinkedDocumentOut,
  type ShipmentHistoryOut,
  type ShipmentOut,
} from "@/lib/api-client";
import { formatAuditTimestamp, shortUserRef } from "@/lib/provenance";
import {
  MAX_LINKED_DOCUMENTS,
  describeMilestone,
  formatShipmentEta,
  shipmentExceptions,
} from "@/lib/shipment-detail";

interface ShipmentDetailPanelProps {
  token: string;
  tenantId: string;
  shipment: ShipmentOut;
  customers: CustomerOut[];
  exceptions: ExceptionOut[];
  /** Changes whenever the shipment is updated so history and documents reload. */
  refreshKey: number;
  onClose: () => void;
}

type LinkedDocumentResult = { id: string; document: LinkedDocumentOut | null };

export function ShipmentDetailPanel({
  token,
  tenantId,
  shipment,
  customers,
  exceptions,
  refreshKey,
  onClose,
}: ShipmentDetailPanelProps) {
  const [history, setHistory] = useState<ShipmentHistoryOut | null>(null);
  const [documents, setDocuments] = useState<LinkedDocumentResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const documentIds = shipment.linked_document_ids.slice(0, MAX_LINKED_DOCUMENTS);
  const documentKey = documentIds.join(",");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErrorMessage(null);
    Promise.all([
      fetchShipmentHistory(token, tenantId, shipment.id),
      Promise.all(
        documentKey
          .split(",")
          .filter(Boolean)
          .map(async (id): Promise<LinkedDocumentResult> => {
            try {
              return { id, document: await fetchLinkedDocument(token, tenantId, id) };
            } catch {
              return { id, document: null };
            }
          }),
      ),
    ])
      .then(([nextHistory, nextDocuments]) => {
        if (cancelled) return;
        setHistory(nextHistory);
        setDocuments(nextDocuments);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setHistory(null);
        setErrorMessage(err instanceof Error ? err.message : "Shipment detail lookup failed");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, tenantId, shipment.id, documentKey, refreshKey]);

  const customer = customers.find((c) => c.id === shipment.customer_id) ?? null;
  const relatedExceptions = shipmentExceptions(exceptions, shipment);
  const hiddenDocuments = shipment.linked_document_ids.length - documentIds.length;

  return (
    <section
      aria-labelledby="shipment-detail-heading"
      className="mt-3 space-y-3 rounded border border-slate-200 bg-slate-50 p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 id="shipment-detail-heading" className="text-sm font-semibold text-slate-900">
          Shipment Detail · {shipment.external_ref}
        </h4>
        <button
          type="button"
          onClick={onClose}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-800 hover:bg-slate-50"
        >
          Close Detail
        </button>
      </div>

      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
        <div>
          <dt className="inline font-medium text-slate-900">Customer: </dt>
          <dd className="inline">
            {customer ? `${customer.name} (${customer.external_ref})` : "Not visible in this list"}
          </dd>
        </div>
        <div>
          <dt className="inline font-medium text-slate-900">Route: </dt>
          <dd className="inline">
            {shipment.mode} {shipment.origin_code} → {shipment.destination_code}
          </dd>
        </div>
        <div>
          <dt className="inline font-medium text-slate-900">Status: </dt>
          <dd className="inline">
            {shipment.status} (version {shipment.version})
          </dd>
        </div>
        <div>
          <dt className="inline font-medium text-slate-900">ETA: </dt>
          <dd className="inline">{formatShipmentEta(shipment.current_eta, formatAuditTimestamp)}</dd>
        </div>
        <div>
          <dt className="inline font-medium text-slate-900">Owner: </dt>
          <dd className="inline">
            <span title={shipment.owner_user_id}>{shortUserRef(shipment.owner_user_id)}</span>
          </dd>
        </div>
        {shipment.cancellation_reason ? (
          <div>
            <dt className="inline font-medium text-slate-900">Cancellation reason: </dt>
            <dd className="inline">{shipment.cancellation_reason}</dd>
          </div>
        ) : null}
      </dl>

      {loading ? <p aria-live="polite">Loading shipment detail…</p> : null}
      {errorMessage ? (
        <p role="alert" className="font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}

      <div>
        <h5 className="font-semibold text-slate-900">Manual Milestone History</h5>
        {history && history.milestones.length > 0 ? (
          <ol className="mt-1 space-y-1" aria-label="Manual milestones, oldest first">
            {history.milestones.map((m, index) => (
              <li
                key={`${m.recorded_at}-${index}`}
                data-testid="shipment-milestone"
                className="rounded border border-slate-200 bg-white px-2 py-1"
              >
                {describeMilestone(m)} · {formatAuditTimestamp(m.recorded_at)} by{" "}
                <span title={m.actor_user_id ?? undefined}>{shortUserRef(m.actor_user_id)}</span>
                {m.version !== null ? ` · v${m.version}` : ""}
              </li>
            ))}
          </ol>
        ) : !loading ? (
          <p className="mt-1">No manual milestones recorded.</p>
        ) : null}
        {history?.truncated ? (
          <p className="mt-1 font-medium text-amber-900">
            Showing the oldest 500 milestones only; see the audit trail for the full record.
          </p>
        ) : null}
      </div>

      <div>
        <h5 className="font-semibold text-slate-900">
          Linked Documents ({shipment.linked_document_ids.length})
        </h5>
        {shipment.linked_document_ids.length === 0 ? (
          <p className="mt-1">No documents linked to this shipment.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {documents.map(({ id, document }) => (
              <li key={id} className="rounded border border-slate-200 bg-white px-2 py-1">
                {document
                  ? `${document.filename} · ${document.doc_type} · revision ${document.revision} · scan ${document.scan_state} · ${document.parse_status}`
                  : `Document ${id.slice(0, 8)} could not be loaded.`}
              </li>
            ))}
          </ul>
        )}
        {hiddenDocuments > 0 ? (
          <p className="mt-1">{hiddenDocuments} more linked document(s) not shown.</p>
        ) : null}
      </div>

      <div>
        <h5 className="font-semibold text-slate-900">
          Exceptions ({relatedExceptions.length})
        </h5>
        {relatedExceptions.length === 0 ? (
          <p className="mt-1">No exceptions on this shipment or its linked documents.</p>
        ) : (
          <ul className="mt-1 space-y-1">
            {relatedExceptions.map((exc) => (
              <li key={exc.id} className="rounded border border-slate-200 bg-white px-2 py-1">
                {exc.kind} · {exc.severity} · {exc.state} · on {exc.linked_type}: {exc.summary}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
