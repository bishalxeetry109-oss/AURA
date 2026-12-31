# Status Bar Quick Pick — Indentation, Encoding, EOL

The status-bar meta items are now interactive VS Code-style quick pickers.

## Menus

- **Indentation** (`Spaces: 4` / `Tabs: 4`) — click opens a menu with
  *Indent Using Spaces/Tabs: 2, 4, 8*. Selecting updates `editor.tab_width` and
  every open editor, saves `config.editor.tab_width`, and switches Tab-key
  insertion between spaces and `\t`.
- **Encoding** (`UTF-8`) — click opens *UTF-8*, *UTF-8 with BOM*, *UTF-16 LE*,
  *ISO-8859-1*. The chosen encoding is used by `CodeEditor.save()` and file
  loads detect UTF-8 BOM / UTF-16 automatically.
- **End of Line** (`LF` / `CRLF`) — click switches the active editor between
  LF and CRLF; saves write the selected sequence and loads detect CRLF files.

## Editor model changes (`widgets/code_editor.py`)

- `CodeEditor` tracks `encoding`, `eol()`, `set_encoding()`, `set_eol()`,
  `uses_tabs()` and `set_use_tabs()`.
- `CodeEditorWidget` inserts a real tab when tab indentation is selected;
  auto-indent after `:` uses tabs or spaces accordingly.
- `load()` reads bytes to detect BOM/UTF-16 and CRLF; `save()` converts line
  endings and encodes with the selected codec.

## Tests

`tests/ui/test_statusbar_quickpick.py` covers CRLF and UTF-16 save/reload
round-trips, status-bar label updates, and indentation/encoding/EOL changes.
