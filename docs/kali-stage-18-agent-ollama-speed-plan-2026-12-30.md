# KALI Stage 18 — Kilo Agent + Ollama Speed: Analysis and Implementation Plan

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs (Snapdragon X), 16 GB
RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.
Runtime: KALI → Kilo ACP (JSON-RPC over stdio) → Kilo native tools → Ollama.

Plan only. No application code, config, or model is changed by this document.
It builds on Stages 12–17; those phases are implemented and their measured
numbers are used as the baseline here.

---

## 1. Current state (measured)

| Area | State | Evidence |
|---|---|---|
| ACP start + `initialize` + `session/new` | prewarmed, session reused | cold 5.7–6.2 s, warm ≤ 1 s |
| Send path outside the model | baseline overlap + content config fingerprint | ≤ 1 s on warm path |
| KV prefix cache for Kilo's ~4,098-token prompt | warmed with a disposable ACP turn | new-session TTFT 24.8 s (granite), 11.9 s (qwen3b), 6.2 s (qwen1.5b) at ctx 8192 |
| Cold prefill (no cache) | model-bound | ~180 s (granite), ~117 s (qwen1.5b) |
| Prefill / decode throughput at ctx 8192 | `granite4.1:3b` 27.2 / 18.2; `qwen2.5-coder:3b` 36.3 / 21.7; `qwen2.5-coder:1.5b` 70.1 / 39.5 tok/s | Stage 16 |
| Prompt floor | 4,098 tokens (Kilo-owned); custom agent only 5.5% smaller | Stage 17 |
| Tool output caps | 200 lines / 12,000 bytes | `.kilocode/kilo.json` |
| Active `.kilocode/kilo.json` model | `ollama/qwen2.5-coder:3b`, context 8192, keep_alive 1h | project config |
| Live Ollama runtime (observed today) | `qwen2.5-coder:3b` loaded at **`context_length: 16384`**, `size_vram: 0` | `/api/ps` |

The important live finding: the runtime is **not** running with the tuned
profile. Ollama is an external server (not KALI-managed), so
`MANAGED_OLLAMA_ENV` (`OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_NUM_PARALLEL=1`, …)
is not applied. That doubles KV allocation and makes cache-hit behavior depend
on how Ollama happened to start.

Everything KALI controls on the hot path is already ≤ 1 s. The near-total
remaining cost is model compute per turn:

```
turn = warm-prefix TTFT (6–25 s)
     + decode (output tokens ÷ 18–40 tok/s)
     + per-tool-round re-prefill of new tool output
```

---

## 2. Remaining bottlenecks, ranked

### R1 — Runtime settings drift per launch (highest determinism risk)
KALI only sets `MANAGED_OLLAMA_ENV` when it starts `ollama serve`; when an
external Ollama is already reachable, `start()` leaves it alone. Today the
runner is at 16384 context (2× the 8192 the prompt needs, and 2× the expected
profile). On a 4096 runner, Stage 15 showed the prefix cache gives **no reuse**
(180–199 s TTFT after a warm). So context drift can silently erase the largest
optimization the app has.

### R2 — CPU inference tuning is untouched
No `num_thread` / `num_batch` sweep has been done. On an 8-core ARM64 CPU,
Ollama's defaults are not guaranteed to be the fastest prefill/decode
combination. Prefill is the dominant cost (27–70 tok/s); a 10–25% gain here
is real seconds on every turn.

### R3 — Request-level output and tool-loop budgets are loose
- The model output cap is 2048 tokens; typical edits are far shorter, and
  decode is 18–40 tok/s, so an overlong answer costs 50–110 s.
- Each tool round re-prefills the new tool output (12 KB ≈ 3k tokens).
- There is no per-request `num_predict` pin; behavior depends on Kilo config.

### R4 — Model choice is not settled through the real pipeline
Standalone benchmarks say `qwen2.5-coder:3b` is 33% faster at prefill and 19%
faster at decode than `granite4.1:3b`, and it also scored 4/4 on the Stage 04
quality gate. The real-pipeline warm TTFT is 11.9 s (qwen3b) vs 24.8 s
(granite). Yet the Stage 16 decision kept granite based on the older bridge
mean total. The decision should be re-made on the real Kilo pipeline.

### R5 — Warm state can be lost without an idle TTL
The re-warm triggers cover idle past `keep_alive`, mode change, workspace
change, and model switch. Missing: detection when Ollama evicts the model early
(another client, memory pressure, external restart), when ACP is recycled after
a semantic config change, and after Kilo context compaction.

### R6 — No continuous telemetry on real turns
Only the opt-in bench harness reports `prompt_eval_count` / durations. The app
has no per-turn record of cached vs new tokens, decode rate, or tool rounds, so
regressions are invisible outside benchmarks.

### R7 — Prompt budget can still be trimmed slightly
`.kilocode/rules` adds ~150 tokens; tool output caps can be tightened; the
8192 context leaves headroom that is cheap to keep, but 6144 may be enough for
a 4098-token prompt plus a few tool rounds and would shrink attention cost.

### R8 — Hardware path
This host is CPU-only today (`size_vram: 0`). If the installed Ollama build
can use the Snapdragon X Adreno GPU over Vulkan, that would dwarf every
software lever. Needs a time-boxed spike, not an assumption.

---

## 3. Design principles

1. **Make the runtime deterministic.** Request options (context, output cap,
   keep-alive) should be pinned per inference request, not inferred from the
   server's environment. A local request should behave the same regardless of
   who started Ollama.
2. **Reuse the KV prefix cache.** Any event that changes the prefix must
   re-arm the warm; any eviction must be detected.
3. **Spend fewer tokens.** Fewer input tokens = less prefill; fewer output
   tokens = less decode; tighter tool results = smaller tool-round re-prefills.
4. **Keep the hot path free of blocking work** (already the norm; preserve).
5. **Measure each change** with `scripts/bench_agent_latency.py` and the
   Stage 16 `bench_ollama.py`; adopt a change only if the gate passes.
6. **No silent model switch, no downloads during a turn.** Keep Kilo ACP +
   native tools + Ollama as the only runtime.

---

## 4. Implementation plan

Ordered by expected win ÷ effort. Each phase is independently shippable and
must leave the test suite green.

### Phase 1 — Deterministic request options via a loopback inference gateway (P0)

**Goal:** every Kilo → Ollama request carries the tuned options regardless of
how Ollama was started, and every real turn is measured.

**Steps:**
1. New `src/aura/integrations/ollama_gateway.py` (stdlib only, loopback-only):
   - `ThreadingHTTPServer` bound to `127.0.0.1` on an ephemeral port; forwards
     `/v1/*` to the configured Ollama base URL.
   - For `/v1/chat/completions` requests, inject defaults when absent:
     `options.num_ctx = 8192`, `options.num_predict = 1024`,
     `options.num_thread`, `options.num_batch`, `keep_alive = "1h"`.
   - Pass streaming SSE responses through unbuffered; never alter token content.
   - Parse streamed `usage`/timing (or the final chunk / `/api/chat` fields) and
     keep an in-memory ring of the last N turns: `prompt_tokens`,
     `cached_tokens`, `completion_tokens`, `ttft_ms`, `duration_ms`,
     `tool_rounds`, `model`, `context`.
   - Expose `start()`, `stop()`, `base_url_v1`, `last_turn()`, `history()`.
2. `src/aura/integrations/kilo_config.py`: write the gateway URL
   (`http://127.0.0.1:<port>/v1`) as `provider.ollama.options.baseURL` for the
   managed config; keep the real Ollama URL in settings/runtime. If the gateway
   is unavailable, fall back to the direct URL (cache behavior unchanged).
3. Lifecycle: start the gateway during `_prewarm_kilo_client` (before Kilo
   config sync); stop it on panel shutdown/close. One instance per app.
4. Tests: option injection, streaming passthrough, no double-encoding of SSE,
   telemetry parse, fallback when gateway is down, loopback-only bind.

**Acceptance:** with an external Ollama running at 16384, a live turn through
Kilo reports `prompt_eval_count > 0` and `/api/ps` shows the request pin took
effect (or the telemetry record shows the requested context); no streaming
regression; existing tests pass.

**Expected win:** removes the "runner at 4096 → no cache reuse" failure mode
(180–199 s → 12–25 s TTFT) and enables Phase 2/6.

---

### Phase 2 — CPU inference tuning sweep (P0/P1, measurement first)

**Goal:** find and pin the fastest `num_thread`/`num_batch`/context combination
on this host, using a Kilo-sized prompt.

**Steps:**
1. Extend `scripts/bench_ollama.py`: `--threads`, `--batch`, `--prompt-file`
   (or generate a ~4,098-token prompt), `--repeat` for variance.
2. Sweep on a fresh runner each combination, `num_ctx` 6144 and 8192,
   `num_thread` {4, 6, 8}, `num_batch` {32, 64, 128, 256, 512}, 64 output
   tokens, unique nonce (as today).
3. Record prefill/decode tok/s per cell; pick the best stable pair (variance
   under ±10%).
4. Pin the winner via Phase 1 gateway defaults and add the same values to
   `MANAGED_OLLAMA_ENV` for KALI-managed servers. Add unit tests asserting the
   defaults.
5. If context 6144 is not materially faster than 8192, keep 8192.

**Acceptance:** ≥ 10% higher prefill tok/s than current defaults, or the best
pair is recorded as a negative finding (no change). Values documented in a
Stage 19 report.

---

### Phase 3 — Model decision on the real Kilo pipeline (P1)

**Goal:** choose the default local model on end-to-end evidence, not the old
tool bridge.

**Steps:**
1. Add a pipeline-graded mode to `scripts/benchmark_agent.py` (or a companion
   harness) that runs the Stage 04 graded tasks through the real
   `KiloACPClient` → Kilo → Ollama path, grading returned code against the
   hidden tests.
2. Run `granite4.1:3b`, `qwen2.5-coder:3b`, `qwen2.5-coder:1.5b`:
   record pass rate, warm TTFT, total, tool rounds.
3. Apply the existing rule: promote a model only if it matches the best pass
   rate and is ≥ 1.5× faster end to end. Otherwise keep the default and
   document the recommendation.
4. If promoted, update only the recommendation hint/selection default — never
   switch silently mid-session and never download during a turn.

**Acceptance:** decision table with pass rate + TTFT + total per model. On
current data, expect `qwen2.5-coder:3b` to win on speed at equal quality; the
harness must confirm it before the default changes.

---

### Phase 4 — Warm lifecycle hardening (P1)

**Goal:** keep the warm prefix valid and rebuild it automatically whenever it
may have been lost.

**Steps:**
1. Add a cheap eviction watcher (reuse `OllamaRuntimeManager` `/api/ps` with
   the existing 5 s cache):
   - on app focus and at a 30 s idle interval, check the loaded model name and
     `context_length`; if the model is missing, context is wrong, or
     `expires_at` is within a safety margin, trigger
     `_maybe_start_kilo_prefix_warm()` (guarded, single worker).
   - detect Ollama server restart via a version/PID/health transition and
     re-arm.
2. Re-arm after an ACP recycle (semantic config change) and when Kilo
   compacts/truncates history, since both reset the cached prefix.
3. Through the Phase 1 gateway, run the warm turn with `num_predict = 1` so
   the warm pays prefill only, not a generated answer.
4. Preserve cancellation/exclusivity: never start a warm while a turn runs or
   another warm is active; a queued user send continues to wait and resume.

**Acceptance:** eviction, restart, and mode/workspace/model changes each
re-arm exactly one warm; next real turn hits the cache (TTFT ≤ 25 s in the
bench harness); no duplicate warms; tests cover each trigger.

---

### Phase 5 — Token and output budget tightening (P1/P2, gate per change)

**Goal:** shrink decode and tool-round re-prefill without reducing task
quality.

**Steps (apply one at a time; keep only if grading and latency pass):**
1. Set local model `limit.output` to 1024 in `kilo_config.py` defaults; add a
   concise-answer line to the local prompt/rules if output is still long.
2. Tighten `tool_output` from 200 lines / 12,000 bytes to 150 lines / 9,000
   bytes via `KiloConfig` limits.
3. Compact `.kilocode/rules` to one small file (~150 tokens saved) and verify
   agent behavior unchanged on the graded tasks.
4. Measure context 6144 vs 8192 on the real pipeline; adopt only if tool
   rounds do not overflow.

**Acceptance:** each change either improves the gated benchmark with unchanged
pass rate, or is reverted and recorded.

---

### Phase 6 — Telemetry, diagnostics, and regression gates (P2)

**Goal:** make speed visible and prevent regressions.

**Steps:**
1. Feed the Phase 1 gateway's per-turn record into the Agent diagnostics panel
   and a rolling JSONL log under the app data dir (never into the transcript):
   TTFT, cached vs new prompt tokens, decode tok/s, tool rounds, model,
   observed context.
2. Add a diagnostics "last turn" line ("3.2k prompt (1.4k cached), 42 tok,
   18 tok/s, 2 tool rounds").
3. Extend `scripts/bench_agent_latency.py` with a tighter warm-session budget
   per model and include it in the verification checklist.
4. Unit tests for telemetry formatting and the gateway ring buffer.

**Acceptance:** a live turn shows real timing in diagnostics; bench thresholds
fail on a cold-prefix regression.

---

### Phase 7 — Hardware acceleration spike (P2, time-boxed research)

**Goal:** determine whether the ARM64 host can use the Adreno GPU.

**Steps:**
1. Run Ollama with debug/verbose logging and check the selected backend and
   thread count on load; confirm `size_vram` stays 0.
2. Try supported GPU/Vulkan flags or a newer Ollama build in an isolated test;
   benchmark prefill/decode with `bench_ollama.py`.
3. If an accelerated path works and is stable, expose it via
   `runtime_profile()` as an opt-in; if not, record a negative finding.

**Acceptance:** measured tok/s or a documented negative result. No forced
hardware config is written.

---

### Phase 8 — Perceived speed polish (P2, mostly complete)

**Steps:**
1. Keep the warm status chip with elapsed seconds and the optimistic
   placeholder (already present).
2. When a send is queued behind a warm, state that clearly ("Finishing local
   model warmup…") and keep cancel responsive.
3. Show model-load state after a model switch and the first-turn estimate.
4. Tests for the status transitions.

**Acceptance:** the app never looks idle while inference is active; no
blocking HTTP on the GUI thread.

---

## 5. Verification harness

- `python scripts/bench_ollama.py --model <m> --ctx 8192 --tokens 64`
  for raw prefill/decode (Phase 2 adds `--threads`/`--batch`).
- `python scripts/bench_agent_latency.py --scenarios new_session_after_warm --threshold 25`
  for the real Kilo → Ollama path (warm TTFT gate).
- `python scripts/diagnose_agent.py --model <m> --live --json` for
  handshake and first-event timing.
- Pipeline grading harness (Phase 3) for pass rate.
- `python -m pytest` for touched unit/UI tests after every phase.

Run before/after each phase on the same host load; paste the table into the
stage report.

---

## 6. Expected effect

| Scenario | Now | After plan |
|---|---:|---:|
| Runtime options without KALI-managed server | varies (today 16384 ctx) | pinned per request (8192, output cap, keep-alive) |
| Warm TTFT, `granite4.1:3b` | ~24.8 s | floor set by prefill; improved by Phase 2/4 |
| Warm TTFT, `qwen2.5-coder:3b` | ~11.9 s | ≤ 12 s (or better with tuning) |
| Cold-prefix regression (runner at 4096) | silent 180–199 s | caught and prevented by request pin + watcher |
| Output tail per turn | up to 2048 tokens | 1024 cap, typical short answers |
| Tool-round re-prefill | 12 KB / round | 9 KB / round |
| Regressions / speed visibility | benchmark-only | per-turn diagnostics + gates |
| GPU acceleration | unknown | measured or recorded negative |

The model's compute is the hard floor: on CPU-only, a 4,098-token prompt at
27–70 tok/s prefill dominates every turn. Phases 1, 2, 3, 4 are where real
seconds can still be won; Phases 5–8 protect those wins and remove unknowns.

---

## 7. Risks and rollback

- **Gateway adds a hop:** loopback-only, streaming pass-through; fall back to
  the direct Ollama URL if it fails to start or a request errors before
  streaming begins. Unit tests cover SSE passthrough.
- **Option injection could break tool calls:** only inject options Kilo does
  not set; verify a tool call round-trip after Phase 1; revert defaults to
  prior values if a regression appears.
- **Warm watcher churn:** use the existing single-worker guard and 30 s idle
  interval; never warm while a turn is running.
- **Budget tightening:** each change is separate and revertible; keep only
  when the graded tasks pass.

---

## 8. Guardrails (unchanged)

- Kilo ACP + Kilo native tools + Ollama remain the only runtime.
- No second generation loop, no KALI MCP server, no custom summarizer.
- No silent model switch or downloads during a turn.
- Approval, native-change integrity, rollback, and workspace isolation stay as
  they are.
- No code or config changes from this plan without a passing test gate.

---

## 9. Implementation status

### Phase 1 — done (2026-12-30)

- `src/aura/integrations/ollama_gateway.py`: loopback proxy for `/v1/*`,
  re-pins runner context via `/api/ps` + `/api/generate`, injects streaming
  usage, records per-turn TTFT/token telemetry.
- Kilo config sync writes the gateway URL; shutdown stops the gateway.
- Tests: `tests/unit/test_ollama_gateway.py`.

### Phase 2 — done (negative result, 2026-12-30)

- `scripts/bench_ollama.py` gained `--threads`, `--batch`, `--prompt-file`,
  `--repeat`.
- Sweep: `num_batch=512` (62.9 tok/s) is the best cell but matches the Ollama
  default within noise; `num_thread=8` stalls on this host (default 4 is
  correct). No runtime change made. Report:
  `docs/kali-stage-19-cpu-tuning-2026-12-30.md`.

### Phase 3 — attempted (2026-12-30, blocked on native tool calls)

- Added `scripts/bench_agent_grade.py` (opt-in): four Stage 04 tasks
  (`fix_dedupe`, `parse_semver`, `is_balanced`, `fix_binary_search`) run
  through the real `KiloACPClient` → Kilo → Ollama path in a throwaway
  workspace, auto-approving write/edit permissions there and grading the
  result in a subprocess.
- Live attempt on `fix_dedupe`:
  - `qwen2.5-coder:1.5b`: `tools=0`, FAIL — replied with a fenced JSON block
    asking for the `read` tool instead of a native tool call.
  - `granite4.1:3b`: `tools=0`, FAIL — replied with clarifying prose.
- Neither model emitted a Kilo native tool call in this bare-workspace ACP
  session, so the harness could not grade the pipeline-quality question.
  No default change; the model decision stays as Stage 16 (granite default).
- Follow-up check: the harness session is already in `code` mode
  (`extract_session_options` reports `current_mode: code`; `set_mode('code')`
  succeeds), so the missing tool calls are model behaviour, not a mode
  problem. Prompts were updated to explicitly ask the model to read/edit the
  file with its tools; a re-run then hit a host-load ACP `initialize` timeout,
  so it remains unverified.
- `qwen2.5-coder:3b` also failed `fix_dedupe` (`tools=0`): it emitted raw
  JSON tool-call text (`{"name": "read", ...}` / `{"name": "edit", ...}`)
  as the assistant message instead of native tool calls.
- Next step: treat this as a tool-calling integration gap to investigate
  (why Kilo/Ollama does not turn these local models' JSON tool-call output
  into native tool calls), not as a model-quality verdict. Re-run
  `scripts/bench_agent_grade.py` when the host is idle and check the
  captured request's `tools` list before blaming the model.

### Phase 7 — hardware acceleration spike (negative, 2026-12-30)

- Host GPU: Qualcomm Adreno X1-45 (integrated, Windows 11 ARM64).
- `ollama ps` reports `PROCESSOR: 100% CPU` and `/api/ps` shows `size_vram: 0` for
  every loaded model; Ollama 0.40.21 exposes no Vulkan/GPU toggle for this
  platform (`ollama serve --help` lists only CUDA/ROCm-style GPU env vars).
- Upstream status: llama.cpp Vulkan does not work on Snapdragon X Windows on
  ARM, and Ollama has no Adreno GPU/NPU backend (llama.cpp issue #8455,
  r/ollama).
- Conclusion: CPU-only is the hard floor on this host; no configuration is
  written. A future Ollama build with Adreno support would be required before
  this becomes a lever.


### Phase 3 — done (partial evidence, 2026-12-30)

- Pipeline file-edit grading is blocked on local models not emitting structured
  tool calls through Kilo ACP (they return tool-call JSON in text, `DONE`, or
  nothing). Harness improvements: per-model workspace, fresh client per task,
  `--mode`, text-answer fallback.
- Decision uses Stage 16 quality (4/4 for qwen2.5-coder:3b and granite4.1:3b;
  1.5b 3/4) plus Stage 15/16 pipeline warm TTFT (qwen3b 11.9 s, granite 24.8 s,
  1.5b 6.2 s): **qwen2.5-coder:3b** was the fastest 4/4 model on those text-only metrics,
  but the native tool-call gate (`docs/kali-stage-20-model-tool-calling-2026-12-30.md`)
  shows only `granite4.1:3b` drives Kilo's tools. The CPU-only default order
  now ranks `granite4.1:3b` first.
- Report: `docs/kali-stage-20-model-decision-2026-12-30.md`.
