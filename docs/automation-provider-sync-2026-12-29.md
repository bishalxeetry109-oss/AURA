# Provider-agnostic automation agent task (Stage 38)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

`AutomationEngine._run_agent_task` always forced the model into the local
Ollama provider (`ollama/<name>`) and created its `KiloACPClient` without
provider environment variables. Automation agent steps therefore could not use
the remote providers and API keys configured in KALI settings, unlike the chat
agent.

## Design

- Resolve the configured provider: `openai`, `anthropic`, `groq`, `openrouter`,
  `gemini` map to Kilo provider ids through `KILO_PROVIDER_IDS`; models already
  containing `/` are treated as provider-qualified; everything else keeps the
  existing `ollama/<name>` path.
- For remote providers, `KiloConfigManager.ensure_provider_model` writes the
  provider base URL / model entry into the project Kilo config, and the client
  is launched with `env=provider_env(model_manager)` (same secret hand-off as
  the chat agent).
- The Ollama branch is unchanged (tool bridge + `ensure_local_ollama`).

## Files changed

| File | Change |
| --- | --- |
| `src/aura/automation/engine.py` | provider-aware model resolution, provider config sync, client env |
| `tests/unit/test_provider_model_sync.py` | new automation provider test |

## Verification

| Check | Result |
| --- | --- |
| `test_provider_model_sync.py test_automation_engine.py` | 17 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- The editor inline-edit service still relies on the shared chat client when
  available; when it creates its own client it uses Kilo's own credentials.
- Provider API keys still travel only through the child process environment.
