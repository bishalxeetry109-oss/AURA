# LSP rename symbol

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`_

Pressing `F2` (Rename Symbol) now tries the active language server's
`textDocument/rename` first. A returned WorkspaceEdit is applied through the
same path as Quick Fix, updating every open buffer (marked dirty) and writing
unopened files, so cross-file renames come from the server when available.

`CodeEditor.lsp_rename(line, column, new_name)` handles the request with a 4 s
timeout and 1-based to 0-based conversion. When the server is unavailable or
returns no edit, the existing local whole-word rename fallback runs.

Tests: `tests/ui/test_lsp_rename.py`.
