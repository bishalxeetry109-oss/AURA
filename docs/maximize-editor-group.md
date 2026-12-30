# Maximize editor group

_Date: 2026-12-24 · Scope: `src/aura/ui/main_window.py`_

VS Code's **Maximize Editor Group**: temporarily give the focused split group
the entire editor area without closing the other groups.

## Behaviour

- **View → Maximize Editor Group** (checkable, `Ctrl+Alt+E`) and the palette
  command `View: Toggle Maximize Editor Group`.
- Maximizing hides every other visible editor group in the splitter (the same
  mechanism the split toggles use), stores the target and the hidden list, and
  checks the menu action. Toggling again restores exactly the groups that were
  hidden.
- The target is the group that currently owns keyboard focus (falling back to
  the first visible group with an open editor). With only one visible group
  the command is a no-op and shows `Only one editor group is visible`.
- Closing tabs or toggling splits while maximized behaves normally; restore
  shows only groups that were hidden by the maximize itself.

## Tests

`tests/ui/test_maximize_editor_group.py` — single-group no-op, maximize with
two visible groups (focused group kept, action checked) and restore (both
groups visible, action unchecked).
