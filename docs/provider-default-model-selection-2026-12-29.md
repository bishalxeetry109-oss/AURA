# Provider-aware default Kilo model selection (Stage 42)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Fix

After discovery, the chat panel preferred `ollama/<ai.model_name>` even when KALI
was configured for a remote provider — so an OpenAI (`gpt-4o-mini`) or
Anthropic configuration selected an `ollama/gpt-4o-mini` entry that does not
exist. The preferred default now maps the configured KALI provider through
`KILO_PROVIDER_IDS` (`openai/gpt-4o-mini`, `google/...`, etc.); provider-
qualified model names pass through unchanged, and non-remote providers keep the
`ollama/<name>` path.

## Files changed

- `src/aura/ui/widgets/chat_panel.py` — provider-aware preferred model in
  `_on_kilo_discovery_complete`.
- `tests/ui/test_kilo_default_model_selection.py` — new remote-provider test.

## Verification

| Check | Result |
| --- | --- |
| `test_kilo_default_model_selection.py test_kilo_prewarm.py test_model_fallback.py` (offscreen) | 9 passed |
| `python -m ruff check` on changed files | All checks passed |
