# LSP hover tooltips

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`_

The native editor now queries the language server for hover documentation
after a short hover delay:

- `CodeEditorWidget` emits `hover_requested(line, column)` when the pointer
  moves to a new cell and no debug variable or diagnostic tooltip is showing.
- `CodeEditor` debounces the request (350 ms), then runs
  `_HoverWorker` (a QThread calling `textDocument/hover`) off the GUI thread.
- `CodeEditorWidget.show_hover_tooltip()` displays the returned contents
  (string, `{value}` object, or list of marked strings) at the pointer.

Tests: `tests/ui/test_lsp_hover.py`.
