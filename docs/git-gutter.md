# Git gutter markers

_Date: 2026-12-24 · Scope: `src/aura/core/git_gutter.py`,
`src/aura/integrations/git.py`, `src/aura/ui/widgets/code_editor.py`_

The native editor gutter now shows VS Code-style change bars for the current
buffer against `HEAD`:

- **green** — added lines;
- **amber** — modified lines;
- **red** — deleted lines (marked at the surrounding line).

`markers_for_text()` diffs the `HEAD` version against the live editor buffer
with `difflib`, so unsaved edits update after a short debounce. New/untracked
files inside a repo show all lines as added. Files outside a git repository
show no markers. `GitAdapter.repo_root()` resolves the repo root so workspace
subfolders still map the relative path correctly.

Tests: `tests/unit/test_git_gutter.py`, `tests/ui/test_git_gutter.py`.
