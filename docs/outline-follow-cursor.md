# Outline Follows the Cursor

The Outline view now highlights the symbol enclosing the active editor's cursor
line as you move through a file (the last symbol whose line is at or before the
cursor). Moving the cursor keeps the outline selection in sync.

Implementation: `OutlineView.highlight_line()` in
`src/aura/ui/widgets/outline_view.py`, called from
`MainWindow._update_cursor_status()`. Tests: `tests/ui/test_outline_filter.py`.
