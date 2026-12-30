# Quick Fix (LSP code actions)

_Date: 2026-12-24 · Scope: `src/aura/core/lsp_edits.py`,
`src/aura/ui/widgets/code_editor.py`, `src/aura/ui/main_window.py`_

**Edit ▸ Quick Fix…** (`Ctrl+.`) and the Command Palette ask the active LSP
client for `textDocument/codeAction` results at the cursor, show a title picker,
and apply the chosen action's `WorkspaceEdit`.

- `CodeEditor.code_actions(line, column)` queries the client.
- `CodeEditor.apply_code_action(action)` applies `changes` and
  `documentChanges` edits via `aura.core.lsp_edits.apply_text_edits`, updating
  open editor buffers (marked dirty) or writing unopened files directly.
- `apply_text_edits` handles multiple ranges in reverse offset order (0-based
  LSP positions).

Actions without an edit (server-side `command` only) are reported as not
applicable. Tests: `tests/ui/test_lsp_code_actions.py`.
