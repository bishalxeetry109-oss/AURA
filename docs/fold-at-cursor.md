# Fold / Unfold at Cursor

**View → Fold at Cursor** (`Ctrl+Shift+[`) and **Unfold at Cursor**
(`Ctrl+Shift+]`) fold or unfold the enclosing region at the cursor, matching
the editor's keyboard shortcuts and discoverable from the menu and command
palette.

Implementation: `CodeEditor.fold_at_cursor()` / `unfold_at_cursor()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_fold_cursor.py`.
