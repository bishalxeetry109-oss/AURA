# Go to Last Edit Location (Ctrl+K Ctrl+Q)

VS Code's **Go → Go to Last Edit Location** jumps back to the most recent place
you edited that is not under the cursor, walking further back through the
stack on each press.

- `EditorTabs` records an edit-location stack `(path, line, column)` from the
  `text_changed` signal of every editor (native or Monaco). Consecutive edits
  on the same line collapse into one entry, and the stack keeps the newest 50
  locations.
- `EditorTabs.go_to_last_edit_location()` pops entries until it finds one that
  differs from the current file and line, then opens/reveals that file at the
  recorded line and column. Missing files are skipped; navigation history is
  not polluted while jumping.
- `MainWindow._go_to_last_edit_location()` runs it against the focused editor
  group, switches the workspace to the editor, and shows
  `No previous edit location` on the status bar when the stack is empty.
- Exposed as **Go → Go to Last Edit Location** (`Ctrl+K, Ctrl+Q`) and the
  palette command `Go: Go to Last Edit Location`.

Tests: `tests/ui/test_go_to_last_edit_location.py` (3 passed).
