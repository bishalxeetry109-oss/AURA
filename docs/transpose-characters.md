# Transpose Characters

**Edit → Transpose Characters** (also in the command palette) swaps the
character before the cursor with the one at the cursor and moves the cursor
right; at the end of a line it swaps the final two characters — matching VS
Code's `editor.action.transpose`.

Implementation: `CodeEditorWidget.transpose_characters()` and wrapper delegate
in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_transpose.py`.
