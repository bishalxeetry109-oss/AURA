# Next / Previous Problem

**View → Next Problem** (`F8`) and **View → Previous Problem** (`Shift+F8`) jump
the cursor straight to the next or previous diagnostic, matching VS Code's
problem navigation.

- Problems are ordered by file path, then line and column.
- Navigation starts from the active editor's cursor line and wraps at the ends.
- Both commands are also in the command palette as `Go: Next Problem` and
  `Go: Previous Problem`.
- With no problems, the status bar reports `No problems found`.

Implementation: `pick_next_problem()` in
`src/aura/ui/widgets/problems_panel.py`, wired in `MainWindow` via
`_navigate_problem()`. Tests: `tests/unit/test_problem_navigation.py`.
