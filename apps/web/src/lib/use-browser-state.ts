"use client";

import { useEffect, useId, useSyncExternalStore } from "react";
import {
  confirmDiscardUnsavedChanges,
  workspaceUnsavedChanges,
} from "./unsaved-changes";

function subscribeToConnectivity(onChange: () => void): () => void {
  window.addEventListener("online", onChange);
  window.addEventListener("offline", onChange);
  return () => {
    window.removeEventListener("online", onChange);
    window.removeEventListener("offline", onChange);
  };
}

/**
 * Browser connectivity as reported by `navigator.onLine`.
 *
 * Assumes online during server rendering so hydration never starts in an offline state.
 * `navigator.onLine === true` does not prove the API is reachable; request failures are still
 * reported per action as typed `network` problems.
 */
export function useOnlineStatus(): boolean {
  return useSyncExternalStore(
    subscribeToConnectivity,
    () => navigator.onLine,
    () => true,
  );
}

/**
 * Register a panel's draft state so workspace navigation and page unload warn before discarding.
 */
export function useUnsavedChangesGuard(dirty: boolean): void {
  const id = useId();

  useEffect(() => {
    workspaceUnsavedChanges.set(id, dirty);
    return () => workspaceUnsavedChanges.set(id, false);
  }, [id, dirty]);

  useEffect(() => {
    if (!dirty) return;
    const handleBeforeUnload = (event: BeforeUnloadEvent) => {
      // Browsers show their own generic prompt; custom text is ignored by design.
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [dirty]);
}

/** Ask before in-app navigation that would discard an unsaved draft. */
export function confirmWorkspaceNavigation(): boolean {
  return confirmDiscardUnsavedChanges(workspaceUnsavedChanges, (message) =>
    window.confirm(message),
  );
}
