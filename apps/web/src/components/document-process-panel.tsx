"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ListControls, usePagedList } from "@/components/paged-list";
import {
  extractDocument,
  fetchShipments,
  linkDocumentToShipment,
  type DocumentExtractionOut,
  type DocumentSummaryOut,
  type ShipmentOut,
} from "@/lib/api-client";
import {
  DOCUMENT_TYPE_OPTIONS,
  checkDocumentText,
  extractedFields,
  matchStatusLabel,
} from "@/lib/document-processing";
import { documentTypeLabel } from "@/lib/documents";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface DocumentProcessPanelProps {
  token: string;
  tenantId: string;
  doc: DocumentSummaryOut;
  /** Refreshes the lists after a saved change; reports its own failures. */
  onChanged: () => Promise<void>;
  onClose: () => void;
}

const FIELD = "mt-1 w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-slate-900";
const PRIMARY =
  "rounded bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800 disabled:opacity-50";

export function DocumentProcessPanel({
  token,
  tenantId,
  doc,
  onChanged,
  onClose,
}: DocumentProcessPanelProps) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [docType, setDocType] = useState("");
  const [shipmentId, setShipmentId] = useState("");
  const [linkedShipmentId, setLinkedShipmentId] = useState(doc.shipment_id);
  const [extraction, setExtraction] = useState<DocumentExtractionOut | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useUnsavedChangesGuard(busy || text.trim() !== "");
  useEffect(() => headingRef.current?.focus(), []);

  const fetchPage = useCallback(
    (cursor: string | null) => fetchShipments(token, tenantId, cursor ? { cursor } : {}),
    [token, tenantId],
  );
  const shipments = usePagedList<ShipmentOut>(fetchPage, "Failed to load shipments");

  async function run(action: () => Promise<string>) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setStatusMessage(null);
    setErrorMessage(null);
    let saved = false;
    try {
      setStatusMessage(await action());
      saved = true;
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "The document could not be processed");
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
    if (saved) await onChanged();
  }

  function handleExtract(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const problem = checkDocumentText(text);
    if (problem) {
      setErrorMessage(problem);
      return;
    }
    void run(async () => {
      const result = await extractDocument(token, tenantId, doc.id, text, docType || null);
      setExtraction(result);
      setLinkedShipmentId(result.shipment_id);
      setText("");
      return `Extraction finished. ${matchStatusLabel(result.match_status)}`;
    });
  }

  function handleLink(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (shipmentId === "") {
      setErrorMessage("Choose a shipment to link.");
      return;
    }
    void run(async () => {
      const result = await linkDocumentToShipment(token, tenantId, doc.id, shipmentId);
      setLinkedShipmentId(result.shipment_id);
      setShipmentId("");
      return "Document linked to the shipment.";
    });
  }

  return (
    <section
      aria-labelledby="document-process-heading"
      className="mt-4 rounded border border-slate-200 bg-slate-50 p-4 text-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3
          ref={headingRef}
          id="document-process-heading"
          tabIndex={-1}
          className="break-all text-sm font-semibold text-slate-900"
        >
          Process {doc.filename}
        </h3>
        <button
          type="button"
          disabled={busy}
          onClick={onClose}
          className="rounded border border-slate-300 bg-white px-2 py-0.5 text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Close
        </button>
      </div>

      <div className="mt-3 grid gap-5 md:grid-cols-2">
        <form onSubmit={handleExtract} aria-label="Extract fields" className="space-y-2">
          <div>
            <label htmlFor="document-text" className="block font-medium text-slate-700">
              Document text
            </label>
            <p id="document-text-help" className="mt-0.5 text-slate-600">
              Files are not read automatically yet. Copy the text from the document and paste it
              here. The uploaded file is never changed.
            </p>
            <textarea
              id="document-text"
              rows={6}
              value={text}
              disabled={busy}
              aria-describedby="document-text-help"
              onChange={(e) => setText(e.target.value)}
              className={FIELD}
            />
          </div>
          <div>
            <label htmlFor="document-type" className="block font-medium text-slate-700">
              Document type
            </label>
            <select
              id="document-type"
              value={docType}
              disabled={busy}
              onChange={(e) => setDocType(e.target.value)}
              className={FIELD}
            >
              {DOCUMENT_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <button type="submit" disabled={busy} className={PRIMARY}>
            Extract fields
          </button>
        </form>

        <form onSubmit={handleLink} aria-label="Link to a shipment" className="space-y-2">
          <p className="text-slate-700">
            {linkedShipmentId
              ? `Linked to shipment ${linkedShipmentId.slice(0, 8)}. Linking again replaces it.`
              : "Not linked to a shipment."}
          </p>
          <div>
            <label htmlFor="document-shipment" className="block font-medium text-slate-700">
              Shipment
            </label>
            <select
              id="document-shipment"
              value={shipmentId}
              disabled={busy}
              onChange={(e) => setShipmentId(e.target.value)}
              className={FIELD}
            >
              <option value="">Choose a shipment</option>
              {shipments.items.map((shipment) => (
                <option key={shipment.id} value={shipment.id}>
                  {`${shipment.external_ref} · ${shipment.origin_code} → ${shipment.destination_code} (${shipment.id.slice(0, 8)})`}
                </option>
              ))}
            </select>
          </div>
          <ListControls noun="shipments" list={shipments} />
          <button type="submit" disabled={busy} className={PRIMARY}>
            Link shipment
          </button>
        </form>
      </div>

      {errorMessage ? (
        <p role="alert" className="mt-3 font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="mt-3 font-medium text-emerald-800">
        {statusMessage}
      </p>

      {extraction ? (
        <div className="mt-2">
          <h4 className="font-medium text-slate-700">
            Extracted values ({documentTypeLabel(extraction.doc_type)})
          </h4>
          <p className="mt-0.5 text-slate-600">Check every value against the original document.</p>
          <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-0.5">
            {extractedFields(extraction).map((field) => (
              <div key={field.label} className="contents">
                <dt className="text-slate-600">{field.label}</dt>
                <dd className="break-all text-slate-900">{field.value}</dd>
              </div>
            ))}
          </dl>
        </div>
      ) : null}
    </section>
  );
}
