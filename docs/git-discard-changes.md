# Discard Changes

Source Control file context menu now has **Discard Changes…**.

- Confirms before discarding (`Yes`/`No`, default `No`).
- Tracked files are restored to `HEAD` in both the index and worktree via
  `git restore --staged --worktree`.
- Untracked files are deleted from the workspace.
- Errors are shown in the Git panel status line and the panel refreshes after
  the operation.

Implementation: `GitAdapter.discard_changes()` in
`src/aura/integrations/git.py` and `GitPanel._discard_changes()`.
Tests: `tests/unit/test_git_adapter.py`.
