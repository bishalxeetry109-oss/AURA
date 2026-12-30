# KALI coding-agent upgrade summary (Stages 27–48)

_Date: 2026-12-29 · Windows ARM64, Python 3.13.4 · Branch `main` (uncommitted working tree)_

This closes the upgrade pass proposed after the coding-agent audit: the model
layer is provider-agnostic, the agent has broader safe autonomy, the review
loop is measurable, and the new behavior is controllable from Settings.

| Stage | Area | What shipped | Doc |
| --- | --- | --- | --- |
| 27 | Model | Provider-agnostic Kilo sync (OpenAI, Anthropic, Groq, OpenRouter, Gemini) with env-only API keys; planner role routing in plan/ask modes; deterministic agent benchmark (6 tasks) | [`model-routing-and-benchmark-2026-12-28.md`](model-routing-and-benchmark-2026-12-28.md) |
| 28 | Autonomy | Ask-permission `ide_run_command` (argv list, no shell, destructive/shell/git-mutation policy refusal) | [`approved-command-tool-2026-12-28.md`](approved-command-tool-2026-12-28.md) |
| 29 | Autonomy | Read-only SSRF-safe `ide_web_fetch` for public docs | [`web-fetch-tool-2026-12-28.md`](web-fetch-tool-2026-12-28.md) |
| 30 | Autonomy | `/fanout` parallel background worktree agents | [`parallel-agent-fanout-2026-12-28.md`](parallel-agent-fanout-2026-12-28.md) |
| 31 | Memory | `ide_remember_fact`, `/remember`, and project-memory prompt injection | [`project-memory-teach-2026-12-28.md`](project-memory-teach-2026-12-28.md) |
| 32 | UX | `/steer` mid-turn redirect (cancel + queue correction) | [`mid-turn-steer-2026-12-28.md`](mid-turn-steer-2026-12-28.md) |
| 33 | Resilience | Missing-model fallback chain; capability-aware default local model | [`model-fallback-chain-2026-12-28.md`](model-fallback-chain-2026-12-28.md) |
| 34 | Resilience | Kilo ACP handshake prewarm on discovery; queued prompt during warmup | [`kilo-acp-prewarm-2026-12-28.md`](kilo-acp-prewarm-2026-12-28.md) |
| 35 | Resilience | One-shot automatic fallback retry after retryable turn failure | [`failure-model-fallback-2026-12-28.md`](failure-model-fallback-2026-12-28.md) |
| 36 | Autonomy | `ide_web_search` (DuckDuckGo HTML, bounded, stub-tested) | [`web-search-tool-2026-12-28.md`](web-search-tool-2026-12-28.md) |
| 37 | Privacy | Local-only mode hides network tools | [`local-only-network-tool-gate-2026-12-29.md`](local-only-network-tool-gate-2026-12-29.md) |
| 38 | Quality | Benchmark (7 tasks) runs in `scripts/check.py` and CI unit job; `reject_secret_path` task | [`agent-benchmark-quality-gate-2026-12-29.md`](agent-benchmark-quality-gate-2026-12-29.md) |
| 39 | Model | Automation agent steps use configured remote providers and keys | [`automation-provider-sync-2026-12-29.md`](automation-provider-sync-2026-12-29.md) |
| 40 | Model | Editor inline-edit client receives provider environment | [`editor-provider-env-2026-12-29.md`](editor-provider-env-2026-12-29.md) |
| 41 | Settings | Settings toggles for agent web tools, Kilo prewarm, and Planner role | [`settings-agent-toggles-2026-12-29.md`](settings-agent-toggles-2026-12-29.md) |
| 42 | Model | Kilo discovery prefers the configured remote provider model | [`provider-default-model-selection-2026-12-29.md`](provider-default-model-selection-2026-12-29.md) |
| 43 | Model | Editor inline edits sync their provider-qualified model into project Kilo config | [`editor-provider-model-sync-2026-12-29.md`](editor-provider-model-sync-2026-12-29.md) |
| 44 | UX | `/undo` restores the newest workspace checkpoint; listed in autocomplete | [`undo-last-checkpoint-2026-12-29.md`](undo-last-checkpoint-2026-12-29.md) |
| 45 | Memory | Project-memory injection ranks facts by prompt keyword overlap | [`relevant-project-memory-ranking-2026-12-29.md`](relevant-project-memory-ranking-2026-12-29.md) |
| 46 | Resilience | Cancel stops an in-flight auto-verify worker | [`cancel-auto-verify-2026-12-29.md`](cancel-auto-verify-2026-12-29.md) |
| 47 | UX | `/stop` halts agent, verify run, and background agents | [`slash-stop-command-2026-12-29.md`](slash-stop-command-2026-12-29.md) |
| 48 | UX | `/export [path]` saves the chat transcript as Markdown | [`export-transcript-2026-12-29.md`](export-transcript-2026-12-29.md) |

## Verification snapshot

- `python scripts/benchmark_agent.py` → 7/7 passed (~0.4 s)
- `python -m ruff check .` → 10 pre-existing `I001` import-order findings in
  unrelated UI files (`brand_mark.py`, `chat_3d.py`, `command_capsule.py`,
  `depth_empty.py`, `editor_tabs.py`, `editor_toolbar.py`, `living_chrome.py`,
  `premium_pages.py`, `send_orb.py`, `welcome_hero.py`); every file touched by
  a stage passes `ruff check`
- `python -m pytest tests/unit -q` → exit 0
- Targeted offscreen UI suites run per stage above (settings, prewarm, network
  gate, steer, fan-out, memory, model fallbacks, editor service) all green.

## Notes

- All changes are left uncommitted in the user's working tree.
- New state is additive: `ai.agent_web_tools`, `ai.role_planner`,
  `kilo.prewarm`; existing config files load unchanged.
