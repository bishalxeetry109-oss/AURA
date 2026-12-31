# Activity bar position (left / right / hidden)

_Date: 2026-12-24 · Scope: `src/aura/core/config.py`, `src/aura/ui/main_window.py`, `src/aura/ui/widgets/settings_workspace.py`_

VS Code-style placement for the activity rail.

## Behaviour

- **View → Appearance → Activity Bar Position** offers **Left**, **Right** and
  **Hidden** (radio group; the current choice is checked).
- Palette commands: `View: Move Activity Bar to Left`, `View: Move Activity
  Bar to Right`, `View: Hide Activity Bar`.
- Settings → General → **Activity bar position** combo mirrors the same three
  choices; the value is saved as `sidebar.activity_bar_position` in the
  application config (default `"left"`), so it survives restarts and settings
  export/import.
- Moving the rail to the right docks it on the window's right edge beside the
  agent dock and defers a shell size re-apply so the docks settle; hiding it
  leaves the full width to the workbench. Zen-mode and agent focus-mode
  restoration keep a hidden rail hidden because they only restore surfaces
  that were visible beforehand.

## Tests

`tests/ui/test_activity_bar_position.py` — default config value plus a
`MainWindow` round-trip moving the rail right, hiding it and restoring left,
checking toolbar area, visibility, persisted config and the menu radio group.
