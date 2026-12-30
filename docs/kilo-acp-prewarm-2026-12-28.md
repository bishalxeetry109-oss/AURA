# Kilo ACP handshake prewarm (Stage 33)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The first prompt in a workspace paid the full Kilo ACP cold start: spawning
`kilo acp`, `initialize` (3–10 s), and `session/new` (6–35 s depending on MCP
servers). The discovery probe already knows Kilo is installed and available, but
the ACP connection was only created when the user pressed send.

## Design

- **Config**: `kilo.prewarm` (default `true`).
- **Prewarm**: when discovery completes with `status.available` and no prompt is
  waiting, `_prewarm_kilo_client()` creates the shared `KiloACPClient` and starts
  the existing `_KiloConnectWorker` in the background. Its `connected`/`failed`
  signals go through the normal `_on_kilo_connect_ready`/
  `_on_kilo_connect_failed` handlers; with no pending send, readiness just leaves
  the initialized client ready for the first prompt.
- **Send during warmup**: `_start_kilo_task` now captures the prompt as
  `_kilo_connect_pending` and resumes it when the handshake finishes (instead
  of only putting it back in the composer). If another prompt was already
  pending, the old "keep it in the box" behavior is kept.
- **Test safety**: prewarm is skipped when `PYTEST_CURRENT_TEST` is set unless a
  test sets `_kilo_prewarm_force`.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/core/config.py` | `KiloSettings.prewarm` |
| `src/aura/ui/widgets/chat_panel_kilo_session.py` | `_prewarm_kilo_client` |
| `src/aura/ui/widgets/chat_panel.py` | discovery triggers prewarm when Kilo is available |
| `src/aura/ui/widgets/chat_panel_kilo_task.py` | in-flight handshake prompt is queued and resumed |
| `tests/ui/test_kilo_prewarm.py` | new (4 tests) |
| `tests/ui/test_stage05_2_reliability.py` | handshake-send test asserts the queued prompt |

## Verification

| Check | Result |
| --- | --- |
| `test_kilo_prewarm.py test_stage05_2_reliability.py test_kilo_default_model_selection.py test_chat_panel_kilo_wiring.py` | 16 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- Prewarm only opens the ACP connection; it does not pre-create a session or
  load the model (the Ollama keep-alive path handles model residency).
- A failed prewarm reports the normal connection error and clears the client;
  the next send retries connecting.
