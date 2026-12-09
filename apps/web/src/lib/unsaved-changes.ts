/**
 * Unsaved-changes tracking shared by editable panels and workspace navigation.
 *
 * Panels report whether they hold an unsaved draft; navigation that would unmount a panel
 * (tab switch, tenant switch, persona sign-in, inspecting another record) asks for explicit
 * confirmation first. Dependency-free so it can be unit tested directly with `node --test`.
 */

export const UNSAVED_CHANGES_PROMPT =
  "You have unsaved changes on this screen. Leave and discard them?";

export interface UnsavedChangesRegistry {
  /** Record whether the source identified by `id` currently holds an unsaved draft. */
  set(id: string, dirty: boolean): void;
  hasUnsavedChanges(): boolean;
}

export function createUnsavedChangesRegistry(): UnsavedChangesRegistry {
  const dirtySources = new Set<string>();
  return {
    set(id, dirty) {
      if (dirty) {
        dirtySources.add(id);
      } else {
        dirtySources.delete(id);
      }
    },
    hasUnsavedChanges() {
      return dirtySources.size > 0;
    },
  };
}

/**
 * Return true when navigation may proceed: nothing is unsaved, or the user confirmed discarding.
 */
export function confirmDiscardUnsavedChanges(
  registry: UnsavedChangesRegistry,
  confirmFn: (message: string) => boolean,
): boolean {
  if (!registry.hasUnsavedChanges()) return true;
  return confirmFn(UNSAVED_CHANGES_PROMPT);
}

/** Process-wide registry used by the workspace UI. */
export const workspaceUnsavedChanges = createUnsavedChangesRegistry();
