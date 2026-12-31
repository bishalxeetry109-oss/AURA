# Add Next Occurrence

**Selection → Add Next Occurrence** (`Ctrl+D`, also in the command palette)
adds a multi-cursor at the next match of the selected word — the same behavior
as pressing `Ctrl+D` inside the editor, now discoverable from the menu and
palette.

Implementation: wrapper delegate in `src/aura/ui/widgets/code_editor.py`.
Tests: `tests/ui/test_editor_add_next_occurrence.py`.
