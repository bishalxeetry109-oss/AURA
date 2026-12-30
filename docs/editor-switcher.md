# Ctrl+Tab recent-editor switcher

_Date: 2026-12-24 · Scope: `src/aura/ui/widgets/editor_switcher.py`, `src/aura/ui/main_window.py`, `src/aura/ui/theme/qss/glass.py`_

VS Code-style most-recently-used editor switcher across all visible editor
groups.

## Behaviour

- **`Ctrl+Tab`** opens a compact glass popup listing open editors in
  most-recently-used order; the previous editor is highlighted first so one
  Tab/Enter opens it. **`Ctrl+Shift+Tab`** starts from the other direction.
- Holding **Ctrl** and pressing **Tab** cycles the highlight; **Shift+Tab** /
  **Up** moves back; **Enter/Space**, releasing **Ctrl**, or clicking a row
  opens the highlighted editor; **Esc** cancels.
- The list spans every visible editor group (split groups included) and shows
  the file icon, file name, parent folder and group label.
- The MRU order is updated from every group's `current_file_changed` signal
  (capped at 40 entries), so it survives tab switches within and across
  groups.
- Also reachable from the command palette as
  **View: Switch Editor (Recently Used)**.

## Surface

The popup reuses the palette's glass grammar: a `switcherSurface` frame with
the `paletteSurface` frosted gradient, specular top edge and drop shadow, and
the `paletteList` accent selection row, plus a quiet `Open Editors` header
and a `Release Ctrl to open` hint. It honours reduced-motion (`fade_window`).

## Tests

`tests/ui/test_editor_switcher.py` — cycling/wrap-around and commit,
Escape cancels without a choice, and a `MainWindow` end-to-end check that
opens two files, shows the switcher and activates the other editor.
