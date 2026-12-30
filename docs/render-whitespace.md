# Render whitespace

_Date: 2026-12-24 · Scope: `src/aura/core/config.py`,
`src/aura/ui/widgets/code_editor.py`, `src/aura/ui/widgets/editor_tabs.py`,
`src/aura/ui/main_window.py`_

**View ▸ Render Whitespace** (and Command Palette) toggles subtle dots for spaces
and bars for tabs on visible lines in the native editor. The preference persists
as `editor.render_whitespace` and is propagated to all editor groups and open
tabs.

Tests: `tests/ui/test_render_whitespace.py`.
