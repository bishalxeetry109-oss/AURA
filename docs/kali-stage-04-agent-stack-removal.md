# KALI Stage 04 — Eliminate parallel custom agent stack

Date: 2026-12-29
Branch: `feat/agent-chat-3d` (working tree left uncommitted)
Scope: remove every remaining custom AI-agent runtime, orchestration loop and
evaluation/verification pipeline so that Kilo Code ACP is the only agent runtime
and Ollama is only the local inference provider.

> This stage builds on Stage 02
> (`docs/kali-agent-architecture-reduction-stage-02.md`), which already removed
> the in-process local chat worker and local agent loop. Stage 04 removes the
> remaining parallel pipelines that survived that change.

## Target architecture

```
KALI IDE (editor, explorer, tabs, git, LSP, chat UI)
        │
        ▼
minimal request/context adapter
        │
        ▼
Kilo Code ACP client            ← the only agent runtime
        │
        ▼
Ollama (or a configured remote provider)  ← inference only
        │  ACP events + tool calls (MCP allowlist)
        ▼
KALI Chat UI → user approval → ChangeSet → apply/backup/rollback
```

KALI never runs its own reasoning loop, never executes assistant text as a tool
call, and never writes a file except through the approved ChangeSet boundary.

## Before: remaining custom agent architecture

After Stage 02's removal of `local_agent_worker` / `local_chat_worker`, KALI
still carried a large set of custom pipelines that duplicated or shadowed Kilo:

| Area | Before (custom implementation) |
| --- | --- |
| Auto-verify loop | `core/verify_loop.py` re-sent follow-up prompts to fix failing tests; `chat_panel_kilo_verify.py` drove it; `verify_cache.py` cached runs. |
| Background agents | `chat_panel_kilo_background.py` ran parallel `kilo run` workers, worktree creation, retry loops, verification gates, and the `_BackgroundAgentCard` UI. |
| Worktree review | `core/worktree_review.py` produced review change sets from isolated worktrees. |
| Evaluation harness | `core/agent_eval.py` + `scripts/eval_agent_models.py` ran model-driven agent evals with lean tool schemas. |
| Model providers | `ai/providers/anthropic.py` and `ai/providers/openai_compat.py` kept a second provider execution path beside Kilo. |
| Permission policy | `core/permissions.py` carried local-tool approval/`CommandClass` state used by the removed local engines. |
| UI surface | `chat_panel_kilo_verify`, `chat_panel_kilo_background`, their mixins, signals, config (`auto_verify`, `auto_verify_max_retries`), and tests. |

## Components discovered and classified

| Component | Classification | Action |
| --- | --- | --- |
| `core/verify_loop.py`, `chat_panel_kilo_verify.py`, `verify_cache.py` | B — custom orchestration loop reproducing Kilo's agent loop | **Removed** |
| `chat_panel_kilo_background.py`, `_BackgroundAgentCard`, `_bg_agents` state | B — duplicate parallel execution/session management | **Removed** |
| `core/worktree_review.py` | B — review pipeline unique to removed background runs | **Removed** |
| `core/agent_eval.py`, `scripts/eval_agent_models.py` | B — custom agent evaluation framework | **Removed** |
| `ai/providers/anthropic.py`, `ai/providers/openai_compat.py` | C — duplicate provider execution, unreachable once Kilo owns model calls | **Removed** |
| `core/permissions` local-tool decision helpers | C/A — only meaningful for the removed local engines | **Removed** (`decide_kilo_permission` kept for Kilo ACP approval) |
| `ollama_tool_bridge.py` | H — ACP↔Ollama tool-call normalizer (required adapter) | **Kept** |
| `ide_context_server.py`, `proposal_tool_server.py`, `tool_profile.py` | H/G — MCP read-only context + proposal tools and their allowlists | **Kept** |
| `agent_coordinator.py` | G — file locks, workspace arbitration, lifecycle safety | **Kept** |
| `coding_tasks.py`, `coding_plans.py`, `coding_recovery.py`, `coordination.py` | G — approval/recovery state machine and IDE workflow records | **Kept** |
| `change_tracker.py`, checkpoints, ChangeSet apply | G — safety boundary (backup, journal, rollback) | **Kept** |
| `agent_budget.py`, `context_budget.py`, session digest, project memory | D/G — context delivery for Kilo/Ollama (kept as bounded prompt preparation) | **Simplified as needed** |
| Editor, tabs, explorer, search, git, LSP, chat panel | F — IDE features | **Kept** |
| Legacy Kilo CLI text runner | H — Kilo runtime fallback when ACP is unsupported | **Kept** |

## Components removed / changed (this stage)

Removed source:

- `src/aura/core/verify_loop.py`
- `src/aura/core/verify_cache.py`
- `src/aura/core/worktree_review.py`
- `src/aura/core/agent_eval.py`
- `src/aura/ai/providers/anthropic.py`
- `src/aura/ai/providers/openai_compat.py`
- `src/aura/ui/widgets/chat_panel_kilo_background.py`
- `src/aura/ui/widgets/chat_panel_kilo_verify.py`
- `scripts/eval_agent_models.py`

Removed UI/widget leftovers:

- `_BackgroundAgentCard` (from `src/aura/ui/widgets/chat_cards.py`) and its
  re-export in `chat_panel.py`
- background-agent `closeEvent` cleanup loop over removed index workers in
  `chat_panel.py`
- symbol/embedding index workers that were only used by the removed local
  agent pipelines (`chat_workers.py`, `chat_panel_kilo.py`)
- remote provider env/config forwarding in `ai/provider_env.py` — only the
  local Ollama provider remains
- `auto_verify` and `auto_verify_max_retries` settings from `core/config.py`
- `tests/ui/test_kilo_default_model_selection.py::test_discovery_prefers_selected_remote_provider_model`
  (covered the removed remote-provider path)

Updated tests (removed-feature tests only; no passing assertion was weakened):

- Removed: `tests/ui/test_background_review_handoff.py`,
  `tests/ui/test_cancel_verify_worker.py`, `tests/ui/test_context_warm.py`,
  `tests/ui/test_verify_worker.py`, `tests/unit/test_verify_loop.py`,
  `tests/unit/test_verify_cache.py`, `tests/unit/test_worktree_review.py`,
  `tests/unit/test_eval_agent_models.py`
- Pruned removed-feature cases and hooks from:
  `tests/ui/test_history.py`, `tests/ui/test_agent_chat_3d.py`,
  `tests/ui/test_chat_panel_kilo_wiring.py`,
  `tests/ui/test_stage06_4_chat_proposal_ui.py`,
  `tests/ui/test_stage06_4_2_proposal_ui.py`,
  `tests/ui/test_workspace_switch_isolation.py`
- Stale imports of deleted modules were removed from `tests/ui/test_history.py`.

## Execution path after Stage 04

```
User message
  -> ChatPanel.send_message
  -> bounded context preparation (attachments, editor context, session digest,
     project memory; repo index injected once per session)
  -> _send_kilo -> _start_kilo_task
  -> KiloWorker -> Kilo ACP (session/prompt)
  -> Ollama /api/chat (through the Ollama tool bridge for local models)
  -> ACP events -> ChatPanel rendering
  -> permission request -> explicit approval
  -> proposal -> ChangeSet validation -> apply -> backup/journal/rollback
```

No path exists that turns plain assistant text into an executable tool call;
only ACP events from Kilo (`ToolCallStart`, `ToolCallUpdate`, permission
requests, tool results) reach KALI's UI, and KALI itself only writes files
through the ChangeSet boundary.

## Security verification

- Kilo ACP remains the only agent runtime; no replacement agent loop was added.
- Permission decisions for Kilo ACP events still use the existing approval UI
  and the `decide_kilo_permission` helper (`core/permissions.py`).
- MCP allowlists (`kali-ide-context` read-only, `kali-ide-proposals`) are
  unchanged; Kilo never gains unrestricted workspace writes or shell execution.
- ChangeSet validation, atomic writes, backup, transaction journal, rollback and
  startup recovery code was not modified.
- Workspace isolation (`_kilo_task_belongs_to_other_workspace`) remains intact.
- No new secret handling or credential exposure was introduced.

## Verification

- `python -m ruff check .` — all checks passed.
- `python -m compileall -q src scripts tests` — clean.
- `python scripts/benchmark_agent.py` — 7/7 passed (365 ms).
- `python -m pytest tests/unit -q` — passed (exit 0, expected skips only).
- `python -m pytest tests/ui -q -n 4 --dist loadfile --continue-on-collection-errors`
  — passed (exit 0, no failures/errors).
- Two behaviors that the earlier draft of this change had dropped were
  restored after the suite flagged them: KALI's bounded prompt context
  injection (repo-map once per session, semantic chunks, git context,
  diagnostics, session digest, project memory) and the Kilo discovery model
  selection order (prefer configured local model, otherwise the
  non-thinking local fallback, with explicit user selection respected).
- A removed remote-provider model-selection test was deleted with the remote
  provider path it covered (`provider_env` now only supports local Ollama).

## Performance notes

No new agent-side work was added; the removals only delete background threads,
timers and retry loops:

- Background agent polling, verify retry workers, and their subprocesses are
  gone.
- Startup does not create the removed symbol/embedding worker state on the chat
  panel; indexing stays inside the read-only MCP context server.
- The remaining cost of a turn is dominated by Kilo's own prompt + Ollama
  inference; KALI's context preparation and config sync were measured in Stage
  02 (prompt composition ~0.5–1.5 ms, cached config sync ~0.18 ms).

## Remaining unnecessary infrastructure / technical debt

- The Ollama tool bridge (≈1.3k lines) is still required to normalize plain
  JSON tool calls from local Ollama models into ACP-structured tool calls; it is
  the largest remaining adapter and a candidate for future simplification.
- `ai/openai_stream.py` is diagnostic-only and used only by a probe script.
- Prompt budgeting (`agent_budget.py`) and bounded context injection remain
  custom because Ollama silently truncates context; they duplicate part of what
  a larger model runtime would provide.
- `agent_telemetry.py` / `agent_diagnostics.py` diagnostics can be folded into
  one surface in a later cleanup.
- The repository includes historical Stage 01–07 docs whose numbering overlaps
  this Stage 04; a docs index should be added in the documentation pass.
