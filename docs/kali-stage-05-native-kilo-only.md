# KALI Stage 05 — Remove custom agent tools; native Kilo ACP + Ollama only

Date: 2026-12-29
Branch: `feat/agent-chat-3d` (working tree left uncommitted)
Scope: remove KALI's own MCP coding-agent tool servers, tool catalogue,
allowlists and custom tool-related configuration so that only Kilo's native
tools, executed by Kilo ACP and served by local Ollama, remain.

> Builds on Stage 02 (local agent workers removed) and Stage 04 (verify loop,
> background agent, eval harness and duplicate providers removed).

## Desired architecture now implemented

```
KALI IDE (editor, explorer, tabs, git, LSP, chat UI)
        │
        ▼
Kilo Code ACP client
        │
        ▼
Kilo native agent (native tools, sessions, tool execution)
        │
        ▼
Ollama (local inference)
        │  ACP events + permission requests
        ▼
KALI chat UI → user approval → change review → ChangeSet apply/rollback
```

KALI no longer starts a tool server, no longer ships tool schemas to the model,
and no longer holds per-tool allowlists or a parallel tool-execution path.

## Custom tools discovered

The `kali-ide-context` MCP server (`aura.integrations.ide_context_server`)
exposed 29 tools:

`ide_read_file`, `ide_list_files`, `ide_find_files`, `ide_project_outline`,
`ide_project_facts`, `ide_search_code`, `ide_git_status`, `ide_git_diff`,
`ide_git_log`, `ide_git_blame`, `ide_symbol_search`, `ide_repo_map`,
`ide_preview_search_replace`, `ide_semantic_search`, `ide_list_checkpoints`,
`ide_diagnostics`, `ide_test_results`, `ide_dependencies`, `ide_open_files`,
`ide_run_checks`, `ide_lsp_diagnostics`, `ide_lsp_definition`,
`ide_lsp_references`, `ide_lsp_hover`, `ide_remember_fact`, `ide_web_search`,
`ide_web_fetch`, `ide_list_tasks`, `ide_run_task`, `ide_run_command`.

The `kali-ide-proposals` MCP server (`aura.integrations.proposal_tool_server`)
exposed 6 tools:

`ide_propose_edit`, `ide_propose_file`, `ide_propose_delete`,
`ide_propose_rename`, `ide_propose`, `ide_list_proposals`.

Supporting KALI-only infrastructure discovered with them:

- custom MCP server registration (`chat_panel_mcp._kilo_mcp_specs`, automation engine)
- tool allowlists and lean/full tool profiles (`tool_profile.py`,
  `_kilo_mcp_read_only_tools`, `_kilo_mcp_ask_tools`, `_kilo_lean_profile_active`)
- per-tool output limits (`output_truncate.bound_tool_output`, lean tool tables)
- custom agent prompt/instructions naming the removed tools (`kilo_config.py`
  `LOCAL_AGENT_PROMPT` / `LEAN_LOCAL_AGENT_PROMPT` / `ensure_local_agent`,
  `agent_instructions.py`)
- unsaved-buffer overlay and IDE-state snapshots for the context server
  (`unsaved_overlay.py`, `chat_panel_mcp` wiring)
- proposal draft store and consumption (`proposal_drafts.py`,
  `_consume_proposal_drafts`)
- capability verification invoking the context server's read tool
  (`agent_capability.py`)
- tool-related settings (`tool_profile`, `lean_local_tools`,
  `allow_model_checks`, `agent_web_tools`)

## Custom tools removed

All 35 KALI tools above are removed; both KALI MCP servers are deleted.

## Files deleted

Source:
- `src/aura/integrations/ide_context_server.py`
- `src/aura/integrations/proposal_tool_server.py`
- `src/aura/core/tool_profile.py`
- `src/aura/core/proposal_drafts.py`
- `src/aura/core/unsaved_overlay.py`

Scripts:
- `scripts/verify_stage06_9_1_live.py`
- `scripts/verify_stage06_9_1_workflow_live.py`
- `scripts/measure_prompt_overhead.py`

Tests that exclusively validated the deleted custom tools:
- `tests/unit/test_ide_context_server.py`, `test_ide_context_git_tools.py`,
  `test_ide_context_state_tools.py`, `test_lsp_agent_tools.py`,
  `test_memory_tool.py`, `test_overlay_symbols.py`, `test_command_tool.py`,
  `test_proposal_tool_server.py`, `test_proposal_drafts.py`,
  `test_proposal_batch_tool.py`, `test_proposal_create_files.py`,
  `test_proposal_rename.py`, `test_run_checks.py`, `test_task_tools.py`,
  `test_web_search_tool.py`, `test_web_fetch_tool.py`,
  `test_unsaved_overlay.py`, `test_lean_tool_output_limits.py`,
  `test_mcp_tool_profile.py`, `test_stage05_15_readonly_workflow.py`,
  `test_stage05_3_runtime.py`, `test_agent_path_edge_cases.py`,
  `test_prompt_tool_consistency.py`, `test_mcp_server_stdio.py`
- `tests/ui/test_lean_local_tools.py`, `test_local_only_network_tools.py`,
  `test_mcp_startup_failure_cache.py`, `test_proposal_tools_wiring.py`,
  `test_run_checks_wiring.py`, `test_task_tools_wiring.py`,
  `test_unsaved_overlay_wiring.py`, `test_ide_state_wiring.py`,
  `test_stage05_14_mcp_project_settings.py`, `test_stage05_15_readonly_ui.py`
- `tests/integration/test_stage06_8_live_kilo_certification.py`,
  `test_stage06_9_live_proposal_certification.py`,
  `test_stage06_10_kilo_runtime_parameters.py`,
  `test_stage07_live_multifile_certification.py`,
  `test_stage12_live_proposal_tool_certification.py`,
  `test_stage13_live_task_approval_certification.py`

## Modified files

- `src/aura/ui/widgets/chat_panel_mcp.py` — now only forwards user-configured
  MCP servers; no KALI server, no overlay/proposal/draft/check helpers.
- `src/aura/ui/widgets/chat_panel.py` — dropped proposal-draft consumption,
  check cancellation, custom tool diagnostics.
- `src/aura/ui/widgets/chat_panel_ollama.py` — dropped tool allowlists, lean
  profile, proposal consume and reviewed-agent writing.
- `src/aura/integrations/kilo_config.py` — removed the custom `kali-local`
  agent prompt/tools/permissions; Kilo's native agent is used.
- `src/aura/ai/agent_capability.py` — verification now asks Kilo to read the
  marker file with its own tools; no custom context server.
- `src/aura/automation/engine.py` — automation runs Kilo without custom MCP.
- `src/aura/ai/model_manager.py`, `src/aura/core/hardware.py` — `platform_cpu_only`
  moved into `hardware.py`; tool profile logic deleted.
- `src/aura/core/output_truncate.py` — kept generic truncation; removed per-tool
  and lean tool tables.
- `src/aura/core/agent_instructions.py` — mode contracts no longer name custom
  KALI tools; they use Kilo's available tools and the envelope formats.
- `src/aura/core/config.py` — removed `tool_profile`, `lean_local_tools`,
  `allow_model_checks`, `agent_web_tools`.
- `src/aura/ui/widgets/chat_panel_ui.py`, `chat_panel_kilo_session.py`,
  `src/aura/ui/widgets/settings_workspace.py`, `src/aura/ui/main_window.py` —
  removed tool-profile / agent-tool settings UI.
- `src/aura/ui/widgets/main_window_build.py`,
  `src/aura/ui/widgets/main_window_editor_context.py` — removed custom MCP
  state/overlay wiring.
- Tests adapted: `test_capability_intelligence.py`, `test_agent_upgrade_p0.py`,
  `test_stage06_9_1_security.py`, `test_stage06_4_4_release_audit.py`,
  `test_stage03_prompt_optimization.py`, `test_agent_instructions.py`,
  `test_model_manager.py`, `test_single_agent_runtime.py`,
  `test_speed_features.py`, `test_stage05_11_granite_reliability.py`,
  `test_stage05_13_mcp_settings.py`, `test_stage05_14_mcp_project_flow.py`,
  `test_stage06_5_3_scope_enforcement.py`,
  `tests/ui/test_settings_pages_upgrade.py`,
  `tests/ui/test_kilo_default_model_selection.py`,
  `tests/ui/test_kilo_runtime_parameters.py`,
  `tests/ui/test_chat_panel_kilo_wiring.py`.

## MCP server registration

| | Before | After |
| --- | --- | --- |
| `session/new` MCP servers | `kali-ide-context`, `kali-ide-proposals` + user MCP servers | user MCP servers only (none by default) |
| KALI tool schemas sent to model | 35 custom tool schemas (lean or full) | none (Kilo's own native tool schemas) |
| KALI tool allowlists | read-only + ask allowlists in Kilo agent config | none |
| Custom Kilo agent config | `agent.kali-local` with tool/permission maps | no KALI agent written; Kilo default agent |

## Native Kilo tools retained

Kilo's built-in tools (file read/edit/write, search, command execution,
subagents, etc.) are untouched and remain available under Kilo's configured
permissions. Approval requests from Kilo still arrive as ACP
`PermissionRequest` events and are shown in KALI's approval UI. Nothing in KALI
reimplements or intercepts them.

## Ollama bridge decision

`src/aura/integrations/ollama_tool_bridge.py` is **retained** as a narrow
compatibility adapter:

- It does not execute tools and does not reason; it only normalizes a bare-JSON
  tool call emitted as assistant text by local models into structured
  `tool_calls` that Kilo ACP executes.
- It was already classified as a required Kilo/Ollama adapter in Stage 02/04.
- Removing it would make small local models that do not emit Ollama structured
  tool calls unable to use Kilo's tools; that is a model-side limitation, not
  KALI tool infrastructure.
- It is no longer passed KALI tool allowlists; it only filters against tools the
  model request itself declared.
- It remains the largest adapter (≈1.3k lines) and a candidate for removal if a
  future Kilo/Ollama combination provides the same normalization natively.

## Security verification

- Kilo ACP is the only agent runtime; KALI has no tool server or tool loop.
- No replacement MCP tools were added.
- Kilo permission requests still require explicit user approval in KALI.
- ChangeSet validation, atomic apply, backups, transaction journal, rollback and
  startup recovery code remain intact.
- Workspace isolation checks remain intact.
- Bridge normalization still only accepts tools declared in the originating
  request (see `test_stage06_9_1_security.py`).

## Test results

- `python -m ruff check .` — All checks passed.
- `python -m compileall -q src scripts tests` — clean.
- `python scripts/benchmark_agent.py` — 7/7 passed.
- `python -m pytest tests/unit -q` — exit 0.
- `python -m pytest tests/ui -q -n 4 --dist loadfile --continue-on-collection-errors`
  — exit 0, no failures.
- Live Kilo ACP handshake (installed Kilo 7.8.40): `initialize` and
  `session/new` succeed with **no** `mcp_servers` passed — the KALI MCP servers
  are not started and no custom tool appears in the session.

## Performance measurements

Structural reductions rather than wall-clock inference measurements:

- MCP servers started per Kilo session: 2 → 0 (custom).
- Custom tool schemas eliminated: 35 (lean catalogue previously up to 34 tools
  plus allowlist logic; the schema/token counters are now 0).
- Custom MCP subprocesses per session: 2 → 0 (fewer Python processes and less
  idle CPU/memory).
- Removed tool-profile/allowlist/lean-profile computation from the send path.
- Wal-clock first-token latency remains dominated by Kilo + Ollama inference and
  was not changed by this stage.

## Remaining custom infrastructure

- `ollama_tool_bridge.py` (required model-output normalization; see above).
- `agent_budget.py` / context injection (local prompt preparation for Ollama).
- `agent_telemetry.py` / `agent_diagnostics.py` (diagnostics).
- `change_proposals.py` / `kilo_change_proposals.py` / ChangeSet pipeline
  (KALI's approved file-change boundary; retained intentionally).
