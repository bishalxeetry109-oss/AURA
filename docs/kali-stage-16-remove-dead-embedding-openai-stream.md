# KALI Stage 16 — Remove dead helper modules after the stack removals

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–15 changes remain uncommitted)

Scope: delete modules that became unreachable once the custom agent stack,
automatic prompt context and capability stack were removed.

## Removed

- `src/aura/core/embedding_cache.py` — the semantic embedding index only fed
  the Stage 12 auto `semantic-chunks` prompt block (and its own tests), so it
  has no live consumer now.
- `src/aura/ai/openai_stream.py` — diagnostic-only SSE/tool-call parser used
  only by `scripts/probe_ollama_stream.py` and one test module.
- `scripts/probe_ollama_stream.py`.
- `tests/unit/test_embedding_cache_speed.py`, `test_embedding_query_cache.py`,
  `test_stage05_8_streaming.py`, and the embedding-only cases in
  `test_incremental_index_fts.py`, `test_performance_audit.py`,
  `test_speed_features.py`.

## Not removed

- `core/symbol_index.py` — still used by workspace symbols / repo map.
- `core/context_budget.py`, `core/prompt_layout.py` — token estimator and
  explicit attachment assembly.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import.
- `tests/unit/test_performance_audit.py`, `test_incremental_index_fts.py`,
  `test_speed_features.py` — passed.
