# `ide_search_code` missed real matches (Stage 28)

_Date: 2026-12-28 (18:05–18:35 NST) · Branch switched by a concurrent session to `feat/agent-chat-3d`_

## What the smoke test showed

Smoke-testing every read-only `ide_*` tool against this repository (1,496 files, 1,213 text
files) turned up one wrong answer:

```
ide_search_code {"query": "def compute_prompt_budget"}
No matches for 'def compute_prompt_budget'.
```

The text is on line 85 of `src/aura/core/agent_budget.py`, and `ide_symbol_search` /
`ide_repo_map` both locate the symbol. Everything else in the sweep behaved: file reads and
listings, project facts/outline, symbol search, repo map, semantic search (slow first call,
~55–90 s, then ~55 s), git status/diff/log/blame, dependencies, tasks, checkpoint list,
diagnostics/test-results/open-editor messages, and clear errors for bad arguments
(`ide_preview_search_replace` needs `patch`, LSP needs `line`/`column`).

## Root cause

This host has no `rg` on `PATH`, so `ripgrep_search` used its Python fallback, which had two
budget bugs in `src/aura/core/ripgrep_search.py`:

1. `_iter_text_files(root, max_files=400)` counted **every** directory entry against
   `max_files` and only applied the text-file filter afterwards. The alphabetical walk spent
   the whole 400-file budget on `.github/`, `docs/`, `scripts/`, binary assets and other
   early entries, so `src/aura/...` was never read and the search honestly returned
   "No matches" for code that exists.
2. `_fallback_walk` ignored the `max_files` argument entirely, so the fallback never matched
   the documented bound and could not be capped by callers.

## Fix

`src/aura/core/ripgrep_search.py`
- `_iter_text_files` now filters (`_is_secret`, `_is_text_file`) **before** counting, so the
  budget measures text files actually searched.
- `_fallback_walk(root, query, limit, max_files=400)` forwards `max_files` to
  `_iter_text_files`, and `ripgrep_search` passes its `max_files` through to the fallback.

`src/aura/integrations/ide_context_server.py`
- `_MAX_SEARCH_FILES` raised 400 → 1500 so the Python fallback covers a workspace of this
  size (1,213 text files) instead of silently dropping the tail of the tree. Search for
  `def compute_prompt_budget` now returns in 0.3 s over this repo and reports
  `src/aura/core/agent_budget.py:85: def compute_prompt_budget(`.

## Tests

`tests/unit/test_ripgrep_search.py` (9 tests, all passing)
- `test_fallback_search_reaches_source_files_behind_many_binary_entries` — 500 binary blobs
  ahead of `src/deep.py`; the hit must still be found (fails on the old counting).
- `test_fallback_search_bounds_text_files_by_max_files` — 12 matching text files, `max_files=4`
  → exactly 4 hits (fails on the old ignored bound).
- Existing 7 tests unchanged and green.

## Verification

- `python -m pytest tests/unit/test_ripgrep_search.py tests/unit/test_agent_path_edge_cases.py tests/unit/test_run_checks.py -q` → 27 passed.
- Live check: `ctx.search("def compute_prompt_budget", 3)` returns the `agent_budget.py:85`
  hit in 0.3 s; timing of the full fallback walk at `max_files=2500` is 1.5 s.
- `ruff check` clean on touched files; full unit suite run recorded in
  `C:\Users\Bishal\.capy\work\unit_stage28.log`.

## Remaining limitation

Without `rg` installed, a repository above 1,500 text files still gets a prefix-only scan
(alphabetical by directory); installing ripgrep removes that bound. The tool's docstring
already states the ripgrep-first, Python-fallback contract.
