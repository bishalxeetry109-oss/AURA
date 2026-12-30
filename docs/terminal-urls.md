# Terminal URL links

Terminal output now supports VS Code-style Ctrl+Click links.

## Behaviour

- `_TerminalSessionWidget.url_at_output_position(pos)` scans the output block
  under the pointer for an `http(s)://` URL.
- Holding Ctrl while hovering over a URL shows a pointing-hand cursor.
- Ctrl+clicking a URL opens it with the system browser via
  `QDesktopServices.openUrl`.
- Trailing punctuation (`.,;:`) is stripped from the detected URL.

## Tests

`tests/ui/test_terminal_urls.py` covers URL detection and plain-text misses.
