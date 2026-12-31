# Phase 5 — Deterministic ACP replay pipeline test

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Goal

Cover the full production chain — ACP transport → typed events → response inspection →
change proposal → ChangeSet creation — without Kilo CLI, Ollama, or a real model, so the
pipeline runs in CI in seconds.

## Added

- `tests/fixtures/acp/replay_proposal_turn.json`: a recorded turn script — thought chunk,
  tool call start/complete, usage update, and a `kali_change_proposal` assistant reply for a
  one-line edit to `app.py`.
- `tests/unit/test_acp_replay_pipeline.py`: a scripted in-memory ACP peer (`_ScriptedProcess`)
  that answers `initialize`, `session/new`, and `session/prompt` and replays the fixture's
  notifications. The test drives the production `KiloACPClient`:
  - asserts `stopReason == "end_turn"`;
  - asserts mapped `AgentThoughtDelta`, `ToolCallStart`, `ToolCallComplete`, `UsageUpdate`
    events;
  - joins `AgentMessageDelta`s into the proposal text and asserts
    `inspect_assistant_response(text) == []`;
  - creates a `ChangeSetService` + `ChangeProposalService` and runs
    `create_change_set_from_response`, asserting the file, proposed content, and a `+x = 10`
    patch line;
  - asserts the workspace file is untouched (nothing applies without user approval).

## Verification

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit/test_acp_replay_pipeline.py -q` | 1 passed (~7 s) |

## Notes

The CI workflow from Phase 0 runs this test as part of `tests/unit` on Ubuntu and Windows,
so the end-to-end agent chain now has a deterministic guard in addition to the opt-in live
integration tests.
