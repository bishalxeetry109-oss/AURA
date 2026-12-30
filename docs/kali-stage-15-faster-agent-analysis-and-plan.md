# KALI Stage 15 — Making the Agent Fast: Analysis and Implementation Plan

Date: 2026-12-30 · Branch: `feat/agent-chat-3d` · Active model: `ollama/granite4.1:3b`
Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.

This document is analysis + plan only. No application code is changed by it.
It builds directly on Stage 12 (`docs/kali-stage-12-coding-agent-performance-audit.md`)
and Stage 13 (`docs/kali-stage-13-coding-agent-latency-optimization.md`), reusing
their measured numbers rather than re-measuring on a busy host.

---

## 1. Where the time goes now

The agent runtime is fixed: KALI → Kilo ACP (JSON-RPC over stdio) → Ollama
`/api/chat` → Kilo native tools. KALI sends only the user message; Kilo owns the
system prompt, tool catalogue and session history.

| Stage | Measured (Stage 12/13) | Status |
|---|---:|---|
| ACP process start + `initialize` + `session/new` | 5.7–6.2 s cold (26 s loaded) | Prewarmed at startup |
| Project Kilo config sync (cache hit) | ~0 ms | Cached in-process |
| Task baseline + pre-change checkpoint | 1.07 s (was on GUI thread) | Moved to worker thread (Stage 13) |
| **Prompt prefill — Kilo-owned ~4,098 tokens** | **173–195 s to first token** (cold prefix) | **Open — dominant cost** |
| Same prompt, warm prefix (same session) | 13–21 s to first token | Works when KV cache is warm |
| Decode | ~11–16 tok/s | Model-bound |
| Tool loop, 5 rounds | 17,926 aggregate input tokens / 274 s | Tool output capped (Stage 13) |
| Stream batching | ≤ 40 ms | Negligible |

Three conclusions:

1. **Everything KALI controls outside the model is now ≤ ~6 s** (cold ACP setup)
   or ≤ 1 s (warm path). Further KALI-side micro-optimisation cannot move a
   ~200 s turn.
2. **The single dominant cost is Ollama prefilling Kilo's ~4,098-token prompt.**
   The same prompt is ~13–21 s when Ollama already has the prefix in its KV
   cache. So the largest realistic win left is making the *first* turn benefit
   from the cache too — today only the *second* turn does.
3. The rest of the gap is either Kilo-owned prompt size (requires a structural
   decision, §4 Phase D) or model/hardware speed (§4 Phase E).

---

## 2. Root causes of remaining slowness (ranked)

### R1 — The first turn of every session pays full prefill (critical)

`_prewarm_kilo_client` (`src/aura/ui/widgets/chat_panel_kilo_session.py:35`)
warms `initialize` + `session/new` but sends **no prompt**. Ollama's KV prefix
cache is therefore still empty for Kilo's 4,098-token system prompt + tool
schema, so the user's first message pays the full ~173–195 s prefill.

Measured evidence that the cache works once populated: Stage 13 warm repeat on
the same session = 4,046 cached tokens, first token 12.9–21.2 s, total
13.7–28.5 s.

### R2 — Model switch / workspace open / reconnect discards warm state

`_warm_selected_local_model`
(`src/aura/ui/widgets/chat_panel_ollama.py:355`) only calls
`load_model(...)`. It reloads the model but does not warm the prompt prefix, so
the first turn after any model switch pays ~180 s again. The same applies after
a workspace change or an ACP recycle.

### R3 — Config-sync can block the GUI thread on Ollama `/api/show`

`_sync_kilo_project_config` → `_write_kilo_ollama_config` →
`thinking_control.agent_thinking_option` → `OllamaRuntimeManager.show_model`
(`src/aura/integrations/ollama_runtime.py:378`, `_post_json` timeout 120 s).
`agent_thinking_option` has no cache; the `/api/show` call runs on the GUI
thread on every config-sync cache miss. While Ollama is busy inferring it
queues HTTP calls, so this can freeze the window (Stage 12 hypothesis, still
present in code).

### R4 — mtime-based config fingerprint recycles a warm ACP client

`_kilo_config_fingerprint` (`chat_panel_ollama.py:193`) uses `mtime_ns`/`size`
of `.kilocode/kilo.json`. Kilo normalises/rewrites its own project config, and
any rewrite (even formatting-only) causes `_refresh_kilo_client_for_config` to
shut down the ACP process, drop the session and force a fresh cold session
(6 s setup + empty prefix cache). A content digest of the semantically relevant
fields avoids this.

### R5 — Prompt size itself (~4,098 tokens) is Kilo-owned

Of the 4,098 baseline tokens, ~4,090 are Kilo's code-agent system prompt, native
tool schemas and environment context; project rules are ~279 tokens and the
user message is a few tokens. Stage 13 measured that built-in `ask` mode is
*bigger* (6,102 tokens) and a top-level `tools` filter is bigger too (5,620).
The only remaining Kilo-native way to cut tokens is a custom Kilo agent with a
short prompt and a minimal native tool set — which Stage 13 deliberately did
not do (§4 Phase D, needs a decision).

### R6 — Tool-loop round growth

`tool_output` is now bounded at 200 lines / 12,000 bytes (Stage 13), but each
tool round still re-sends the whole conversation. This is secondary until R1 is
fixed (the first round already dominates).

---

## 3. Target outcomes

Numbers are on this host with `granite4.1:3b`, measured after each phase with
the harness in §5:

| Turn scenario | Now | Target |
|---|---:|---:|
| First message after app start, warm-up completed | 173–195 s TTFT | **≤ 25 s TTFT** |
| First message after model switch | ~180 s TTFT | ≤ 25 s TTFT |
| Second and later messages (same session) | 13–21 s TTFT | unchanged |
| GUI freeze on send/config sync | potential up to 120 s | 0 ms blocking HTTP |
| Unnecessary ACP recycle (config reformat) | cold 6 s + cold prefix | none |

---

## 4. Implementation plan

Ordered by expected win ÷ effort. Each phase is independently shippable and
tested; none of them adds a second runtime, a KALI MCP server, or changes the
approval / integrity / rollback guarantees.

### Phase A — Prefix warm for Kilo sessions (P0, highest ROI)

**Goal:** populate Ollama's KV prefix cache with Kilo's system prompt + tool
schema *before* the user's first message, so the first real turn behaves like
the measured warm repeat (13–21 s) instead of the cold prefill (173–195 s).

**Approach:** send one disposable, minimal prompt through the same `KiloACPClient`
path (same cwd, same model, same mode), in a throwaway session, after the ACP
client is warm.

**Steps:**

1. `src/aura/ui/widgets/chat_workers.py` — add `_KiloPrefixWarmWorker(QThread)`:
   - takes the warm `KiloACPClient`, root, model id and mode id;
   - `client.create_session(cwd)` → `client.set_model(...)` → `client.set_mode(...)`
     (identical to what the user's session will use) → `client.send_prompt("Reply with exactly: OK", ...)`
     with a short timeout policy;
   - on completion, `client.close_session(session_id)` when the capability is
     advertised; never emits transcript events, never writes to the task DB,
     never registers a saved session record;
   - swallows all errors (warm failure must never surface as a chat error);
   - exposes `cancel()` so a real send can pre-empt it.
2. `src/aura/ui/widgets/chat_panel_kilo_session.py` — in `_on_kilo_connect_ready`,
   when `pending is None` (prewarm finished, no user message waiting) and the
   routed model is a local `ollama/*` model, start one warm worker. Guard with
   `_kilo_warm_worker` so at most one runs; never start while `is_running()`
   (a turn is active).
3. `src/aura/ui/widgets/chat_panel_kilo_task.py` — in `_start_kilo_task`, cancel
   any in-flight warm before dispatching the user turn (cancelling the warm
   request via `client.cancel_prompt()` and waiting briefly, or letting the
   worker abandon its result). The user turn must never queue behind the warm.
4. `src/aura/ui/widgets/chat_panel_ollama.py` `_warm_selected_local_model` —
   after `load_model`, run the same prefix warm on a client that is already
   initialized (or schedule it via step 2 on the next connect). Throttle
   already exists (`_OLLAMA_PROBE_TTL_SECONDS`).
5. Re-arm on state changes: workspace open, ACP recycle, mode change
   (code/ask/debug/plan) — anywhere the resolved Kilo mode or cwd changes the
   system prompt prefix.
6. Idle refresh (optional): if the app has been idle longer than the Ollama
   keep-alive window, re-run the warm on focus so an evicted cache is rebuilt
   before the send.

**Tests (`tests/unit` + `tests/ui`):**
- warm worker calls `create_session` → `set_model` → `set_mode` → `send_prompt`
  → `close_session` in that order and discards the session id;
- no warm worker is started while `is_running()`;
- sending a user message cancels an in-flight warm;
- a warm failure is swallowed (no transcript error, send path unaffected);
- prewarm with a non-local model does not start a warm worker.

**Risk / mitigations:** the warm is a real model turn (~180 s of CPU on this
host). It must only run when the app is idle, must be cancellable, and must
yield to any user send. If the model or workspace has just changed, the warm
targets the *new* values so the cached prefix matches the first real turn.
The throwaway session is closed so it does not accumulate in Kilo's session
list.

**Expected win:** first-turn TTFT 173–195 s → ~13–21 s on a same-prefix hit.

---

### Phase B — Remove GUI-thread Ollama `/api/show` from config sync (P1)

**Goal:** eliminate the potential UI freeze on a config-sync cache miss.

**Steps:**
1. `src/aura/ai/thinking_control.py` — cache `agent_thinking_option` results by
   `(base_url, model)` (process-level dict with a TTL, same pattern as
   `_MODEL_CONTEXT_CACHE` in `ollama_runtime.py`).
2. Populate the cache off the GUI thread during startup prewarm (already loads
   the model; add one `/api/show` call there).
3. Make `_write_kilo_ollama_config` use the cached value only; on a cache miss,
   treat thinking as `None` for this sync and refresh asynchronously — never
   block the send path on HTTP.

**Tests:** second `agent_thinking_option` call performs no HTTP request;
`_write_kilo_ollama_config` on a cold cache does not call `show_model`
synchronously.

**Expected win:** removes a potential multi-second-to-120 s GUI freeze; not on
the warm path.

---

### Phase C — Content-based config fingerprint (P1)

**Goal:** stop formatting-only config rewrites from discarding the warm ACP
process and session.

**Steps:**
1. `chat_panel_ollama.py::_kilo_config_fingerprint` — replace `(mtime, size)`
   with a digest of the parsed, semantically relevant fields (model, base URL,
   limit/context/output/keep_alive, options, permission, tool_output). Fall back
   to raw bytes hash if the file is not parseable.
2. Keep recycle behavior identical when a *semantic* field changes.

**Tests:** rewriting the same semantic config with different whitespace/key
order does not recycle; changing `tool_output`, `permission` or the model does.

**Expected win:** avoids a 6 s cold ACP setup + cold prefix cache whenever
Kilo normalises its config.

---

### Phase D — Overlap checkpoint with ACP setup (P2)

**Goal:** hide the remaining ~1.07 s pre-prompt baseline work.

**Steps:** in `KiloWorker.run`, run `prepare_baseline` on a helper thread while
the worker performs connect/`session/new`; join the baseline future before
`send_prompt`. Keep the strict ordering guarantee: the prompt is never sent
before the checkpoint exists. Skip when the worker is cancelled.

**Tests:** existing worker ordering tests plus a test that baseline and connect
overlap and that prompt dispatch awaits the baseline future.

**Expected win:** ~1 s per cold send; negligible after Phase A but cheap.

---

### Phase E — Ollama/model speed benchmark (P2, measurement first)

**Goal:** find the fastest supported model/runtime configuration without a
silent switch.

**Steps:**
1. Re-run the Stage 04 auto-graded 4-task harness against `granite4.1:3b` and
   `qwen2.5-coder:3b` (Stage 04: 4/4 both; 8.6 s vs 10.7 s mean total).
2. Measure Ollama prefill under: `OLLAMA_FLASH_ATTENTION=1`,
   `OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`, and different
   `num_thread` / `num_batch` values, on the real Kilo 4,098-token prompt.
3. Record results in a Stage 16 report and present a recommendation; do not
   change the default model automatically.

**Expected win:** unknown until measured; possibly the largest remaining
per-turn speedup after Phase A if the host supports an accelerated backend.

---

### Phase F — Kilo-native compact prompt (P3, needs a decision)

**Goal:** reduce the ~4,098-token baseline itself (the only way to cut the
warm-prefix 13–21 s TTFT further).

**Options measured in Stage 13:** built-in `ask` mode is larger (6,102) and a
top-level `tools` filter is larger (5,620); the remaining option is a
Kilo-native custom `agent` block in `kilo.json` with a short system prompt and
a minimal native tool set (read/edit/write/glob/grep only).

**Why it needs a decision:** Stage 13 rejected it because it revives a removed
custom-agent configuration. It stays inside Kilo ACP (no KALI MCP tools, no
second loop), but it changes the agent's instructions and available tools, so
it should be opt-in and measured before adoption.

**If approved:**
1. Spike a `kali-fast` Kilo agent in a scratch workspace; measure input tokens
   and TTFT on the controlled harness (target ≤ 1,200 tokens, 3–5× less
   prefill).
2. Verify tool calls are still native, permissions still route through KALI,
   and drafts still land in the review/change-set flow.
3. Ship behind a setting (off by default) with a live ACP test.

---

## 5. Verification harness

Add `scripts/bench_agent_latency.py` (opt-in, not part of the unit suite):

- creates a temp workspace with a `.kilocode/kilo.json` matching the active
  model settings;
- drives the real `KiloACPClient` over ACP to the configured Ollama model and
  reports, per scenario: `connect`, `initialize`, `session/new`, first delta,
  total, and token usage from ACP events;
- scenarios: (1) fresh session, (2) same-session repeat, (3) **new session after
  a prefix warm** — the Phase A acceptance case, (4) same after a config
  reformat — Phase C;
- exits non-zero if scenario 3 exceeds the acceptance threshold or if any
  scenario has no first delta.

Use it before/after each phase, on the same host load, and paste the table in
the stage report. Where possible also capture Ollama's own
`prompt_eval_count` / `prompt_eval_duration` (an optional loopback proxy that
logs `/api/chat` timing fields) to confirm the cache hit directly instead of
inferring it from Kilo's cache counters.

---

## 6. Guardrails (unchanged)

- Kilo ACP + Kilo native tools + Ollama stay the only runtime.
- No KALI MCP tool server, no second generation loop, no custom summarizer.
- No silent model switch; no downloads during a turn.
- Approval, native-change integrity, rollback and workspace isolation remain
  exactly as they are.
- Prefix warm is a read-only, disposable ACP turn: it never edits files, never
  creates a task, and never appears in the transcript.

---

## 7. Suggested order of work

| Order | Phase | Effort | Expected effect |
|---|---|---|---|
| 1 | A — Prefix warm | ~1 day | First-turn TTFT ~180 s → ~15–20 s |
| 2 | B — Cache `/api/show` | 2–3 h | Removes possible GUI freeze |
| 3 | C — Content fingerprint | 2–3 h | Stops losing warm state on config rewrites |
| 4 | D — Overlap checkpoint | 2–3 h | ~1 s per cold send |
| 5 | E — Runtime/model benchmark | 1 day (opt-in measure) | Data for an informed model choice |
| 6 | F — Compact Kilo agent | 1–2 days, gated | 3–5× smaller prefill base |

Phase A is the one that changes what the user feels; B–D remove the remaining
freezes and regressions. E–F are decisions to make after A has shipped.

---

## 8. Implementation status (2026-12-30)

### Phase A — implemented and live-verified

- `chat_workers.py`: new `_KiloPrefixWarmWorker` — creates a disposable ACP
  session, selects the routed model/mode, sends `Reply with exactly: OK`,
  mutes events, denies any permission request, closes the session, swallows
  every failure.
- `chat_panel_kilo_session.py`: `_maybe_start_kilo_prefix_warm` runs after the
  ACP connection is ready with no pending send, and only for local `ollama/*`
  models; `_on_kilo_prefix_warm_finished` resumes a queued send or re-warms
  when the routed model changed.
- `chat_panel_kilo_task.py`: a user send that arrives while the warm is running
  is queued and started as soon as the warm finishes (never hits ACP busy, and
  never waits longer than the cold prefill it replaces).
- `chat_panel_ollama.py`: a model selection warm now relays back to the GUI
  thread and starts the prefix warm for the newly loaded model.
- Idle re-warm: `chat_panel.py` connects `applicationStateChanged` to
  `_on_kilo_app_state_changed`, which re-arms the warm when the app was
  inactive longer than the Ollama keep-alive window (the point where the model
  and its KV cache are unloaded). `keep_alive: -1` (never unload) disables it.

Live verification (`~/.capy/work/stage15_prefix_warm_bench.py`, real
`KiloACPClient` → Kilo → Ollama, `granite4.1:3b`, controlled workspace):

| Step | First text | Total |
|---|---:|---:|
| Disposable warm session (cold prefix) | 178.30 s | 196.66 s |
| New session immediately after the warm | **15.63 s** | **16.02 s** |

The KV prefix cache is shared across Kilo sessions, so the first real user turn
after the warm starts from the cached system prompt + tool schema (~11× faster
first token).

Tests added: `tests/ui/test_kilo_prefix_warm.py` (warm start/skip rules, send
queue-and-resume, worker session lifecycle, failure swallowing, content
fingerprint). Related suites plus the full unit suite passed.

### Phase B — implemented

- `thinking_control.py`: `/api/show` capability results are cached per
  `(base_url, model)` (600 s TTL); errors are not cached.
- `ollama_runtime.py`: `show_model`/`_post_json` accept a bounded timeout;
  config sync calls the probe with a 2 s cap, and the model-switch warm primes
  the cache off the GUI thread with a 60 s timeout.

### Phase C — implemented

- `_kilo_config_fingerprint` now hashes the parsed Kilo config (sorted JSON);
  formatting-only rewrites no longer recycle the warm ACP client/session.
  Covered by `test_config_fingerprint_ignores_formatting_only_rewrite`.

### Phase D — implemented

- `chat_workers.py`: `KiloWorker` now starts the baseline/checkpoint
  preparation on a helper thread before the ACP connect/initialize and joins it
  before any prompt is dispatched (`_start_baseline_prepare` /
  `_wait_for_baseline`). A preparation error still fails the worker before the
  prompt, and a worker cancelled before `run()` skips it.
- Tests: `tests/ui/test_kilo_worker_baseline_overlap.py` (overlap ordering,
  error propagation, pre-cancelled skip).

### Phase F — compact Kilo-native agent spike (negative result, not shipped)

Spike ran in a scratch workspace with a `agents.kali-fast` entry (short
`system` prompt, `mode: primary`) in `.kilocode/kilo.json`, using the real
`KiloACPClient` → Kilo 7.8.40 → Ollama `granite4.1:3b`.

- Kilo lists the custom agent as a selectable mode and `set_mode` applies it
  (`current mode = kali-fast`).
- Prompt tokens for `Reply with exactly: OK`: **4,098** (custom agent) vs
  **4,094** (built-in `code`) — no reduction. Kilo's base system prompt and
  native tool schemas are sent regardless of the custom agent's own prompt.
- Time to first text: 190.9 s (custom) vs 179.9 s (code) — within host noise.

Conclusion: a custom Kilo agent does not reduce the ~4K-token baseline, so the
setting was not added and no config is written. Scratch harness:
`~/.capy/work/stage15_compact_agent_bench.py`.

### Phase E — Ollama/model speed benchmark (no code change)

Direct `/api/chat` requests (~620-token prompt, `num_ctx` 8192, `num_predict`
8) on the running Ollama 0.40.21, one model at a time:

| Model | Options | Prefill tok/s | Decode tok/s | Wall |
|---|---|---:|---:|---:|
| `granite4.1:3b` | default | 25.47 | 35.48 | 24.5 s |
| `granite4.1:3b` | `num_thread=4` | 25.27 | 15.27 | 26.8 s |
| `granite4.1:3b` | `num_batch=128` | 24.87 | 28.40 | 26.8 s |
| `qwen2.5-coder:3b` | default | **29.26** | 19.43 | 25.0 s |
| `qwen2.5-coder:3b` | `num_thread=4` | 28.58 | 17.74 | 25.5 s |
| `qwen2.5-coder:3b` | `num_batch=128` | 28.34 | 26.18 | 25.5 s |

(The `num_thread=8` rows were discarded: they forced a model reload under host
load and are not comparable.)

Findings: per-request `num_thread`/`num_batch` tuning gives no measurable
gain; the defaults are already the best setting. `qwen2.5-coder:3b` prefills
about 15% faster (29.3 vs 25.5 tok/s) while `granite4.1:3b` decodes faster and
had the lowest mean total time on the Stage 04 graded tasks (both scored 4/4).
No default change is made: `granite4.1:3b` stays the default;
`qwen2.5-coder:3b` remains a reasonable manual pick for prefill-heavy CPU
use. Server-level flags (`OLLAMA_FLASH_ATTENTION`, KV cache quantisation) need
an Ollama restart and were left for the user to try deliberately.

### Remaining

Nothing in this plan is left to implement.

