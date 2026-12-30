# View Quick Toggles — Word Wrap and Zoom

Adds VS Code's everyday editor view commands to the **View** menu and command
palette.

- **Toggle Word Wrap** (`Alt+Z`) — flips `editor.word_wrap`, applies it to
  every editor group immediately, and persists the setting.
- **Zoom In** (`Ctrl+=`), **Zoom Out** (`Ctrl+-`) — adjusts
  `editor.font_size` between 8 and 32 pt, applies to open editors, and saves.
- **Reset Zoom** (`Ctrl+0`) — restores the default 11 pt font size.

## Tests

`tests/ui/test_view_toggles.py` covers wrap mode flipping on the live editor
and zoom in/out/reset with config persistence.
