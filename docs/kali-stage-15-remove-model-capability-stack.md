# KALI Stage 15 — Remove the custom model-capability verification stack

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–14 changes remain uncommitted)

Scope: delete KALI's own model capability store, compatibility profiler,
probe/verify jobs and gating UI. Kilo ACP + Ollama is the runtime; a local
model is tried as-is rather than being graded by a KALI-side matrix.

## Removed modules

- `src/aura/ai/agent_capability.py` (live Kilo ACP verification loop)
- `src/aura/ai/model_capabilities.py` (capability store)
- `src/aura/ai/model_compatibility.py` (profiles, gates, warnings)
- `src/aura/ai/model_compat_badge.py` (chat header badge)
- `src/aura/core/capability_probe.py` (5-point Ollama probe)
- `scripts/evaluate_model_compat.py`

## Removed wiring

- `chat_panel.py` `_preferred_default_ollama_model` no longer prefers
  "tool-verified" records; it picks the CPU-ordered default.
- `chat_panel_model.py` `_refresh_model_compat_chip` plus the chip widget and
  its signal hookups in `chat_panel_ui.py` / `chat_panel_kilo.py`.
- `main_window_local_models.py` model-selection capability gate (warning modal
  / status-bar caveat) is gone; selection just updates config.
- `local_models_panel.py`: `ModelCapabilityStore`, `capability_store` argument,
  Capability probe + Verify agent buttons/methods, capability labels in the
  model list, capability detail lines in Inspect, and capability writes from
  smoke/tool-call tests; `apply_to_kilo` no longer shows a tool-calling
  verification warning.
- `ollama_runtime.py` `capability_probe` method.

## Retained

- `core/agent_capabilities.py` — the ChangeSet permission model (different
  concept, used by proposal/application safety).
- `core/compatibility.py` (`build_compatibility_report`) — Kilo/Ollama
  environment compatibility panel, unrelated to model capability grading.
- `ai/tool_call_validation.py` and the Local Models "Validate tool calls"
  action (single call through the model manager).

## Tests

Deleted the 14 capability-stack test modules (chat model compat, granite
capability/display labels, capability probe/intelligence, model capabilities,
model compatibility, model provider/qwen3/model-selection compatibility).
Trimmed the compat-only cases from `test_stage05_4_tool_calling.py`,
`test_stage05_7_qwen3_runtime.py`, `test_model_fallback.py` and the live
integration module.

## Verification

- `python -m ruff check src tests scripts` — passed.
- Import scan — all `aura.*` modules import.
- `python -m pytest tests -q --collect-only` — collects cleanly.
- `python -m pytest tests/unit -q` — passes.
