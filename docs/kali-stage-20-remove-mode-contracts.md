# KALI Stage 20 — Remove the mode-contract prompt prefixes

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–19 changes remain uncommitted)

Scope: KALI prefixed every first prompt of a session with its own prose
"contract" for ask/debug/review/plan modes, even though the requested mode is
already sent to Kilo through ACP (`session/set_mode`). The prefix duplicated
Kilo's native mode instructions and inflated the prompt. The envelope contracts
that KALI itself parses (`plan_request_instruction`,
`proposal_request_instruction`) are unchanged.

## Removed

- `ChatPanel._mode_contract_key`, `_apply_mode_contract` and
  `_apply_mode_contract_once` in `src/aura/ui/widgets/chat_panel.py`, plus the
  `_kilo_contract_marker` reset on workspace switch.
- The `text = self._apply_mode_contract_once(text)` call in
  `chat_panel_kilo_task.py` and the `_kilo_contract_marker` initialiser in
  `chat_panel_ui.py`.
- `ask_instruction`, `debug_instruction`, `review_instruction`,
  `_MODE_INSTRUCTIONS` and `mode_request_instruction` from
  `src/aura/core/agent_instructions.py` (module now only holds the plan and
  proposal envelope contracts).
- `tests/ui/test_agent_mode_contracts.py` (whole file) and the
  `test_mode_request_instruction_dispatches_ask_debug_review_and_plan` case in
  `tests/unit/test_agent_instructions.py`.

## Not removed

- `plan_request_instruction` and `proposal_request_instruction` — the plan and
  change-proposal review workflow parses those explicit `kali-implementation-plan`
  / `kali-change-proposal` envelopes.
- Mode selection itself: the mode chip still resolves to Kilo's own ACP mode
  list (populated from `extract_session_options`) and is applied with
  `set_mode`.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `tests/unit/test_agent_instructions.py`, `tests/ui/test_kilo_worker_mode.py`,
  `tests/ui/test_chat_panel_kilo_wiring.py` — 10 passed.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` — all
  tests passed (4 skipped). A combined `tests/unit tests/ui` run was attempted
  and timed out after 30 minutes without output, so the full UI suite is not
  verified here; the targeted UI suites above pass.
