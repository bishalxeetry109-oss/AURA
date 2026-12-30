# Find Selection in Files

**Edit → Find in Files** (`Ctrl+Shift+F`) now prefills the Search view's query
with the active editor's selected text, matching VS Code. With no selection it
opens the Search view as before.

Implementation: `MainWindow._find_selection_in_files()` in
`src/aura/ui/main_window.py`. Tests:
`tests/ui/test_find_selection_files.py`.
