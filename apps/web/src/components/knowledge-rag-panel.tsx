"use client";

import { useState, type FormEvent } from "react";
import {
  approveKnowledgeDocument,
  createKnowledgeDocument,
  queryKnowledgeRag,
  revokeKnowledgeDocument,
  type KnowledgeDocumentOut,
  type KnowledgeQueryOut,
} from "@/lib/api-client";

interface KnowledgeRagPanelProps {
  token: string;
  tenantId: string;
  role: string;
  ragEnabled: boolean;
  documents: KnowledgeDocumentOut[];
  onRefresh: () => Promise<void>;
}

const DEFAULT_ACL_ROLES = [
  "coordinator",
  "pricing_officer",
  "reviewer",
  "manager",
  "tenant_admin",
];

export function KnowledgeRagPanel({
  token,
  tenantId,
  role,
  ragEnabled,
  documents,
  onRefresh,
}: KnowledgeRagPanelProps) {
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<"sop" | "policy" | "service_guidance" | "quote_precedent">("sop");
  const [content, setContent] = useState("");
  const [aclRolesInput, setAclRolesInput] = useState(DEFAULT_ACL_ROLES.join(", "));
  const [queryText, setQueryText] = useState("");
  const [queryResult, setQueryResult] = useState<KnowledgeQueryOut | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const canAuthor = ["tenant_admin", "manager", "pricing_officer", "coordinator"].includes(role);
  const canApprove = ["tenant_admin", "manager", "reviewer"].includes(role);
  const canRevoke = ["tenant_admin", "manager"].includes(role);

  if (!ragEnabled) {
    return (
      <section
        aria-labelledby="knowledge-rag-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-2"
      >
        <h2 id="knowledge-rag-heading" className="text-base font-semibold text-slate-900">
          Knowledge &amp; SOP RAG (P1 Feature-Flagged)
        </h2>
        <p className="text-sm text-slate-700">
          P1 Tenant-Isolated Knowledge RAG is currently gated off (
          <code>ENABLE_KNOWLEDGE_RAG=false</code>). Enable the P1 Knowledge RAG capability flag in
          backend configuration to ingest, approve, and query tenant SOP citations.
        </p>
      </section>
    );
  }

  async function handleCreateSop(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const aclRoles = aclRolesInput
        .split(",")
        .map((r) => r.trim())
        .filter(Boolean);
      const created = await createKnowledgeDocument(token, tenantId, {
        title: title.trim(),
        doc_category: category,
        acl_roles: aclRoles.length > 0 ? aclRoles : DEFAULT_ACL_ROLES,
        content,
      });
      setTitle("");
      setContent("");
      setStatusMessage(
        `Created draft SOP "${created.title}" v${created.doc_version} (${created.chunk_count} chunks). Awaiting distinct MFA approver.`,
      );
      await onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to create SOP draft");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApprove(doc: KnowledgeDocumentOut) {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const approved = await approveKnowledgeDocument(
        token,
        tenantId,
        doc.id,
        doc.doc_version,
        doc.source_sha256,
      );
      setStatusMessage(
        `Approved SOP "${approved.title}" v${approved.doc_version}; ${approved.chunk_count} chunks active for scoped retrieval.`,
      );
      await onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to approve SOP");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRevoke(doc: KnowledgeDocumentOut) {
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const revoked = await revokeKnowledgeDocument(
        token,
        tenantId,
        doc.id,
        "Revoked from workspace SOP governance console",
      );
      setStatusMessage(
        `Revoked SOP "${revoked.title}" and immediately purged all vector/keyword chunks.`,
      );
      await onRefresh();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Failed to revoke SOP");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleQuery(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const res = await queryKnowledgeRag(token, tenantId, queryText.trim(), 3);
      setQueryResult(res);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Knowledge query failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="knowledge-query-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-4"
      >
        <div>
          <h2 id="knowledge-query-heading" className="text-base font-semibold text-slate-900">
            Tenant-Isolated SOP &amp; Guidance Assistant (FR-28 · ACL-Before-Ranking)
          </h2>
          <p className="mt-1 text-xs text-slate-600">
            Searches only approved, non-revoked SOP chunks authorized for your role (
            <code>{role}</code>). Live rates, shipment status, and financial totals abstain to
            authoritative services.
          </p>
        </div>

        <form onSubmit={handleQuery} className="flex flex-col gap-2 sm:flex-row">
          <label htmlFor="sop-query-input" className="sr-only">
            Ask a tenant SOP or service guidance question
          </label>
          <input
            id="sop-query-input"
            type="text"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="e.g., What packaging controls apply to lithium UN3481 shipments?"
            required
            className="min-w-0 flex-1 rounded border border-slate-300 px-3 py-2 text-sm text-slate-900"
          />
          <button
            type="submit"
            disabled={submitting || !queryText.trim()}
            className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Ask SOP RAG
          </button>
        </form>

        {statusMessage ? (
          <p role="status" className="rounded border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
            {statusMessage}
          </p>
        ) : null}
        {errorMessage ? (
          <p role="alert" className="rounded border border-rose-200 bg-rose-50 p-3 text-xs text-rose-900">
            {errorMessage}
          </p>
        ) : null}

        {queryResult ? (
          <div
            className={`rounded border p-4 space-y-3 ${
              queryResult.abstained
                ? "border-amber-200 bg-amber-50 text-amber-950"
                : "border-slate-200 bg-slate-50 text-slate-900"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold">
                {queryResult.abstained
                  ? `Abstained (${queryResult.abstention_reason ?? "INSUFFICIENT_EVIDENCE"})`
                  : `Grounded Citations (${queryResult.citations.length})`}
              </span>
              <span className="text-slate-600">Mode: {queryResult.retrieval_mode}</span>
            </div>
            <p className="whitespace-pre-line text-sm">{queryResult.answer}</p>
            {queryResult.citations.length > 0 ? (
              <ul className="space-y-2 border-t border-slate-200 pt-2">
                {queryResult.citations.map((cit) => (
                  <li key={cit.chunk_id} className="rounded bg-white p-2.5 text-xs border border-slate-200">
                    <p className="font-semibold text-slate-900">
                      {cit.document_title} · v{cit.doc_version} · p.{cit.page_number}
                      {cit.section_heading ? ` · ${cit.section_heading}` : ""} (score:{" "}
                      {cit.relevance_score.toFixed(2)})
                    </p>
                    <p className="mt-1 text-slate-700">{cit.excerpt}</p>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
      </section>

      <section
        aria-labelledby="knowledge-docs-heading"
        className="rounded-lg border border-slate-200 bg-white p-5 shadow-xs space-y-4"
      >
        <h3 id="knowledge-docs-heading" className="text-base font-semibold text-slate-900">
          Tenant Knowledge Corpus ({documents.length})
        </h3>
        <div tabIndex={0} className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
            <thead className="bg-slate-50 text-slate-700">
              <tr>
                <th scope="col" className="px-3 py-2 font-semibold">Title</th>
                <th scope="col" className="px-3 py-2 font-semibold">Category</th>
                <th scope="col" className="px-3 py-2 font-semibold">Version</th>
                <th scope="col" className="px-3 py-2 font-semibold">Status</th>
                <th scope="col" className="px-3 py-2 font-semibold">ACL Roles</th>
                <th scope="col" className="px-3 py-2 font-semibold">Chunks</th>
                <th scope="col" className="px-3 py-2 font-semibold">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {documents.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-3 py-4 text-slate-600">
                    No SOP documents visible for role {role}.
                  </td>
                </tr>
              ) : (
                documents.map((doc) => (
                  <tr key={doc.id}>
                    <td className="px-3 py-2 font-medium text-slate-900">{doc.title}</td>
                    <td className="px-3 py-2 text-slate-700">{doc.doc_category}</td>
                    <td className="px-3 py-2 text-slate-700">v{doc.doc_version}</td>
                    <td className="px-3 py-2 text-slate-700">{doc.status}</td>
                    <td className="px-3 py-2 text-slate-700">{doc.acl_roles.join(", ")}</td>
                    <td className="px-3 py-2 text-slate-700">{doc.chunk_count}</td>
                    <td className="px-3 py-2 space-x-2 whitespace-nowrap">
                      {canApprove && doc.status === "draft" ? (
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => handleApprove(doc)}
                          className="rounded bg-emerald-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
                        >
                          Approve
                        </button>
                      ) : null}
                      {canRevoke && doc.status !== "revoked" ? (
                        <button
                          type="button"
                          disabled={submitting}
                          onClick={() => handleRevoke(doc)}
                          className="rounded bg-rose-700 px-2.5 py-1 text-xs font-medium text-white hover:bg-rose-800 disabled:opacity-50"
                        >
                          Revoke
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {canAuthor ? (
          <form onSubmit={handleCreateSop} className="space-y-3 border-t border-slate-200 pt-4">
            <h4 className="text-sm font-semibold text-slate-900">Author Draft SOP / Policy</h4>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="sop-title-input" className="block text-xs font-medium text-slate-700">
                  Document Title
                </label>
                <input
                  id="sop-title-input"
                  type="text"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  required
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                />
              </div>
              <div>
                <label htmlFor="sop-cat-select" className="block text-xs font-medium text-slate-700">
                  Category
                </label>
                <select
                  id="sop-cat-select"
                  value={category}
                  onChange={(e) =>
                    setCategory(
                      e.target.value as "sop" | "policy" | "service_guidance" | "quote_precedent",
                    )
                  }
                  className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
                >
                  <option value="sop">sop</option>
                  <option value="policy">policy</option>
                  <option value="service_guidance">service_guidance</option>
                  <option value="quote_precedent">quote_precedent</option>
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="sop-acl-input" className="block text-xs font-medium text-slate-700">
                ACL Allowed Roles (comma-separated)
              </label>
              <input
                id="sop-acl-input"
                type="text"
                value={aclRolesInput}
                onChange={(e) => setAclRolesInput(e.target.value)}
                required
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sop-content-input" className="block text-xs font-medium text-slate-700">
                SOP / Guidance Content (supports [Page N] and # Heading markers)
              </label>
              <textarea
                id="sop-content-input"
                rows={4}
                value={content}
                onChange={(e) => setContent(e.target.value)}
                required
                className="mt-1 w-full rounded border border-slate-300 px-2.5 py-1.5 text-sm"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="rounded bg-slate-900 px-4 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              Create Draft SOP
            </button>
          </form>
        ) : null}
      </section>
    </div>
  );
}
