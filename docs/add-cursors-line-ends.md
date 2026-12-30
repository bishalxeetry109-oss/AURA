# Add Cursors to Line Ends

**Selection → Add Cursors to Line Ends** (`Shift+Alt+I`, also in the command
palette) places a cursor at the end of every line touched by the selection,
using the editor's multi-cursor support.

Implementation: `CodeEditorWidget.add_cursors_to_line_ends()` and the wrapper
delegate in `src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_line_end_cursors.py`.
