# KALI Stage 13 — Coding Agent Latency Optimization and Prompt Reduction

Date: 2026-12-30 · Branch: `feat/agent-chat-3d` · HEAD: `015ca96c`
Environment: Windows 11 ARM64, Snapdragon X (8 logical CPUs), 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40, active model `ollama/granite4.1:3b`.

Scope: implement the Stage 12 optimizations that are supported by Kilo's
native architecture, without adding a custom agent, custom MCP tools, another
runtime, or independent model/tool loops.

Preserved from the working tree: `src/aura/ui/widgets/chat_panel_ollama.py`,
`tests/ui/test_send_path_throttle.py` (the pre-Stage-12 keep-alive fix) and the
unrelated `tests/unit/test_mcp_pack.py`. No commit/push/reset/stash/branch
operation was performed. No global Kilo/Ollama configuration was changed and no
model was downloaded or switched.

---

## 1. Baseline measurements (reproduced before edits)

Controlled harness: `~/.capy/work/stage13_bench.py`, temporary workspace with no
project rules, real `KiloACPClient` → ACP → Ollama, model `granite4.1:3b`.

| Benchmark | Input tokens | Output tokens | First token | Total | Notes |
|---|---:|---:|---:|---:|---|
| Fresh ACP session: `Reply with exactly: OK` (code mode) | 4,098 | 109 | 181.45 s | 199.34 s | cold process/session, model resident |
| Same session warm repeat | 53 new / 4,045 cached | 117 | 21.24 s | 28.54 s | prefix cache active |
| Built-in `ask` mode greeting (first attempt) | — | — | — | 0.75 s | failed: ACP error -32603 OpenCode service failure |

ACP setup on the fresh session: `connect` 0.030 s, `initialize` 2.464 s,
`session/new` 3.196 s, `set_model` 0.000 s → 5.69 s total.

Stage 12 baseline on the same runtime was consistent: 4,097 input tokens,
195.39 s first token, 210.65 s total for a fresh session. The variation between
runs is host-load noise (OneDrive/Chrome/background activity), not a code
change.

### Kilo-native modes and prompt-size investigation

The installed Kilo CLI exposes five built-in modes through ACP:
`code`, `ask`, `debug`, `orchestrator`, `plan` (current default: `code`).

A follow-up live run switched to built-in `ask` mode and sent the same
greeting. It **succeeded but used more tokens, not fewer**:

| Mode | Aggregate prompt tokens | First token | Total |
|---|---:|---:|---:|
| `code` (fresh) | 4,098 | 173.48 s | 192.72 s |
| `ask` (same session, after set_mode) | 6,102 (1,000+ new/cached accounting) | 333.99 s | 334.50 s |

There is no Kilo-native mode in this version that reduces the prompt below the
`code` mode. Creating a custom agent override would restore a custom KALI agent
architecture (previously removed in Stage 05) and is explicitly out of scope;
therefore prompt-token reduction inside Kilo is documented as a Kilo limitation
rather than implemented speculatively.

Kilo's published config schema supports a native `tool_output` block
(`max_lines`, default 2,000; `max_bytes`, default 51,200). This is the supported
mechanism for bounding large native tool results without touching tool
execution or permissions.

---

## 2. Implemented optimizations

### 2.1 Move baseline snapshot and pre-change checkpoint off the GUI thread

**Problem (Stage 12):** `_start_kilo_task` called
`self._change_tracker.start_task(...)` synchronously on the GUI thread.
`AgentChangeTracker.start_task` walks the workspace (`_snapshot_metadata`) and
`CheckpointManager.create` copies and hashes every file. Measured on this
workspace: 1,343 files / 92.2 MB → 0.314 s metadata + 0.753 s copy/hash =
**1.067 s GUI freeze** before the Kilo worker started.

**Change:**

- `src/aura/ui/widgets/chat_workers.py`: `KiloWorker` accepts an optional
  `prepare_baseline` callable. In `run()` it executes before any legacy runner
  or ACP connect/session/prompt. It is skipped if the worker was already
  cancelled.
- `src/aura/ui/widgets/chat_panel_kilo_task.py`: the `start_task` call is
  replaced with a closure capturing the task's root, task id, Kilo session id
  and project id; that closure is passed to `KiloWorker`. The task ID and
  session rows are still created synchronously before the worker starts.
- Ordering guarantee: the baseline snapshot + checkpoint are complete before
  Kilo connects or receives `session/prompt`, so Kilo cannot write a file before
  the pre-change checkpoint exists. A preparation exception fails the worker
  instead of allowing an unprotected prompt.
- Cancellation: if the worker was cancelled before `run()`, preparation is
  skipped; a cancellation during preparation still completes on the worker
  thread while the prompt cannot start.
- Native-change ledger, SHA-256 verification, approval flow, rollback and
  workspace-isolation code are unchanged.

**Tests added:**
- `tests/ui/test_chat_panel_kilo_wiring.py::test_kilo_worker_runs_prepare_baseline_off_gui_thread_before_runner`
  — verifies preparation runs on the worker thread and before the runner.
- `tests/ui/test_chat_panel_kilo_wiring.py::test_kilo_worker_skips_prepare_baseline_when_cancelled`.

**Result:** the 1.07 s filesystem work no longer runs on the GUI thread; it adds
no change to native-change safety or checkpoint semantics. It still runs before
the prompt on the worker thread (about 1 s added to turn start, hidden from the
UI). Overlapping it with ACP setup was not added because it would introduce a
daemon worker/shutdown race for only ~1 s; the current order is safer.

### 2.2 Bound native Kilo tool output

**Problem:** default Kilo `tool_output` is 2,000 lines / 51,200 bytes per result
— far larger than the 8,192-token local context after the ~4,098-token code
agent baseline, and larger than the old Stage 06 lean limits. Large read/grep
results inflate every subsequent model round (Stage 12: 17,926 aggregate input
tokens across five tool rounds).

**Change:**

- `src/aura/integrations/kilo_config.py`: added
  `KiloConfigManager.ensure_tool_output_limits(max_lines=200, max_bytes=12000)`.
  It writes Kilo-native `tool_output`, and preserves user-configured tighter
  values instead of loosening them.
- `src/aura/ui/widgets/chat_panel_ollama.py`: `_write_kilo_ollama_config` now
  applies the bounds whenever it syncs the project Kilo config (same flow as
  native permissions).
- `.kilocode/kilo.json` in this workspace updated to
  `"tool_output": {"max_lines": 200, "max_bytes": 12000}`.
- Kilo's own truncation mechanism remains in place (oversized output is saved
  to disk with a truncated view); KALI does not introduce its own summary model
  or truncation pipeline.

**Tests added:**
- `tests/unit/test_kilo_config.py::test_ensure_tool_output_limits_bounds_defaults_and_keeps_tighter_values`
- `tests/ui/test_chat_panel_kilo_wiring.py::test_write_kilo_ollama_config_bounds_tool_output`

### 2.3 Rejected / not implemented optimizations

- **Custom compact Kilo agent**: rejected — it would recreate the deleted
  custom agent architecture and needs a custom tool allowlist; Stage 05 removed
  it deliberately.
- **Reintroducing KALI MCP tools/output pipeline**: forbidden and unnecessary.
- **Automatic model switching / classification model**: not performed; model
  selection remains explicit.
- **Built-in `ask` mode as a prompt reduction**: rejected after measurement —
  ask mode sent 6,102 tokens vs 4,098 in code mode and was 334 s for a
  two-character reply.
- **Kilo top-level `tools` filter**: rejected after measurement — the schema
  marks it deprecated, and a live probe restricting tools to
  `read/edit/write/bash/glob/grep` produced **5,620 input tokens and 252.84 s
  first token** (vs 4,098 tokens / 173.48 s for code mode). Not deployed.
- **Custom summarization of tool output**: rejected; Kilo's native
  `tool_output` bounds are supported without another model loop.

---

## 3. ACP and session reuse

- Session reuse remains based on `_kilo_session_id` + `_kilo_session_cwd` in
  `chat_panel_kilo_task.py` and requires the matching ACP client.
- Controlled warm repeat in the same session used 53 new input tokens and
  4,046 cache-read tokens (13.7 s total after the change vs 28.5 s before;
  timings are load-sensitive). No workspace-crossing reuse was added.
- `session/new` cold setup cost remains 5.7–6.2 s (initialize 2.46–2.59 s +
  session_new 3.20–3.39 s) and is unchanged; prewarm and config-fingerprint
  recycling behavior were preserved.
- Ask-mode ACP switch failed once with an OpenCode internal error, then
  succeeded on a later session; this is a Kilo-side behavior and was not
  worked around.

---

## 4. Before/after benchmark summary

The after run used the same controlled harness and workspace configuration
with the same `granite4.1:3b` model. The only code changes affecting the
greeting path are the checkpoint-threading and `tool_output` configuration;
neither changes Kilo's model prompt, so token counts are expected to match.

| Metric | Before | After | Change |
|---|---:|---:|---|
| Code-mode fresh input tokens | 4,098 | 4,098 | 0 (Kilo-native prompt) |
| Code-mode fresh first token | 181.45 s | 173.48 s | −7.97 s (load-noise range) |
| Code-mode fresh total | 199.34 s | 192.72 s | −6.62 s (load-noise range) |
| Warm repeat input tokens | 53 new / 4,045 cached | 52 new / 4,046 cached | 0 (within rounding) |
| Warm repeat first token | 21.24 s | 12.87 s | load-sensitive |
| Warm repeat total | 28.54 s | 13.74 s | load-sensitive |
| ACP connect + initialize + session/new | 5.69 s | 6.03 s | unchanged/noise |
| GUI-thread baseline/checkpoint block | **~1.07 s (measured)** | **0 s in GUI thread; worker-thread work** | eliminated from UI |
| Kilo tool-output cap | 2,000 lines / 51,200 bytes (default) | 200 lines / 12,000 bytes (config) | 76% byte reduction per capped result |

No model-speed improvement is claimed: token counts did not change because
Kilo's built-in prompt remains the same. The measurable Stage 13 improvements
are the eliminated GUI-thread checkpoint block and the bounded native
tool-output configuration; warm-request timings improved substantially on this
run but are load-sensitive and not attributed solely to the changes.

---

## 5. Remaining bottlenecks and recommended next stage

1. **Kilo-owned ~4,098-token prompt** remains the dominant cost. Every fresh
   session pays ~173–195 s to first token on this CPU-only host. Further gains
   require a supported Kilo-native compact prompt/tool profile (not available
   in the current Kilo CLI without a custom agent). Re-check after a Kilo CLI
   upgrade or accept a remote/faster model for interactive work.
2. **Tool-loop aggregate context** still grows across rounds even with the
   12 KB per-result cap. A future native Kilo compaction setting or targeted
   read policy could reduce it; measure with real coding tasks first.
3. **ACP cold setup** (5.7–6.2 s) remains; prewarm reduces the user-visible
   first-send cost when the process stays warm.
4. **Worker-thread baseline/checkpoint** still adds ~1.07 s before the prompt.
   If desired, it can be overlapped with ACP setup with a shutdown-safe barrier,
   but the current sequential order preserves the simplest integrity guarantee.
5. The pre-existing `scripts/diagnose_agent.py` still imports the removed
   `aura.core.agent_budget` module; it is a stale diagnostic script, not in the
   agent runtime path.

Recommended next stage: evaluate a supported Kilo-native prompt/tool profile on
a newer CLI, or benchmark a remote/faster model; add a live latency harness
that records Ollama `prompt_eval_count`/`prompt_eval_duration` on every prompt
so warm-cache behavior is measured directly rather than inferred from Kilo's
cache counters.

---

## Follow-up optimization — faster workspace metadata snapshot

`AgentChangeTracker._snapshot_metadata` previously used `os.walk` and called
`Path.resolve()` for every file. Replaced with an iterative `os.scandir` walk
that uses `DirEntry` metadata directly, preserving the same ignored-directory
filter and relative path keys.

Measured on the current workspace (1,346 files):

| | Before | After |
|---|---:|---:|
| `_snapshot_metadata` | 0.314 s | 0.012–0.024 s |

This reduces the synchronous cost of the task-start baseline and the
post-turn `finalize_task` reconciliation (which still runs on the GUI thread).
Tests: `test_change_tracker_metadata.py`, `test_checkpoints.py`,
`test_workspace_switch_isolation.py` → 30 passed; Ruff clean.

Live tool-cap probe: a 400-line `big.txt` workspace with `tool_output`
`{max_lines: 200, max_bytes: 12000}` and an explicit read instruction returned
4,098 input tokens and 129 output tokens, but the 3B model did not emit a tool
call (`tool events: []`). The `tool_output` setting is therefore verified by the
Kilo config schema and unit tests, not by a live large-read event in this run.

## 6. Files changed in Stage 13

- `src/aura/core/change_tracker.py` — faster `os.scandir` metadata snapshot.
- `src/aura/integrations/kilo_config.py` — native `tool_output` bounds helper.
- `src/aura/ui/widgets/chat_panel_ollama.py` — applies tool-output bounds during
  config sync (also preserves the earlier keep-alive fix).
- `src/aura/ui/widgets/chat_panel_kilo_task.py` — baseline preparation moved to
  `KiloWorker`.
- `src/aura/ui/widgets/chat_workers.py` — worker-thread baseline preparation
  with cancellation skip.
- `tests/unit/test_kilo_config.py` — tool-output limits tests.
- `tests/ui/test_chat_panel_kilo_wiring.py` — worker-thread preparation,
  cancellation, and config tests.
- `tests/ui/test_send_path_throttle.py` — previous keep-alive regression test
  preserved.
- `.kilocode/kilo.json` — project config (ignored by Git) updated with
  `tool_output` bounds.
- `docs/kali-stage-13-coding-agent-latency-optimization.md` — this report.

## 7. Verification

- Focused suite (15 files):
  `test_change_tracker_metadata`, `test_checkpoints`, `test_kilo_config`,
  `test_kilo_permissions_verify`, `test_native_change_auto_allow`,
  `test_native_change_integrity`, `test_native_change_review`,
  `test_chat_panel_kilo_wiring`, `test_kilo_permissions`,
  `test_kilo_worker_mode`, `test_native_change_auto_allow_ui`,
  `test_native_change_integrity_ui`, `test_native_change_review_ui`,
  `test_send_path_throttle`, `test_workspace_switch_isolation`
  → **101 tests: 100 passed, 1 skipped, 0 failed**.
- `python -m ruff check` on changed source/test files → all checks passed.
- `python -m compileall -q src/aura ...` → exit 0.

Architecture remains Kilo ACP + Ollama + native Kilo tools only; no custom MCP
servers, no replacement runtime, no weakened approval/integrity/rollback
guarantees, and workspace isolation remains intact.
