# Model fallback chain and capability-aware default selection (Stage 32)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

Two model-resilience holes remained in the chat path:

1. When a selected Ollama model was not installed, the turn stopped with an
   error even when the configured `ai.fallback_model` was installed.
2. The default local model chosen after discovery was the first non-thinking
   model in list order, ignoring tool-call verification records.

## Design

- **Fallback chain**: after the Ollama probe reports the requested model missing,
  `_on_ollama_probe_done` checks `ai.fallback_model` (with or without the
  `ollama/` prefix). If installed, it notes the substitution, selects the
  fallback in the Kilo model combo (`_select_kilo_model`) and continues the
  same task; otherwise the original "not installed" error and composer restore
  are unchanged.
- **Capability-aware default**: `_preferred_default_ollama_model` now checks the
  `ModelCapabilityStore` and prefers a model whose record is
  `TOOL_CALL_VERIFIED`, falling back to the previous first non-thinking model
  order.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/ui/widgets/chat_panel_ollama.py` | `_configured_ollama_fallback`, `_select_kilo_model`, fallback branch in `_on_ollama_probe_done` |
| `src/aura/ui/widgets/chat_panel.py` | capability-aware `_preferred_default_ollama_model` |
| `tests/ui/test_model_fallback.py` | new (3 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_model_fallback.py test_kilo_ollama_probe.py test_kilo_default_model_selection.py` | 10 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- The fallback applies to local Ollama selections; remote provider models keep
  their explicit selection.
- The default-model preference only ranks by tool-call verification state, not
  measured latency.
