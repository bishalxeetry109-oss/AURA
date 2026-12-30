# Project memory teaching and prompt injection (Stage 30)

_Date: 2026-12-28 · Windows ARM64, Python 3.13.4 · Branch `main`_

## Gap

KALI already stored scanned and learned project facts and exposed them through
`/memory` and `ide_project_facts`, but there was no way to teach a convention
(or have the agent save one) and stored memory was not injected into prompts.

## Design

- **Agent tool**: `ide_remember_fact` in the `kali-ide-context` read-only tool
  list. Accepts `content` (max 500 chars) and optional `kind`
  (`convention`/`decision`/`preference`/`note`, unknown kinds fall back to
  `convention`). Stores a learned fact in app project memory via
  `Storage.add_project_fact` (existing cap for learned facts applies) and
  returns "Remembered…" or "Already remembered…".
- **Slash command**: `/remember <text>` stores the same learned fact from the
  composer; listed in autocomplete and `/help`.
- **Prompt injection**: `ChatPanel._compose_prompt_with_attachments` now adds a
  `project-memory` block (up to 12 facts, 300 chars each) ahead of the user
  request, so conventions survive across sessions and models.
- **Management**: existing `/memory` shows facts and `/forget [keyword]` removes
  learned ones.

## Files changed

| File | Change |
| --- | --- |
| `src/aura/integrations/ide_context_server.py` | `IdeContext.remember_fact`, `ide_remember_fact` schema and dispatch |
| `src/aura/ui/widgets/chat_panel_kilo_memory.py` | `_remember_project_memory`, `_project_memory_block` |
| `src/aura/ui/widgets/chat_panel.py` | prompt injection, `/remember` handler and help text |
| `src/aura/ui/widgets/chat_panel_ui.py` | slash-command registry entry |
| `tests/unit/test_memory_tool.py` | new (2 tests) |
| `tests/ui/test_project_memory_teach.py` | new (2 tests) |

## Verification

| Check | Result |
| --- | --- |
| `test_memory_tool.py test_prompt_tool_consistency.py test_command_tool.py test_web_fetch_tool.py` | 23 passed |
| Offscreen UI: `test_project_memory_teach.py test_slash_autocomplete.py test_background_fanout.py` | 12 passed |
| `python -m ruff check .` | All checks passed |
| `python -m pytest tests/unit -q` | exit 0 |

## Limits

- Learned facts are capped by the existing project-memory limit; prompt
  injection shows the first 12 facts only.
- `ide_remember_fact` writes only KALI app storage, never workspace files.
