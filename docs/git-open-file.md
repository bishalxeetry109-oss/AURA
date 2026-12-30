# Git Context Menu: Open File / Copy Path

Source Control's file context menu now includes:

- **Open File** — opens the changed file in the editor (resolves repo-relative
  paths against the Git panel working directory).
- **Copy Path** — copies the absolute path of the changed file.

Implementation: `GitPanel.file_open_requested` wired to
`MainWindow._open_git_file()`. Tests: `tests/ui/test_git_open_file.py`.
