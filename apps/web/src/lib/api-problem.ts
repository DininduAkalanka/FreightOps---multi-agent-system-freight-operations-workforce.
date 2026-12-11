/**
 * RFC 9457 problem-details parsing for user-facing API errors.
 *
 * Converts failed API responses into a typed {@link ApiProblemError} so every screen shows the
 * backend's safe reason code and detail, a retry hint for rate limits, and a support reference
 * (trace ID), instead of a bare status code or raw response body. Dependency-free on purpose so
 * it can be unit tested directly with `node --test`.
 */

export type ApiErrorKind =
  | "unauthenticated"
  | "permission_denied"
  | "not_found"
  | "conflict"
  | "validation"
  | "rate_limited"
  | "quota_paused"
  | "unavailable"
  | "server_error"
  | "network"
  | "unknown";

export interface HeaderLookup {
  get(name: string): string | null;
}

const MAX_DETAIL_LENGTH = 300;
const MAX_RETRY_AFTER_SECONDS = 86_400;
const CODE_PATTERN = /^[A-Z][A-Z0-9_]{0,63}$/;
const TRACE_ID_PATTERN = /^[A-Za-z0-9._:-]{1,64}$/;

const KIND_HINTS: Record<ApiErrorKind, string> = {
  unauthenticated: "Your session is no longer valid. Sign in again.",
  permission_denied: "Your role does not permit this action.",
  not_found: "The record was not found or is not visible in this workspace.",
  conflict: "The record changed since it was loaded. Reload and try again.",
  validation: "Check the entered values and try again.",
  rate_limited: "Too many requests were sent.",
  quota_paused:
    "AI processing is paused for this workspace. Manual workflows remain available.",
  unavailable: "A dependent service is temporarily unavailable.",
  server_error: "An unexpected server error occurred.",
  network:
    "The FreightOps API could not be reached. Check your connection, then reload to confirm the current state before retrying.",
  unknown: "The request could not be completed.",
};

export interface ApiFieldError {
  field: string;
  reason: string;
}

const MAX_FIELD_ERRORS = 101;

/** Field-level problems from the body; malformed entries are skipped. */
function parseFieldErrors(value: unknown): ApiFieldError[] {
  if (!Array.isArray(value)) return [];
  const errors: ApiFieldError[] = [];
  for (const entry of value.slice(0, MAX_FIELD_ERRORS) as unknown[]) {
    if (entry === null || typeof entry !== "object") continue;
    const record = entry as Record<string, unknown>;
    const field = cleanText(record.field, 120);
    const reason = cleanText(record.reason, 200);
    if (field !== null && reason !== null) errors.push({ field, reason });
  }
  return errors;
}

export class ApiProblemError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly code: string | null;
  readonly detail: string | null;
  readonly traceId: string | null;
  readonly retryAfterSeconds: number | null;
  readonly fieldErrors: readonly ApiFieldError[];

  constructor(init: {
    message: string;
    status: number;
    kind: ApiErrorKind;
    code: string | null;
    detail: string | null;
    traceId: string | null;
    retryAfterSeconds: number | null;
    fieldErrors?: readonly ApiFieldError[];
  }) {
    super(init.message);
    this.name = "ApiProblemError";
    this.status = init.status;
    this.kind = init.kind;
    this.code = init.code;
    this.detail = init.detail;
    this.traceId = init.traceId;
    this.retryAfterSeconds = init.retryAfterSeconds;
    this.fieldErrors = init.fieldErrors ?? [];
  }
}

export function classifyApiError(status: number, code: string | null): ApiErrorKind {
  if (status === 429) {
    return code === "AI_QUOTA_EXCEEDED" ? "quota_paused" : "rate_limited";
  }
  if (status === 401) return "unauthenticated";
  if (status === 403) return "permission_denied";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 400 || status === 413 || status === 415 || status === 422) {
    return "validation";
  }
  if (status === 503) return "unavailable";
  if (status >= 500) return "server_error";
  return "unknown";
}

/** Parse an HTTP `Retry-After` value (delta-seconds or HTTP-date) into whole seconds. */
export function parseRetryAfter(value: string | null, nowMs: number = Date.now()): number | null {
  if (value === null) return null;
  const trimmed = value.trim();
  if (trimmed === "") return null;
  if (/^\d+$/.test(trimmed)) {
    return Math.min(Number(trimmed), MAX_RETRY_AFTER_SECONDS);
  }
  const dateMs = Date.parse(trimmed);
  if (Number.isNaN(dateMs)) return null;
  return Math.min(Math.max(0, Math.ceil((dateMs - nowMs) / 1000)), MAX_RETRY_AFTER_SECONDS);
}

function cleanText(value: unknown, maxLength: number): string | null {
  if (typeof value !== "string") return null;
  // Replace control characters and collapse whitespace; rendering stays plain text (React escapes).
  const withoutControls = Array.from(value, (ch) => {
    const codePoint = ch.charCodeAt(0);
    return codePoint < 0x20 || codePoint === 0x7f ? " " : ch;
  }).join("");
  const normalized = withoutControls.replace(/\s+/g, " ").trim();
  if (normalized === "") return null;
  return normalized.length > maxLength ? `${normalized.slice(0, maxLength - 1)}…` : normalized;
}

function cleanTraceId(value: unknown): string | null {
  const text = cleanText(value, 64);
  return text !== null && TRACE_ID_PATTERN.test(text) ? text : null;
}

/** Build a typed error from an already-read response body (pure; used by tests and client). */
export function buildApiProblemError(
  action: string,
  status: number,
  body: unknown,
  headers: HeaderLookup,
): ApiProblemError {
  const record =
    body !== null && typeof body === "object" && !Array.isArray(body)
      ? (body as Record<string, unknown>)
      : {};
  const rawCode = record.code;
  const code = typeof rawCode === "string" && CODE_PATTERN.test(rawCode) ? rawCode : null;
  const detail = cleanText(record.detail, MAX_DETAIL_LENGTH);
  const traceId = cleanTraceId(record.trace_id) ?? cleanTraceId(headers.get("X-Request-ID"));
  const retryAfterSeconds = parseRetryAfter(headers.get("Retry-After"));
  const kind = classifyApiError(status, code);

  let message = `${action} failed (${status}${code ? ` ${code}` : ""}): ${detail ?? KIND_HINTS[kind]}`;
  if ((kind === "rate_limited" || kind === "quota_paused") && retryAfterSeconds !== null) {
    message += ` Retry in ${retryAfterSeconds}s.`;
  }
  if (traceId !== null) {
    message += ` Reference: ${traceId}.`;
  }

  return new ApiProblemError({
    message,
    status,
    kind,
    code,
    detail,
    traceId,
    retryAfterSeconds,
    fieldErrors: parseFieldErrors(record.errors),
  });
}

/** Read a failed fetch Response (JSON problem bodies only; raw text/HTML is never surfaced). */
export async function toApiProblemError(
  action: string,
  response: Response,
): Promise<ApiProblemError> {
  let body: unknown = null;
  const contentType = response.headers.get("content-type") ?? "";
  if (/\bjson\b/i.test(contentType)) {
    try {
      body = await response.json();
    } catch {
      body = null;
    }
  }
  return buildApiProblemError(action, response.status, body, response.headers);
}

/** Status used for requests that never produced an HTTP response (offline, DNS, CORS, reset). */
export const NETWORK_ERROR_STATUS = 0;

/** Build a typed error for a request that failed before any HTTP response was received. */
export function buildNetworkProblemError(action: string): ApiProblemError {
  return new ApiProblemError({
    message: `${action} failed (network): ${KIND_HINTS.network}`,
    status: NETWORK_ERROR_STATUS,
    kind: "network",
    code: null,
    detail: null,
    traceId: null,
    retryAfterSeconds: null,
  });
}

function isAbortError(error: unknown): boolean {
  return (
    error !== null &&
    typeof error === "object" &&
    "name" in error &&
    (error as { name: unknown }).name === "AbortError"
  );
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

/**
 * `fetch` wrapper that converts transport failures into a typed `network` problem.
 *
 * Caller-initiated aborts are rethrown unchanged so cancellation is never reported as an outage.
 * The browser's raw error text is not surfaced; it can contain internal hostnames.
 */
export async function fetchOrNetworkProblem(
  action: string,
  input: string,
  init?: RequestInit,
  fetchImpl: FetchLike = (url, options) => globalThis.fetch(url, options),
): Promise<Response> {
  try {
    return await fetchImpl(input, init);
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw buildNetworkProblemError(action);
  }
}
