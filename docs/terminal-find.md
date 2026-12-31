# Find in Terminal

Each terminal session now has a find bar, matching VS Code's terminal search.

- Press `Ctrl+F` while the terminal input or output is focused to toggle it.
- Typing shows a live match count (case-insensitive).
- **Prev** / **Next** or Enter steps through matches and wraps around.
- New output updates the match count while the bar is open; **Close** hides it.

Implementation: `_TerminalSessionWidget.toggle_find()`, `find_next()`,
`find_prev()` and `_refresh_find_count()` in
`src/aura/ui/widgets/terminal_panel.py`. Tests:
`tests/ui/test_terminal_find.py`.
