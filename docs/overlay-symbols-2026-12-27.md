# Overlay-aware symbol search and repo map (C-12)

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Gap

`ide_read_file` and `ide_search_code` already read unsaved editor buffers through the
unsaved-buffer overlay (G-06), but `ide_symbol_search` and `ide_repo_map` came only from the
disk-based symbol index — a dirty buffer's new/renamed symbols were invisible to the agent.

## Change

`src/aura/integrations/ide_context_server.py`:

- `IdeContext._overlay_symbols()` extracts symbols from the overlay's unsaved files with the
  existing `symbol_index.extract_symbols(text, rel_path)`.
- `IdeContext._combined_symbols(index, query, cap)` merges disk index results with overlay
  symbols: overlay paths replace disk symbols for the same file, matches are filtered by
  name/qualified/signature, then sorted and capped.
- `symbol_search()` and `repo_map()` now use `_combined_symbols()`, keeping their existing
  output formats.

No change to the tool list, schema, allowlist, or security boundary.

## Tests

`tests/unit/test_overlay_symbols.py` (3):

- unsaved buffer with a renamed function and a new class is found and the old disk symbols are
  hidden from search;
- `repo_map()` reports the overlay's symbols;
- without an overlay the disk-based symbols still work.

## Verification

| Command | Result |
| --- | --- |
| `python -m pytest tests/unit/test_overlay_symbols.py tests/unit/test_ide_context_server.py tests/unit/test_run_checks.py -q` | 18 passed |
| `python -m ruff check src/aura/integrations/ide_context_server.py tests/unit/test_overlay_symbols.py` | clean |
| `python -m pytest tests/unit -q` | 1 failure: `test_stage05_prompt_lifecycle.py::test_real_progress_resets_stall_while_metadata_does_not` — a timing-sensitive test that passes in isolation (~83 s), i.e. flaky under full-suite load, unrelated to this change |
