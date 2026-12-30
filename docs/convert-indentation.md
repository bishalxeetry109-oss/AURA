# Convert Indentation

The status-bar indentation menu (click `Spaces: 4` / `Tabs: 4`) now includes:

- **Convert Indentation to Spaces** — replaces leading tabs with spaces based
  on the editor's tab width.
- **Convert Indentation to Tabs** — replaces leading spaces with tabs where
  possible, keeping any remainder as spaces.

Both are also in the command palette. The status bar reports how many lines
were changed, and the conversion is a single undoable edit block.

Implementation: `CodeEditor.convert_indentation()` in
`src/aura/ui/widgets/code_editor.py`, wired through `MainWindow`.
Tests: `tests/ui/test_editor_indentation_convert.py`.
