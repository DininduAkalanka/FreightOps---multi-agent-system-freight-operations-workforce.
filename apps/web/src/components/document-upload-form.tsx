"use client";

import { useRef, useState, type FormEvent } from "react";
import { uploadDocument } from "@/lib/api-client";
import { UPLOAD_ACCEPT, checkUploadFile } from "@/lib/document-upload";
import { useUnsavedChangesGuard } from "@/lib/use-browser-state";

interface DocumentUploadFormProps {
  token: string;
  tenantId: string;
  /** Called after every attempt: a blocked upload is also recorded and listed. */
  onUploadFinished: () => Promise<void>;
}

export function DocumentUploadForm({ token, tenantId, onUploadFinished }: DocumentUploadFormProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const uploadingRef = useRef(false);
  const [uploading, setUploading] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Leaving mid-upload would hide whether the file was accepted or blocked.
  useUnsavedChangesGuard(uploading);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploadingRef.current) return;
    setStatusMessage(null);
    setErrorMessage(null);
    const file = inputRef.current?.files?.[0];
    if (!file) {
      setErrorMessage("Choose a file to upload.");
      return;
    }
    const check = checkUploadFile(file);
    if (!check.ok) {
      setErrorMessage(check.reason);
      return;
    }
    uploadingRef.current = true;
    setUploading(true);
    try {
      await uploadDocument(token, tenantId, file, check.mime);
      if (inputRef.current) inputRef.current.value = "";
      setStatusMessage(`Uploaded ${file.name}. The security scan passed.`);
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Document upload failed");
    } finally {
      uploadingRef.current = false;
      setUploading(false);
    }
    await onUploadFinished();
  }

  return (
    <form
      onSubmit={handleSubmit}
      aria-label="Upload a document"
      className="mt-3 rounded border border-slate-200 bg-slate-50 p-4"
    >
      <label htmlFor="document-upload-file" className="block text-xs font-medium text-slate-700">
        Upload a document
      </label>
      <p id="document-upload-help" className="mt-0.5 text-xs text-slate-600">
        PDF, PNG, JPEG, EML or CSV, up to 20 MB. Every file is security scanned before use.
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <input
          ref={inputRef}
          id="document-upload-file"
          type="file"
          accept={UPLOAD_ACCEPT}
          disabled={uploading}
          aria-describedby="document-upload-help"
          className="max-w-full text-xs text-slate-800"
        />
        <button
          type="submit"
          aria-disabled={uploading}
          className="rounded bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
        >
          {uploading ? "Uploading…" : "Upload document"}
        </button>
      </div>
      {errorMessage ? (
        <p role="alert" className="mt-2 text-xs font-medium text-red-700">
          {errorMessage}
        </p>
      ) : null}
      <p aria-live="polite" className="mt-2 text-xs font-medium text-emerald-800">
        {statusMessage}
      </p>
    </form>
  );
}
