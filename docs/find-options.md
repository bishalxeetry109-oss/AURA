# Editor Find Options

The editor's in-file find widget now has VS Code's three option toggles:

- **`Aa` Match Case** — case-sensitive matching (off = case-insensitive).
- **`ab` Match Whole Word** — wraps the query in word boundaries.
- **`.*` Use Regular Expression** — compiles the query as a regex; invalid
  patterns show `Invalid pattern` in the match counter.

Toggling any option refreshes the match count immediately. Navigation
(`find_next` / `find_prev`) and **Replace / Replace All** respect the active
options, with Replace All applying the pattern and literal replacement text.

Implementation: `CodeEditor._find_pattern`, `_do_find`, `_refresh_match_count`,
`replace_current`, `replace_all` in `src/aura/ui/widgets/code_editor.py`.

Tests: `tests/ui/test_editor_find_options.py` (2 passed).
