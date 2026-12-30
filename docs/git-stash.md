# Git Stash

The Source Control commit-action row now has **Stash** and **Pop** buttons.

- **Stash** runs `git stash push -m <message>`; it uses the commit message field
  as the stash message when filled, otherwise `KALI IDE stash`. Errors appear
  in the panel status line.
- **Pop** runs `git stash pop` to restore the latest stash. When more than one
  stash exists, a picker lists them (`stash@{0}: …`) so a specific stash can be
  popped (`stash_pop(index)`).
- `GitAdapter.stash_push(message)`, `stash_pop()` and `stash_list()` expose the
  same operations to the rest of the app.

Tests: `tests/unit/test_git_adapter.py`, `tests/unit/test_git_control_center.py`.
