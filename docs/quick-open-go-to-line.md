# Quick Open: `:line` go-to-line mode

Typing `:42` (or `:42:7` for line + column) in **Quick Open** (`Ctrl+P`) now
shows a single `Go to Line 42` row naming the active file, and Enter jumps the
active editor to that line/column — matching VS Code's `:` prefix mode.

- `QuickOpenDialog` takes an optional `active_file_provider` (label for the row)
  and a `line_selected(line, column)` callback. The `:` prefix only triggers
  when the query is numeric; anything else (`:abc`) falls through to normal
  fuzzy file search.
- `MainWindow` wires `_quick_active_file_name` and `_quick_go_to_line`, which
  move the active editor group's cursor and reveal the editor surface.
- Existing `file.py:42` file queries, `>` commands, `#` workspace symbols and
  `@` editor symbols are unchanged.

Tests: `tests/ui/test_quick_open_go_to_line.py` (3 passed).
