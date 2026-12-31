# Command Palette Shortcuts

Command palette rows now show the command's keyboard shortcut on the right,
matching VS Code's command palette.

- Rows are built with the shortcut registered by `CommandPalette.add_command(...,
  shortcut)`.
- When the palette opens, `MainWindow._attach_palette_shortcuts()` walks the
  menu bar and fills in matching shortcuts from QActions, so menu-bound
  commands display their chord automatically.
- Works in both the empty-query view (recently used + all commands) and the
  filtered results.

Implementation: `src/aura/ui/widgets/command_palette.py` and
`MainWindow._attach_palette_shortcuts()` in `src/aura/ui/main_window.py`.
Tests: `tests/ui/test_command_palette.py`.
