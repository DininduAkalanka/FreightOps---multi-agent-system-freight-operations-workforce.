"use client";

import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { appendPage } from "@/lib/admin-workspace";
import type { CursorPage } from "@/lib/api-client";

/** Cursor-paged list. `fetchPage` must be stable; a newer request always supersedes an older one. */
export function usePagedList<T extends { id: string }>(
  fetchPage: (cursor: string | null) => Promise<CursorPage<T>>,
  fallbackError: string,
) {
  const [items, setItems] = useState<T[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const requestSeq = useRef(0);
  const statusRef = useRef<HTMLParagraphElement>(null);

  const load = useCallback(
    async (fromCursor: string | null) => {
      const seq = ++requestSeq.current;
      setLoading(true);
      setError(null);
      try {
        const page = await fetchPage(fromCursor);
        if (seq !== requestSeq.current) return;
        // The button disappears after the last page, so move keyboard focus somewhere meaningful.
        if (fromCursor !== null && page.next_cursor === null) statusRef.current?.focus();
        setItems((current) => (fromCursor === null ? page.items : appendPage(current, page.items)));
        setCursor(page.next_cursor);
      } catch (err) {
        if (seq !== requestSeq.current) return;
        setError(err instanceof Error ? err.message : fallbackError);
      } finally {
        if (seq === requestSeq.current) setLoading(false);
      }
    },
    [fetchPage, fallbackError],
  );

  useEffect(() => {
    // A different source (filter or workspace) must never show the previous source's rows.
    setItems([]);
    setCursor(null);
    void load(null);
    return () => {
      requestSeq.current += 1;
    };
  }, [load]);

  return { items, cursor, loading, error, load, statusRef };
}

interface ListControlsProps {
  noun: string;
  list: {
    items: readonly unknown[];
    cursor: string | null;
    loading: boolean;
    error: string | null;
    load: (cursor: string | null) => Promise<void>;
    statusRef: RefObject<HTMLParagraphElement | null>;
  };
}

export function ListControls({ noun, list }: ListControlsProps) {
  const { items, cursor, loading, error, load, statusRef } = list;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
      <p ref={statusRef} tabIndex={-1} aria-live="polite" className="text-slate-600">
        {loading
          ? `Loading ${noun}...`
          : error
            ? `${items.length} ${noun} loaded; the list may be incomplete.`
            : `Showing ${items.length} ${noun}${cursor ? "; more available." : "."}`}
      </p>
      {cursor ? (
        <button
          type="button"
          disabled={loading}
          onClick={() => void load(cursor)}
          className="rounded border border-slate-300 px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
        >
          Load more {noun}
        </button>
      ) : null}
      {error ? (
        <p role="alert" className="font-medium text-red-700">
          {error}
        </p>
      ) : null}
    </div>
  );
}
