# Split Editor Down

_Date: 2026-12-24 · Scope: `src/aura/ui/main_window.py`_

VS Code's stacked editor split: the editor area can now hold the four side-by-
side groups **plus** a bottom group (group E) below them.

## Behaviour

- **View → Split Editor Down** (`Ctrl+K, Ctrl+\`) and the palette command
  `View: Split Editor Down` toggle the bottom editor group. When opened it
  reuses the active editor (or a new untitled buffer) and takes the lower third
  of the editor area; closing collapses it.
- Layout: the horizontal group splitter (`editorSplitter`) and the new group
  live in a vertical `QSplitter` (`editorVerticalSplitter`); the editor
  toolbar stays pinned above both. `_layout_editor_groups` only sizes the
  horizontal groups, so side-by-side splits and the stacked split coexist.
- The bottom group has its own corner close button, is included in
  `_editor_groups()` (theme, MRU, run/debug relays, close-all), and can be
  focused with `Ctrl+5` / `View: Focus Editor Group 5`.

## Tests

`tests/ui/test_editor_groups.py` — group list now includes the bottom group
and a new test toggles Split Down on and off, checking the split opens with
the active file and collapses cleanly.
