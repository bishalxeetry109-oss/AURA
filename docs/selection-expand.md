# Expand / Shrink Selection

**Selection → Expand Selection** (`Shift+Alt+Right`) and **Shrink Selection**
(`Shift+Alt+Left`), also available from the command palette, mirror VS Code's
Smart Select.

- With no selection, Expand selects the word at the cursor (or the whole line
  when the cursor is not on a word).
- Repeated expands grow to the enclosing bracket pair, then the current line,
  then the whole document.
- Shrink walks back through the expansion history, restoring each previous
  range.

Implementation: `CodeEditor.expand_selection()` and `shrink_selection()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_selection_expand.py`.
