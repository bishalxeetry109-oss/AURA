# Select All Find Matches

**Edit → Select All Find Matches** (also in the command palette, and via
`Alt+Enter` in the find field) turns every match of the current find query
into a multi-cursor selection. The primary
selection is the first match and the remaining matches become extra cursors,
so typing or deleting edits all matches at once — matching VS Code's
"Select All Find Matches".

- Respects Match Case, Whole Word, Regex, and the Find in Selection scope.
- The match label reports how many matches are selected.
- Works with the multi-cursor editing already in the editor.

Implementation: `CodeEditor.select_all_find_matches()` in
`src/aura/ui/widgets/code_editor.py`. Tests:
`tests/ui/test_editor_find_options.py`.
