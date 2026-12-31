# Command palette & Quick Open — VS Code redesign

_Date: 2026-12-24 · Scope: `widgets/command_palette.py`, `theme/tokens.py`_

## Before

- Both palettes were plain modal dialogs (`setMinimumSize(560, 380)`) with a
  default OS title bar, a bare input and a text-only list. No prefix glyph, no
  category hints, no keyboard navigation from the input field, no recent
  commands, no footer hints, and Quick Open showed full relative paths as the
  only label.

## After

### Shared chrome (`_FloatingPalette`)
- Frameless, translucent top-level dialog anchored **near the top-centre** of
  the parent window (`min(660, parent.width - 120)` wide) — the VS Code
  command palette position.
- Rounded `paletteSurface` with a soft drop shadow (`QGraphicsDropShadowEffect`).
- Input row with an accent `>` prefix glyph (or `⌕` for Quick Open), borderless
  input and a subtle bottom divider.
- List footer hint: `↑↓ Navigate  ↵ Select  Esc Close`.
- **Keyboard navigation works while typing**: the input event filter routes
  Up/Down and PageUp/PageDown to the list, skipping category headers.

### CommandPalette
- Icon + label + category rows (`_PaletteRow`): icon on the left, command name
  centred, category ("Preferences", "View", …) muted on the right.
- Empty query shows a disabled **recently used** header (last 8 selections,
  session-scoped), then **all commands** sorted alphabetically when no recents
  exist.
- Typed queries use fuzzy matching with category display.
- Selecting a row records it in the recent list and accepts the dialog.

### QuickOpenDialog
- Rows show the **file name** prominently and its directory muted on the right,
  with file icons; full path in the tooltip.
- Empty query shows **recently opened** files first (session-scoped), then all
  files alphabetically.
- Fuzzy ranking now scores file names above path matches and fixes the false
  positive where a non-matching file still received the name bonus.

## Verification

- New `tests/ui/test_command_palette.py` (2 tests): command filtering,
  activation, recents header; quick-open filtering and selection callback.
- `ruff` clean; live capture `palette_after.png`.


## Recent files

Quick Open accepts an optional `recent_files` list (passed from
`AppConfig.recent_files` by `MainWindow.show_quick_open`). Existing recent
files are shown in a `recently opened` section above the workspace file list
when the query is empty; missing paths are filtered out.

Tests: `tests/ui/test_quick_open_recents.py` (1 passed).
