# KALI Stage 05 — Per-turn prompt reuse and editor-context cap

Date: 2026-12-29
Scope: cut repeated per-turn tokens in long Kilo sessions after the first turn.

## Changes

- `src/aura/ui/widgets/chat_panel.py`
  - Added `_apply_mode_contract_once()`: the ASK/DEBUG/REVIEW/PLAN contract is
    now prefixed once per Kilo session and mode instead of on every user
    turn. A session change (including recovery) or mode switch re-applies it.
  - Editor-context block cap reduced from 2,400 to 1,600 characters.
  - Reset `_kilo_contract_marker` when the chat session is cleared.
- `src/aura/ui/widgets/chat_panel_kilo_task.py`
  - Uses `_apply_mode_contract_once` for normal turns; proposal retries keep
    their existing behavior.
- `src/aura/ui/widgets/chat_panel_ui.py`
  - Clears the contract marker with the session digest on transcript clear.
- `tests/ui/test_agent_mode_contracts.py`
  - Added a test covering once-per-session injection, mode switching, and a
    new session re-applying the contract.

## Effect

The Kilo session already retains the contract from the first turn in its
conversation history, so re-sending it on later turns only duplicated tokens.
Savings after the first turn in non-Code modes:

- PLAN: ~344 estimated tokens per turn no longer repeated.
- DEBUG: ~191 estimated tokens per turn no longer repeated.
- ASK/REVIEW: ~110–116 estimated tokens per turn no longer repeated.
- Editor context: up to 800 characters (~200 estimated tokens) less per turn
  when the active file buffer is large.

At the measured ~18.7 tok/s uncached prefill rate, that removes roughly
6–18 seconds of prefill per repeated plan/debug turn, depending on how much
of the conversation prefix is already cached.

## Verification

- `python -m pytest -q tests/ui/test_agent_mode_contracts.py` — 5 passed.
- Prompt/context regression tests (`test_stage06_8_plan_retry_ui.py`,
  `test_stage06_5_2_plan_ui.py`, `test_auto_context_blocks.py`,
  `test_chat_editor_context.py`, `test_stage02_incremental_context.py`,
  `test_stage03_prompt_optimization.py`, `test_agent_instructions.py`) —
  passed.
- `python -m ruff check` on changed files — passed.
