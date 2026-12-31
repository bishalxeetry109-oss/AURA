# Editor diagnostics (squiggles and hover)

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`_

Native editor diagnostics from LSP/Problems now render as wavy underlines
coloured by severity (red error, amber warning, blue info, muted hint) and
explain themselves on hover.

- `CodeEditorWidget.set_diagnostics()` stores normalized ranges;
  `diagnostic_at(line, column)` resolves hits; `_paint_diagnostics()` draws
  squiggles over visible blocks.
- Hovering a diagnostic shows `message\nsource`; debug variable tooltips still
  take priority while a session is paused.
- `MainWindow._push_minimap_markers` forwards the grouped rich Problems rows to
  each open editor in addition to minimap markers.

Tests: `tests/ui/test_editor_diagnostics.py`.
