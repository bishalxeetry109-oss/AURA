# Duplicate Selection

**Edit → Duplicate Selection** (also in the command palette) repeats the
selected text immediately after itself and keeps the duplicated copy selected,
matching VS Code's duplicate-selection command.

Implementation: `CodeEditorWidget.duplicate_selection()` and wrapper delegate
in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_duplicate_selection.py`.
