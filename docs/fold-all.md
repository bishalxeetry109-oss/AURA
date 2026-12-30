# Fold All / Unfold All

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/code_editor.py`,
`src/aura/ui/main_window.py`_

View menu and Command Palette gained **Fold All** (`Ctrl+K, Ctrl+0`) and
**Unfold All** (`Ctrl+K, Ctrl+J`), forwarding to new
`CodeEditorWidget.fold_all()` / `unfold_all()` methods that recompute
indent-derived regions and fold/unfold every region at once.

Tests: `tests/ui/test_editor_vscode_features.py::test_fold_all_and_unfold_all`.
