# Breadcrumb Directory Navigation

Directory segments in the editor breadcrumb are now clickable buttons instead
of static labels:

- Clicking a folder segment opens a menu of the files in that folder (sorted
  alphabetically, hidden files omitted, capped at 40 entries) with file icons.
- Choosing a file emits `CodeEditor.file_activated`, relayed by `EditorTabs`
  to `open_file`, so the file opens in the editor.
- Empty directories show a disabled `No files in this folder` action.
- The file segment keeps its label + file icon and the symbol dropdown remains
  at the end of the trail.

Implementation: `_BreadcrumbBar` directory buttons plus
`CodeEditor._show_breadcrumb_directory` / `_breadcrumb_directory_files` in
`src/aura/ui/widgets/code_editor.py`; signal relay in `editor_tabs.py`.

Tests: `tests/ui/test_breadcrumb_directories.py` (2 passed).
