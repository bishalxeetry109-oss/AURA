# KALI Stage 12 — Remove automatic prompt context injection

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–11 changes remain uncommitted)

Scope: stop KALI from prepending its own automatic context blocks to every
Kilo prompt. On a CPU-only Ollama setup, uncached prefill runs at ~18.7 tok/s
(Stage latency attribution); the auto-injected blocks (repo map, semantic
chunks, editor context, git context, LSP diagnostics) added up to ~7.6 KB,
roughly ~1,900 tokens / ~100 s of extra prefill on a first turn.

Kilo has its own read/search tools and sees the workspace directly, so KALI no
longer duplicates that discovery in the prompt.

## Changed

- `ui/widgets/chat_panel.py` — `_compose_prompt_with_attachments` now assembles
  only the user-attached contexts (explicit `@`-mentions / quick context) plus
  the user's text. The automatic repo-map, semantic-chunks, editor-context,
  git-context and diagnostics blocks are gone.
- Removed the auto-context helpers from `ui/widgets/chat_panel_context.py`:
  `set_lsp_diagnostics_provider`, `set_editor_context_provider`,
  `_editor_context_for_prompt`, `_collect_lsp_diagnostics`,
  `set_git_context_provider`, `_git_context_for_prompt`,
  `_auto_diagnostics_context`, `_symbol_store_ready`, `_embedding_store_ready`.
- `ui/widgets/main_window_build.py` no longer wires the LSP/editor/git context
  providers into the chat panel (the providers themselves remain for other
  UI like error explanations).
- Removed chat-panel state `_auto_context_session_marker` and
  `_editor_context_provider`.

## Retained

- Explicit context attachments (`@file`, quick contexts, attach buttons) are
  still sent, with freshness refresh and the context chip bar.
- Prompt budgeting (`_fit_prompt_to_budget`) still guards context overflow.
- Mode contracts (`_apply_mode_contract_once`) and the autonomous preamble.

## Tests

- Deleted `tests/ui/test_auto_context_blocks.py`,
  `tests/ui/test_chat_editor_context.py`,
  `tests/ui/test_stage02_incremental_context.py`.
- Removed the three repo-map / semantic-chunk composition tests from
  `tests/ui/test_stream_batching.py` (kept the user-text/no-context test).

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- `tests/ui/test_stream_batching.py` + `tests/ui/test_attachment_freshness.py`
  — 9 passed.
