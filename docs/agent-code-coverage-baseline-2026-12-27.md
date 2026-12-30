# Agent-path code coverage baseline (Stage 09)

_Date: 2026-12-27 (20:20–20:45 NST) · Branch `main`, HEAD `2cf13abe` · Python 3.13.4_

The completion plan's testing strategy asked for one measured coverage baseline of the agent
package (`aura/core`, `aura/integrations`) before any threshold is set. This is that
measurement, plus one new edge test file that closes the largest gaps in the two MCP tool
servers and the Ollama bridge.

## Measurement

```
PYTHONPATH=src python -m pytest tests/unit -q --cov=aura --cov-report=term-missing
```

- Unit suite only (UI tests are excluded; they need an offscreen Qt run and would add the
  whole `aura/ui` tree to the denominator).
- Whole `aura` package: **33 %** (65 130 statements) — `aura/ui` is largely untested by the
  unit suite and dominates the miss count.
- Agent path (`aura/core` + `aura/integrations`, 77 files, 17 439 statements): **73 %**.

| Package | Files | Statements | Missed | Coverage |
| --- | --- | --- | --- | --- |
| `src/aura/core` | 65 | 11 975 | 3 221 | **73 %** |
| `src/aura/integrations` | 12 | 5 464 | 1 422 | **74 %** |

## Key agent modules

| Module | Coverage |
| --- | --- |
| `core/agent_instructions.py` | 100 % |
| `core/unsaved_overlay.py` | 100 % |
| `core/kilo_change_proposals.py` | 86 % |
| `integrations/mcp_client.py` | 86 % |
| `core/editor_context.py` | 85 % |
| `core/coding_plans.py` | 84 % |
| `core/acp_session_registry.py` | 82 % |
| `core/proposal_drafts.py` | 82 % |
| `integrations/acp_transport.py` | 81 % |
| `integrations/kilo_acp.py` | 80 % |
| `integrations/acp_protocol.py` | 80 % |
| `core/coding_tasks.py` | 80 % |
| `core/change_sets.py` | 79 % |
| `core/coding_recovery.py` | 77 % |
| `core/file_application.py` | 75 % |
| `integrations/ollama_tool_bridge.py` | 75 % |
| `integrations/kilo_config.py` | 71 % |
| `integrations/ide_context_server.py` | 68 % |
| `integrations/proposal_tool_server.py` | 59 % |
| `core/agent_budget.py` | 39 % |

Lowest files outside the agent path: `core/lsp_edits.py` 0 %, `core/py_debug_bridge.py` 0 %,
`core/change_tracker.py` 15 %, `core/port_scanner.py` 20 %, `core/test_explorer.py` 24 %,
`core/task_runner.py` 26 %. These are editor/LSP helpers not used by the coding-agent flow.

## Gaps closed this stage

`tests/unit/test_agent_path_edge_cases.py` (7 tests) exercises previously uncovered branches:

- `ide_context_server`: unknown tool name → `Error: unknown tool '…'`; `ide_search_code` empty
  query and no-match paths; git status/diff degrade gracefully; `ide_read_file` rejects a
  path outside the workspace root.
- `proposal_tool_server` dispatch: unknown JSON-RPC method → `-32601`; unknown tool →
  `-32602`; `ide_list_proposals` empty listing; `ide_propose_file` drafts a new file without
  writing the workspace and rejects an existing path (`isError` true, file untouched).
- `ollama_tool_bridge`: an unreachable upstream returns a JSON **502** (error payload), not
  a hang or crash.

Result: `python -m pytest tests/unit/test_agent_path_edge_cases.py -q` → **7 passed**, ruff
clean.

## Notes and limitations

- The measured baseline precedes the new edge tests; the two servers' numbers in the key
  table are from the full-suite measurement and are the floor, not the ceiling.
- Coverage is statement coverage only; branch coverage was not measured.
- The 73–74 % package figures sit just under the plan's "≥ 75 % on `aura/core`,
  `aura/integrations`" target. Reaching it means covering optional LSP/debug helper branches
  that the coding-agent path does not use; no threshold was made a hard gate in this pass.
- The unit suite passes with the new file; the chunked offscreen UI suite was last verified
  green in the closure stage (all four chunks exit 0).
