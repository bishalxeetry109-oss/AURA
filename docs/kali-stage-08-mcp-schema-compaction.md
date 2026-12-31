# KALI Stage 08 — MCP schema description compaction

Date: 2026-12-29
Scope: trim verbose descriptions in the lean MCP tool schemas while keeping
every tool name, parameter, required field, and permission unchanged.

## Changes

- `src/aura/integrations/proposal_tool_server.py`
  - Shortened `ide_propose` and its property descriptions; all parameters
    (`summary`, `entries`, `operation`, `path`, `edits`, `content`,
    `new_path`, `expected_sha`) and required fields are intact.
- `src/aura/integrations/ide_context_server.py`
  - Shortened `ide_list_tasks`, `ide_run_task`, and `ide_run_command`
    descriptions; the `argv` (argv-only, no shell), `cwd`, and `timeout`
    schema fields are unchanged.

## Catalog size

| Catalog | Tools | Before | After |
| --- | ---: | ---: | ---: |
| Context — full | 30 | 8,630 B / ~2,157 tok | 8,451 B / ~2,112 tok |
| Context — lean | 8 | 2,158 B / ~539 tok | 1,979 B / ~494 tok |
| Proposals — lean | 2 | 1,601 B / ~400 tok | 1,353 B / ~338 tok |
| **Lean combined** | **10** | **3,759 B / ~939 tok** | **3,332 B / ~832 tok** |

Lean catalog: **−427 bytes / ~107 estimated tokens** while keeping the full
approval-gated task/command behavior intact.

## Verification

- `tests/unit/test_mcp_tool_profile.py`,
  `test_ide_context_server.py`, `test_proposal_tool_server.py`,
  `test_prompt_tool_consistency.py` — 24 passed.
- `python -m ruff check` on both changed modules — passed.
