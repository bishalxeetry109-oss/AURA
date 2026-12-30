# KALI Stage 06 — Lean tool-output bounds

Date: 2026-12-29
Scope: stop a single MCP tool result from consuming the small context window
shared by the local Kilo agent and its schemas.

## Changes

- `src/aura/core/output_truncate.py`
  - Added `LEAN_TOOL_OUTPUT_LIMITS` and `KALI_TOOL_PROFILE` awareness in
    `bound_tool_output()`.
  - Full-profile limits are unchanged; the MCP servers already receive
    `KALI_TOOL_PROFILE=lean` from `chat_panel_mcp.py`.
- `tests/unit/test_lean_tool_output_limits.py`
  - Covers lean vs full read bounds, env handling, and unchanged small output.

## Limits

| Tool | Full cap | Lean cap |
| --- | --- | --- |
| `ide_read_file` | 320 lines / 24,000 chars | 200 lines / 12,000 chars |
| `ide_search_code` | 160 / 9,000 | 100 / 6,000 |
| `ide_find_files` | 120 / 8,000 | 80 / 5,000 |
| `ide_git_diff` | 300 / 14,000 | 160 / 8,000 |
| `ide_git_status` | 160 / 8,000 | 100 / 5,000 |
| `ide_diagnostics` | 160 / 8,000 | 100 / 5,000 |
| `ide_run_checks` | 120 / 6,000 | 100 / 5,000 |

At the previously measured `num_ctx=8192` setting, a single 24,000-char
`ide_read_file` result is roughly 6,000 estimated tokens, leaving little room
for Kilo's prompt and the follow-up turn. The lean caps keep results within a
practical slice of that window; larger reads can still request line ranges.

## Verification

- `python -m pytest -q tests/unit/test_lean_tool_output_limits.py
  tests/unit/test_mcp_tool_profile.py tests/unit/test_ide_context_server.py`
  — 16 passed.
- `python -m ruff check src/aura/core/output_truncate.py
  tests/unit/test_lean_tool_output_limits.py` — passed.
