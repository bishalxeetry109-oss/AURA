# KALI Stage 02 — Agent architecture reduction

_Date: 2026-12-29 · Windows ARM64 (Snapdragon X), Python 3.13.4 · branch `feat/agent-chat-3d`, working tree left uncommitted_

## Summary

KALI previously shipped three chat execution routes behind one send button:

1. **Kilo ACP** (the intended primary agent runtime).
2. **Local Chat Worker** — a direct Ollama `/api/chat` streaming path for Ask
   mode that skipped Kilo ACP, MCP, tools, and project rules.
3. **Local Agent Worker** — an in-process Ollama tool loop with its own system
   prompt, tool schemas, and multi-step (6-step) execution loop for lean Code
   mode. It bypassed Kilo ACP entirely and competed with the review/proposal
   pipeline through its own draft writer.

Stage 02 removes routes 2 and 3 and their supporting prompt/routing code, so a
chat message always goes through KALI's context preparation and into Kilo ACP
(which owns tool execution, MCP allowlists and permission events). It also
stops rewriting/parsing the project Kilo configuration on every send when the
on-disk fingerprint and model settings are unchanged.

No security boundary, approval step, ChangeSet layer, backup, journal, rollback,
session persistence, or editor feature was removed.

## Before: agent architecture

```
ChatPanel.send_message
  -> _compose_prompt_with_attachments (symbols, embeddings, git, memory)
  -> _route_prompt -> _send_kilo -> _start_kilo_task
       |-- direct Ask + ollama/*  -> LocalChatWorker  -> Ollama /api/chat
       |-- lean Code + ollama/*   -> LocalAgentWorker -> Ollama tool loop
       |                              (own prompt + 6-step loop + drafts)
       `-- otherwise              -> KiloWorker -> Kilo ACP -> Ollama/provider
                                      -> MCP servers (read-only allowlist)
                                      -> ACP events -> ChatPanel
  -> approval / ChangeSet / apply / verify / checkpoint
```

Supporting pieces: `ChatPanelKiloTaskMixin` routed by `_should_use_direct_local_chat`
and `_should_use_direct_local_agent`; `ChatPanel._compose_prompt_with_attachments`
had a `direct_local` branch that skipped all automatic context; `_on_kilo_done`
had special-cased `_local_fast_task` / `_local_agent_task` cleanup; the local
agent relied on `aura.core.local_agent_prompt` (system prompt, lean tool-schema
serialization, and an Ollama prefix warm request).

## Redundant pipelines discovered and classified

| Component | Finding | Action |
| --- | --- | --- |
| `aura/ui/widgets/local_agent_worker.py` (E) | Complete custom agent loop (prompt, 6-step tool execution, its own draft path) duplicating Kilo ACP's tool loop. | **Removed** |
| `aura/core/local_agent_prompt.py` (E/F) | System prompt, tool schemas and prefix warm only for the removed worker. | **Removed** |
| `LocalChatWorker` in `chat_workers.py` (E) | Second execution route bypassing Kilo ACP for Ask turns. | **Removed** |
| Direct-local routing in `chat_panel_kilo_task.py` (E/D) | `_should_use_direct_local_chat`, `_should_use_direct_local_agent`, `_local_ask_model_id`, `_local_chat_history`, local worker launchers. | **Removed** |
| Direct-local state in `chat_panel.py` (D) | `direct_local` context skip, `_local_fast_task` / `_local_agent_task` branches in `_on_kilo_done` / `_on_kilo_failed`. | **Simplified** |
| Prefix warm in `ai_assistant_service._PrewarmWorker` (E) | Warmed the removed local-agent prompt; kept only the model load warm. | **Consolidated** |
| Per-send Kilo config sync in `chat_panel_ollama._sync_kilo_project_config` (G) | Parsed/rewrote project Kilo config several times per message even when unchanged (~122 ms per send). | **Optimized** with fingerprint/settings cache |
| `ollama_tool_bridge.py` (A/B) | Required by Kilo ACP to normalize plain-JSON local model tool calls. | **Kept** |
| `ide_context_server.py`, `proposal_tool_server.py` (A/B) | MCP servers and read-only/proposal allowlists used by Kilo ACP. | **Kept** |
| `tool_profile.py` (C/A) | Still used to pick lean/full MCP tool sets for Kilo. | **Kept** |
| `agent_coordinator.py`, `coding_tasks.py`, `coding_plans.py` (B/C) | File locks, task state, plan state used by approval/ChangeSet/recovery boundaries and UI progress. | **Kept** |
| Symbol/embedding indexes (C/G) | Still used for bounded context blocks; already incremental (mtime+size fast path) and off the GUI thread. | **Kept** |
| Background fan-out, auto-verify, editor inline edits (C) | Use Kilo ACP or the editor feature boundary; user-visible features. | **Kept** |
| Legacy Kilo CLI text runner (A) | Only used when the installed Kilo CLI lacks ACP; still a Kilo runtime. | **Kept** |
| `agent_eval.py` (F) | Offline evaluation harness used by `scripts/eval_agent_models.py` and tests. | **Kept** |

## Files changed

Removed:
- `src/aura/ui/widgets/local_agent_worker.py`
- `src/aura/core/local_agent_prompt.py`
- `tests/unit/test_local_agent_worker.py`
- `tests/ui/test_local_fast_chat.py`

Modified:
- `src/aura/ui/widgets/chat_panel_kilo_task.py` — always routes through Kilo ACP (or Kilo legacy CLI when ACP unsupported); removed local worker helpers/routing.
- `src/aura/ui/widgets/chat_panel.py` — removed direct-local prompt skip and local-task completion branches.
- `src/aura/ui/widgets/chat_workers.py` — removed `LocalChatWorker` and its now-unused event imports.
- `src/aura/ui/widgets/chat_panel_ollama.py` — added keyed cache to `_sync_kilo_project_config`.
- `src/aura/services/ai_assistant_service.py` — prewarm only loads the model; removed removed-module import.
- `scripts/benchmark_stage02.py` — new reproducible benchmark for prompt prep, config sync, memory and thread count.

## After: execution path

```
User message
  -> ChatPanel.send_message
  -> minimal context preparation (_compose_prompt_with_attachments, bounded blocks)
  -> _send_kilo -> _start_kilo_task
  -> KiloWorker -> Kilo ACP (session/prompt)
  -> configured provider (Ollama via localhost tool bridge, or remote provider)
  -> read-only allowlisted MCP tools (kali-ide-context / kali-ide-proposals)
  -> ACP events -> ChatPanel rendering
  -> approval -> ChangeSet validation/apply -> backups/journal/checkpoint
```

KALI remains the authorized writer through ChangeSets; Kilo never receives
shell or unrestricted filesystem write access. The approval workflow is
unchanged.

## Performance measurements

Command: `python scripts/benchmark_stage02.py` (offscreen Qt, throwaway
workspace and data directory, Windows ARM64, Python 3.13.4).

| Metric | Result |
| --- | ---: |
| `aura.ui.widgets.chat_panel` cold import | 1046.7 ms |
| `aura.integrations.kilo_acp` cold import | 89.5 ms |
| `ChatPanel` construction | 69.0 ms |
| Prompt composition (first / steady-state) | 6.39 ms / 0.62–1.00 ms |
| Prompt budget check (4000-char prompt) | 17.6 ms |
| Kilo config sync — first/uncached call | 122.4 ms |
| Kilo config sync — cached (5 sends) | 0.16–0.20 ms |
| Process RSS after panel init | 107.0 MB |
| Live threads after panel init | 8 |

Before/after equivalent for the per-send config sync: the previous code ran the
uncached parse/write path on every send (measured 122.4 ms through the same
entry point with the cache cleared); now repeated sends take ~0.18 ms, a ~680×
reduction on that step. Prompt composition itself was already local and fast;
the main latency win from removing the direct-local routes is that there is no
longer a second code path, prompt, or tool-schema set to maintain and warm.

Static reduction: roughly 715 lines of custom execution/routing/prompt code
removed across the two engines and their branches.

## Verification

- `python -m ruff check src scripts tests` → all checks passed.
- `python -m compileall -q src scripts` → clean.
- `python -m pytest tests/unit -q` → passed (expected skips only).
- `python scripts/benchmark_agent.py` → 7/7 passed (263 ms).
- Targeted chat/Kilo/context UI suites → passed.
- Full UI suite (`python -m pytest tests/ui -q`) → passed, 0 failures
  (~439 s, one unrelated Qt deprecation warning in `test_panel_tabs`).

Security checks preserved:
- Kilo ACP still owns the session and permission request hooks.
- MCP tool allowlists (`kali-ide-context` read-only + `kali-ide-proposals`)
  are still generated by `_kilo_mcp_read_only_tools` / `_kilo_mcp_ask_tools`.
- Approval audit log, ChangeSet validation, backups, transaction journals,
  rollback and startup recovery code were untouched.
- Workspace isolation (`_kilo_task_belongs_to_other_workspace`) remains.

## Follow-up: incremental session context (KV-prefix warmth)

After Stage 02, the next leverage point was repeated workspace-context
injection. `_compose_prompt_with_attachments` previously included repo-map,
semantic chunks, diagnostics and git context on **every** message, even
though Kilo keeps the active ACP conversation history. The panel now records
`_auto_context_session_marker = (workspace_root, kilo_session_id)` when the
session becomes ready and injects those indexed/workspace blocks once per
session. Later turns in the same session send only the user message plus
manual attachments, editor context, session digest and project memory, so the
session history and Ollama KV prefix stay reusable. Switching session or
workspace resets the marker and re-injects context.

Benchmark results (`python scripts/benchmark_stage02.py`):

| Metric | Result |
| --- | ---: |
| First-turn prompt with repo-map | 99 chars |
| Repeat-turn prompt in same session | 23 chars |
| Repeat turn contains `[repo-map]` | no |
| `prompt_chars_first_turn` / `prompt_chars_repeat_turn` | 99 / 23 |
| Prompt composition (steady state) | 0.46–1.48 ms |

New regression test: `tests/ui/test_stage02_incremental_context.py`.

## Follow-up: lean catalogue automatic on CPU-only local platforms

`resolve_tool_profile` now accepts an `acceleration_capable` hint. When it is
`False`, `auto` mode selects the lean MCP tool catalogue regardless of the
configured context window. `ChatPanel._kilo_lean_profile_active()` supplies
that hint on Windows ARM64 (`platform_cpu_only()`), where Ollama has no CUDA
path and prefill is CPU-bound. Explicit `tool_profile = "full"` still wins.

Measured on the benchmark workspace:

| Tool catalogue | MCP tools exposed |
| --- | ---: |
| `auto` on CPU-only local platform (32768-token window) | 7 |
| `full` | 33 |

Regression tests: `test_cpu_only_local_platform_uses_lean_tools_even_with_large_window`
and `test_tool_profile_auto_lean_on_cpu_only_local_platform`.

## Follow-up: CPU-aware default local model

Both auto-selection paths now prefer smaller local coder models on CPU-only
platforms (`platform_cpu_only()`):
- `ModelManager.suggest_ollama_model` reorders its preferred list to
  `qwen2.5-coder:3b` → `1.5b` → `granite4.1:3b` → `7b` when the model is not
  explicitly configured.
- `ChatPanel._preferred_default_ollama_model` applies the same order to the
  default Ollama dropdown selection (still respecting tool-verified records
  and any explicitly configured model).

Regression tests: `test_cpu_only_suggestion_prefers_smaller_coder` and
`test_cpu_only_platform_prefers_small_coder_models`.

## Follow-up: startup warm-up earlier

The window used to defer the local model load until 4 s after construction.
`MainWindow` now schedules `_prewarm_model` at 1.2 s, once the first frame is
painted, so the cold Ollama load overlaps with the user reading/typing instead
of arriving on the first send. `AIAssistantService._PrewarmWorker` loads the
configured model with `keep_alive` so Ollama keeps it resident.

## Follow-up: no blocking Ollama probe on the send path

`_fit_prompt_to_budget` ran on the GUI thread and called
`OllamaRuntimeManager.effective_context`, whose `/api/ps` cache expires every
5 s. A cache miss issued a synchronous HTTP request to Ollama just as a prompt
was being submitted. `effective_context(..., refresh_running=False)` now uses
the last snapshot (or configured context) without blocking; background callers
keep the default refresh. Regression test:
`test_effective_context_no_refresh_never_blocks_send_path`.

## Follow-up: no full-project hashing on every send

`AgentChangeTracker.start_task` used to read and SHA-256 every file in the
workspace and then immediately read it all again when building the task
checkpoint; `finalize_task` read the whole project again. The tracker now:
- stores a stat-only baseline (`mtime_ns`, `size`) at task start;
- lets `CheckpointManager.create` copy and hash in one read pass;
- at finalize only reads/hashes files whose mtime/size changed, taking the
  original text from the task checkpoint copy.

Synthetic 300-file benchmark (200 lines each):

| Step | Before | After |
| --- | ---: | ---: |
| `start_task` | 3755.6 ms | 809.8 ms |
| `finalize_task` (no changes) | 77.8 ms | 100.2 ms |

(After-timing includes touching three files to verify modified/created/deleted
detection; the no-change path skips all content reads.) Tests:
`tests/unit/test_change_tracker_metadata.py`.

## Follow-up: parallel task checkpoint copies

`CheckpointManager.create` now copies and hashes files through a bounded
`ThreadPoolExecutor` (up to 8 workers) while preserving manifest order. On a
200-file synthetic workspace under the same load: serial 1771–2898 ms vs
parallel 385–584 ms per checkpoint (~3–5× faster). Checkpoint format, restore
behavior and hash verification are unchanged; existing checkpoint and change
tracker tests pass.

## Follow-up: turn checkpoint reuses reconciled change list

`_finalize_kilo_changes` already learns exactly which files the turn changed.
`_create_turn_checkpoint` now reuses that list instead of spawning
`git status --porcelain` on the GUI thread at the end of every turn. Besides
saving a subprocess, this avoids snapshotting pre-existing unrelated dirty
files in the user's worktree (legacy direct callers keep the git fallback).

## Remaining bottleneck / next step

The remaining latency is dominated by the **first-turn local model prefill of
the Kilo system prompt + lean tool schemas + repo rules** on CPU-only hardware
(documented in `agent-response-latency-analysis-and-speed-plan-2026-12-29.md`).
KALI's own preparation path is now ~0.5 ms, injects indexed context once per
session, loads the model earlier, and selects a 3B/1.5B default on CPU-only
platforms. Further gains require model/hardware changes or a custom OpenAI-
compatible shim to shorten Kilo's own system prompt, which would cross into
Kilo's responsibility and was intentionally left untouched.
