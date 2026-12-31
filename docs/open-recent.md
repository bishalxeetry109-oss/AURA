# Open Recent

File → **Open Recent** submenu lists up to ten recent workspaces from
`AppConfig.recent_workspaces` (populated by the workspace service on every
open/additional open).

- Entries show `folder — parent` with the full path as tooltip; clicking opens
  that workspace.
- Missing folders are filtered out.
- **Clear Recently Opened** empties `recent_workspaces` and `last_workspace`,
  saves config, and leaves a disabled `No recent workspaces` placeholder.
- The menu rebuilds after any workspace open.

Implementation: `MainWindow._rebuild_recent_menu` and
`_clear_recent_workspaces` in `src/aura/ui/main_window.py`.

The submenu also includes a **Recent Files** section from
`AppConfig.recent_files`, populated as files are activated in any editor group
(deduplicated, max 10). Clicking opens the file; Clear Recently Opened clears
both workspaces and files. Files are shown even when no recent workspace
exists.

Tests: `tests/ui/test_open_recent.py` and `tests/ui/test_recent_files.py`
(3 passed combined).
