# Editor inline edit syncs its provider model config (Stage 43)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

`EditorAgentService` passed provider credentials to its owned Kilo client but
did not register a provider-qualified model (`openai/...`, `google/...`) in the
project Kilo config, so remote inline edits could fail to resolve the model.

## Design

- `EditorAgentService` accepts an optional `model_sync_provider(model_id, cwd)`
  callback and calls it before starting an inline edit when a model is
  configured.
- `MainWindow` supplies a callback that routes to the chat panel's
  `_write_kilo_provider_config(cwd, model_id)`, reusing the existing provider
  sync (which is a no-op when no KALI key is configured for the provider).

## Files changed

- `src/aura/services/editor_agent_service.py` — `model_sync_provider` hook.
- `src/aura/ui/main_window.py` — wires the callback to the chat panel writer.
- `tests/unit/test_editor_agent_service.py` — new test.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/unit/test_editor_agent_service.py` | 8 passed |
| `python -m ruff check` on changed files | All checks passed |
