# Timeline view

_Date: 2026-12-24 · Scope: `src/aura/core/local_history.py`,
`src/aura/integrations/git.py`, `src/aura/ui/widgets/timeline_view.py`,
`src/aura/ui/widgets/explorer_panel.py`, `src/aura/ui/main_window.py`_

## Overview

The Explorer sidebar now shows a collapsible **TIMELINE** section below
**OUTLINE** for the active file, matching VS Code's Timeline view.

Events are merged and sorted newest first:

- **File saved** — local snapshots recorded whenever a file is saved
  (`EditorTabs.file_saved`, across all editor groups). Snapshots live under
  the app data directory (`AURA_DATA_DIR`-aware) in
  `local-history/<sha1-of-path>/<timestamp>.snapshot`, dedupe identical
  consecutive saves, and keep the newest 40 per file.
- **Git commits** — `git log --follow` for the file's workspace-relative path
  (`GitAdapter.file_log`), showing subject, short hash and author.

Clicking an event opens the Timeline diff dialog (`VersionDiffDialog`) with the
historical version on the left and the current file on the right. **Restore
This Version** writes the historical content back, reloads any open editor
group showing that file, refreshes the timeline and raises a notification.

## Tests

- `tests/unit/test_local_history.py` — record/dedupe/order/read/clear, the
  40-entry prune cap, and `GitAdapter.file_log` / `file_at_rev`.
- `tests/ui/test_timeline.py` — sorting, count/visibility, click emission and
  the restore flag in the diff dialog.
