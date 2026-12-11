"use client";

import { useCallback, useState } from "react";
import { DocumentUploadForm } from "@/components/document-upload-form";
import { ListControls, usePagedList } from "@/components/paged-list";
import { fetchDocuments, type DocumentSummaryOut } from "@/lib/api-client";
import { canUploadDocuments } from "@/lib/document-upload";
import {
  DOCUMENT_SCAN_OPTIONS,
  canViewDocuments,
  documentProcessingLabel,
  documentScanLabel,
  documentTypeLabel,
  formatFileSize,
} from "@/lib/documents";
import { formatAuditTimestamp } from "@/lib/provenance";

interface DocumentsPanelProps {
  token: string;
  tenantId: string;
  role: string;
}

const TH = "px-2 py-1.5 font-medium";
const TD = "px-2 py-1.5";

export function DocumentsPanel({ token, tenantId, role }: DocumentsPanelProps) {
  return (
    <section
      aria-labelledby="documents-heading"
      className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs"
    >
      <h2 id="documents-heading" className="text-base font-semibold text-slate-900">
        Documents
      </h2>
      {canViewDocuments(role) ? (
        <DocumentList token={token} tenantId={tenantId} role={role} />
      ) : (
        <p className="mt-2 text-sm text-slate-600">Your role does not have access to documents.</p>
      )}
    </section>
  );
}

function DocumentList({ token, tenantId, role }: DocumentsPanelProps) {
  const [scanFilter, setScanFilter] = useState("");
  const fetchPage = useCallback(
    (cursor: string | null) => fetchDocuments(token, tenantId, scanFilter, cursor),
    [token, tenantId, scanFilter],
  );
  const documents = usePagedList<DocumentSummaryOut>(fetchPage, "Failed to load documents");

  return (
    <>
      {canUploadDocuments(role) ? (
        <DocumentUploadForm
          token={token}
          tenantId={tenantId}
          onUploadFinished={() => documents.load(null)}
        />
      ) : null}
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="document-scan-filter" className="block text-xs font-medium text-slate-700">
            Scan result
          </label>
          <select
            id="document-scan-filter"
            value={scanFilter}
            onChange={(e) => setScanFilter(e.target.value)}
            className="mt-1 rounded border border-slate-300 px-2 py-1.5 text-sm text-slate-900"
          >
            {DOCUMENT_SCAN_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <button
          type="button"
          disabled={documents.loading}
          onClick={() => void documents.load(null)}
          className="rounded border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Refresh documents
        </button>
      </div>

      {documents.items.length > 0 ? (
        <div className="mt-3 overflow-x-auto" role="region" aria-label="Document list" tabIndex={0}>
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-300 text-slate-700">
                <th scope="col" className={TH}>File Name</th>
                <th scope="col" className={TH}>Type</th>
                <th scope="col" className={TH}>Security Scan</th>
                <th scope="col" className={TH}>Processing</th>
                <th scope="col" className={TH}>Source</th>
                <th scope="col" className={TH}>Shipment</th>
                <th scope="col" className={TH}>Size</th>
                <th scope="col" className={TH}>Received (UTC)</th>
              </tr>
            </thead>
            <tbody>
              {documents.items.map((doc) => (
                <tr key={doc.id} className="border-b border-slate-100 last:border-b-0">
                  <td className={`${TD} max-w-xs break-all font-medium text-slate-900`}>
                    {doc.filename}
                  </td>
                  <td className={TD}>{documentTypeLabel(doc.doc_type)}</td>
                  <td className={TD}>{documentScanLabel(doc.scan_state, doc.scan_reason)}</td>
                  <td className={TD}>{documentProcessingLabel(doc.parse_status)}</td>
                  <td className={TD}>{doc.email_id ? "Email" : "Manual upload"}</td>
                  <td className={TD}>
                    {doc.shipment_id ? (
                      <span title={doc.shipment_id}>Linked ({doc.shipment_id.slice(0, 8)})</span>
                    ) : (
                      "Not linked"
                    )}
                  </td>
                  <td className={`${TD} whitespace-nowrap`}>{formatFileSize(doc.size_bytes)}</td>
                  <td className={`${TD} whitespace-nowrap`}>
                    {formatAuditTimestamp(doc.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : !documents.loading && !documents.error ? (
        <p className="mt-3 text-sm text-slate-600">
          {scanFilter ? "No documents match the selected scan result." : "No documents received yet."}
        </p>
      ) : null}
      <ListControls noun="documents" list={documents} />
    </>
  );
}
