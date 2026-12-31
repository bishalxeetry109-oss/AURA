# Find All References

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`_

**Go ▸ Find All References** (`Shift+F12`) queries the active editor's LSP
client for `textDocument/references` at the cursor, normalizes each location
to path/line/column, and shows a picker; selecting an entry opens that file at
the target line.

`CodeEditor.references(line, column)` performs the request (with a 4 s timeout
and 0-based conversion) and returns normalized dicts. Deduplicates repeated
locations before showing the picker.

Tests: `tests/ui/test_lsp_references.py`.
