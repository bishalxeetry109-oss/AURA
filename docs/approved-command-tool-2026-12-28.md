# User-approved workspace command tool (Stage 27)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The agent could run detected checks (`ide_run_checks`) and named project tasks
(`ide_run_task`), but had no way to run an arbitrary workspace command such as
`git status`, a filtered test target, or a build script. That left common coding
loops outside the agent's reach.

## Design

- **Tool**: `ide_run_command` (`COMMAND_TOOL_NAMES`), registered in the
  `kali-ide-context` MCP server. It takes `argv` as a list of strings (never a
  shell string), optional workspace-relative `cwd`, and an optional `timeout`
  clamped to 1–180 seconds.
- **Approval**: `_kilo_mcp_ask_tools` now always attaches
  `kali-ide-context_ide_run_command` as an **ask-permission** tool, so Kilo asks
  the user through the existing chat permission UI before each call. The wildcard
  stays `deny` and the tool is not in `READ_ONLY_TOOL_NAMES`.
- **Policy**: `command_policy_violation()` refuses destructive executables
  (`rm`, `del`, `format`, `taskkill`, `shutdown`, `chmod`, `sudo`, …) and
  shells (`cmd`, `powershell`, `bash`, `sh`, …) so the argv policy cannot be
  bypassed through a shell string. Git mutations (`push`, `reset`, `clean`,
  `rebase`, `restore`, `checkout`, `filter-branch`, `update-ref`) are refused.
- **Execution**: reuses `_execute_bounded_command` (single active process,
  process-group termination on timeout or the task cancel flag, bounded output).
  The working directory must resolve inside the workspace. Results are stored in
  the task-scoped check-result snapshot so `ide_test_results` can recall them.
- **Prompt**: `LOCAL_AGENT_PROMPT` names the tool; the prompt/tool consistency test
  includes `COMMAND_TOOL_NAMES` in its allowlist and asserts the prompt names it.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/integrations/ide_context_server.py` | `IdeContext.run_command`, `command_policy_violation`, `_COMMAND_TOOLS`/`COMMAND_TOOL_NAMES`, tool listing and dispatch |
| `src/aura/ui/widgets/chat_panel_ollama.py` | `_kilo_mcp_ask_tools` always includes the command tool |
| `src/aura/integrations/kilo_config.py` | `LOCAL_AGENT_PROMPT` names `ide_run_command` |
| `tests/unit/test_command_tool.py` | new (4 tests) |
| `tests/unit/test_prompt_tool_consistency.py` | includes command tool in prompt/tool catalog check |
| `tests/ui/test_task_tools_wiring.py` | ask-tool expectation includes the command tool |

## Verification

| Check | Result |
| --- | --- |
| `pytest tests/unit/test_command_tool.py test_prompt_tool_consistency.py test_task_tools.py test_stage06_4_4_release_audit.py test_stage06_9_1_security.py` | 27 passed |
| Offscreen UI: `test_task_tools_wiring.py test_lean_local_tools.py` | 3 passed |
| `python -m ruff check .` | All checks passed |
| `python -m pytest tests/unit -q` | exit 0 |

## Limits

- Only argv commands are supported (no shell interpolation); destructive and
  shell commands are refused even after approval.
- The live Kilo ask-permission round trip for the command tool was not exercised
  here; the config write and the tool policy/behaviour are covered
  deterministically, matching the task-tool stage limits.
