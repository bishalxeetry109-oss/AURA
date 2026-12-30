# Editor file drop

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/widgets/editor_tabs.py`_

Dropping one or more files from the OS file manager or Explorer onto the
native editor opens them as editor tabs (existing files are focused, not
duplicated).

- `CodeEditorWidget` intercepts URL mime drops, normalizes local paths and
  emits `files_dropped`; internal text drag/drop still falls through to Qt.
- `CodeEditor` relays the signal, and `EditorTabs._open_dropped_files` opens
  each file through `open_file`.

Tests: `tests/ui/test_editor_file_drop.py`.
