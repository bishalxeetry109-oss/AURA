# Git Keyboard Activation

- Pressing Enter on a changed file in Source Control opens its diff in the
  editor, matching double-click.
- Pressing Enter on a commit in the History list previews that commit's diff.

Implementation: wired `itemActivated` in `GitPanel` (`src/aura/ui/widgets/git_panel.py`).
Tests: `tests/ui/test_git_panel_activation.py`.
