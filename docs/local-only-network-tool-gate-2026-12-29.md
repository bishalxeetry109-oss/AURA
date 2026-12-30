# Local-only mode hides agent network tools (Stage 36)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

The agent's `ide_web_fetch` / `ide_web_search` tools were always attached to the
compact Kilo agent, even when `ai.local_only` (Local-only mode) was enabled.
That mode blocks remote model providers, so outbound network tools should not
be exposed either.

## Design

- `read_only_tool_names(...)` gains `allow_network: bool = True`; when false,
  `ide_web_fetch` and `ide_web_search` are removed from the allowlist (lean mode
  already excluded them).
- `ChatPanel._kilo_mcp_read_only_tools` passes
  `allow_network=not ai.local_only`.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/integrations/ide_context_server.py` | `_NETWORK_TOOL_NAMES`, `allow_network` parameter |
| `src/aura/ui/widgets/chat_panel_ollama.py` | passes `allow_network` from `ai.local_only` |
| `tests/unit/test_web_search_tool.py` | +1 test |
| `tests/ui/test_local_only_network_tools.py` | new (1 test) |

## Verification

| Check | Result |
| --- | --- |
| `test_web_search_tool.py test_run_checks.py` | 17 passed |
| Offscreen UI: `test_local_only_network_tools.py test_lean_local_tools.py` | 3 passed |
| `python -m ruff check` on changed files | All checks passed |

## Limits

- The gate is at the tool allowlist level; the web tools themselves still carry
  the SSRF guard if attached by another path.
