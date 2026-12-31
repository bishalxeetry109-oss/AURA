# Read-only web search tool (Stage 35)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The agent could fetch a known URL (`ide_web_fetch`) but had no way to discover
documentation links when it did not already know the URL.

## Design

- **Tool**: `ide_web_search` in the `kali-ide-context` read-only list. Takes
  `query` (max 200 chars) and optional `limit` (1–10, default 5), queries the
  DuckDuckGo HTML endpoint, and returns numbered result titles, resolved URLs
  (DuckDuckGo redirect links decoded), and snippets (300 chars each).
- **Safety**: uses the same `_is_public_web_url` SSRF guard as `ide_web_fetch`
  for the fixed endpoint, 15 s timeout, 200 KB response cap; no page following.
- **Prompt**: `LOCAL_AGENT_PROMPT` points to search-then-fetch for public docs.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/integrations/ide_context_server.py` | `IdeContext.web_search`, parser helpers, tool schema and dispatch |
| `src/aura/integrations/kilo_config.py` | `LOCAL_AGENT_PROMPT` names `ide_web_search` |
| `tests/unit/test_web_search_tool.py` | new (4 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_web_search_tool.py test_web_fetch_tool.py test_prompt_tool_consistency.py test_stage06_4_4_release_audit.py` | 27 passed |
| `python -m ruff check` on changed files | All checks passed |
| `python -m pytest tests/unit -q` | exit 0 |

## Limits

- Search results come from DuckDuckGo HTML markup, which is a third-party page
  and may change or rate-limit; failures are reported as tool errors.
- Deterministic tests use a stub HTTP client and make no live internet request.
