# Find in Selection

The editor find bar (Ctrl+F / Ctrl+H) has a fourth option toggle next to
**Match Case**, **Match Whole Word** and **Use Regular Expression**: **Sel**
(tooltip **Find in Selection**).

## Behaviour

- Select a range in the editor, open Find, and toggle **Sel**.
- The match counter only counts matches inside the selected range.
- Previous / Next cycle through matches inside the range and wrap within it.
- **Replace All** rewrites only the selected range; the surrounding text is
  untouched.
- Toggling **Sel** off returns to whole-document search.
- If no text is selected, the option falls back to whole-document search.

## Implementation

`CodeEditor._find_scope_bounds()` records the selection range on first use and
keeps it stable while the user steps through matches inside it.
`_find_in_bounds()` performs backward/forward search constrained to those
bounds, and `replace_all()` applies substitutions to the selected slice via a
`QTextCursor`.

Tests: `tests/ui/test_editor_find_options.py`.
