# Go to Definition to the Side

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/editor_tabs.py`, `src/aura/ui/main_window.py`_

VS Code's `Ctrl+K F12`: jump to the definition under the caret without leaving
the current file.

## Behaviour

- **Go → Go to Definition to the Side** (`Ctrl+K F12`, palette
  `Go: Go to Definition to the Side`).
- `EditorTabs.goto_definition_side()` resolves the identifier under the caret
  through the active editor's LSP bridge. When the definition resolves, the
  group emits `definition_side_requested(path, line)` instead of opening a
  tab in place; `MainWindow` handles that by opening the target in the side
  editor group (`_open_in_split_group`) at the definition line, showing the
  split if it was closed.
- If nothing resolves or no file is open, the regular Go to Definition (F12)
  path is untouched and a status hint is shown when there is no active editor.

## Tests

`tests/ui/test_definition_to_side.py` — opens a source file, stubs the LSP
definition result to a target file/line, and asserts the side group becomes
visible with the target open at line 2.
