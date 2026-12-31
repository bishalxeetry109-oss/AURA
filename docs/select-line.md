# Select Line

**Selection → Select Line** (`Ctrl+L`) selects the content of the current line
without the trailing newline. An empty line makes it a no-op and returns false.
Also available in the command palette as `Selection: Select Line`.

Implementation: `CodeEditor.select_line()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_select_line.py`.
