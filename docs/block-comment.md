# Toggle Block Comment

**Selection → Toggle Block Comment** (`Shift+Alt+A`, also in the command
palette as `Edit: Toggle Block Comment`) wraps the selection, or the current
line when nothing is selected, in the language's block-comment tokens and
removes them again on a second toggle.

| Language | Tokens |
| --- | --- |
| Python | `"""` … `"""` |
| HTML / XML / SVG / Vue | `<!--` … `-->` |
| JS / TS / CSS / C-family / SQL | `/*` … `*/` |

Implementation: `CodeEditor.toggle_block_comment()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_block_comment.py`.
