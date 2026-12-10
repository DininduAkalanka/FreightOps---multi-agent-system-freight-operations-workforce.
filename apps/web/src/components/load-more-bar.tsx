"use client";

import { useRef, useState } from "react";

interface LoadMoreBarProps {
  noun: string;
  count: number;
  hasMore: boolean;
  loading: boolean;
  /** Resolves true when the last page was loaded. */
  onLoadMore: () => Promise<boolean>;
}

/** Paging controls for a list. Renders nothing while the whole list fits on one page. */
export function LoadMoreBar({ noun, count, hasMore, loading, onLoadMore }: LoadMoreBarProps) {
  const [used, setUsed] = useState(false);
  const statusRef = useRef<HTMLParagraphElement>(null);

  if (!hasMore && !used) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-3 text-xs">
      <p ref={statusRef} tabIndex={-1} aria-live="polite" className="text-slate-600">
        {loading
          ? `Loading more ${noun}…`
          : hasMore
            ? `Showing ${count} ${noun}. More are available.`
            : `Showing all ${count} ${noun}.`}
      </p>
      {hasMore ? (
        <button
          type="button"
          aria-disabled={loading}
          onClick={async () => {
            if (loading) return;
            setUsed(true);
            // The button disappears after the last page, so move keyboard focus to the status.
            if (await onLoadMore()) statusRef.current?.focus();
          }}
          className="rounded border border-slate-300 bg-white px-2.5 py-1 font-medium text-slate-800 hover:bg-slate-50"
        >
          Load more {noun}
        </button>
      ) : null}
    </div>
  );
}
