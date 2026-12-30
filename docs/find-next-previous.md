# Find Next / Find Previous

`F3` jumps to the next match of the active find query and `Shift+F3` to the
previous one, even when the find bar is closed — matching VS Code.

- Both are available from the **Edit** menu and the command palette as
  `Edit: Find Next` / `Edit: Find Previous`.
- The search respects the active find options (match case, whole word, regex,
  and Find in Selection scope).
- Handled directly in the editor widget; also fixed parent lookup for F2
  rename, Shift+Alt+F format, and Tab/Shift+Tab indent/outdent commands that
  were resolving the wrong ancestor widget.

Implementation: `CodeEditorWidget.keyPressEvent()` and `_owner_editor()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_find_options.py`.
