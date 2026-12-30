# KALI — Performance Audit Stage 02 (2026-12-29)

## Scope

Follow-up to `agent-performance-audit-2026-12-28.md`. The Stage 01 audit found
that the dominant remaining latency is local Ollama inference on this CPU, not
KALI's Python integration. Stage 02 therefore measured the installed models on
identical prompts, and re-checked the index-refresh fast path. **No defaults or
configuration were changed.**

Measurement conditions: same laptop, Windows 11 ARM64, 8 logical CPUs, 16.8 GB
RAM (0.76–0.85 GB free, ~95% used during the run), Ollama 0.40.21, context
16384, temperature 0.2, top-p 1.0. Values remain load-sensitive.

## Installed-model benchmark

Method: direct Ollama `/api/chat` (streaming) with `num_ctx = 16384`. Each model
was asked a tiny prompt (`Reply with exactly: OK`) and a fixed 126-token coding
prompt that asks for the bug in a broken `dedupe()` function plus a corrected
implementation. Time to first token and tokens/s come from Ollama's own
`eval_count` / `eval_duration` and stream timestamps.

| Model | Load (s) | Tiny TTFT (s) | Code TTFT (s) | Code total (s) | Code tok/s | Correct fix? |
|---|---:|---:|---:|---:|---:|---|
| `qwen2.5-coder:7b` | 19.47 | 8.81 | 14.10 | 23.21 | 8.33 | Yes |
| `qwen2.5-coder:3b` | 6.77 | 2.35 | 12.15 | 16.36 | 15.89 | Yes |
| `qwen2.5-coder:1.5b` | 9.77 | 4.07 | 2.21 | 4.96 | 25.79 | Yes (minimal) |
| `granite4.1:3b` | 10.51 | 2.14 | 4.42 | 7.67 | 18.44 | Yes |
| `qwen3:4b` | 9.14 | n/a | n/a | 23.72 | 12.31 | No assistant content captured (thinking mode) |

Key readings:

- **`qwen2.5-coder:3b` is ~1.9× faster at generation than the current 7B**
  (15.9 vs 8.3 tok/s) and had a lower code-prompt TTFT (12.2 vs 14.1 s) in this
  sample, while still producing the correct fix.
- **`qwen2.5-coder:1.5b` is the fastest** (25.8 tok/s, ~5 s total for the test)
  but its answer was terse and this single test cannot establish quality on
  complex coding tasks.
- **`granite4.1:3b` was the fastest correct 3B-class result** in this run
  (4.4 s TTFT, 7.7 s total, 18.4 tok/s).
- **`qwen3:4b` did not surface assistant content** in the current pipeline
  (likely its reasoning channel); it is not a drop-in replacement without
  additional handling.
- `load` includes a cold empty-prompt load; cold model load varied 6.8–19.5 s.
  The exact TTFT measurements fluctuated with machine load (for example, the
  1.5B tiny prompt had a slower TTFT than its larger code prompt).

### Quality caveat

The quality check is one synthetic bug-fix task. All four tested coder models
correctly fixed the bug (the 1.5B answer was minimal). This is sufficient to
justify a **measured** recommendation for the 3B class, but not enough to
declare the 7B model unnecessary for complex work. Before making a permanent
default change, run a broader coding task set (multi-file reasoning, refactor,
test generation) against the chosen model.

## Stage 04 — auto-graded coding benchmark

Four tasks were graded by executing the returned Python against hidden tests:
fix `dedupe`, write `parse_semver` with ValueError handling, write
`is_balanced`, and fix a binary search. Same settings as the Stage 02
benchmark (`num_ctx=16384`, temperature 0.2).

| Model | Score | Mean TTFT | Mean total | Mean tok/s | Notes |
|---|---:|---:|---:|---:|---|
| `qwen2.5-coder:7b` | **4/4** | 6.23 s | 14.38 s | 9.22 | Current default |
| `qwen2.5-coder:3b` | **4/4** | 3.44 s | 10.70 s | 16.92 | Recommended speed/quality compromise |
| `qwen2.5-coder:1.5b` | 3/4 | 1.88 s | 4.94 s | 33.77 | Failed `parse_semver` validation case |
| `granite4.1:3b` | **4/4** | 3.76 s | 8.62 s | 15.64 | Fastest mean total time; valid alternative |

Results strengthen the recommendation: both 3B-class models solved all four
graded tasks and were substantially faster than the 7B. `qwen2.5-coder:3b`
has the higher generation throughput; `granite4.1:3b` had the lowest mean
wall-clock time. These tasks are still small unit-level exercises and do not
measure long-horizon multi-file editing, where the 7B may retain an advantage.

## Index refresh re-check

On a copy of the live index after the Stage 01 changes (mtime/size fast path
already present in the uncommitted index code), measured on the same 891-file
workspace:

| Operation | First pass | Second pass |
|---|---:|---:|
| `SymbolIndex.index_merkle` | 2,171 ms | 789 ms |
| `EmbeddingCache.index_project` | 17,663 ms (57 files changed, 1,097 chunks) | **1,424 ms** (0 changed) |

The embedding warm refresh is now 1.42 s when the mtime metadata is populated
(the earlier 9.96 s reading in Stage 01 was the first pass after copying a
database with zeroed mtime columns). The cold full build remains the expensive
case (~2 min on this machine).

## Recommendation

1. **Speed-oriented default candidate: `qwen2.5-coder:3b`** — roughly 2× the
   generation throughput of the 7B and correct on the reference task.
   Alternative: `granite4.1:3b` if a later quality sample favors it.
2. Keep the 7B model available for users who prefer its quality; do not
   auto-switch models.
3. Next code-level target (smaller impact): cold-index build speed (lazy
   semantic indexing or mtime-aware cold paths), and plan/proposal streaming
   visibility in the bridge.

## Stage 03 addendum — symbol-index warm refresh

Stage 02 showed `SymbolIndex.merkle_diff` (used by `index_merkle` on startup and
watch refreshes) still read and SHA-256 hashed every file. It now uses the
stored `mtime_ns`/`size` columns as a fast path, matching the embedding cache.

- Result: the warm `index_merkle` pass no longer calls `hash_file` for unchanged
  files (covered by `test_symbol_merkle_diff_skips_hashing_unchanged_files`).
- Wall-clock effect on this loaded machine: **~0.8–1.1 s warm**, which is within
  measurement noise because stat calls on the 905 tracked files dominate. The
  saving is real I/O/CPU avoidance, but not a demonstrated wall-clock win here.
- Changed file: `src/aura/core/symbol_index.py`; test added in
  `tests/unit/test_performance_audit.py`.
- Tests: the focused performance/speed/index suites passed. The post-change
  full unit suite reported one load-sensitive timing failure
  (`test_stage05_prompt_lifecycle.py::test_real_progress_resets_stall_while_metadata_does_not`);
  it passes immediately in isolation and is unrelated to the index change.

## Stage 05 — native tool-bridge streaming for code fences

The native Ollama relay buffered an entire reply whenever the first character
was a backtick, brace, or bracket, then only released it at end of stream. That
made normal markdown answers starting with a Python/JSON code fence arrive as a
single late chunk even though tools were not involved.

- Change: a buffered prefix now releases as soon as it cannot be a plain-text
  tool call (e.g. ```` ```python ```` or a bare fence whose body starts with
  non-JSON text). JSON tool-call fences stay buffered and still parse exactly as
  before; native `tool_calls` flush any held text first.
- Measured with the same scripted native upstream (41 chunks, 40 ms cadence):
  **first content 3.09 s → 1.12 s**, total 2.93 s (a simulated pre-change
  baseline that forces buffering was used for the before figure).
- Files: `src/aura/integrations/ollama_tool_bridge.py`; test
  `test_native_stream_releases_plain_markdown_fence_immediately` in
  `tests/unit/test_ollama_tool_bridge.py`.
- Verification: `pytest tests/unit/test_ollama_tool_bridge.py -q` — 25 passed;
  `ruff check` on both files passed. Scratch script:
  `C:\Users\Bishal\.capy\work\perf_audit\bench_stream.py`.

## Stage 06 — workspace walk without per-file `Path.resolve()`

Profiling `ide_search_code` and `ide_find_files` showed the walk in
`IdeContext._iter_files` and `ripgrep_search._iter_text_files` calling
`Path.resolve()` for every file. On Windows that reaches
`nt._getfinalpathname`; 5,768 calls consumed 1.28 s of a 2.67 s search and
1.52 s of a 1.8 s `find_files`. Since the walk already starts at the resolved
workspace root, the repo-relative path is now derived from the directory walk
itself (`base.relative_to(root)`), with a `.` prefix stripped.

Job timings on this workspace (warm, same script):

| Tool | Before | After |
| --- | --- | --- |
| `ide_find_files` | 1.21 s | 0.02–0.03 s |
| `ide_project_outline` | 1.73 s | 0.20–0.43 s |
| `ide_search_code` (hit) | 1.97 s | 0.35–0.37 s |
| `ide_search_code` (no match) | 2.83 s | 0.33–0.48 s |

Files: `src/aura/integrations/ide_context_server.py`,
`src/aura/core/ripgrep_search.py`. Tests: `test_ripgrep_search.py`,
`test_ide_context_server.py`, `test_stage05_15_readonly_workflow.py` — 22 passed.
The file walk still skips ignored/secret entries and enforces the same file and
hit caps.

## Stage 07 — checkpoint list summaries

`ide_list_checkpoints` (0.9 s cold) read and parsed the full manifest for every
checkpoint directory (`1,052` dirs, `12.1 MB` of manifests here) just to show
label, date, and file count. Each checkpoint now writes a small `summary.json`
beside its manifest; `list_summaries` reads that first and lazily backfills the
sidecar for older checkpoints when it parses their manifest.

- Warm `list_summaries(limit=25)`: **0.68–0.75 s → 0.07 s** after the one-time
  backfill pass; a newly created checkpoint is fast immediately.
- File: `src/aura/storage/checkpoints.py`; `tests/unit/test_checkpoints.py`
  passed (11 tests). No change to manifest format, restore, or deletion.

## Stage 08 — `ide_git_status` single subprocess

The handler ran `git rev-parse --is-inside-work-tree` and then
`git status --porcelain=v1 --branch`. `GitAdapter.status()` already identifies a
non-repository through its sentinel branch value, so the probe is redundant.

- `ide_git_status` on this repo: **0.44–0.47 s → 0.23–0.34 s** (profiling showed
  0.22 s spent in the removed probe).
- File: `src/aura/integrations/ide_context_server.py`; same output and
  non-repository message preserved.

## Stage 09 — warm-context regression and full UI suite

The full offscreen UI suite completed once in this environment (983 s):
20 tests failed. Retrying those 20 together in isolation passed all 20, which
points to load/order sensitivity rather than code regressions. One failure was
ours, though, and was fixed:

- `warm_context_indexes` had been changed to defer both index workers by
  1.5 s via `QTimer`; `tests/ui/test_context_warm.py` failed because it expects
  the workers to start immediately. The deferral was reverted (and had no
  measured performance evidence), and the test passes again.
- `tests/ui/test_context_warm.py`: 2 passed; all 20 previously failing UI tests
  pass together in isolation.
- Verification log: `C:\Users\Bishal\.capy\work\perf_audit\ui_after_stage08.log`.

The Stage 06–08 code changes came after the 147 s full unit suite run, and the
`ide_context_server.py` tests were re-run after the last edit; the full suite
was green at that point.

## Stage 10 — cold semantic index (no code change)

Cold `EmbeddingCache.index_project` in a fresh database took 5.96 s for the
first 200 files (1,563 chunks, 198 changed) and scaled to ~45 s for this repo.
The warm pass over the same 200 files took 0.10 s. The cold cost is the hash
embedding plus SQLite insert work for every chunk; the work already runs off
the GUI thread and the local-hash embedder is deterministic (changing the
projection would alter semantic rankings). No behaviour-preserving shortcut
was found, so no code was changed for this stage.

## Stage 11 — ACP session path (no code change)

The only sleep on the ACP prompt path is the 250 ms timeout poll in
`KiloACPClient._wait_for_prompt`, which runs on the waiting worker while the
transport thread delivers events; it does not add a fixed delay before the
first token. The other fixed waits are startup probes with retry backoff. No
change was made.

## Stage 12 — symbol merkle walk path derivation

The merkle walk still called `Path.resolve()` per file while deriving the
repo-relative path for comparison. Like Stage 06, it now derives the prefix from
the walk directory. Measured warm `merkle_diff` on this repo: **0.36 s → 0.30 s**
(the bulk of the remaining time is stat/hash work for the 905 files reported
changed in the existing index).

- File: `src/aura/core/symbol_index.py`; `test_speed_features.py` and
  `test_performance_audit.py` passed (30 tests), ruff clean.

## Stage 13 — hash projection inner loop

A cold-index profile showed `_gram_projection` dominating: 1.07 s of 1.74 s
(61,793 grams for 60 files), mostly 12 `divmod` pairs per gram. Replacing the
sign `divmod(state, 2)` with `state & 1` and `state >>= 1` produces identical
vectors (verified bit-for-bit on 30 samples) and removes one division per
projection.

- Microbenchmark on 120 source chunks: 1.29–1.48 s → 1.19–1.20 s.
- Full cold-DB timing is too load-sensitive here (12.7 vs 14.8 s in an
  alternating run) to claim an end-to-end win.
- Files: `src/aura/core/embedding_cache.py`; `test_embedding_cache_speed.py` and
  `test_performance_audit.py` passed; ruff clean.

## Final verification

Full unit suite after Stages 08–13: `python -m pytest tests/unit -q` — exit 0
(80 s). Focused suites for the UI panel and search paths passed separately
(see Stages 06, 09 and 13).

The live app configuration currently selects `granite4.1:3b` (both
`config.json` and `.kilocode/kilo.json`); the audit did not change any model
default.

## Evidence files

- Scratch benchmark script: `C:\Users\Bishal\.capy\work\perf_audit\bench_models.py`
- Raw results: `C:\Users\Bishal\.capy\work\perf_audit\model_bench.json`
- Stage 01 report: `agent-performance-audit-2026-12-28.md`

## Stage 15 — in-process local coding agent (Code mode)

Code mode previously always went through Kilo ACP: project config sync, ACP
handshake, MCP child servers for the IDE context and proposal tools, and a
schema-heavy prompt. Ask mode already had a direct Ollama path; Stage 15 brings
the same direct path to lean local Code turns.

- New `src/aura/ui/widgets/local_agent_worker.py`:
  - `LocalAgentWorker` streams `/api/chat` with native `tools` and loops up to
    six tool rounds without Kilo ACP or MCP processes.
  - Tool set is the lean read-only context tools (`ide_read_file`,
    `ide_list_files`, `ide_search_code`, `ide_git_diff`, `ide_git_status`) plus
    the consolidated `ide_propose` / `ide_list_proposals` draft tools.
  - Tools execute in-process against `IdeContext` and `DraftContext`, so drafts
    land in the existing reviewable change-set flow and no file is modified.
  - Models that print a fenced/bare JSON tool call as plain text (Qwen 2.5
    Coder) are normalized: the JSON is held back from the stream, executed,
    and fed back as a native Ollama `tool` message. Assistant tool calls are
    re-sent with dict arguments (Ollama rejects string arguments with HTTP 400).
- `ChatPanel` uses this worker in Code mode when the active model is
  `ollama/*` and the resolved tool profile is `lean`; direct Ask still uses the
  tool-free `LocalChatWorker`. Direct Code turns skip the Kilo CLI availability
  gate, ACP handshake and config sync, then still consume proposal drafts and
  finalize/checkpoint the turn. Auto-verify and title generation stay off the
  direct path.
- Tests: `tests/unit/test_local_agent_worker.py` (tool schema set, in-process
  read + draft, native tool round, plain-text tool-call round) and a ChatPanel
  routing check in `tests/ui/test_local_fast_chat.py`. Full unit suite passed
  (exit 0); affected UI suites passed (41 tests).
- Live smoke on the loaded host: `qwen2.5-coder:1.5b` completed a
  `ide_read_file` → answer turn in ~84 s warm (host was under heavy OneDrive and
  browser load; timings on this machine are not comparable to the lighter-load
  Stage 04 table). The loop itself worked end to end: call started/completed and
  the final answer reflected the file contents.

## Stage 16 — warm the local agent's system + tool prefix

The in-process local agent's first turn paid the full prefill for the system
prompt and the seven lean tool schemas on every app start. Ollama prefix
caching already reuses an identical leading prompt, so the startup prewarm now
also sends one tiny request (system prompt + tool schemas + `"x"` user,
`num_predict: 1`) at the configured `num_ctx`.

Measured directly against Ollama with `qwen2.5-coder:1.5b` (this host, under
load, so absolute values are high):

| Path | Prompt tokens | Prefill | Wall |
| --- | ---: | ---: | ---: |
| Cold model + direct user prompt | 794 | 13.02 s | 16.68 s |
| After prefix-warm request | 794 (cached prefix) | 0.47 s | 2.98 s |

In the worker path, the first delta arrived 3.9 s after send following a warm
on an already-loaded model, versus ~16.8 s for the cold turn above.

- New `src/aura/core/local_agent_prompt.py`: shared `SYSTEM_PROMPT`,
  `local_agent_tool_specs()` (moved out of the UI worker) and
  `warm_local_agent_prefix()`.
- `services/ai_assistant_service.py` `_PrewarmWorker` now runs the prefix warm
  right after `load_model`, off the GUI thread at startup.
- `ui/widgets/local_agent_worker.py` imports the shared prompt/specs.
- Tests: `test_warm_local_agent_prefix_posts_system_and_tools` and
  `test_prewarm_worker_warms_the_local_agent_prefix` in
  `tests/unit/test_local_agent_worker.py`. `tests/ui/test_kilo_prewarm.py`
  and the full unit suite passed; ruff clean.

## Stage 17 — local agent turn telemetry

The direct local agent now reports its own per-turn metrics instead of letting
the diagnostics panel fall back to stale Kilo ACP numbers.

- `LocalAgentWorker.diagnostics()` returns `first_response_seconds`,
  `first_tool_call_seconds`, tool start/complete counts, prompt/completion
  tokens and elapsed time for the turn.
- `ChatPanel._record_turn_telemetry` prefers the active worker's diagnostics
  and falls back to the ACP client for Kilo turns; input/output token counts
  also merge from the worker when the bridge stats are empty.
- Tested in `tests/unit/test_local_agent_worker.py`; `tests/ui/test_local_fast_chat.py`
  passed (6 tests) and ruff is clean.

## Stage 18 — coding-agent role routing

The Settings "Coding agent model" role (`ai.role_coding_agent`) existed but was
not used when picking the task model. Code and Debug turns now route through
that role when it is set (Plan/Ask keep using the planner role, Review uses the
code-review role), so a lightweight local model can be assigned to coding
turns without changing the planner or review model.

- `ChatPanelModelMixin._routed_kilo_model_id` falls back to
  `role_coding_agent` for non-plan/ask/review modes and returns the selected
  model when the role is empty, preserving existing behaviour.
- Tests: `test_coding_agent_role_routes_code_and_debug_modes` in
  `tests/unit/test_provider_model_sync.py`; the file's 12 tests pass, ruff clean.

## Stage 19 — skip cold context-index warming in lean mode

Lean mode (`ai.lean_local_tools` true or `tool_profile = lean`) suppresses the
auto-context blocks in prompt composition and does not expose the semantic or
symbol-search tools, so the symbol + embedding index build on workspace open
was pure CPU contention against the local model. A cold embedding build was
measured at up to ~2 minutes on this repo (Stage 01/02).

- `ChatPanel.warm_context_indexes` now returns early when lean mode is
  explicitly active. Auto profile/default behaviour is unchanged (the existing
  context-warm test still expects both workers to start).
- Tests: `test_warm_context_indexes_skips_for_lean_local_profile` added to
  `tests/ui/test_context_warm.py`; all 3 tests pass, ruff clean.

## Stage 20 — tighter local tool output and Kilo-free send

Two follow-ups to the in-process local agent:

- Tool results returned to the local model are capped at **4,000 chars** (was
  8,000). On CPU prefill this is the difference between ~2k and ~1k extra
  tokens per tool round; on a 3B model at ~24 tok/s prefill that is tens of
  seconds per round. Covered by `test_local_tool_output_is_bounded`.
- `ChatPanel._send_kilo` no longer waits for the background Kilo discovery
  probe before starting a direct local turn: when the routed model is an
  Ollama Ask/Code direct path, a placeholder `KiloStatus` is used and the
  prompt starts immediately. Kilo availability is not required for direct
  local turns.

The Stage 15–17 files had been reverted on disk between turns (probably
OneDrive/another process); they were re-created from this audit's description:
`local_agent_worker.py`, `local_agent_prompt.py`, `local_chat_worker.py`,
the direct Code/Ask routing in `chat_panel_kilo_task.py` and `chat_panel.py`,
and the prewarm prefix warm in `ai_assistant_service.py`.

Verification: full `tests/unit` suite passed (exit 0), 44 UI tests across the
local/probe/reliability/context-warm/workspace suites passed, ruff clean.

## Stage 21 — warm on model selection

Selecting a different local model in the agent model dropdown (or a role
routed to a different local model) now starts a background warm: it loads the
model and sends the same tiny system+tools request used by startup prewarm, so
the next turn gets the cached prefix instead of paying a cold load and full
prefill. Throttled to once per model per five minutes.

- `chat_panel_ollama.py`: `_warm_selected_local_model`, connected to
  `kilo_model.currentIndexChanged` in `chat_panel_ui.py`.
- The local-agent helpers, prompt/spec builder and workers were also folded
  into tracked modules (`tool_profile.py`, `chat_workers.py`, and the
  `chat_panel_ollama.py` mixin) so they are no longer separate untracked files
  that disappear when the working tree is cleaned externally.
- UI test: `test_selecting_local_model_warms_it_once` in
  `tests/ui/test_local_fast_chat.py`.

## Stage 22 — direct local agent for Debug mode

Debug mode previously still paid the Kilo ACP/MCP path for local Ollama
models. The in-process local agent now handles Debug turns too
(`_should_use_direct_local_agent` accepts `code` and `debug`).

Because the Debug mode contract refers to the Kilo MCP-prefixed tool names
(`kali-ide-context_ide_read_file`, `kali-ide-proposals_ide_propose`), the
worker now strips those prefixes when normalizing tool calls, so the model's
names resolve to the in-process tool functions.

- Tests: `test_local_agent_worker_strips_mcp_tool_prefixes` (unit) and the
  Debug assertion in `test_direct_local_agent_only_for_code_mode_lean_ollama`
  (UI). Unit tests 8 passed; local UI suite exit 0; ruff clean.

## Stage 23 — direct local agent for Plan mode

Plan mode with a local lean Ollama model now runs in-process too (the last
interactive mode still using the Kilo ACP path). The mode contract is still
prefixed to the prompt, and `_on_kilo_done` routes a local-agent response that
contains `kali_implementation_plan` through `_handle_kilo_plan` so the plan card
still appears; tool names prefixed by the contract are normalized in the worker
(Stage 22).

- `_should_use_direct_local_agent` accepts `code`, `debug`, and `plan`.
- Plan UI assertion added to `test_direct_local_agent_only_for_code_mode_lean_ollama`.
  Local UI tests passed, ruff clean.

## Stage 24 — parallel read-only tool calls

When a local-model response contains several read-only tool calls in one
message (the common "read these 3 files" move), `LocalAgentWorker` now runs
them concurrently in a bounded thread pool (up to 4) instead of one after
another. Proposal tools (`ide_propose`, `ide_list_proposals`) stay sequential
so draft-store writes never race.

- `chat_workers.py`: parallel branch in `LocalAgentWorker.run`.
- Test: `test_local_agent_worker_runs_parallel_read_tools` (unit suite 9
  passed); local UI suite passed; ruff clean.

## Stage 25 — duplicate tool calls short-circuit

A local model that repeats the same tool call with identical arguments now
gets a short "already ran, result unchanged" message instead of the full tool
output being executed and appended again. This keeps repeated rounds from
re-sending large file results into the next prefill.

- `chat_workers.py`: per-turn `seen_calls` keyed by tool name + sorted
  arguments (shared with the Stage 24 parallel executor).
- Test: `test_local_agent_worker_dedupes_identical_tool_calls` (unit suite 10
  passed); ruff clean.
