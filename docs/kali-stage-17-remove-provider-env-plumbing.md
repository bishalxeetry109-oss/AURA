# KALI Stage 17 — Remove the remote provider environment plumbing

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–16 changes remain uncommitted)

Scope: remove the last traces of remote-provider credential forwarding. Since
KALI runs only the local Ollama server (`provider.ollama.options.baseURL` in
`.kilocode/kilo.json`), every remaining helper in that path returned an empty
value.

## Removed

- `src/aura/ai/provider_env.py` — `provider_env`, `provider_key`,
  `provider_base_url`, `provider_for_model`, `split_kilo_model_id`; all
  returned constants / did nothing once remote providers were gone.
- `ChatPanelOllamaMixin._kilo_provider_env` and the `env=` argument at both
  `KiloACPClient(...)` construction sites (`chat_panel_kilo_session.py`,
  `chat_panel_kilo_task.py`).
- `MainWindowEditorContextMixin._agent_provider_env`.
- `KiloACPClient(env=...)`, `KiloACPClient.env`, and
  `launch_acp_process(extra_env=...)` — no caller ever supplied a non-empty
  mapping, so the ACP child process inherits the plain environment.
- The provider-env assertions in `tests/unit/test_provider_model_sync.py`;
  the model sync, invalid-provider and routed-model tests stay.

## Not removed

- `KiloConfigManager.ensure_provider_model` — still used by the Ollama project
  config sync and its tests.
- `KiloACPClient(binary=...)` / `launch_acp_process(cwd=...)` — the `binary`
  default of `"kilo"` stays so existing callers and `test_kilo_process.py`
  keep working.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `tests/unit/test_provider_model_sync.py`, `test_kilo_process.py`,
  `test_kilo_acp.py`, `test_ollama_and_kilo_upgrades.py`,
  `tests/ui/test_chat_panel_kilo_wiring.py`, `tests/ui/test_kilo_worker_mode.py`
  — 50 passed.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` —
  all tests passed (4 skipped).
