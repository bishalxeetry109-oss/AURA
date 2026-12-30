# Prompt-relevant project memory ranking (Stage 45)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Change

Project-memory prompt injection previously took the first 12 stored facts in
storage order, so useful conventions could be pushed out by unrelated ones.
`_project_memory_block(limit=12, query="")` now tokenizes the current prompt
(lowercase alphanumeric terms of 3+ chars) and stable-sorts facts by keyword
overlap before truncating to 12; the prompt composer passes the user text as
the query. With no query the original order is kept.

## Files changed

- `src/aura/ui/widgets/chat_panel_kilo_memory.py` — keyword-overlap ranking.
- `src/aura/ui/widgets/chat_panel.py` — pass `raw_text` as query.
- `tests/ui/test_project_memory_teach.py` — relevance ranking test.

## Verification

| Check | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen pytest tests/ui/test_project_memory_teach.py` | 3 passed |
| `python -m ruff check` on changed files | All checks passed |
