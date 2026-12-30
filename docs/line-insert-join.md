# Insert Line Above / Below and Join Lines

Three VS Code line-editing commands are available from the **Selection** menu,
the command palette, and the editor itself:

| Command | Shortcut | Behaviour |
| --- | --- | --- |
| Insert Line Above | `Ctrl+Shift+Enter` | Inserts an empty line above the current line and moves the cursor there. |
| Insert Line Below | `Ctrl+Enter` | Inserts an empty line below the current line and moves the cursor there. |
| Copy Line Up | `Shift+Alt+Up` | Duplicates the current line above it and keeps the cursor on the original line. |
| Join Lines | command palette | Joins the current line with the next line, or every line touched by a selection, using VS Code-style spacing around punctuation. |

Implementation: `CodeEditor.insert_line_above`, `insert_line_below` and
`join_lines` in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_line_commands.py`.
