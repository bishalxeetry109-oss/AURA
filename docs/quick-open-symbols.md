# Quick Open @ symbol mode

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/command_palette.py`, `src/aura/ui/main_window.py`_

VS Code's `Ctrl+P` → `@` in-editor symbol search.

## Behaviour

- `QuickOpenDialog` accepts an optional `symbol_provider` (wired by
  `MainWindow.show_quick_open` to `_palette_symbol_rows`, the same provider
  the command palette's `@` mode uses).
- Typing `@` at the start of the Quick Open input switches the prefix to `@`,
  changes the placeholder to `Go to symbol in editor` and lists the active
  editor's symbols (`label`, `kind · line`). Text after `@` fuzzy-filters the
  symbol names.
- Selecting a symbol accepts the dialog and jumps the active editor to that
  line (or opens the file at the symbol when the provider points elsewhere).
  Clearing the `@` restores the normal file search and `⌕` prefix.

## Tests

`tests/ui/test_quick_open_symbol_mode.py` — typing `@` lists editor symbols,
`@paint` filters to the matching symbol, and clearing the input restores the
file-search prefix; existing quick-open line and recents suites still pass.
