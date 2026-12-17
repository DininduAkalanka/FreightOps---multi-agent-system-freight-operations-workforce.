/**
 * Keeps late answers out of the workspace on screen.
 *
 * Signing in or switching workspace starts a new view. A load started for an earlier view may
 * still answer afterwards, and a screen left behind may still finish an action; their results
 * must be dropped, or one workspace's records would show under another. Dependency-free so it
 * can be unit tested with `node --test`.
 */

/** Names one signed-in workspace: the same tenant under another sign-in is another workspace. */
export function workspaceKey(token: string, tenantId: string): string {
  return `${tenantId}\n${token}`;
}

export interface WorkspaceView {
  /** Start a new view with no workspace yet; every earlier `capture` reports out of date. */
  replace(): void;
  /** Name the workspace the current view is for, once it is known. */
  show(workspace: string): void;
  /** Whether the current view is for this workspace. */
  shows(workspace: string): boolean;
  /**
   * Remember the view a load starts in. The result is true while that view is current and,
   * when a workspace is given, while the view is for that workspace.
   */
  capture(workspace?: string): () => boolean;
}

export function createWorkspaceView(): WorkspaceView {
  let current = 0;
  let shown = "";
  return {
    replace() {
      current += 1;
      shown = "";
    },
    show(workspace) {
      shown = workspace;
    },
    shows(workspace) {
      return workspace !== "" && workspace === shown;
    },
    capture(workspace) {
      const started = current;
      return () => started === current && (workspace === undefined || workspace === shown);
    },
  };
}
