/**
 * Keeps late answers out of the workspace on screen.
 *
 * Signing in or switching workspace starts a new view. A load started for an earlier view may
 * still answer afterwards; its result must be dropped, or one workspace's records would show
 * under another. Dependency-free so it can be unit tested with `node --test`.
 */
export interface WorkspaceView {
  /** Start a new view; every earlier `capture` then reports that it is out of date. */
  replace(): void;
  /** Remember the view a load starts in; the result is true while that view is still shown. */
  capture(): () => boolean;
}

export function createWorkspaceView(): WorkspaceView {
  let current = 0;
  return {
    replace() {
      current += 1;
    },
    capture() {
      const started = current;
      return () => started === current;
    },
  };
}
