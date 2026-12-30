# KALI Stage 10 — Remove prompt enhancer, subagent fan-out and legacy custom-agent config

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–09 changes remain uncommitted)

Scope: finish the "Kilo ACP + Ollama only" cleanup by deleting the remaining
custom coding-agent surface still present after Stages 02–09:

- the `/enhance` prompt-enhancer command and its model-catalog roles;
- the parallel subagent fan-out card and its per-tool fan-out tracking;
- KALI-generated custom Kilo subagents (`.kilo/agents/*.md` tester/reviewer)
  and their `@`-mention popup provider;
- the retired `kali-local` custom agent block, MCP catalog entries and stale
  `kali-ide-*` permission keys left in an existing project Kilo config.

Kilo ACP remains the only agent runtime and Ollama the only inference
provider. No Kilo native tool, permission flow, ChangeSet boundary, backup,
checkpoint or workspace isolation was touched.

## Removed

### Prompt enhancer

- `chat_panel.py` — `/enhance` slash-command handler and `/help` entry.
- `chat_composer.py` — `/enhance` composer special-case.
- `chat_panel_ui.py` — `/enhance` entry in the autocomplete command table.
- `ai/model_catalog.py` — `prompt_enhancement` role tags and wording.

### Parallel subagent / fan-out stack

- `ui/widgets/chat_cards.py` — `_SubagentFanOutCard` widget.
- `ui/widgets/chat_panel.py` — fan-out re-export, `_kilo_running_tools`
  tracking in `_dispatch_acp_event`, `_on_fanout_subagent_selected`.
- `ui/widgets/chat_panel_ui.py` — fan-out card creation/cleanup and
  `_ensure_fanout`.
- `ui/widgets/chat_panel_kilo_task.py` — per-turn fan-out/running-tool reset.
- `core/repo_rules.py` — `TESTER_AGENT`, `REVIEWER_AGENT`, `_AGENTS_DIR`,
  `has_agent_templates`, `ensure_agent_templates`; rule text no longer tells
  Kilo to delegate to `@tester`/`@reviewer`.
- `services/workspace_service.py` — no longer writes `.kilo/agents/*.md`.
- `@`-mention subagent provider (`chat_composer.py`, `chat_panel_mention.py`,
  `chat_panel_ui.py`, `chat_panel.py` re-exports).

### Legacy custom-agent Kilo config

- `integrations/kilo_config.py` — `_strip_legacy_custom_agent()` removes
  `agent.kali-local`, `default_agent: kali-local` and `kali-ide-*` permission
  keys on the next config write.
- The live `.kilocode/kilo.json` in this workspace was cleaned by hand: the
  `agent`, `default_agent` and `mcp` (context7/playwright) blocks and the
  `context7_*`/`playwright_*` permissions are gone; only the local Ollama
  provider + `edit`/`write`/`bash: ask` remain.
- `.kilo/agents/tester.md` and `.kilo/agents/reviewer.md` deleted from the
  workspace; `.kilocode/rules/autonomous-loop.md` no longer references them.

## Tests

- `tests/unit/test_repo_rules.py` — the two template-generation tests removed.
- `tests/ui/test_agent_chat_3d.py` — fan-out card removed from the card slab test.
- `tests/ui/test_agent_frontend_gaps.py` — fan-out state and `/enhance`
  assertions removed; slash test now asserts `/enhance` is absent.
- `tests/ui/test_slash_autocomplete.py` — `@-mention` subagent test removed.

## Out of scope / retained

- `integrations/ollama_tool_bridge.py` — unchanged (local tool-call
  normalizer between Kilo and Ollama; not a tool).
- MCP manager for user-configured Kilo MCP servers — unchanged.
- Kilo ACP permission flow, native change review, ChangeSets, checkpoints.
