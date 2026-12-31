# KALI Stage 07 — Final rules compaction

Date: 2026-12-29
Scope: reduce the project rule text Kilo loads into every session while
keeping the workflow and explicit security boundary.

## Changes

- `.kilocode/rules/workflow.md` — 296 bytes: orient, read, edit, and test rules.
- `.kilocode/rules/autonomous-loop.md` — 281 bytes: autonomy, destructive-command
  prohibition, and delegation.
- `AGENTS.md` — 582 bytes: project facts, rule pointers, and explicit security
  invariant (Kilo ACP only, reviewable drafts, no direct shell/file writes).
- `src/aura/core/repo_rules.py` — generator templates updated to emit the same
  compact files for new workspaces.

## Size

| Rules payload | Before Stage 03 | After Stage 07 |
| --- | ---: | ---: |
| `AGENTS.md` + two `.kilocode/rules` files | 2,376 B / ~594 tok | 1,159 B / ~290 tok |

Total reduction: **−1,217 bytes / ~304 estimated tokens** (~51%) from the
original project rules, with the security boundary still explicit. At the
measured ~18.7 tok/s prefill rate this saves roughly 16 seconds of cold
prefill per new Kilo session.

## Verification

- `tests/unit/test_stage03_prompt_optimization.py` (compact rules + security),
  `test_repo_rules.py` (generator preservation/idempotency),
  `test_prompt_tool_consistency.py`, and `test_agent_instructions.py` — 19
  passed.
- `python -m ruff check src/aura/core/repo_rules.py` — passed.
