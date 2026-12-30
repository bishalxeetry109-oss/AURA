# KALI Stage 21 — Inline the session title fallback and drop its module

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–20 changes remain uncommitted)

Scope: `core/title_generation.py` only spawned a thread that computed a
deterministic truncated string — the background Ollama title call it was
written for is gone. The chat panel now derives the title synchronously and the
module is deleted.

## Removed

- `src/aura/core/title_generation.py` (`maybe_generate_title`, `_fallback_title`,
  `_looks_titled` and the in-flight bookkeeping).
- The title-generation cases in `tests/unit/test_frontend_units.py`
  (`test_fallback_title_normalizes_and_truncates`, `test_looks_titled_rules`,
  `test_maybe_generate_title_skips_titled_or_empty`) and its now-unused
  `threading` import.

## Changed

- `ChatPanel._maybe_title_session` (in `chat_panel_kilo.py`) now reads the
  stored title, skips when it is already 4–80 characters, skips `kilo-session…`
  and too-short prompts, and otherwise applies the same whitespace-collapsed,
  80-character-truncated title directly. It no longer starts a thread.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `tests/unit/test_frontend_units.py` — 2 passed.
- `tests/ui/test_history.py`, `tests/ui/test_stage05_chat_panel_response.py`,
  `tests/ui/test_kilo_worker_mode.py` — 20 passed.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` — all
  tests passed (4 skipped).
