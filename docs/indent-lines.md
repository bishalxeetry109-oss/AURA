# Indent / Outdent Lines

Editor Tab handling now matches VS Code for selections:

- **Tab** with a multi-line selection indents every selected line by one
  indent unit (tabs or spaces according to the active indent mode). Without a
  multi-line selection it still inserts the usual tab/spaces at the cursor.
- **Shift+Tab / Backtab** outdents the current line or all selected lines,
  removing one tab or up to `tab_width` leading spaces.
- Monaco-engine editors route to `editor.action.indentLines` /
  `editor.action.outdentLines`.
- Selection menu adds **Indent Line** and **Outdent Line**; the command palette
  exposes the same two commands.

Implementation: `CodeEditorWidget.keyPressEvent` plus
`CodeEditor.indent_lines()` / `outdent_lines()` in
`src/aura/ui/widgets/code_editor.py`.

Tests: `tests/ui/test_indent_lines.py` (2 passed).
