# Smart Indent and Dedent

The editor's Enter key now adds one indentation level after `:`, `{`, `[` or
`(` (previously only `:` worked, and only when tab width was available on the
widget). Typing `)`, `]` or `}` on a line that contains only indentation now
outdents that line by one level first, matching VS Code's smart indent.

- Typing a closing bracket when the same character already sits at the cursor
  jumps over it instead of inserting a duplicate, and Backspace between a
  matching auto-pair deletes both characters.
- Pressing Enter between an auto-closed pair (`{|}`, `[|]`, `(|)`) expands it
  into a three-line block with the cursor on the indented middle line and the
  closing bracket aligned to the opener.
- Tab/space width follows the editor's tab stop distance.
- `CodeEditorWidget._indent_width()` fixes the previously broken colon
  auto-indent path that called a wrapper-only method.
- Indentation changes happen in one undoable edit.

Implementation: `CodeEditorWidget.keyPressEvent()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_auto_indent.py`.
