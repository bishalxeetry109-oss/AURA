# Making the Kilo Agent + Ollama Fast — Analysis and Implementation Plan

Date: 2026-12-30
Companion to `docs/kali-stage-15-faster-agent-analysis-and-plan.md` (Phases A–D
are already implemented in the working tree and 16/16 targeted tests pass).

This document covers **what is left**: a latency budget of the current agent,
the levers that can still move it, and an ordered implementation plan.

---

## 1. What is already fast (implemented)

| Area | State | Evidence |
|---|---|---|
| ACP process start + `initialize` + `session/new` | prewarmed at startup, session reused | cold 5.7–6.2 s, warm path ≤ 1 s |
| KV prefix cache for Kilo's ~4,096-token prompt | warmed with a disposable ACP turn | cold TTFT 178–195 s → **15.6 s** on the next session |
| Config sync on `/api/show` | 600 s in-process cache, 2 s capped probe | no GUI-thread HTTP on the send path |
| Config fingerprint | parsed-JSON digest | formatting rewrites no longer recycle the warm ACP client |
| Task baseline / pre-change checkpoint | moved off GUI thread and overlapped with ACP connect | ~1.07 s hidden |
| Tool output | capped at 200 lines / 12,000 bytes | no single tool floods the context |
| Thinking mode | disabled for thinking-capable local models (granite is not one) | no reasoning tokens burned |

Everything outside the model on the warm path is now **≤ 1 s**. The kilocode
prompt baseline is fixed at **4,096–4,098 tokens** (Kilo-owned; a custom Kilo
agent measured 4,098 vs 4,094 for `code`, so that route does not shrink it).

Remaining hard number: **the model itself**. On this host (Windows 11 ARM64,
8 logical CPUs, 16 GB RAM, CPU-only Ollama 0.40.21, `granite4.1:3b`):

- prefill ≈ **23 tok/s** (4,100 tokens in ~180 s),
- decode ≈ **11–16 tok/s**,
- warm turn TTFT **13–21 s**, total 14–29 s (Stage 13/15 measurements).

So after the prefix warm, every new user message costs ~15 s of TTFT simply
because the few hundred uncached suffix tokens plus the prompt-processing
overhead are still model-bound.

---

## 2. Where the remaining time goes

```
turn = ACP/UI overhead (≤1 s)
     + prompt prefill of uncached suffix (cached prefix via KV, ~15 s warm)
     + decode (11–16 tok/s × output length)
     + tool rounds (each round re-prefills the new tool output, then decodes)
```

Ranked remaining costs:

### R1 — Cold prefill still happens on every launch (background, but real)
The warm turn takes ~180 s of CPU. Until it finishes, the app is running a
full prefill. If the user sends in the first seconds, the send is queued behind
the warm, which means the user still waits ~195 s in total (same as a cold turn,
but no worse).

### R2 — The Ollama runtime is not reliably using the tuned server flags
`MANAGED_OLLAMA_ENV` (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`,
`OLLAMA_NUM_PARALLEL=2`, `OLLAMA_CONTEXT_LENGTH=16384`, `KEEP_ALIVE=1h`) is
only applied when KALI starts `ollama serve`. `start()` returns immediately
if an API is already reachable, so the Ollama desktop tray server (present on
this host) runs with **its own** environment. The server log shows runs at
`n_ctx_slot = 4096` and at `16384`, i.e. the effective settings vary by launch.

Also relevant: `.kilocode/kilo.json` pins context to **8192** and
`keep_alive` to `1h` for granite. `OLLAMA_NUM_PARALLEL=2` doubles KV allocation
for a single-agent workload, and `OLLAMA_CONTEXT_LENGTH=16384` is twice what
the prompt needs.

### R3 — Model choice is 2× slower than the available alternative
Installed models that advertise native `tools`:

| Model | Params / size | Context | Notes |
|---|---|---|---|
| `granite4.1:3b` (current) | 3.4 B / 2.1 GB Q4_K_M | 131k | supports tools, no thinking |
| `qwen2.5-coder:1.5b` | 1.5 B / 986 MB Q4_K_M | 32k | supports tools, insert |
| `qwen2.5-coder:3b` | 3.1 B / 1.9 GB Q4_K_M | 32k | supports tools |
| `qwen2.5-coder:7b` | 7.6 B / 4.7 GB Q4_K_M | 32k | probably too slow on CPU |

Prefill and decode on CPU scale roughly linearly with parameter count, so the
1.5 B model should be ~2× faster per turn. It has not been graded on the
Kilo pipeline yet (Stage 04 graded the old tool bridge: both 3B models were
4/4, granite 8.6 s vs qwen 10.7 s mean total).

### R4 — The ~4,096-token Kilo prompt is fixed
Kilo sends its base code-agent system prompt and native tool schemas whatever
the Kilo agent is; custom agents do not reduce it. This is the floor of every
prefill. Only a Kilo-native way to hide unused tools (not yet found) could
lower it.

### R5 — Perceived latency
There is no "warming local model" indicator; the first ~180 s after launch
looks like nothing is happening. The warm also competes for CPU with whatever
the user does in the IDE.

---

## 3. General principles the plan follows

1. **Keep the hot path free of blocking work** — any HTTP, subprocess, config
   write, or disk scan that can run before the send or on a worker must do so
   (already largely done; verified by tests).
2. **Reuse the KV prefix cache** — the single biggest lever for CPU inference.
   Any event that changes the prefix (model, mode, cwd, system config) must
   re-arm the warm; any event that does not must never recycle the session.
3. **Spend fewer tokens** — fewer input tokens = less prefill, fewer output
   tokens = less decode. Tool output caps and context trimming are the levers.
4. **Pipeline and overlap** — model load, ACP setup, baseline prep, and prefix
   warm should never sit in series with the user's send when avoidable.
5. **Make the runtime deterministic** — the effective Ollama settings must be
   known and the same on every launch, not a function of how Ollama happened
   to start.
6. **Measure before and after each phase** with the same harness and host
   load; no silent model or runtime switches.

---

## 4. Implementation plan (ordered by expected win ÷ effort)

### Phase 1 — Attribute and lock the runtime (P0, ~2–3 h)

**Goal:** guarantee the tuned Ollama settings are actually in effect and make
the inference request deterministic regardless of who started the server.

Steps:
1. `src/aura/integrations/ollama_runtime.py`
   - Add `effective_runtime_profile()` that reads `/api/ps` (`context_length`,
     `size_vram`, `expires_at`) and returns the observed profile plus whether
     the server looks KALI-managed. Show it in the Ollama diagnostics/settings
     panel (read-only): server reachable, model resident, observed context,
     backend (CPU/VRAM split), keep-alive expiry.
   - In `OllamaRuntimeManager.start()`, keep the current "don't kill an external
     server" rule but expose a `restart_managed(context_length=...)` path the
     settings UI can invoke after a confirmation, so tuned flags can be applied
     on demand.
   - Tune the defaults in `MANAGED_OLLAMA_ENV`:
     - `OLLAMA_NUM_PARALLEL=1` (single local agent: no slot split, half KV),
     - `OLLAMA_CONTEXT_LENGTH=8192` (matches `.kilocode/kilo.json`; the full
       prompt is ~4.1 k),
     - `OLLAMA_MAX_LOADED_MODELS=1` (one model resident = better CPU cache),
     - keep `KEEP_ALIVE=1h`, `FLASH_ATTENTION=1`, `KV_CACHE_TYPE=q8_0`.
   - Make the Kilo request pin the same context via model options
     (`limit.context` = 8192) so behavior does not depend on server env.
2. `src/aura/integrations/kilo_config.py` — verify `ensure_local_ollama`
   writes `num_ctx`-equivalent model options (currently `limit.context` is
   trimming-only and may not be forwarded). If Kilo supports provider model
   `options.num_ctx`, write it; otherwise document the limitation in the
   runtime profile.
3. Tests (`tests/unit/test_ollama_runtime.py`, extend): defaults assertion,
   profile parsing from a fake `/api/ps`, `start()` still does not touch an
   external server, restart path applies env and records ownership.

**Acceptance:** on a KALI-managed server, `/api/ps` reports the pinned context
and `n_ctx` in the Ollama log matches; the settings panel shows the profile.

### Phase 2 — Latency harness with acceptance gates (P0, ~3–4 h)

**Goal:** one repeatable command that reports TTFT / total / tokens per
scenario, so every later change is judged on the same number.

Steps:
1. Add `scripts/bench_agent_latency.py` (opt-in, not in the unit suite):
   - temp workspace + `.kilocode/kilo.json` copied from the active config;
   - real `KiloACPClient` → Kilo → Ollama, with an optional loopback proxy
     that logs `/api/chat` response fields (`prompt_eval_count`,
     `prompt_eval_duration`, `eval_count`, `load_duration`) — this distinguishes
     cached vs newly evaluated tokens instead of inferring from Kilo counters;
   - scenarios: `cold_session`, `same_session_repeat`, `new_session_after_warm`,
     `after_config_reformat`, `after_model_switch`;
   - exits non-zero if `new_session_after_warm` TTFT exceeds the threshold
     (start at 25 s) or any scenario produces no first delta.
2. Record baseline numbers from the current tree in the Phase 2 report.

**Acceptance:** script runs end-to-end on this host; table reproducible within
±15%.

### Phase 3 — Model benchmark and recommendation (P1, ~1 day measurement)

**Goal:** pick the fastest model that still completes the coding tasks
correctly; present it as a recommendation, never switch silently.

Steps:
1. Run `scripts/benchmark_agent.py` (graded tasks, new Kilo pipeline) and
   `scripts/bench_agent_latency.py` for `granite4.1:3b`,
   `qwen2.5-coder:3b`, `qwen2.5-coder:1.5b`.
2. Compare pass rate first, then TTFT and total time per task.
3. If 1.5b passes the quality gate and is ≥1.5× faster, add it as the
   recommended default in the model picker (hint text only; the user still
   chooses). If it fails quality, keep granite and document the result.
4. Report the per-model prefill/decode numbers in a Stage report.

**Acceptance:** decision table with pass rate, TTFT, total, and the chosen
default recorded.

### Phase 4 — Warm-path refinements (P1, ~4–6 h)

**Goal:** keep the warm state valid and make the warm visible and yielding.

Steps:
1. `chat_panel_kilo_session.py` — re-arm the warm when the KV cache may have
   been evicted: on window focus after idle longer than the keep-alive TTL
   minus a safety margin, and after an ACP recycle/mode/workspace change
   (most of this exists; add the idle/focus case). Guard with one worker.
2. Emit a lightweight status line ("Warming the local model…") in the chat
   status area while `_kilo_prefix_warm_worker` runs; clear it on completion.
   Never write into the transcript.
3. Yield policy: if a user send arrives while the warm is running, keep the
   current queue-and-resume (waiting for the warm then running the turn is
   never slower than a cold turn), but make sure cancellation still returns
   promptly and that a failed warm never blocks the send.
4. Ensure the warm uses the exact same model options / context as the real
   session (same `kilo.json` model entry) so the cached prefix matches.
5. Tests: focus re-arm after idle, status shown/cleared, no duplicate warm,
   model-switch re-arm.

**Acceptance:** after an idle gap longer than the keep-alive window, the next
send still hits the warm prefix (TTFT ≤ 25 s in the harness).

### Phase 5 — Token diet (P2, measurement-gated)

**Goal:** reduce the ~4,096-token baseline if a Kilo-native knob exists.

Steps:
1. Use the Phase 2 proxy to profile the actual prompt: split system prompt,
   tool schemas, project rules, user message. (Stage 13: ~4,090 Kilo-owned,
   279 rules, rest trivial.)
2. Try Kilo-native ways to hide unused tools — e.g. per-agent `tools`
   allowlist in `kilo.json` (the top-level filter was already measured as
   *bigger*, so only the agent-scoped form is worth a spike) — and verify the
   tool calls still route through KALI approval. Reject anything that breaks
   native tool routing or raises the token count.
3. Check MCP servers stay disabled/absent (they add schema tokens); the
   current `.kilocode/kilo.json` has `context7` and `playwright` disabled.
4. Tighten `tool_output` caps (200 lines / 12 KB → 120 lines / 8 KB) only if
   the graded tasks stay green.

**Acceptance:** ≥25% prompt-token reduction with grading unchanged, or the
result is recorded as a negative finding and no config is written.

### Phase 6 — Perceived speed polish (P2, ~3–4 h)

1. Show elapsed time + "waiting for the local model" state during the warm and
   long prefills so a slow first token never looks like a freeze.
2. Confirm streaming is displayed per chunk (stream batching ≤ 40 ms is
   already in place) and that the send button/status clearly shows progress.
3. Optional: when the user picks a model, start the model load + warm
   immediately (existing `_warm_selected_local_model`), and show "model
   loaded" once resident.

**Acceptance:** no UI state where the app looks idle while inference is
running; no blocking HTTP on the GUI thread (existing tests remain green).

---

## 5. Expected effect summary

| Scenario | Now | After this plan |
|---|---:|---:|
| First turn after launch (warm done) | 13–21 s TTFT | ≤ 13–21 s (unchanged floor) |
| First turn after launch (send during warm) | ~180 s + turn | ~180 s total, or ≤ 15 s if warm finished |
| Turn on a 1.5B model (if quality passes) | 15 s TTFT | ~7–8 s TTFT, decode ~2× |
| Ollama runtime flags applied reliably | varies by launch | deterministic, 1 slot / 8192 ctx |
| Warm re-armed after idle | no | yes |
| GUI blocking HTTP | none | none |

The hard floor on this CPU-only host is the model compute:
`(new tokens × seconds-per-token)` on a ~4 k-token prompt. Phases 1–3 are
where real seconds can still be won; Phases 4–6 protect those wins and remove
the remaining unknowns.

## 5a. Implementation status

### Phase 1 — implemented (2026-12-30)

- `MANAGED_OLLAMA_ENV` is now tuned for a single local agent:
  `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_CONTEXT_LENGTH=8192`,
  `OLLAMA_MAX_LOADED_MODELS=1`, with keep-alive / flash-attention / q8_0 KV
  retained.
- `OllamaRuntimeManager.runtime_profile(model)` reports the observed runtime
  (reachable, KALI-managed or external, loaded model context, expected context,
  warnings on drift).
- `OllamaRuntimeManager.restart(context_length=...)` forwards the tuned context
  when restarting a KALI-managed server.
- The Local Models settings panel renders the profile line ("Runtime profile:
  KALI-managed / external server | loaded context | tuned context | warnings").
- Tests: `tests/unit/test_ollama_runtime_profile.py` and updated
  `tests/unit/test_speedpack.py`.

Phase 1 is done.

### Phase 2 — implemented (2026-12-30)

- Added `scripts/bench_agent_latency.py` (opt-in): throwaway workspace with an
  `.kilocode/kilo.json` derived from the active project config, real
  `KiloACPClient` → Kilo → Ollama run, per-scenario `first_text_s` / `total_s`
  / `context_tokens` / tool-event counts.
- Scenarios: `fresh_session`, `same_session_repeat`,
  `new_session_after_warm` (acceptance case), `new_session_after_config_reformat`,
  `after_model_switch` (`--alt-model`). `--scenarios` selects a subset.
- Built-in loopback `TimingProxy` captures Ollama timing fields
  (`prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `load_duration`)
  and OpenAI-compatible SSE `usage`; `--no-proxy` bypasses it.
- Exits non-zero when an acceptance scenario's TTFT exceeds `--threshold`
  (default 25 s) or any scenario produces no first text delta.
- Tests: `tests/unit/test_bench_agent_latency.py` covers timing extraction and
  proxy streaming round-trip.

**Live verification (2026-12-30, real Kilo → Ollama, `new_session_after_warm`):**

| Model | Runner context | Warm session TTFT | New session TTFT | Result |
|---|---:|---:|---:|---|
| `granite4.1:3b` | 4096 (server default) | 310.0 s | 180.9 s | FAIL — cache not reused |
| `granite4.1:3b` | 4096 | 182.0 s | 199.3 s | FAIL — cache not reused |
| `granite4.1:3b` | 8192 | 277.5 s | 24.8 s | PASS |
| `qwen2.5-coder:3b` | 8192 | 221.7 s | 11.9 s | PASS |
| `qwen2.5-coder:1.5b` | 8192 | 117.6 s | 6.2 s | PASS |

Key finding: the prefix warm only works when Ollama's runner context is at
least as large as Kilo's ~4,098-token prompt. On the 4,096 default the prompt
is truncated and the KV cache gives no reuse at all (~180–199 s TTFT after a
warm), which is exactly the drift the Phase 1 `runtime_profile()` warning is
meant to catch. A prompt capture showed the warm and new sessions differ only
in the `Message time:` line inside `<environment_details>` after the identical
system prompt, so the cached system-prompt prefix is what makes the warm turn
fast. Any future warm/re-warm path must therefore ensure the runner context is
8192, not rely on Ollama's default.

Phase 2 is done.

### Phase 3 — done (2026-12-30)

- `scripts/bench_ollama.py` at ctx 8192, 64 tokens: `granite4.1:3b` 27.2
  prefill / 18.2 decode tok/s; `qwen2.5-coder:3b` 36.3 / 21.7;
  `qwen2.5-coder:1.5b` 70.1 / 39.5.
- Stage 04 graded quality: granite 4/4, qwen 3b 4/4, qwen 1.5b 3/4.
- Decision: default stays `granite4.1:3b`; `qwen2.5-coder:3b` is the
  recommended manual alternative; the 1.5B model was not promoted because it
  failed the quality gate. Report:
  `docs/kali-stage-16-model-benchmark-2026-12-30.md`.

### Phase 4 — done (2026-12-30)

- Idle re-warm on app re-activation after the keep-alive window
  (`_kilo_prefix_warm_ttl_seconds`, `_on_kilo_app_state_changed`).
- Re-arm on mode change and workspace change (`_on_kilo_mode_changed`,
  `_on_workspace_changed_coding_tasks`) plus a completion check comparing
  model/mode/cwd.
- Status line "Warming local model..." shown while the warm runs and restored
  afterwards (never in the transcript).
- Send during warm still queues and resumes; tests cover mode/cwd re-arm and
  the status line.

### Phase 5 — done (negative finding, 2026-12-30)

- Captured the real Kilo chat request via a loopback proxy: `code` mode sends
  17 tools / 54,479 bytes / **4,098 Ollama prompt tokens**; an agent-scoped
  allowlist (`agent.kali-fast`, 6 tools) sends 16,681 bytes but still
  **3,871 prompt tokens** — only a 5.5% reduction, below the 25% gate.
- Kilo's base system prompt dominates the token count; the tool allowlist only
  shrinks the JSON body. No config written, no setting added. Report:
  `docs/kali-stage-17-token-diet-2026-12-30.md`.

### Phase 6 — done (2026-12-30)

- The streaming indicator already shows the current phase and elapsed time
  (`Waiting for first response.  2m 05s`) and streams per chunk (≤ 40 ms
  batcher); the optimistic placeholder appears on send.
- The background warm status chip now ticks elapsed seconds
  (`Warming local model... 65s`) while the warm runs and is restored on
  completion; a queued send keeps using it until the turn starts.
- Selecting a local model still warms it immediately (`_warm_selected_local_model`)
  and the relay now also re-arms the prefix warm.
- Test: `test_warming_status_counts_elapsed_seconds`; streaming-indicator and
  batching suites remain green.

All phases of this plan are now done.

## 6. Non-goals / guardrails (unchanged)

- Kilo ACP + Kilo native tools + Ollama remain the only runtime.
- No second generation loop, no KALI MCP server, no custom summarizer.
- No silent model switch or downloads during a turn.
- Approval, native-change integrity, rollback and workspace isolation stay as
  they are.
- All tests touched by a phase must pass before the next phase starts.
