# Close Folder

File → **Close Folder** (also palette `File: Close Folder`) closes the open
workspace:

- prompts to save/discard dirty editors via the editor close flow (cancel aborts
  the close);
- stops the workspace watcher and clears `WorkspaceManager` roots;
- clears the Explorer tree and folder chips, the Search roots, resets the
  window title / project label to "No project", logs `Closed workspace`, and
  shows a status-bar confirmation.

Implementation: `MainWindow._close_workspace` in `src/aura/ui/main_window.py`.

Tests: `tests/ui/test_close_workspace.py` (1 passed).
