# Model routing, provider-agnostic Kilo sync and agent benchmark

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

Goal: raise the agent's ceiling on the model layer and make future upgrades
measurable. Two pieces shipped together:

1. Provider-agnostic model wiring for the reviewed Kilo agent.
2. A deterministic benchmark harness over the plan → proposal → change set →
   approve → apply → verify → rollback pipeline.

## 1. Provider-agnostic Kilo model sync

### Before

Only `ollama/*` model ids were written to the project Kilo config
(`chat_panel_ollama._write_kilo_ollama_config` returned early for everything
else). Remote providers configured in KALI settings — OpenAI, Anthropic, Groq,
OpenRouter, Gemini — were unknown to Kilo ACP, and their API keys never reached
the Kilo child process.

### What shipped

| Area | Change |
| --- | --- |
| `src/aura/integrations/kilo_config.py` | New `KiloConfigManager.ensure_provider_model(...)` writes `provider.<id>.options.baseURL`, `provider.<id>.models.<model>` (limits, temperature/top_p, `tool_call`) and the top-level `model`/`small_model`. It never writes API keys. |
| `src/aura/ai/provider_env.py` | New module mapping KALI provider ids to Kilo provider ids (`gemini` → `google`), splitting `provider/model` ids, resolving stored keys (config or keyring), default base URLs and building the child-process environment (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY`/`GOOGLE_GENERATIVE_AI_API_KEY`, `OLLAMA_API_KEY`). |
| `src/aura/integrations/kilo_process.py` | `launch_acp_process(..., extra_env=None)` merges provider environment into the Kilo process environment. |
| `src/aura/integrations/kilo_acp.py` | `KiloACPClient(env=...)` stores the environment and forwards it on `connect()`. |
| `src/aura/ui/widgets/chat_panel_ollama.py` | New `_kilo_provider_env()` and `_write_kilo_provider_config(root, model_id)`: when a remote provider has a KALI key, its model is registered in the project Kilo config. |
| `src/aura/ui/widgets/chat_panel_kilo_task.py` | Non-Ollama selections run the provider sync and the chat client launches with the provider environment. |

Kilo Gateway models (`kilo/...`, e.g. `kilo/kilo-auto/free`) already work
through Kilo's own login and are left alone by this sync.

## 2. Planner role routing

- New config field `ai.role_planner` (persisted through settings save).
- `ChatPanelModelMixin._routed_kilo_model_id()` picks the configured planner
  model in `plan`/`ask` modes and `role_code_review` in `review` mode, falling
  back to the combo selection. Bare local model names are normalised to
  `ollama/<name>`.
- Role selectors in the chat panel and the Local Models panel now list
  **Planner**; assigning a model to it no longer affects code-mode tasks.

## 3. Agent benchmark harness

`scripts/benchmark_agent.py` runs seeded tasks against the real review
pipeline with a temporary workspace, no model, Kilo process or GUI:

| Task | Checks |
| --- | --- |
| `plan_accept` | plan envelope accepted, user acceptance recorded |
| `replace_single_file` | replace → apply → verify → rollback restores content |
| `replace_multi_file` | two-file replace applies and rolls back together |
| `create_new_file` | create appears after apply and disappears after rollback |
| `delete_file` | delete removes the file and rollback restores it |
| `reject_escape_path` | `../escape.py` proposal is rejected |

Options: `--json`, `--list`, `--task <name>`. Exit code is non-zero when any
task fails. Local run: **6/6 passed in ~448 ms**.

## Files touched

- `src/aura/ai/provider_env.py` (new)
- `src/aura/integrations/kilo_config.py`
- `src/aura/integrations/kilo_process.py`
- `src/aura/integrations/kilo_acp.py`
- `src/aura/core/config.py`
- `src/aura/ui/widgets/chat_panel_ollama.py`
- `src/aura/ui/widgets/chat_panel_kilo_task.py`
- `src/aura/ui/widgets/chat_panel_model.py`
- `src/aura/ui/widgets/local_models_panel.py`
- `src/aura/ui/widgets/main_window_automation.py`
- `src/aura/ui/main_window.py`
- `scripts/benchmark_agent.py` (new)
- `tests/unit/test_provider_model_sync.py` (new, 12 tests)
- `tests/unit/test_agent_benchmark.py` (new, 2 tests)

## Verification

| Check | Result |
| --- | --- |
| `python scripts/benchmark_agent.py` | 6/6 passed (~448 ms) |
| `pytest tests/unit/test_provider_model_sync.py tests/unit/test_agent_benchmark.py` | 14 passed |
| Targeted unit suites (kilo_config, kilo_process, kilo_acp, ollama/kilo upgrades, runtime, replay, model manager/selection, security) | passed |
| Offscreen UI suites (default model selection, Kilo wiring/worker/runtime, model compat) | 14 passed |
| `python -m ruff check .` | All checks passed |
| `python -m pytest tests/unit -q` | exit 0 |

## Limits

- Provider sync covers the chat agent's Kilo client. The automation engine and
  editor inline-edit service create their own Kilo ACP clients without the
  provider environment; they still rely on Kilo's own credentials.
- Provider API keys are passed only through the child environment, never
  written into project Kilo config.
