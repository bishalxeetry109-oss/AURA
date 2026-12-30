# Trim Trailing Whitespace

**Edit → Trim Trailing Whitespace** (also in the command palette as
`Edit: Trim Trailing Whitespace`) removes trailing spaces and tabs from every
line in the active editor in one undoable edit block.

- Lines containing only whitespace are reduced to empty lines.
- Leading indentation and the final newline are preserved.
- Returns the number of lines changed; no-op when the file is already clean.

Implementation: `CodeEditorWidget.trim_trailing_whitespace()` in
`src/aura/ui/widgets/code_editor.py`; wired from `MainWindow` Edit menu and
command palette. Tests: `tests/ui/test_trim_trailing_whitespace.py`.
