# Selection transforms

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`_

Selection menu and Command Palette gained quick text operations over the active
selection:

- Transform to Uppercase / Lowercase / Title Case
- Sort Lines Ascending / Descending (preserves a trailing newline)

Implemented by `CodeEditorWidget.transform_selection(mode)` and
`sort_selection_lines(descending)`; each returns False when there is no
selection (or fewer than two lines for sorting).

Tests: `tests/ui/test_editor_vscode_features.py::test_selection_transforms_and_sort_lines`.
