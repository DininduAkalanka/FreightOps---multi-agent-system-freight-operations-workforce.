/**
 * Shipment detail helpers (UX shipment: customer, reference, manual milestone history, linked
 * documents, exception list). Dependency-free so it can be unit tested with `node --test`.
 */

export interface MilestoneRef {
  event: "created" | "updated";
  from_status: string | null;
  to_status: string | null;
}

export interface ExceptionLinkRef {
  linked_type: string;
  linked_id: string;
}

export interface ShipmentLinkRef {
  id: string;
  linked_document_ids: readonly string[];
}

/** Maximum linked documents fetched for one detail view (bounded fan-out). */
export const MAX_LINKED_DOCUMENTS = 20;

/** Exceptions raised on the shipment itself or on any document linked to it. */
export function shipmentExceptions<T extends ExceptionLinkRef>(
  exceptions: readonly T[],
  shipment: ShipmentLinkRef,
): T[] {
  const documentIds = new Set(shipment.linked_document_ids);
  return exceptions.filter(
    (exc) =>
      (exc.linked_type === "shipment" && exc.linked_id === shipment.id) ||
      (exc.linked_type === "document" && documentIds.has(exc.linked_id)),
  );
}

export function describeMilestone(milestone: MilestoneRef): string {
  const to = milestone.to_status ?? "unrecognized status";
  if (milestone.event === "created") return `Created as ${to}`;
  const from = milestone.from_status ?? "unrecognized status";
  if (milestone.from_status !== null && milestone.from_status === milestone.to_status) {
    return `Updated (status unchanged: ${to})`;
  }
  return `${from} → ${to}`;
}

/** ETA is shown only when observed or entered; it is never estimated by the UI. */
export function formatShipmentEta(eta: string | null, formatTimestamp: (iso: string) => string): string {
  return eta === null ? "None recorded (not estimated)" : formatTimestamp(eta);
}
