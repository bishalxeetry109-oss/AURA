# Settings for agent web tools, Kilo prewarm and planner role (Stage 40)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

New agent capabilities were config-only: `agent_web_tools` did not exist,
`kilo.prewarm` had no control, and the settings page had no Planner role field.

## Design

- `AISettings.agent_web_tools` (default `true`): when off (or in local-only
  mode), `_kilo_mcp_read_only_tools` drops `ide_web_search`/`ide_web_fetch`.
- Settings → Local models gains **Agent web tools** and **Warm Kilo connection**
  (`kilo.prewarm`) toggles using the grouped toggle-row pattern.
- Settings → Role overrides gains a **Planner model** field
  (`ai.role_planner`, used by `/plan` and `/ask` mode routing).
- `MainWindow._save_settings` copies the new fields back into the live config.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/core/config.py` | `AISettings.agent_web_tools` |
| `src/aura/ui/widgets/chat_panel_ollama.py` | network tool gating uses `agent_web_tools` |
| `src/aura/ui/widgets/settings_workspace.py` | two toggles + planner role field, load/save |
| `src/aura/ui/main_window.py` | persists new settings |
| `tests/ui/test_settings_pages_upgrade.py` | toggle list + round-trip test |
| `tests/ui/test_local_only_network_tools.py` | covers `agent_web_tools = False` |

## Verification

| Check | Result |
| --- | --- |
| `test_settings_pages_upgrade.py test_local_only_network_tools.py test_kilo_prewarm.py` (offscreen) | 13 passed |
| `python -m ruff check` on changed files | All checks passed |
