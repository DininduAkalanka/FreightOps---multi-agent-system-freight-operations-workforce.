/**
 * Document upload pre-checks (FR-05: PDF, PNG, JPEG, EML and CSV through quarantine).
 *
 * These checks only save the user a wasted upload. The server is the authority: it re-checks
 * size, inspects the real bytes, scans for malware and blocks anything unsafe or mislabelled.
 * Dependency-free so it can be unit tested with `node --test`.
 */

/** Matches the server's default `max_upload_bytes`. */
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const MAX_FILENAME_LENGTH = 255;

/**
 * Media types by extension. The browser's own guess is not used: it depends on the software
 * installed on the user's computer (for example, CSV is often reported as a spreadsheet type).
 */
const MIME_BY_EXTENSION: Record<string, string> = {
  pdf: "application/pdf",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  eml: "message/rfc822",
  csv: "text/csv",
};

/** Value for the file input's `accept` attribute (a convenience filter, not a control). */
export const UPLOAD_ACCEPT = Object.keys(MIME_BY_EXTENSION)
  .map((extension) => `.${extension}`)
  .join(",");

/** Roles the API permits to upload documents. */
const UPLOAD_ROLES: readonly string[] = ["coordinator"];

/** Display gate only: the server enforces the same role on every request. */
export function canUploadDocuments(role: string): boolean {
  return UPLOAD_ROLES.includes(role);
}

export type UploadCheck = { ok: true; mime: string } | { ok: false; reason: string };

export function checkUploadFile(file: { name: string; size: number }): UploadCheck {
  const dot = file.name.lastIndexOf(".");
  const extension = dot > 0 ? file.name.slice(dot + 1).toLowerCase() : "";
  const mime = Object.prototype.hasOwnProperty.call(MIME_BY_EXTENSION, extension)
    ? MIME_BY_EXTENSION[extension]
    : undefined;
  if (mime === undefined) {
    return { ok: false, reason: "Only PDF, PNG, JPEG, EML and CSV files can be uploaded." };
  }
  if (file.name.length > MAX_FILENAME_LENGTH) {
    return { ok: false, reason: "The file name is too long (maximum 255 characters)." };
  }
  if (file.size <= 0) {
    return { ok: false, reason: "The file is empty." };
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return { ok: false, reason: "The file is larger than 20 MB." };
  }
  return { ok: true, mime };
}
