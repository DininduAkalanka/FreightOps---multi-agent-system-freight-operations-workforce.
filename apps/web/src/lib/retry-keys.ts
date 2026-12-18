/**
 * Retry keys for create requests the server makes retry-safe (`Idempotency-Key`).
 *
 * One key belongs to one intended change: the same body to the same route in the same
 * workspace. Sending it again (a double click, or a retry after a lost answer) reuses the key,
 * so the server creates once and returns the first result. Answers that prove the change is
 * settled release the key, so a later identical create on purpose is a new one. Answers that
 * leave it unknown keep the key. Dependency-free so it can be unit tested with `node --test`.
 */

/** At most this many unsettled changes are remembered; the oldest is forgotten first. */
const DEFAULT_LIMIT = 50;

export interface RetryKeys {
  /** The key for this change, made on first use. */
  keyFor(scope: string): string;
  /** Forget the key once the change is settled. */
  release(scope: string): void;
}

export function createRetryKeys(limit = DEFAULT_LIMIT): RetryKeys {
  const keys = new Map<string, string>();
  return {
    keyFor(scope) {
      const known = keys.get(scope);
      if (known) return known;
      const key = globalThis.crypto.randomUUID();
      keys.set(scope, key);
      while (keys.size > limit) {
        const oldest = keys.keys().next().value;
        if (oldest === undefined) break;
        keys.delete(oldest);
      }
      return key;
    },
    release(scope) {
      keys.delete(scope);
    },
  };
}

/**
 * Whether an answer proves the change is settled. 2xx: created. Other 4xx: refused, nothing
 * kept. 409 and 5xx leave the outcome unknown (for example a request still in progress), so the
 * key is kept and a retry cannot create twice.
 */
export function releasesKey(status: number): boolean {
  return status < 500 && status !== 409;
}

type Send = (input: string, init: RequestInit) => Promise<Response>;

/** Send a create with the key for its change; a transport failure keeps the key. */
export async function retrySafeFetch(
  keys: RetryKeys,
  input: string,
  init: RequestInit,
  send: Send,
): Promise<Response> {
  const headers = { ...(init.headers as Record<string, string> | undefined) };
  const body = typeof init.body === "string" ? init.body : "";
  const scope = [init.method ?? "GET", input, headers["X-Tenant-ID"] ?? "", body].join("\n");
  const key = keys.keyFor(scope);
  const response = await send(input, { ...init, headers: { ...headers, "Idempotency-Key": key } });
  if (releasesKey(response.status)) keys.release(scope);
  return response;
}
