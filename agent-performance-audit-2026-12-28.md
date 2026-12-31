# KALI — Performance Audit 2026-12-28

Stage 01: coding-agent latency audit, bottleneck analysis, and safe optimization.

> **Measurement caveat.** All timings below come from the existing working tree on
> the user's laptop while it was under real load: 94.9% RAM used (~0.85 GB free,
> `MemCompression` ≈ 4.4 GB), a Chrome session, a running KALI instance, and a
> pre-existing `pytest tests/ui` process. Ollama and ACP timings were therefore
> highly variable. Before/after comparisons were taken under the same
> conditions; absolute times will be faster on an idle 16 GB machine.

---

## 1. Environment and hardware profile

| Item | Value |
|---|---|
| Branch / HEAD | `feat/agent-chat-3d` / `0c50d91a` |
| Working tree | Dirty before this audit (≈80 modified files, many untracked docs); **all pre-existing changes preserved**; no commits, resets, or branch changes |
| OS | Windows 11 (10.0.26200), ARM64 |
| CPU / RAM | 8 logical CPUs, 16.8 GB RAM total; **0.85 GB available** at profiled moment; `MemCompression` 4.38 GB |
| Python | 3.13.4 ARM64 |
| Node | 24.14.0 |
| Kilo CLI | 7.8.40 (at `C:\Users\Bishal\AppData\Roaming\npm\kilo`) |
| Ollama | 0.40.21, managed locally at `127.0.0.1:11434` |
| Installed models | `granite4.1:3b` (2.1 GB), `qwen3:4b` (2.5 GB), `qwen2.5-coder:7b` (4.7 GB), `qwen2.5-coder:3b` (1.9 GB), `qwen2.5-coder:1.5b` (986 MB), `nomic-embed-text` (274 MB) |
| Loaded model | `qwen2.5-coder:7b`, 6.0 GB resident, **100% CPU**, context 16384, runner `llamacpp` |
| Active model config | `ollama/qwen2.5-coder:7b`; context 16384; output 8192; keep-alive 1h; prewarm on; `embed_model` empty → local hash embedder |
| Effective Kilo config | `.kilocode/kilo.json` → `provider.ollama.options.baseURL = http://127.0.0.1:11455/v1` (KALI tool bridge) |
| Existing instrumentation | `KiloACPClient.timings` (`process_start`, `initialize`, `session_new`, `session_load`, `cancel_latency`), ACP first-event/first-assistant/tool-wait metrics in `diagnostics()`, `StreamBatcher` (40 ms), `AgentDiagnostics` |
| Concurrent activity | KALI app (`python -m aura`), Kilo ACP process, one older `pytest tests/ui -n 2` still running, Chrome, several Capy worker processes |

---

## 2. Actual agent execution path

Traced from the live code (`src/aura/ui/widgets/chat_panel*.py`,
`src/aura/ui/widgets/chat_workers.py`, `src/aura/services/agent_coordinator.py`,
`src/aura/integrations/kilo_acp.py`, `src/aura/integrations/ollama_tool_bridge.py`,
`src/aura/integrations/ide_context_server.py`):

```mermaid
flowchart TD
    A[send_message / ChatPanel.send_message] --> B[_compose_prompt_with_attachments]
    B --> B1[_refresh_stale_attachments]
    B --> B2[SymbolIndex.repo_map]
    B --> B3[EmbeddingCache.repo_map_snippet]
    B --> B4[editor / diagnostics / git / session digest / project memory]
    B --> C[_send_kilo → _start_kilo_task]
    C --> C1[_fit_prompt_to_budget]
    C1 --> C1a[OllamaRuntimeManager.model_max_context → /api/show]
    C1 --> C1b[OllamaRuntimeManager.effective_context → /api/ps]
    C --> C2[Ollama model probe → /api/tags, if cache stale or model unknown]
    C --> C3[keep-alive thread → /api/generate]
    C --> C4[Kilo config sync: read/write .kilocode/kilo.json]
    C --> D[KiloWorker thread]
    D --> D1[ensure connect + initialize if not warmed]
    D1 --> D2[ensure_session: reuse / session/load / session/new]
    D2 --> D2a[session/new spawns MCP servers: kali-ide-context + kali-ide-proposals]
    D --> D3[set_model (no-op when already selected)]
    D --> E[KiloACPClient.send_prompt → session/prompt]
    E --> F[Kilo ACP runtime]
    F --> G[OllamaToolBridge 127.0.0.1:11455 → /api/chat with num_ctx]
    G --> H[Ollama model inference]
    H --> I[MCP tool calls → ide_context_server / proposal_tool_server over stdio]
    I --> H
    F --> J[ACP events: AgentMessageDelta / ToolCall* / UsageUpdate / PlanUpdate]
    J --> K[Qt queued signals → ChatPanel._on_kilo_event]
    K --> L[StreamBatcher + 40 ms QTimer → transcript / cards]
    E --> M[_on_kilo_done → plan/proposal handling → change review → verify]
```

Key architecture observations:

- **Kilo ACP is the sole execution runtime**; no second session manager was added.
- The ACP client is **long-lived** and the session is **reused** across turns
  (`ensure_session` returns the existing in-memory session with 0 network cost).
- **Prewarming** is already in place (`_prewarm_kilo_client`); the first cold
  `initialize` cost is paid off the GUI thread.
- No new filesystem/write/shell/auto-approval capability was introduced.

---

## 3. End-to-end latency measurements (live)

### 3.1 Full live turn — Kilo ACP + local Ollama

Prompt: `Reply with exactly: OK` (no tool call needed). Model:
`ollama/qwen2.5-coder:7b`. New ACP process; existing project config and MCP
specs used.

| Stage | Measured |
|---|---|
| Process start | 0.082 s |
| ACP initialize | 17.67 s |
| Connect + initialize (total) | 26.13 s |
| Session new + set model | 8.38 s (session/new 8.38 s) |
| Prompt dispatch → first assistant delta (TTFT) | **≈550 s** |
| Prompt dispatch → final completion | **551.33 s** |
| ACP events | 5 (`AgentMessageStart`, `AgentMessageDelta`, `UsageUpdate`, `AgentMessageComplete`, `TaskCompleted`) |
| Tool calls | 0 |
| Final stop reason | `end_turn` |

This turn was dominated by model **prompt prefill** on the CPU-bound 7B model
with the machine swapping. There were no tool calls or UI blocks to blame.
See §5 for the isolated inference numbers that explain this result.

### 3.2 Isolated component timings

| Metric | Measurement |
|---|---|
| Ollama API latency while loaded/under pressure (before optimizations) | `/api/version` 3.15–3.95 s; `/api/ps` 2.71–3.96 s; `/api/tags` 3.44–4.23 s; `/api/show` 3.43–3.62 s |
| Context preparation (warm, after fixes) | 0.36–0.46 s for a 5,270-char prompt |
| Repository-map symbol query (warm) | 5–12 ms |
| Embedding snippet search (warm, after fixes) | 0.29–0.83 s (see §6 for before) |
| Time-to-first-token, isolated warm model (tiny prompt) | 0.515 s |
| Warm generation | 13.9 tok/s |
| Cold model load (context 16384) | 14.05 s load + 4.24 s prompt eval → 18.6 s to first token |
| Time to first token, 648-token prompt (under memory pressure) | 76.7 s (prompt eval 76.4 s) |
| ACP session reuse (existing session) | 0.0 ms |
| ACP set_model when already selected | 0.3–0.8 ms |
| MCP tool execution (warm, direct) | see §9 |

The 550 s live TTFT is consistent with the 648-token direct prompt result
(≈118 ms per prompt token in that heavily loaded sample) and the agent's
multi-thousand-token prompt (Kilo agent prompt + tool schemas + workspace
instructions).

---

## 4. Time-to-first-token breakdown

There are two distinct TTFTs:

1. **Send → worker start (UI dispatch).** Baseline included context search
   (43–48 s on the live index), two synchronous Ollama metadata requests
   (3–4 s each under load), and a synchronous model-unload probe (2.7–4.0 s).
   After fixes, the same path measured:
   - prompt composition: **0.36–0.46 s**
   - prompt budget/fit: **0.197 s first call, 0.8 ms when cached**
   - MCP specs: **1.6–40 ms**
   - session/ensure calls: **15 ms**
   - keep-alive: **0 ms** when throttled
   → the GUI-thread portion is now sub-second in the warm state.
2. **Worker start → model first token.** This is dominated by Ollama prefill
   (seconds for a short prompt, minutes for the agent prompt on this CPU), not
   by KALI Python code.

---

## 5. Model inference performance

Installed models were not downloaded, switched, or reconfigured. Measurements
were taken with the already-loaded `qwen2.5-coder:7b` on CPU:

| Scenario | First token | Total | Tokens/s | Prompt eval | Notes |
|---|---|---|---|---|---|
| Tiny `Reply with exactly: OK`, warm | 0.515 s | 0.662 s | 13.9 | 0.167 s | 2 output tokens |
| Same, cold (model load) | 18.6 s | 18.7 s | 13.76 | 4.24 s | `load_duration` 14.05 s |
| 648-token prompt, under load | 76.7 s | 77.2 s | 4.56 | 76.4 s | Prefill is the cost |
| Live Kilo agent turn, trivial reply | ≈550 s | 551.3 s | — | — | No tools; prompt prefill |

Conclusion: the dominant delay is **model computation/prefill on CPU plus
memory pressure**, not KALI integration. Changing Python code cannot make this
model answer faster; the next stage must address context size, model choice, or
hardware acceleration with measured quality trade-offs.

---

## 6. Context assembly performance

### Baseline finding (confirmed)

`_compose_prompt_with_attachments` calls
`EmbeddingCache.repo_map_snippet()` **on the GUI thread** in `send_message`.

Measured on the real index (5,930–7,653 chunks) before changes:

| Operation | Baseline | After |
|---|---|---|
| `EmbeddingCache.search()` (hybrid) | **16.94 s** (profile: FTS 14.81 s + vector 2.12 s) | **0.28–0.32 s** |
| `repo_map_snippet()` inside live chat context | **43.15 / 45.15 / 47.94 s** (3 runs, live DB) | **0.29–0.83 s** |
| `_vector_scores()` pure Python over 5,930 chunks | 1.93 s (profile 2.12 s) | 0.28 s via optional NumPy path |
| `_fts5_keyword_hits()` for the same query | 13.67 s | 0.17 s |
| `SymbolIndex.repo_map()` | 5–6 ms | 5–12 ms |

The FTS query-planner problem was isolated with `EXPLAIN QUERY PLAN`: the
original `rowid IN (SELECT id FROM embeddings WHERE project_root=?)` predicate
made SQLite score the whole FTS corpus before applying the project filter. A
`JOIN embeddings e ON e.id = embeddings_fts.rowid` predicate returned the same
top rows in **172 ms vs 14,412 ms** on the test copy (≈84× faster). Stop-word
filtering removes high-frequency prefix matches without dropping identifiers.

The vector scan was pure-Python dot products over all chunks. NumPy is
available here (2.5.1) and is used lazily; when absent the original pure-Python
path still runs. Top-k sets and scores matched to 1e-16.

### Cold vs warm index build

- Symbol index: 24.5 s cold for 891 files; **2.2 s** for a no-change warm refresh.
- Embedding index: ~141 ms/file cold (≈2 min for 891 files) with the local
  hash embedder; a first refresh after the mtime/size metadata migration took
  **9.96 s** (the migrated rows had no mtime yet); a subsequent no-change
  refresh took **1.42 s**.
- These builds run in background workers, not on the GUI thread, but they
  consume CPU while the model is running. The index refresh TTL was raised from
  30 s to 120 s (chat panel and MCP server) to reduce repeated work.

### Task-aware context profiles

The service already composes distinct blocks per request: attachments, editor
context, diagnostics only for error-related prompts, git context, session
digest, project memory, repo-map symbols, semantic snippets. No new
context-management system was introduced.

---

## 7. ACP and session performance

Measured with a live `KiloACPClient` (new process, project cwd):

| Operation | Time |
|---|---|
| `connect()` process start | 80 ms |
| `initialize()` | 16.1 s (live turn run: 17.67 s; connect+init total 26.1 s under load) |
| `session/new` with empty MCP list (first) | 8.30 s |
| `session/new` with `kali-ide-context` + `kali-ide-proposals` (second) | 0.85 s |
| `ensure_session()` for an existing session | 0.0 ms |
| `set_model()` (same model) | 0.3–0.8 ms |

Findings:

- The session is already reused across turns (`_sessions` in the ACP client);
  no session recreation per message was found in the normal flow.
- Prewarm is already present and covers the expensive handshake.
- The first `session/new` creates the session once per task/conversation; MCP
  Python processes start in <1 s once Kilo is initialized.
- No second ACP runtime or session manager was introduced.

---

## 8. Ollama bridge performance

Live request to the running bridge (`POST http://127.0.0.1:11455/v1/chat/completions`,
model `qwen2.5-coder:7b`, `stream: true`):

- HTTP 200; 3 SSE chunks; **first chunk at 4.76 s**, total 4.93 s.
- Direct `/api/chat` request for the same prompt: first chunk 23.19 s, total
  23.44 s (load/cache variance; the bridge request ran immediately after).
- No added buffering was observed for ordinary text streaming: the first chunk
  was forwarded before completion.
- Code inspection: `_relay_native_stream` intentionally buffers responses that
  begin with `{`, `[` or a backtick until complete so plain-text tool-call JSON
  is parsed and not shown as raw text. This is a **likely user-visible delay for
  plan/proposal turns** (JSON-shaped output) and is preserved for correctness.
- The bridge continues to enforce the declared tool allowlist; validation was
  not weakened.

---

## 9. MCP tool latency report

The current branch exposes **27** allowlisted tool names from
`ide_context_server.py` (the earlier "13 tool" inventory is stale). All
measured payloads were bounded and read-only.

| Tool | Warm duration | Output chars |
|---|---|---|
| `ide_symbol_search` | 7.4 ms | 1,414 |
| `ide_repo_map` | 1.7 ms | 1,586 |
| `ide_semantic_search` | 940 ms / 323 ms (two queries) | 1,111 |
| `ide_read_file` | 1.6 ms | 3,646 |
| `ide_list_files` | 0.8 ms | 458 |
| `ide_find_files` | 797 ms | 727 |
| `ide_search_code` | 1,795 ms | 1,626 |
| `ide_git_status` | 243 ms | 3,743 |
| `ide_git_log` | 121 ms | 436 |
| `ide_git_diff` | 125 ms | 9,748 |
| `ide_project_outline` | 1,000 ms | 421 |
| `ide_project_facts` | 3.4 ms | 69 |
| `ide_open_files` | 0.0 ms | 53 |
| `ide_list_checkpoints` | 738 ms | 1,999 |
| `ide_dependencies` | 15.7 ms | 345 |
| `ide_test_results` | 0.2 ms | 55 |

Index refresh costs inside the MCP server: symbol store **2.83 s** and embedding
store **9.96 s** (incremental, unchanged files) on the first call after the TTL.
The TTL was raised from 30 s to 120 s to stop this from recurring on every tool
call after a brief model pause. Index-backed discovery remains functional; the
file-reading tools always read live files.

No tool was parallelized in this stage; the slow tools are mostly filesystem or
git operations and would need separate batching design.

---

## 10. Worker and UI performance

- `KiloWorker` uses a plain daemon thread (Windows QThread + subprocess hang
  workaround) and delivers events via Qt signals; no blocking work on the GUI
  thread during model streaming was found after removing the synchronous Ollama
  calls.
- Streamed deltas are coalesced by `StreamBatcher` (40 ms flush timer; max
  buffer 8,192 chars) so the transcript is not repainted per token.
- `_on_kilo_event` performs per-event coordinator/registry bookkeeping; the
  coding-task lookups are in-memory (`CodingTaskService.get`), not SQLite.
- A real Qt event-loop responsiveness benchmark (main-thread freeze under
  streaming) was **not** instrumented in this stage; this remains an
  insufficient-measurement item.
- The confirmed UI block was prompt composition (section 6), now ≈0.4 s.

---

## 11. Performance bottleneck register

| ID | Severity | Classification | Component / source | Measured baseline | Root cause | Effect | Optimization | Expected benefit | Risk / test |
|---|---|---|---|---|---|---|---|---|---|
| PERF-01 | P0 | **CONFIRMED BOTTLENECK** | `embedding_cache.py` `_fts5_keyword_hits`, `search`, called from `ChatPanel.send_message` | `search()` 16.94 s; 3 live `repo_map_snippet` calls 43–48 s | FTS planner used an `IN (SELECT …)` project filter behind `ORDER BY bm25`, scoring the whole corpus; pure-Python cosine over 5.9k vectors | GUI freeze after Send, context omitted/delayed | Rewrite FTS as `JOIN`; drop stopwords; optional NumPy vector path | **~60×** faster search; live context prep 43–48 s → 0.36–0.46 s | Low. Regression tests in `test_performance_audit.py`; same top results and 1e-16 score parity |
| PERF-02 | P1 | **CONFIRMED BOTTLENECK** | `chat_panel_kilo_task.py` `_fit_prompt_to_budget` → `OllamaRuntimeManager` `/api/show` + `/api/ps` | 2 HTTP calls per send, 3–4 s each under load | Model max context and running-model list fetched every send on GUI thread | Send delay before worker start | TTL caches (context 600 s, running models 5 s) | ~6–8 s per send avoided in loaded state; sub-ms cache hits | Low/medium: stale max context ≤10 min, running models ≤5 s; `test_ollama_runtime_cache.py` |
| PERF-03 | P1 | **CONFIRMED BOTTLENECK** | `_start_kilo_task` called `_unload_other_ollama_models` on GUI thread | 2.7–4.0 s `/api/ps` + possible unload POST | Duplicate of `KiloWorker._prepare_local_model`, which already runs off-thread | GUI block on local-model sends | Removed the GUI-thread call; worker keeps the off-thread unload | Removes redundant 3–4 s | Low; worker behavior retained; manual live validation |
| PERF-04 | P1 | **CONFIRMED BOTTLENECK** | `_ollama_keep_alive` thread spawned per send | One extra `/api/generate` on every send | Refreshed residency every message | Background load on the Ollama server | Throttle to once per 300 s/model (`_request_ollama_keep_alive`) | Removes per-send Ollama request; model still resident | Low; `test_send_path_throttle.py` |
| PERF-05 | P2 | **LIKELY BOTTLENECK** | `/api/tags` probe TTL 60 s blocks first send after expiry | 3.4–4.2 s probe under load | Blocking probe before worker start | Periodic first-send stall | TTL 60 → 300 s | Fewer blocking probes | Low; unknown models still probe immediately; existing probe tests |
| PERF-06 | P2 | **CONFIRMED BOTTLENECK** | `ChatPanel` index workers; `ide_context_server._symbol_store/_embedding_store` | Symbol 2.8 s + embedding 10 s warm refresh every 30 s | Rebuild triggered on a fixed 30 s idle TTL | Repeated background CPU contention and tool latency | TTL 30 → 120 s in both | ≤4× fewer refreshes | Low/medium: index may be ≤2 min stale; live file reads unchanged |
| PERF-07 | P2 | **LIKELY BOTTLENECK** | `EmbeddingCache.index_project` cold build on workspace open | ~141 ms/file cold → ~2 min for 891 files; symbol cold 24.5 s | Pure-Python hash embedding + per-file SQLite commits; cold cache | CPU saturation during startup/first minutes | Not changed this stage (TTL only controls refresh) | Next-stage candidate: mtime gate/batched commits/lazy semantic index | — |
| PERF-08 | P0 (user impact) | **MODEL/HARDWARE-LIMITED** | Ollama `qwen2.5-coder:7b` on CPU with 0.85 GB free RAM | Warm 13.9 tok/s; 648-token prompt 76 s TTFT; live trivial turn ≈550 s TTFT | Prefill/CPU contention + memory pressure; 6 GB model on 16.8 GB machine | User waits minutes for responses | Documented only; no code can fix | Needs measured model/context/hardware decision | No model/config changed |
| PERF-09 | P2 | **ENVIRONMENT-LIMITED** | Kilo ACP initialize | 16–26 s per new ACP process | Node CLI startup/config with system loaded | First send after idle/cold | Already mitigated by existing prewarm/session reuse; not changed | — | Session reuse verified (0 ms) |
| PERF-10 | P2 | **LIKELY BOTTLENECK** | Ollama bridge `_relay_native_stream` | JSON-prefixed replies buffered until completion | By-design parse of plain-text tool calls | No visible streaming for plan/proposal output | Preserved for correctness; flagged for next stage | — | Must preserve tool-call correctness/security |
| PERF-11 | P2 | **NOT A BOTTLENECK** | ACP session lifecycle / model selection | `ensure_session` 0 ms; `set_model` no-op 0.3–0.8 ms | Correct reuse already present | — | None | — | Verified live |
| PERF-12 | P3 | **INSUFFICIENT MEASUREMENT** | Worker/UI rendering, cancellation latency | Not measured as a delta this stage | — | — | — | Needs UI-event-loop instrumentation | — |

---

## 12. Root causes ranked by user impact

1. **Local 7B model prefill on CPU** under severe memory pressure (minutes per
   agent turn).
2. **GUI-thread hybrid search** inside context composition (tens of seconds
   before the worker started, now sub-second in warm state).
3. **Synchronous Ollama metadata/unload/keep-alive requests** on the send path
   (seconds per send under load; removed/cached/throttled).
4. **Fixed-TTL index rehashing** (2.8–10 s repeated work in MCP and background
   workers; refresh TTL relaxed).
5. **Cold index build** for large workspaces (minutes; background but competes
   with model inference).
6. **ACP cold initialize** (16–26 s, already covered by prewarm and not paid per
   turn).

---

## 13. Optimizations implemented

All changes are in the existing architecture and do not alter security or
approval behavior. All are uncommitted in the working tree.

1. `src/aura/core/embedding_cache.py`
   - `_fts5_keyword_hits`: replaced the slow `IN (SELECT …)` filter with a
     `JOIN` on `embeddings` and kept project scoping; added
     `_keyword_terms()` stop-word filtering with a fallback for stop-word-only
     queries.
   - `_vector_scores`: lazy optional NumPy cosine path with a pure-Python
     fallback; same scoring semantics.
2. `src/aura/integrations/ollama_runtime.py`
   - Process-wide TTL caches for `model_max_context` (600 s) and
     `_cached_running_models` (5 s); used by `effective_context` and
     `release_idle_models`; `clear_runtime_caches()` for tests.
3. `src/aura/ui/widgets/chat_panel_kilo_task.py`
   - Removed duplicate synchronous `_unload_other_ollama_models` from the GUI
     send path (the worker remains responsible for off-thread unloading).
   - Replaced per-send keep-alive thread with `_request_ollama_keep_alive()`.
4. `src/aura/ui/widgets/chat_panel_ollama.py`
   - Added throttled keep-alive (`_OLLAMA_KEEP_ALIVE_TTL_SECONDS = 300`); probe
     TTL raised from 60 s to 300 s.
5. `src/aura/ui/widgets/chat_panel_kilo.py`
   - Context index worker TTL 30 s → 120 s.
6. `src/aura/integrations/ide_context_server.py`
   - Symbol/embedding index refresh TTL 30 s → 120 s.
7. Tests
   - `tests/unit/test_performance_audit.py`
   - `tests/unit/test_ollama_runtime_cache.py`
   - `tests/ui/test_send_path_throttle.py`
   - `tests/conftest.py` autouse cache reset; updated
     `test_ollama_and_kilo_upgrades.py` to clear the cache between its
     fetch and failure-path assertions.

Security/architecture preserved: Kilo ACP remains sole agent runtime; Ollama
remains local; MCP tools remain allowlisted and read-only; workspace
containment/isolation untouched; user approval/ChangeSet/backups/rollback
untouched; no model downloads/switching/config changes.

---

## 14. Before-and-after benchmarks

| Measurement | Before | After |
|---|---|---|
| `EmbeddingCache.search()` on 5,930-chunk workspace index | 16.94 s | 0.28–0.32 s |
| FTS query plan (`_fts5_keyword_hits`) on same copy | 13.67 s (old SQL) / 14.41 s (EXPLAIN sample) | 0.17 s |
| Pure-Python vector scoring vs NumPy | 1.93 s | 0.28 s (NumPy; 1.93 s fallback) |
| Live `repo_map_snippet` inside context prep | 43.15 / 45.15 / 47.94 s | 0.29 / 0.37 / 0.83 s |
| Full context composition, warm | did not complete within 245 s in a test run because of the above | 0.36–0.46 s |
| Prompt budget check | 2 synchronous HTTP calls per send (3–4 s each under load) | 0.197 s first, 0.8 ms cached |
| Model unload check on send | 2.7–4.0 s on GUI thread | removed (worker thread only) |
| Keep-alive request | per send | ≤1 per model per 300 s |
| Model probe | up to once per 60 s, blocking first send | once per 300 s |
| Index refresh cadence | 30 s (symbol 2.8 s, embedding 10 s warm) | 120 s |
| Model inference (qwen2.5-coder:7b, warm tiny prompt) | 0.515 s TTFT, 13.9 tok/s | unchanged (model-limited) |
| Live trivial agent turn | ≈550 s TTFT / 551 s total | unchanged at the model layer; KALI overhead reduced |

Not all before/after pairs share identical system load; the comparisons above
are from the same machine within the same session and directionally consistent
across repeats.

---

## 15. Tests and verification evidence

- Focused tests (modified components):
  - `tests/unit/test_performance_audit.py`
  - `tests/unit/test_ollama_runtime_cache.py`
  - `tests/unit/test_embedding_cache_speed.py`
  - `tests/unit/test_speed_features.py`
  - `tests/unit/test_ide_context_server.py`
  - `tests/ui/test_context_warm.py`
  - `tests/ui/test_send_path_throttle.py`
  - `tests/ui/test_kilo_ollama_probe.py`
  - `tests/ui/test_kilo_prewarm.py`
  - `tests/ui/test_chat_panel_ui_smoke.py`
  - Result: **60 passed** (after fixes; plus the affected legacy test rerun passed).
- Full unit suite: `python -m pytest tests/unit -q` — initial run found 1
  failure (`test_ollama_model_max_context_reads_model_info`, an assertion that
  needed a cache reset between its two cases); the test was updated to clear
  the cache, and the full suite then passed on rerun (exit 0, ~187 s).
- Full offscreen UI suite: **could not complete in this environment.** Two
  attempts were interrupted before completion (one reached ~34%, a second with
  `-n 2` reached 27% and exited with shell code 127). Failures seen in the
  partial runs were repeated in isolation and are unrelated to the changed
  code paths: `tests/ui/test_chat_motion.py::test_animate_in_uses_a_forward_lift_and_fade`,
  `tests/ui/test_chat_motion.py::test_new_tool_activity_group_lifts_in`, and
  `tests/ui/test_sidebar_premium_3d.py::test_rail_button_paints_distinct_idle_active_and_hover_states`
  (motion/rail-paint assertions). All UI tests covering the modified
  components passed in the focused batch above.
- `python -m ruff check .`: **All checks passed.**
- `python -m compileall -q src scripts`: **exit 0.**
- Live measurements (opt-in, not default pytest):
  - Direct Ollama via `scripts/measure_ollama.py` (`qwen2.5-coder:7b`, num_ctx
    16384): warm/cold results in §5.
  - Live Kilo ACP lifecycle and prompt: §3.1.
  - Live Ollama tool bridge streaming: §8.
  - Direct MCP tool calls on the real workspace: §9.
- Regression behavior: no changes to model selection, session ownership,
  workspace isolation, MCP allowlist, permission prompts, proposal approval, or
  ChangeSet application were made.

### Live test notes

- The first `session/new` (8.3 s) and ACP `initialize` (16–26 s) are one-time
  or prewarm-covered costs; on subsequent turns the session was reused with
  0 ms latency and `set_model` was a no-op.
- Ollama model load/reload was observed only when the context/settings differed
  from the running runner (e.g., a direct call without `num_ctx` forced a 4096
  context reload). The KALI bridge pins `num_ctx` to the configured 16384, so
  normal KALI turns avoid accidental reloads.

---

## 16. Remaining limitations

- **Model/hardware wall:** a 7B qwen model at 16k context on 8 ARM64 CPU cores
  with memory pressure produces minutes-long agent turns. This must be
  addressed by a measured model-selection/context/hardware decision (e.g., a
  smaller/quantized model, reduced context, a faster CPU or GPU), not by more
  Python micro-optimizations.
- **Cold index build:** the local hash embedding index is still expensive on
  the first workspace open (~2 min for 891 files on this machine). The next
  stage should add an mtime-based fast path and/or lazy semantic indexing.
- **JSON-shaped streaming:** plan/proposal turns are deliberately buffered by
  the bridge until complete; improving visible TTFT there requires coordinating
  with Kilo's tool-call protocol.
- **Slow MCP tools:** `ide_search_code` (1.8 s), `ide_project_outline` (1.0 s),
  and `ide_find_files` (0.8 s) remain candidates for caching or bounded
  parallel read-only work.
- **UI responsiveness:** not instrumented with a live event-loop monitor in
  this stage; the known GUI-thread blockers were removed, but a formal
  responsiveness test remains.
- **System load:** measurements include concurrent Chrome/KALI/pytest processes
  and 95% RAM pressure; numbers are not reproducible on a quiet machine.

---

## 17. Recommended next optimization stage

Target the two or three largest remaining bottlenecks, in order:

1. **Local inference strategy (measured, prompt-driven):** benchmark the
   installed smaller models (`qwen2.5-coder:3b`, `qwen2.5-coder:1.5b`,
   `granite4.1:3b`) on the same prompt set; test a reduced agent context/tool
   schema; verify quality before changing the default. Do not switch models
   automatically.
2. **Cold index speed:** add an mtime-based skip before SHA-256 hashing; batch
   SQLite commits; consider lazy embedding indexing until a semantic/heuristic
   tool is actually used.
3. **Plan/proposal streaming visibility:** investigate safe incremental parsing
   at the bridge boundary so JSON-prefixed responses can display progress
   without exposing raw tool calls.

No further implementation stage was started automatically.

---

## Appendix — Files changed in this audit

- `src/aura/core/embedding_cache.py`
- `src/aura/integrations/ollama_runtime.py`
- `src/aura/integrations/ide_context_server.py`
- `src/aura/ui/widgets/chat_panel.py`
- `src/aura/ui/widgets/chat_panel_ollama.py`
- `src/aura/ui/widgets/chat_panel_kilo.py`
- `src/aura/ui/widgets/chat_panel_kilo_task.py`
- `tests/conftest.py`
- `tests/unit/test_ollama_and_kilo_upgrades.py`
- `tests/unit/test_performance_audit.py` (new)
- `tests/unit/test_ollama_runtime_cache.py` (new)
- `tests/ui/test_send_path_throttle.py` (new)
- `agent-performance-audit-2026-12-28.md` (this report)

Local measurement harnesses (scratch, outside the repository):
`C:\Users\Bishal\.capy\work\perf_audit\measure_context.py`,
`C:\Users\Bishal\.capy\work\perf_audit\bench_prompt.py`.
