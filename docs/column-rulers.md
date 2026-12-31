# Column rulers

_Date: 2026-12-24 · Scope: `src/aura/core/config.py`,
`src/aura/ui/widgets/code_editor.py`, `src/aura/ui/widgets/editor_tabs.py`,
`src/aura/ui/widgets/settings_workspace.py`, `src/aura/ui/main_window.py`_

**View ▸ Show Column Rulers** (and Command Palette) draws subtle vertical
guides at columns 80 and 120 in the native editor. The preference persists as
`editor.rulers` and is exposed on Settings → Editor alongside Render whitespace.

Tests: `tests/ui/test_render_whitespace.py` (shared toggle/repaint checks).
