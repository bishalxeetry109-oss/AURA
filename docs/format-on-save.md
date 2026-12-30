# Format on save

_Date: 2026-12-24 · Scope: `src/aura/core/config.py`,
`src/aura/ui/widgets/editor_tabs.py`,
`src/aura/ui/widgets/settings_workspace.py`, `src/aura/ui/main_window.py`_

Editor settings now include `editor.format_on_save` (default off), exposed as
**Format on save** on the Settings → Editor page and in Settings JSON.

When enabled, `EditorTabs.save_editor` / `save_editor_as` run the existing
Format Document pipeline before writing the file. Format Document now asks the
language server (`textDocument/formatting`) first and applies its TextEdits;
when no server edit is available it falls back to Ruff for Python,
`json.dumps` for JSON, Prettier when installed, and a whitespace/newline
fallback. Settings are propagated to all three editor groups on save.

Tests: `tests/ui/test_format_on_save.py`.
