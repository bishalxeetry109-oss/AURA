# Git blame status item

_Date: 2026-12-24 · Scope: `src/aura/integrations/git.py`,
`src/aura/ui/main_window.py`_

The status bar now shows compact blame for the cursor's line when the active
file is inside a git repository: `Author, Jun 12 • commit summary`. The
tooltip carries the short hash, author, date, and full summary, and clicking
logs the blame to the Output panel (Git Blame channel).

Blame is computed lazily (220 ms after cursor movement, cached per path/line,
cleared on save) through `GitAdapter.blame_line`, which parses
`git blame --porcelain -L line,line`.

Tests: `tests/unit/test_git_blame.py`.
