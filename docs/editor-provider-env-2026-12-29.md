# Editor inline-edit client receives provider credentials (Stage 39)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

`EditorAgentService` reuses the chat panel's initialized Kilo client when one is
available, but when it launches its own `KiloACPClient` (inline edit before any
chat connect) it was created without the provider environment and therefore
could not authenticate to remote providers configured in KALI.

## Design

- `_InlineEditWorker` accepts `env` and passes it to its own `KiloACPClient`.
- `EditorAgentService` accepts `env_provider` and forwards its result into the
  worker for each inline edit.
- `MainWindow` supplies `_agent_provider_env()` (via the editor-context mixin),
  which builds `provider_env(state.model_manager)`.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/services/editor_agent_service.py` | `env_provider` / worker `env` plumbing |
| `src/aura/ui/widgets/main_window_editor_context.py` | `_agent_provider_env` |
| `src/aura/ui/main_window.py` | passes `env_provider` to `EditorAgentService` |
| `tests/unit/test_editor_agent_service.py` | new test for the env hand-off |

## Verification

| Check | Result |
| --- | --- |
| `pytest tests/unit/test_editor_agent_service.py` (offscreen) | 7 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- A remote model still needs its provider entry in the project Kilo config;
  the chat panel and automation paths write that entry, and provider-qualified
  models configured there are usable by editor edits too.
