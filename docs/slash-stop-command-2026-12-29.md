# `/stop` halts agent, verify, and background work (Stage 47)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## UX

There was no typed way to halt everything: the Stop button targets the active
turn, and auto-verify or background agents could still be running with nothing
obvious to press. `/stop` now stops any running background agents, requests
cancellation of the active command/check, cancels the Kilo worker, and cancels
an in-flight auto-verify worker (from Stage 46), leaving a single "Cancelling…"
status. It is listed in `/help` and composer autocomplete.

## Files changed

- `src/aura/ui/widgets/chat_panel.py` — `/stop` slash handler and `/help` line.
- `src/aura/ui/widgets/chat_panel_ui.py` — `/stop` autocomplete entry.
- `tests/ui/test_cancel_verify_worker.py` — `/stop` cancellation test.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_cancel_verify_worker.py tests/ui/test_slash_autocomplete.py` | 10 passed |
| `python -m ruff check` on changed files | All checks passed |
