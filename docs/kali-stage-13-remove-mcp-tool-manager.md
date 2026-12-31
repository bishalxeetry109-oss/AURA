# KALI Stage 13 — Remove the custom MCP tool manager

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–12 changes remain uncommitted)

Scope: remove KALI's own MCP client / server manager and its UI so the coding
agent has only Kilo's native tools. Kilo reads its own `mcp` config from
`kilo.json`; KALI no longer launches or forwards third-party tool servers.

## Removed

- `src/aura/integrations/mcp_client.py` (MCP manager, stdio client, allowlists).
- `src/aura/core/extension_catalog.py` (one-click MCP marketplace entries).
- `src/aura/ui/widgets/chat_panel_mcp.py` (`_kilo_mcp_specs`,
  `_workspace_mcp_manager`) and the `ChatPanelMcpMixin` base class.
- MCP from the chat path:
  - `chat_panel.py` `/mcp` command + `_show_mcp_status` + help text;
  - `chat_panel_ui.py` SLASH_COMMANDS `/mcp`;
  - `chat_panel_kilo_session.py` / `chat_panel_kilo_task.py` /
    `chat_workers.py` no longer build or pass `mcp_servers`;
  - `integrations/kilo_acp.py` `create_session` / `load_session` /
    `ensure_session` lost the `mcp_servers` parameter and always send
    `"mcpServers": []` (Kilo's own config still applies).
- MCP UI:
  - `settings_workspace.py` — the whole "MCP Servers" page and `mcp_manager`
    constructor argument;
  - `local_models_panel.py` — the MCP server list and Add/Remove/Presets
    actions (Kilo Rules panel remains);
  - `extensions_view.py` — MCP/catalog cards, toggle/install signals, and
    `main_window_options.py` `_workspace_mcp_manager` / install / toggle.
  - `main_window_build.py` / `main_window_events.py` / `main_window.py` /
    `core/state.py` no longer create, wire or close a manager.
- `integrations/kilo_config.py` — `list_mcp_servers`, `upsert_mcp_server`,
  `remove_mcp_server`.
- `ui/dialogs/model_dialog.py` — MCP server summary in the Kilo info line.

Protocol-level `mcpServers` shape validation stays in `acp_protocol.py`
(it validates ACP payloads), and `kilo_config` still preserves an `mcp` block
if a user or Kilo writes one.

## Tests

Deleted (covered removed features only):
`test_mcp_client.py`, `test_extension_catalog.py`,
`test_stage05_12_native_mcp.py`, `test_stage05_13_mcp_settings.py`,
`test_stage05_14_mcp_project_flow.py`, `test_mcp_settings.py`,
`test_stage05_13_mcp_readonly_settings.py`.

Adapted: `test_kilo_runtime_parameters.py`, `test_settings_pages_upgrade.py`,
`test_ollama_and_kilo_upgrades.py`, `test_stage06_4_4_release_audit.py`,
`test_stage06_5_7_qt_lifecycle.py`, `test_stage06_5_8_qt_integration.py`,
`test_extensions_view.py`.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts tests` — clean.
- Import scan: all `aura.*` modules import cleanly.
- `tests/unit/test_kilo_acp.py`, `test_acp_protocol.py`,
  `test_ollama_and_kilo_upgrades.py`, `test_stage06_4_4_release_audit.py`
  — passed.
- UI: `test_kilo_runtime_parameters.py`, `test_settings_pages_upgrade.py`,
  `test_kilo_worker_mode.py`, `test_stage06_5_7_qt_lifecycle.py`,
  `test_stage06_5_8_qt_integration.py`, `test_extensions_view.py` — passed.
