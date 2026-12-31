# Panel position — bottom / right / top

_Date: 2026-12-24 · Scope: `src/aura/ui/main_window.py`, `src/aura/ui/widgets/settings_workspace.py`, `src/aura/ui/theme/qss/glass.py`_

The bottom panel (Problems / Output / Terminal / Debug Console) can now be
docked at the **bottom**, moved to the **right** beside the agent dock, or
docked across the **top** of the workbench.

## Behaviour

- **View → Appearance → Panel Position** offers Bottom / Right / Top (radio
  group), mirrored by the Settings → General **Panel position** combo and the
  palette commands `View: Move Panel to Bottom / Right / Top`.
- Persisted as `sidebar.panel_position` (`"bottom"` default) and applied on
  startup, settings save and settings import.
- Moving the dock preserves its visibility, re-docks it into
  `Bottom`/`Right`/`TopDockWidgetArea`, updates the dock's `side` property
  and repolishes its glass styling. Right placement splits beside the agent
  dock; bottom/top dock across the workbench with a 200 px height.
- A dedicated `QDockWidget#dock_terminal[side="top"]` glass rule flattens the
  top corners so the panel reads as a full-width bar under the title chrome.

## Tests

`tests/ui/test_panel_position.py` — default value plus a `MainWindow`
round-trip moving the panel right, top and back to bottom with dock area,
`side` property, persisted config and menu radio checks.
