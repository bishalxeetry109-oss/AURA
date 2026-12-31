# Kilo agent + Ollama response speed — analysis and implementation plan

_Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs (Snapdragon X), 16 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40_
_Runtime path: KALI UI → Kilo ACP (JSON-RPC over stdio) → Kilo native tools → loopback inference gateway → Ollama._
_Active settings: `qwen2.5-coder:3b`, context 8192, output 2048, keep-alive 1h._

This report consolidates the Stage 12–19 measurements and audits the code as it stands
today. It records what is already fast, what still costs seconds, and the remaining
implementation plan with measurable acceptance gates.

**Status (2026-12-30): all phases A–F are complete.** A (warm lifecycle), B (output
budget), C (tool-output caps + round telemetry), D (harness unblocked, matrix run —
granite4.1:3b 2/4 and is the active model), E (telemetry closure + regression gate),
F (hardware path — negative: CPU-only Ollama build). Changes are in the working tree,
uncommitted.

---

## 1. Verdict

There is no large non-model cost left on the hot path. Cold ACP setup is prewarmed,
the KV prefix cache is warmed with a disposable session, the loopback gateway pins the
runner context per request, and config sync/caching is off the critical path. On a warm
session everything outside the model is **≤ 1 s**.

The remaining cost is model compute per turn, on a fixed ~4.1k-token Kilo prompt:

```
turn = warm-prefix TTFT (6–25 s, model-dependent)
     + decode            (output_tokens ÷ 18–40 tok/s)
     + tool rounds       (each round re-prefills the new tool output, then decodes)
```

Everything in the plan below either (a) keeps the KV prefix cache valid, (b) spends
fewer prompt/completion tokens, or (c) chooses the fastest model that still passes the
quality gate — plus closing the harness/telemetry blind spots so regressions are visible.

---

## 2. Measured latency budget

### 2.1 Model throughput (ctx 8192, `scripts/bench_ollama.py`)

| Model | Prefill tok/s | Decode tok/s | Warm new-session TTFT | Stage 04 quality |
|---|---:|---:|---:|---:|
| `granite4.1:3b` | 27.2 | 18.2 | 24.8 s | 4/4 |
| `qwen2.5-coder:3b` | 36.3 | 21.7 | 11.9 s | 4/4 |
| `qwen2.5-coder:1.5b` | 70.1 | 39.5 | 6.2 s | 3/4 |

### 2.2 Other measured costs

| Item | Measured | Notes |
|---|---:|---|
| Kilo prompt floor | **4,098 tokens** | Kilo-owned system prompt + 17 tool schemas (Stage 17) |
| Custom Kilo agent tool allowlist (6 tools) | 3,871 tokens (−5.5%) | Below 25% gate → not shipped |
| Cold prefill (no cache), granite | ~150–180 s | 4,098 ÷ 27.2 tok/s + load |
| Prefix warm lost (runner at 4096) | 180–199 s TTFT | Prompt truncated → no KV reuse (Stage 18 Phase 2) |
| ACP `initialize` + `session/new`, cold | 5.7–6.2 s | Prewarmed and reused; warm path ≤ 1 s |
| CPU thread/batch tuning | default 4 threads / 512 batch is already optimal | `num_thread=8` stalls > 600 s |
| Output budget | 2048 tokens | Worst-case tail 94–112 s decode on 3B models |
| Tool output cap | 200 lines / 12,000 bytes (≈3k tokens) | Each new tool round can re-prefill up to ~83 s (qwen3b) |

---

## 3. Slow features, ranked

### S1 — Model compute on CPU-only hardware (fundamental)
No VRAM path (`size_vram: 0`); Snapdragon X runs prefill/decode on 4 physical cores.
This is the hard floor: a 4.1k-token prompt takes 58–150 s cold and 6–25 s warm
depending on the model.

### S2 — KV prefix-cache invalidation (biggest recoverable cost)
The cache makes a turn 6–25 s instead of 150–199 s, but several events silently drop it:
- **Runner context drift** — an externally started Ollama running at 4096 truncates the
  prompt and yields zero reuse. Now mitigated by the Phase 1 gateway pinning
  `num_ctx=8192` via `/api/ps` + `/api/generate` (checked at most every 15 s).
- **Model eviction** — another client or memory pressure unloads the model. The working
  tree adds a 30 s idle watcher (`_ensure_kilo_eviction_watch`), verified passing tests.
- **Kilo context compaction / session truncation** — resets the cached prefix. No
  re-arm exists in the code today (`grep` shows no compaction hook).
- **Pre-send gap** — the watcher polls every 30 s; a send in the window between an
  eviction and the next tick still pays the cold path.

### S3 — Output length (decode tail)
`limit.output = 2048` in `.kilocode/kilo.json` and `ollama_output_tokens = 2048` in app
config. Decode is 18–40 tok/s, so a long answer can add 50–110 s. Typical edits are far
shorter, so the cap mainly protects worst-case turns; there is no distribution yet.

### S4 — Tool-round re-prefill
Each round appends tool output to the conversation and re-prefills it. At 12 KB
(≈3k tokens) per tool result that is up to ~83 s on `qwen2.5-coder:3b` per round, and
Kilo is allowed multiple rounds. Caps are 200 lines / 12,000 bytes.

### S5 — Prompt floor (~4,098 tokens)
Kilo's own system prompt dominates; the tool allowlist spike proved this is not
reducible with agent-scoped `tools` (5.5% only). Any further reduction must be
Kilo-native and is not known today.

### S6 — Pipeline quality decision is still unproven
Stage 18 Phase 3's bare-workspace harness did not produce Kilo native tool calls with
`qwen2.5-coder:1.5b` or `granite4.1:3b` (both replied in prose/fenced JSON), so the
model decision still rests on standalone benchmarks rather than the real pipeline.
The faster `qwen2.5-coder:3b` is currently selected in `.kilocode/kilo.json`, while the
Stage 16 decision doc kept granite as default — this inconsistency should be resolved by
the fixed harness.

### S7 — Telemetry is new and partly unverified in live use
The working tree adds per-turn gateway records (`agent_turns.jsonl`, last-turn status
tooltip). There is no per-tool-round breakdown yet, and no regression gate wired to the
recorded numbers.

---

## 4. Remaining implementation plan

Ordered by expected win ÷ effort. Each phase is independently shippable and must leave
the suite green. Phases 1–6 of the prior plan are done (see
`docs/kilo-ollama-speed-plan-2026-12-30.md` §5a); this covers what remains.

### Phase A — Finish the warm-lifecycle hardening (P0, ~1–2 h) — done

Model-eviction watcher (30 s), turn telemetry log, and last-turn tooltip were already in
the working tree (verified: 7 unit + 15 UI tests). Completed 2026-12-30:

- **Compaction re-arm.** `UsageUpdate` now feeds `_note_kilo_context_usage`; when the
  reported context drops to ≤60% of a ≥3,000-token previous reading (Kilo compressed the
  history), `_kilo_rearm_warm_after_turn` is set and `_cleanup_kilo_worker` re-arms the
  prefix warm once the turn (and any queued next task) ends.
- **Pre-send freshness check.** `_start_kilo_task` asks `_needs_kilo_send_probe` whether
  the local model was confirmed resident within the last 10 s. If not, it parks the send
  (`_park_kilo_send_for_probe`), runs the existing off-thread `/api/ps` probe with a
  2.5 s safety timeout, and either resumes the send immediately (model loaded) or starts
  the prefix warm and resumes the send when the warm finishes. A warm completion itself
  marks the model fresh. Non-Ollama models, unconnected clients, and the pytest guard
  skip the probe.
- Files: `chat_panel_kilo_session.py`, `chat_panel_kilo_task.py`, `chat_panel.py`,
  `chat_panel_kilo_completion.py`.
- Tests: 4 new UI tests in `tests/ui/test_kilo_prefix_warm.py` (probe resumes on loaded,
  probe warms then resumes when gone, compaction drop re-arms after turn, small usage
  swing does not). `test_kilo_prefix_warm.py` → 19 passed; related UI suites (57 tests)
  and the full unit suite passed; ruff clean.

Acceptance: after idle > keep-alive, after eviction, and after a compaction-like context
drop, the next real turn hits the warm prefix (harness TTFT ≤ 25 s); no duplicate warms;
tests for each trigger. (Live harness re-run remains opt-in on a loaded host.)

### Phase B — Output-length budget, measurement-gated (P1, ~2–3 h) — done

- Evidence: no live `agent-turns.jsonl` existed yet (telemetry was added in Phase A), so
  the recorded gateway/harness runs were used: 8 captured completions of **59–126
  tokens** (`stage16_latency_*.json`), far below the cap. A captured real Kilo request
  (`kilo_capture.jsonl`) confirms Kilo forwards `limit.output` as `max_tokens: 2048`.
- Change: `limit.output` 2048 → **1024** in `.kilocode/kilo.json` and
  `ollama_output_tokens` 2048 → **1024** in the user config
  (`config.json`, backup `config.json.bak-output-20261230`). Typical turns are unaffected;
  the worst-case decode tail halves (qwen3b: 2048 tok ≈ 94 s → 1024 tok ≈ 47 s).
- No extra concise-answer rule was added (observed outputs are already short).
- Tests: Kilo config suite passed (`tests/unit/test_kilo_config.py` + config-related
  selection, 13 tests); the project/app configs now agree on `limit.output = 1024`.

### Phase C — Tool-output caps and round cost (P1, ~2–3 h) — done

- **Round telemetry:** `OllamaInferenceGateway` now records `round` (1 = user prompt,
  incrementing per follow-up request in the same turn) and `tool_result_tokens_est`
  (characters of `role: "tool"` messages ÷ 4) on every turn record. The turn summary
  line shows `N rounds` and `X.Xk tool`. Tests: `test_gateway_counts_tool_rounds_and_
  tool_result_tokens`, `test_format_turn_summary_includes_rounds_and_tool_tokens`.
- **Caps lowered:** `tool_output` 200 lines / 12,000 bytes → **120 lines / 8,000 bytes**
  in `kilo_config.py::ensure_tool_output_limits` defaults and `.kilocode/kilo.json`
  (≈3k → ≈2k tokens max per tool result, cutting each tool-round re-prefill by a third).
  `tests/unit/test_kilo_config.py` updated; the settings sync preserves tighter
  user values.
- **Measurement note:** no live turns existed at the time of the change; the new fields
  will quantify rounds/tool tokens on the next real sessions. The graded harness remains
  blocked on native tool calls (Phase D), so quality is checked there next.
- Tests: gateway + turn log + Kilo config focused suites passed (13), ruff clean.

### Phase D — Unblock the pipeline quality gate (P1, ~3–4 h) — done — partial (harness fixed)

Root causes found in `scripts/bench_agent_grade.py`:
1. **The harness workspace differed from the app workspace.** It wrote a bare
   `kilo.json` with only `edit/write/bash: ask` (no app permission block, no rules).
   Qwen 1.5B picked the then-available `task` tool and emitted it as fenced JSON text
   instead of calling `read/edit`. Fixed: `_make_workspace` now merges the app project
   config's `permission` and `tool_output` blocks and copies `.kilocode/rules/`.
2. **The prompt nudged models away from tools** ("If you cannot edit the file directly,
   reply with the complete file content in a ```python code block"). Removed.
3. **The text fallback overwrote tool edits.** When a tool-mode run failed grading, the
   fallback wrote the model's prose into the target file, corrupting the tool result and
   masking the real error. It now runs only when `tool_events == 0`; failed tool runs
   report `answer_mode: tool_failed` with the real check error.
4. Model config in the harness now matches the app (`limit.output = 1024`,
   `tool_output 120/8000`).

Outcome (live, host under concurrent load): after the fix, `granite4.1:3b` emits **2–3
native tool calls** on `fix_dedupe` (was 0), while `qwen2.5-coder:1.5b` replies `DONE`
or fenced JSON with 0 tool calls. Granite still failed the graded task twice because of
the file content it wrote (a non-breaking hyphen in a comment → `SyntaxError`, and in
another run the edit wrote `DONE` into the file) — a model-quality result, not a harness
issue. The full 4-task × 3-model matrix was **not** completed: two `aura` app instances
and another grading process were saturating the host during the run (ACP requests timed
out). No model default was promoted or changed.

Next step (idle host): `python scripts/bench_agent_grade.py --model ollama/granite4.1:3b
--model ollama/qwen2.5-coder:3b --model ollama/qwen2.5-coder:1.5b --json-out
~/.capy/work/grade.json`.

**Matrix run (2026-12-30):**

| Model | Score | Tool calls | Mean total | Report |
|---|---:|---:|---:|---|
| `granite4.1:3b` | **2/4** | 1–3 per task | 121 s | `~/.capy/work/phase_d_grade.json` |
| `qwen2.5-coder:3b` | 0/4 | 0 | 37 s | `~/.capy/work/phase_d_qwen.json` |
| `qwen2.5-coder:1.5b` | 0/4 | 0 | 21 s | `~/.capy/work/phase_d_qwen.json` |

- Granite passed `fix_dedupe` and `is_balanced`; `parse_semver` and `fix_binary_search`
  failed the check on the content it wrote. It is the only model emitting native tool
  calls in the Kilo ACP pipeline.
- A first Qwen pass was aborted by ACP `initialize` timeouts under host load; the
  harness `startup_timeout` was raised 60 s → 180 s and the clean re-run completed all
  eight tasks with no timeouts. Both Qwen models consistently reply with fenced JSON
  tool calls in prose (e.g. `{"name":"read",...}`) instead of native ACP tool calls, so
  no edit is executed and every task fails.
- **Decision:** no promotion — `granite4.1:3b` stays the active model.
  `.kilocode/kilo.json` and the app config select `ollama/granite4.1:3b` (context 8192,
  output 1024, keep-alive 1h).

Result (2026-12-30): `scripts/bench_agent_grade.py` in `code` mode with a
fresh Kilo client per task and a stable workspace confirms granite performs
native `read`/`edit`/`write` tools with permissions auto-approved. Granite
passed 3/4 tasks (`fix_dedupe`, `parse_semver`, `is_balanced`); the binary
search write was line-numbered. `qwen2.5-coder:3b` and `1.5b` still emit no
native tool calls and score 0/4. Default stays `granite4.1:3b`; the CPU-only
preference order now ranks granite first. Report:
`docs/kali-stage-21-pipeline-grade-2026-12-30.md`.

### Phase E — Telemetry closure and regression gate (P2, ~2 h) — done

- `agent-turns.jsonl` now receives the full gateway record including `round` and
  `tool_result_tokens_est`; the diagnostics tooltip summary shows them
  (`3.2k prompt · 1.4k cached · 42 tok · 18 tok/s · 2 rounds · 0.8k tool · ttft 12.5s`).
- Gateway telemetry is now also recorded on **failed** turns (`_on_kilo_failed`), not
  only on `_on_kilo_done`, so timeouts/errors still land in the log.
- The latency harness's existing `--threshold` (warm TTFT) and `--min-cached-ratio`
  gates were extracted into a testable `evaluate_acceptance()`; `main` exits non-zero
  with `ACCEPTANCE FAIL: ...` when warm TTFT > threshold or cached ratio < 0.8 on
  `new_session_after_warm`.
- Tests: `test_gateway_turn_telemetry_logs_and_summarizes` (UI),
  `test_format_turn_summary_includes_rounds_and_tool_tokens` (unit),
  `test_evaluate_acceptance_gates_ttft_and_cached_ratio` (unit). 34 focused tests pass;
  ruff clean.

### Phase F — Hardware acceleration spike (P2, time-boxed research) — done (negative finding)

- GPU present: **Qualcomm Adreno X1-45**, driver 31.0.152.0.
- Ollama 0.40.21 (Windows ARM64) install has **no Vulkan backend library** — its
  `lib/ollama` folder contains `ggml-cpu.dll` (and a CUDA folder), no `ggml-vulkan.dll`.
- Server startup with `OLLAMA_VULKAN=1` (already the default) logs
  `discovering available GPUs...` followed by only
  `inference compute id=cpu library=cpu ... total="15.6 GiB"`.
- A test server started on port 11435 with `OLLAMA_VULKAN=1 OLLAMA_IGPU_ENABLE=1`
  produced the same CPU-only profile — the iGPU opt-in does not add a backend.
- `/api/ps`: `size_vram: 0`, `runner: "llamacpp"`, `context_length: 16384`.
- **Conclusion:** no GPU acceleration is reachable on this Ollama build. Re-check after
  an Ollama upgrade that ships an ARM64 Vulkan backend; nothing to expose in
  `runtime_profile()` today. No runtime config was changed.

---

## 5. Verification harness

| Command | Purpose |
|---|---|
| `python scripts/bench_ollama.py --model <m> --ctx 8192 --tokens 64` | raw prefill/decode tok/s |
| `python scripts/bench_agent_latency.py --scenarios new_session_after_warm --threshold 25` | real Kilo→Ollama warm TTFT gate |
| `python scripts/diagnose_agent.py --model <m> --live --json` | handshake + first-event timing |
| `scripts/bench_agent_grade.py` (after Phase D) | pipeline pass rate per model |
| `python -m pytest tests/unit -q` / `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q` | regression checks |

Targets: warm TTFT ≤ 25 s, cached ratio ≥ 0.8 on new sessions after warm, grading pass
rate unchanged, p95 turn total reduced by the phase's gate.

### Live verification — 2026-12-30

`python scripts/bench_agent_latency.py --scenarios new_session_after_warm --threshold 25`
(active `ollama/qwen2.5-coder:3b`, idle host):

```
new_session_after_warm  ok  first_text=4.722s  total=26.031s  tokens=4098  tools=0
ACCEPTANCE new_session_after_warm: TTFT 4.722s <= 25.0s cached=0.987 -> PASS
RESULT: PASS
```

4.7 s warm TTFT and **98.7 % of the 4,098-token prompt served from the KV cache** — the
warm-prefix path works end to end with the new output/tool caps. Report:
`~/.capy/work/phase_g_warm_gate.json`.

**Decode tail (2026-12-31 addendum):** in that gate the 136 completion tokens took
~21 s after first text (**≈6.5 tok/s**), versus a simultaneous direct benchmark at a
2,956-token prompt (`qwen2.5-coder:3b`, ctx 8192) of 19.7 tok/s prefill /
11.7 tok/s decode. Decode is both context- and load-sensitive, so output length is the
largest remaining per-turn cost: at ~7–12 tok/s a 1,024-token cap is still a 85–146 s
worst-case tail. Next candidate lever: a concise-answer rule (applied 2026-12-31 as a
single bullet in `.kilocode/rules/workflow.md` — "Reply concisely: state the outcome
and check result; do not restate code or narrate steps") and a possible 512-token cap
once real answer lengths are in `agent-turns.jsonl`. The rule is not yet measured; the
cap was left at 1024.

---

## 6. Non-goals / guardrails

- Kilo ACP + Kilo native tools + Ollama remain the only runtime; no second generation
  loop or custom proxy rewrite of message content.
- No silent model switch or download during a turn; no forced `num_thread` (8 stalls).
- Do not retry the tool-allowlist prompt cut (measured 5.5%, not 25%).
- Byte-level UI/bridge micro-optimizations are not worth further work: the warm path
  outside the model is already ≤ 1 s.

---

## 7. Current working-tree state (verified 2026-12-30)

- Uncommitted: `chat_panel_kilo_session.py` (eviction watcher, telemetry sink, pre-send
  model probe, compaction re-arm), `chat_panel_kilo_task.py` (probe gate),
  `chat_panel.py` (telemetry record on completion, usage-drop hook),
  `chat_panel_kilo_completion.py` (post-turn warm re-arm), `chat_panel_ui.py` (last-turn
  tooltip), `core/agent_turn_log.py` (JSONL rolling log), tests, and
  `scripts/bench_agent_grade.py`.
- Checks run: full `tests/unit` suite passed; 57 related UI tests passed; the 19
  `tests/ui/test_kilo_prefix_warm.py` tests passed; `ruff check` clean on changed files.

_Sources: `docs/kali-stage-12`–`19` reports, `docs/kilo-ollama-speed-plan-2026-12-30.md`,
`docs/kali-stage-18-agent-ollama-speed-plan-2026-12-30.md`,
`docs/kali-stage-19-cpu-tuning-2026-12-30.md`, and this audit's code reads._

---

## 8. Live acceptance re-check (2026-12-30)

`python scripts/bench_agent_latency.py --model ollama/granite4.1:3b
--scenarios new_session_after_warm` ran to completion but failed the gate:

- warm session: TTFT 198.1 s (cold prefill, 4,098 prompt tokens)
- new-session acceptance: TTFT 580.8 s, total 604.2 s, cached_tokens 4,097/4,098
  (proxy request duration 134.1 s)

The host was contended during the run: `/api/ps` afterwards showed a different
model (`qwen2.5:3b`) resident from another client, and OneDrive/Chrome/Capy
were consuming CPU. The gate correctly flagged the failure; rerun on an idle
host with only `granite4.1:3b` resident. Raw report:
`~/.capy/work/stage22_acceptance.json`.


### Clean isolated rerun (2026-12-30)

To remove the contention, a temporary second Ollama server was started on
`127.0.0.1:11435` (`OLLAMA_CONTEXT_LENGTH=8192`, `OLLAMA_NUM_PARALLEL=1`,
`OLLAMA_KEEP_ALIVE=1h`, flash attention + q8_0 KV) and the gate was rerun
against it:

`python scripts/bench_agent_latency.py --model ollama/granite4.1:3b --base-url http://127.0.0.1:11435/v1 --scenarios new_session_after_warm`

**PASS** — `new_session_after_warm` TTFT **11.301 s** (threshold 25 s), total
11.763 s, cached ratio **0.987** (threshold 0.8). The temporary server was
stopped afterwards. Report: `~/.capy/work/stage23_acceptance.json`.

**Retry (2026-12-30):** `new_session_after_warm` on the contended host
(other model resident) passed: TTFT **11.8 s**, cached ratio 0.987. The gate is
green with the warm prefix working end to end.
