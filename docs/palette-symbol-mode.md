# Command Palette `@` Symbol Mode

Typing `@` in the command palette switches to VS Code's symbol mode:

- The palette prefix changes from `>` to `@` and shows symbols from the
  active editor via a registered provider.
- Filtering matches symbol names and activating a row jumps to that symbol's
  line in the active file.
- Clearing `@` restores normal command search and the `>` prefix.
- Symbol selections are not recorded in the recently-used command list, and
  the "recently used" section only appears when recents match available
  commands.

Implementation: `CommandPalette.set_symbol_provider` and `@` handling in
`command_palette.py`; `MainWindow._palette_symbol_rows` builds rows from the
active editor's symbol list.

Tests: `tests/ui/test_palette_symbol_mode.py` (2 passed).
