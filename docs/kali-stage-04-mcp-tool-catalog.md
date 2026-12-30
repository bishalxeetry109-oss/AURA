# KALI Stage 04 — Lean MCP tool catalog for local Kilo agents

Date: 2026-12-29
Scope: reduce the MCP tool schemas Kilo receives on the first turn without
changing permissions, approvals, or read-only restrictions.

## Changes

- `src/aura/integrations/ide_context_server.py`
  - Added `KALI_TOOL_PROFILE` handling and `listed_tools(profile=None)`.
  - In `lean` profile `tools/list` advertises only the five lean read-only
    tools (`ide_read_file`, `ide_list_files`, `ide_search_code`,
    `ide_git_status`, `ide_git_diff`) plus the approval-gated task/command
    tools (`ide_list_tasks`, `ide_run_task`, `ide_run_command`).
  - `tools/call` validation and the full allowlist remain unchanged.
- `src/aura/integrations/proposal_tool_server.py`
  - Added matching `KALI_TOOL_PROFILE` handling; `lean` advertises only
    `ide_propose` and `ide_list_proposals`.
- `src/aura/ui/widgets/chat_panel_mcp.py`
  - Passes `KALI_TOOL_PROFILE=lean|full` in the MCP server environment based
    on the active tool profile when Kilo sessions start.
- `tests/unit/test_mcp_tool_profile.py`
  - Covers lean/full catalogs, env handling, required task/command tools,
    and catalog size reduction.

## Measured catalog size

| Catalog | Tools | Schema bytes | Est. tokens |
| --- | ---: | ---: | ---: |
| Context — full | 30 | 8,630 | ~2,157 |
| Context — lean | 8 | 2,158 | ~539 |
| Proposals — full | 6 | 3,959 | ~989 |
| Proposals — lean | 2 | 1,601 | ~400 |
| **Combined full** | **36** | **12,589** | **~3,146** |
| **Combined lean** | **10** | **3,759** | **~939** |

Catalog reduction: **−8,830 bytes / ~2,207 estimated tokens** if Kilo
serializes the advertised catalog into its first-turn prompt. Kilo's internal
filtering is still not observable through ACP, so this is an upper-bound
saving; it also reduces MCP `tools/list` parse work during `session/new`.

## Verification

- `python -m pytest -q tests/unit/test_mcp_tool_profile.py
  tests/unit/test_stage03_prompt_optimization.py
  tests/unit/test_prompt_tool_consistency.py
  tests/unit/test_ide_context_server.py
  tests/unit/test_proposal_tool_server.py
  tests/unit/test_mcp_server_stdio.py` — all passed.
- `python -m ruff check` on the changed files — all checks passed after
  import formatting.

## Security impact

No permission map, approval requirement, read-only allowlist, or ChangeSet
boundary changed. The lean profile hides schemas for tools that the compact
agent allowlist already disabled; all task/command tools remain visible and
approval-gated.
