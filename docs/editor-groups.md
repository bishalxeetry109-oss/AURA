# Editor Groups — Three-Way Split

The editor area now supports up to three side-by-side groups, matching VS Code's
multi-group workflow.

## Behaviour

- **Group A** — primary `editor_tabs` group.
- **Group B** — `editor_tabs_b`, toggled with View → Split Editor Right
  (`Ctrl+\`) or the tab-corner split button.
- **Group C** — `editor_tabs_c`, toggled with View → Split Editor into Three
  Groups (`Ctrl+Alt+\`) or its corner close button. Opening C keeps B open, so
  three files can be compared side by side.
- `_layout_editor_groups()` gives visible groups an even share of the splitter;
  closing one redistributes space.
- `_editor_groups()` returns A, B and C so preferences, external-change sync,
  and completion settings apply to every group.
- `_active_editor()` now resolves the group containing keyboard focus first, so
  editor actions (run, breakpoint, commands) target the focused column rather
  than always the primary group.
- Breakpoints, file-save reindexing, context refresh and AI actions are wired
  for group C exactly like group B.

## Tests

`tests/ui/test_editor_groups.py` covers independent group visibility toggles,
`_open_in_split_group`, and breakpoint relay through `run_debug_panel`.
