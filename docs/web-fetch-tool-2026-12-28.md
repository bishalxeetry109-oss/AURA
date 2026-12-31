# Read-only web documentation fetch tool (Stage 28)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The agent could only inspect local workspace evidence; when library API details
were not in the repo it had no way to read public documentation and had to
guess.

## Design

- **Tool**: `ide_web_fetch` in the `kali-ide-context` read-only tool list. It
  takes a public `http(s)` URL and an optional `max_chars` (default 4000, clamped
  500–12000) and returns bounded readable text.
- **SSRF protection**: `_is_public_web_url()` requires `http`/`https`, resolves
  the host and refuses loopback, private, link-local, multicast, reserved and
  unspecified addresses. Redirects (up to 3) are re-validated before following.
- **Content handling**: only text content types (`text/html`, `text/plain`,
  `application/xhtml+xml`, `text/markdown`, `application/json`) are accepted;
  HTML is reduced to readable text with script/style bodies dropped. Responses
  are capped at 200 KB and 15 s, and output is truncated to `max_chars`.
- **Prompt**: `LOCAL_AGENT_PROMPT` points to the tool for public documentation.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/integrations/ide_context_server.py` | `IdeContext.web_fetch`, `_is_public_web_url`, `_TextExtractor`, tool schema and dispatch |
| `src/aura/integrations/kilo_config.py` | `LOCAL_AGENT_PROMPT` names `ide_web_fetch` |
| `tests/unit/test_web_fetch_tool.py` | new (5 tests, 11 cases) |

## Verification

| Check | Result |
| --- | --- |
| `pytest tests/unit/test_web_fetch_tool.py test_command_tool.py test_prompt_tool_consistency.py test_stage06_4_4_release_audit.py` | 27 passed |
| `python -m ruff check .` | All checks passed |
| `python -m pytest tests/unit -q` | see run log (exit 0) |

## Limits

- The tool is read-only and makes outbound HTTP requests to public hosts only;
  loopback and private networks are refused before any request is made.
- Fetch tests use a stub HTTP client; no live internet request is made in the
  deterministic suite.
