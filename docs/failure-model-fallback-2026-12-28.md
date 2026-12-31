# Automatic fallback retry after a failed turn (Stage 34)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The fallback chain only handled a missing local model before a turn started.
If a running turn failed with a retryable model/connection error, the prompt
was left in the failure state instead of being retried on the configured
`ai.fallback_model`.

## Design

- `_start_kilo_task` records the full prompt in `_kilo_last_full_prompt`.
- On `_on_kilo_failed`, `_maybe_schedule_failure_fallback(err)` checks:
  - the turn was not user-cancelled and the app is not shutting down;
  - this user send has not already used its one fallback retry
    (`_kilo_fallback_retries`, reset on a new user send);
  - the error matches a retryable hint (timeout, connection, ECONN, not found,
    unavailable, internal error, failed to);
  - the current model is `ollama/...`, the configured `fallback_model` differs
    and is in the installed Ollama model list.
- When all hold, the fallback is selected in the model combo
  (`_select_kilo_model`) and `_kilo_fallback_retry` stores the full prompt; a
  warning line notes the retry.
- `_cleanup_kilo_worker` routes the stored prompt once the failed worker is
  released (after any `/steer` prompt).

## Files changed

| File | Change |
| --- | --- |
| `src/aura/ui/widgets/chat_panel_ollama.py` | `_maybe_schedule_failure_fallback` |
| `src/aura/ui/widgets/chat_panel.py` | state init, send reset, call from `_on_kilo_failed` |
| `src/aura/ui/widgets/chat_panel_kilo_task.py` | record `_kilo_last_full_prompt` |
| `src/aura/ui/widgets/chat_panel_kilo_completion.py` | fallback retry hand-off in `_cleanup_kilo_worker` |
| `tests/ui/test_model_failure_fallback.py` | new (2 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_model_failure_fallback.py`, `test_main_window.py::test_agent_error_marks_timeline_failed_not_completed`, `test_stage06_4_2_proposal_ui.py`, `test_stage06_4_chat_proposal_ui.py` | 27 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- One automatic retry per user send; a second failure stays in the normal
  error state.
- Only local Ollama fallback models are retried automatically.
