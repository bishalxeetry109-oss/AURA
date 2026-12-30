# Go to Bracket

Go → **Go to Bracket** (`Ctrl+Shift+\`) jumps between matching brackets.

- With the caret next to an opening `(`, `[`, or `{`, the command scans forward
  (respecting nesting) and places the caret on its closing bracket.
- With the caret next to a closing bracket, it scans backward to the opener.
- Monaco-engine editors delegate to `editor.action.jumpToBracket`.
- If no bracket is under the caret or none matches, the status bar reports
  `No matching bracket found`.

Implementation: `CodeEditor.goto_bracket` in
`src/aura/ui/widgets/code_editor.py`, wired to the Go menu and palette in
`main_window.py`.

Tests: `tests/ui/test_goto_bracket.py` (2 passed).
