# Multi-Root Workspaces UI

The workspace backend already tracked multiple roots; the Explorer now surfaces
them.

## Explorer folder strip

- `ProjectExplorer.set_roots(roots)` accepts one or more workspace folders.
  `set_root(str)` remains as a single-root wrapper.
- When more than one root is open, a compact chip strip
  (`QWidget#workspaceFolders`) appears above the filter bar. Each chip
  (`QToolButton#workspaceFolderChip`) shows the folder name; clicking switches
  the file tree to that root and marks the active chip.
- Right-click a chip → **Remove Folder from Workspace** emits
  `workspace_folder_removed`; removal stays disabled while only one root is
  open.
- `reveal_path` switches to the root that contains the target before expanding,
  so revealing an editor file from another folder works.
- `workspace_roots()` exposes the current folder list.

## Main window wiring

- `open_workspace` now calls `explorer.set_roots(...)` so all active roots show
  as chips after an additional folder is added.
- `open_additional_workspace` refreshes Explorer, Search, and the chip strip,
  and raises a notification.
- `_remove_workspace_folder(path)` removes a root via
  `state.workspace.close(path)` and refreshes Explorer, Search, and status
  output.

## Tests

`tests/ui/test_multiroot_workspace.py` covers chip switching, reveal-path root
switching, and adding/removing a workspace folder from `MainWindow`.
