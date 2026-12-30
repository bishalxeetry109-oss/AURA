# Interface density — Comfortable / Compact

_Date: 2026-12-24 · Scope: `src/aura/core/config.py`, `src/aura/ui/theme/qss/density.py`, `src/aura/ui/theme/qss/base.py`, `src/aura/ui/main_window.py`, `src/aura/ui/widgets/settings_workspace.py`_

A VS Code-style density switch that keeps the glass grammar while tightening
the chrome for a lighter, more content-first workbench.

## Behaviour

- **View → Appearance → UI Density** offers **Comfortable** (default) and
  **Compact**. The same choice lives in Settings → General → **Interface
  density** and in the palette as `View: UI Density — Comfortable / Compact`.
- The value is persisted as `AppConfig.ui_density` (`"comfortable"` |
  `"compact"`), so it survives restarts and settings export/import.
- Compact is a final QSS layer (`density.compact_qss`) appended after Aurora
  Glass and the component layer, independent of the `glass_effects` toggle. It only
  tightens paddings/heights: menu bar, menus, buttons, inputs, tabs, tree and
  list rows, status bar and small composer/panel details. Colours, radii,
  borders and shadows stay untouched, so dark / light / cyber / aurora / KALI
  all keep their identity.

## Tests

`tests/ui/test_ui_density.py` — default config, compact layer opt-in and
brace balance for every theme (including the flat glass-off fallback), and a
`MainWindow` switch that persists the choice and updates the live stylesheet.
