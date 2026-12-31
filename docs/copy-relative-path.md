# Copy Path / Copy Relative Path

- Editor tab context menu now has **Copy Relative Path** beside **Copy Path**.
- The command palette has `File: Copy Path of Active File` and
  `File: Copy Relative Path of Active File`.
- Relative paths are workspace-relative with forward slashes; files outside
  the workspace fall back to their full path.
- The status bar confirms what was copied.

Implementation: `EditorTabs.relative_path_for()` in
`src/aura/ui/widgets/editor_tabs.py`, and `MainWindow._copy_active_path()`.
Tests: `tests/ui/test_editor_copy_relative_path.py`.
