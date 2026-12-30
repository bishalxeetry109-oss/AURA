# Delete All Left / Right

**Edit → Delete All Left / Delete All Right** (also in the command palette)
remove the text between the cursor and the start or end of the current line,
or remove the current selection when one exists — matching VS Code's
`deleteAllLeft` / `deleteAllRight` commands.

Implementation: `CodeEditorWidget.delete_all_left()` / `delete_all_right()` and
wrapper delegates in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_delete_all_side.py`.
