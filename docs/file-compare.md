# Select for Compare / Compare with Selected

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/project_explorer.py`, `src/aura/ui/main_window.py`_

VS Code's two-step file comparison from the Explorer.

## Behaviour

- The Explorer file context menu gains **Select for Compare** and **Compare
  with Selected**.
- Select marks a file as the compare source (status bar confirms the choice);
  Compare with Selected diffs that file against the chosen one and opens the
  result in a normal diff tab titled `a.txt ↔ b.txt` through the existing
  `EditorTabs.open_diff` viewer.
- Identical files still open a compare tab with a `No differences between …`
  message. Choosing the source itself or comparing without a selected source
  posts a status-bar hint instead of opening a tab, and the selection is
  cleared after a successful compare.

## Tests

`tests/ui/test_file_compare.py` — comparing without a selection is a guarded
no-op, and comparing two files opens a diff tab with the combined title
(including the identical-files case).

## Compare Active File with Clipboard

File menu → **Compare with Clipboard** (palette:
`File: Compare Active File with Clipboard`) diffs the active editor buffer
against the system clipboard and opens the result in a `name ↔ Clipboard`
diff tab. An empty clipboard shows a status-bar hint instead of opening a tab.
Tests: `tests/ui/test_compare_clipboard.py` (1 passed).
