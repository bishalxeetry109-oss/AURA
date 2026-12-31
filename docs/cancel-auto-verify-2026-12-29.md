# Cancel stops an in-flight auto-verify run (Stage 46)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

`ChatPanel.cancel()` cancelled the Kilo worker and signalled the MCP check
runner, but not an auto-verify `_VerifyWorker` started after a completed turn.
Pressing Stop while verification ran left the test subprocess alive until it
finished or hit its 10-minute deadline.

## Change

`cancel()` now checks `_verify_worker` and calls its existing `cancel()` when
it is running. `_VerifyWorker` already checks the flag inside its step loop and
kills the subprocess, emitting `-999` so `_on_verify_finished` ignores the
cancelled result. Background-agent verify workers were already covered by
`_cancel_bg_agent`.

## Files changed

- `src/aura/ui/widgets/chat_panel.py` — cancel running verify worker.
- `tests/ui/test_cancel_verify_worker.py` — new test.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_cancel_verify_worker.py` | 1 passed |
| `python -m ruff check` on changed files | All checks passed |
