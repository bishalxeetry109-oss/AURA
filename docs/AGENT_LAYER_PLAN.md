# Agent Layer Plan — connections, result surfacing, and next features

> **Superseded (2026-12-16):** this document describes the pre-`7437c28`
> in-house agent runtime (`aura/agent/`, `aura/tools/`), which was removed.
> The shipped architecture is Aura (PySide6 shell) → Kilo ACP (agent engine)
> → Ollama (local models), with Kilo-native subagents in `.kilo/agent/`.
> See `docs/LOCAL_AGENT_PLAN.md` (Phases 0–6 landed) and `docs/SUBAGENTS.md`.
> Kept for history; do not implement from this document.

Full analysis of how every layer connects, where each backend result must
surface in the UI, and the feature roadmap to make KALI a top-tier local
coding agent.

---

## 1. The layer map (as implemented today)

```
User prompt (ChatPanel.send_message)
   │
   ├─► Prompt Automation Pipeline  (pipeline.py, toggleable in Agent menu)
   │      1. intent            → suggests ask/debug/plan/code mode
   │      2. context           → ProjectMemoryService recall
   │      3. enhance           → local model prompt rewrite (optional)
   │      4. plan_scaffold     → numbered step scaffold for multi-part work
   │      5. subagent_plan     → [IDE intelligence] preset specs (intelligence.py)
   │
   ├─► Router (_route_prompt)
   │      ├─ background queue (task_queue.py)      → deferred runs
   │      ├─ Kilo CLI/ACP   (kilo_cli/kilo_acp)    → run_stream, own tools
   │      └─ KALI runtime   (AgentRuntime.run)     → the full agent loop
   │
   └─► AgentRuntime.run  (per session, per step, max_steps≈20)
          1. ModelManager.chat → OllamaProvider (stream) / OpenAI-compat
          2. StreamChunk deltas → on_delta → chat bubble (live)
          3. tool_calls (native OR parsed from text) → permission gate
          4. Tool dispatch → AgentTools → file/shell/git/test tools
          5. Subagent fan-out (asyncio.gather, presets, isolated context)
          6. Loop guard (batch-sig), budget check, auto-compaction
          7. Repeat until final text → task record persisted
```

**Connection contract:** every backend event reaches the UI through Qt
signals on `AgentWorker` (`delta/thought/status/tool_call/tool_result/
usage/approval/finished`). The UI never talks to providers directly. That
contract is the spine — new features below all ride on it.

## 2. Where every result must surface (current → target)

| Backend event | Surfaces today | Gap / target |
|---|---|---|
| Token stream | Live bubble (`_on_delta`) | OK |
| Thinking | Thought card (`_on_thought`) | OK |
| Plan (`update_plan`) | Plan card + tool row | Raw JSON bubble (fixed: text-tool JSON stripped) |
| File edit (`edit_file`) | Diff card with old→new | OK; add "Apply to editor" on diff cards |
| File write (`write_file`) | Code card + insert button | OK |
| Shell/tests/lint | Tool row + structured result | Add a **Verification card**: pass/fail counts, failing test names, one-click "fix failures" follow-up |
| Subagent fan-out | Per-subagent rows + status feed | Add a **fan-out card**: one card, N live rows, aggregate ok/failed, elapsed |
| Approval requests | Approval card inline | OK |
| Usage/budget | Footer + ctx chip | OK |
| Checkpoints | Created silently | **Surface**: "Checkpoint saved · Rollback" chip after edit batches |
| Route/intelligence | Activity panel + status line | Add a compact **route chip in the task card** (backend, model, subagent count) |
| Kilo results | Streamed + tool rows via ACP | Same verification/fan-out treatment where ACP exposes it |

Principle: **nothing the backend does may be invisible, and nothing visible
should be raw payload.** Cards for structured results; prose bubble only for
the model's actual answer.

## 3. Why raw JSON appeared (root cause, fixed 2025)

Small local models (qwen2.5-coder:3b class) often cannot emit native tool
calls. Ollama receives the `tools` array but the model answers with the tool
call as plain text. The runtime already parses that text into a real tool
call (`_parse_tool_calls_from_text`) and executes it — but the raw JSON had
already streamed into the chat bubble via `on_delta` and stayed visible next
to the plan card. Fix: `_strip_tool_json` removes text-emitted tool-call
payloads (`{"name": …, "arguments": …}` / `{"function": …}`, fenced or bare)
from the stream buffer when the matching tool card is created.

## 4. Feature roadmap (each: what, why, how, where)

### P0 — make the loop trustworthy

1. **Verification gate.** After any `write_file`/`edit_file` batch, the
   runtime auto-runs `run_tests` + `run_lint` once per step (config: 
   `ai.auto_verify: bool = True`), and emits a structured verification event.
   UI: Verification card with pass/fail and a "Fix failures" follow-up chip.
   Files: `runtime.py` (post-edit hook), `chat_panel._on_tool_result`,
   `config.py`.
2. **Malformed tool-call repair.** When text-parsed JSON fails, retry the
   model once with a system nudge ("return ONLY the JSON tool call") before
   erroring. Files: `runtime.py` step 1 error path.
3. **Loop-guard UX.** The batch-sig guard already nudges/aborts; surface it
   as a status + activity event ("Loop detected — changing approach") instead
   of only nudging the model silently.

### P1 — speed via parallelism

4. **Subagent fan-out card** (see table) — one card, live per-subagent rows
   fed by the existing `[i/n name]` status feed and `spawn_subagents` result
   payload (already includes `preset`, `elapsed_s`).
5. **Spec-aware model routing.** `role_fast_assistant` (config exists) for
   `explorer`/`documenter` subagents, main model for coder/tester. Pass
   `model_override` per subagent in `_handle_spawn_subagents`; resolve via
   `model_manager.get_model(role)`.
6. **Background task queue surfacing.** The queue exists; add a task-queue
   drawer with per-task status (queued/running/done) reusing task records.

### P2 — quality of the coding loop

7. **Checkpoint chips.** After each edit batch, emit
   `activity("checkpoint", id)`; task card gets "Rollback" action wired to
   the existing `CheckpointManager`.
8. **Follow-up suggestion chips.** After a finished run, parse the final
   plan state: pending steps → chips ("Continue step 4", "Run checks"
   exists), failed verification → "Fix failures".
9. **Diff review flow.** After edits, offer a "Review my diff" chip that
   spawns a `reviewer` subagent with `git_diff` output as the task.
10. **Plan persistence sync.** `update_plan` writes to the TaskRecord
    already; render historical plan state in the history dialog so past runs
    are reviewable step-by-step.

### P3 — reach

11. **Kilo parity events.** Map ACP tool events onto the same card types so
    Kilo runs look identical to KALI runs.
12. **Model capability guardrails.** `ModelCapabilityStore` already flags
    weak tool-callers; when flagged, auto-enable a stricter system prompt
    ("always answer with the JSON tool call") and the repair loop from P0-2.

## 5. What NOT to build

- No second agent loop — `AgentRuntime.run` is the single loop; features
  attach as pre-stages (pipeline) or post-hooks (verification), never as
  parallel loops.
- No auto-switching between Kilo and KALI without a user-visible setting;
  route recommendations stay advisory.
- No config writes from the intelligence layer; Kilo's config stays
  user-owned (KiloConfigManager remains the only writer).

## 6. Suggested order

P0-1 → P0-2 → P1-4 → P1-5 → P2-8 → P2-7 → rest. Each item is
signal-compatible with the existing `AgentWorker` contract and testable
without a live model via the FakeModelManager pattern in
`tests/unit/test_agent_runtime.py`.
