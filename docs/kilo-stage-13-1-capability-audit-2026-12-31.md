# Stage 13.1 — Kilo + Ollama Performance Capability Audit and Optimization Design

_Date: 2026-12-31 · Host: Windows 11 ARM64 (Snapdragon X), 8 logical CPUs, 16 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40_
_Scope: what the installed Kilo and Ollama actually support for speed work. Audit only — no configuration or runtime setting was changed._

---

## 1. Method

Each capability was measured, not assumed:

1. A loopback capture server recorded the exact `/v1/chat/completions` request body Kilo 7.8.40 sends
   for a one-word prompt (`Reply with exactly: OK`) under a given mode/agent config in a throwaway
   workspace seeded with the project's `.kilocode/kilo.json` and `.kilocode/rules/`.
2. For the key variants the captured body was replayed once to Ollama `/v1/chat/completions`
   (`max_tokens: 1`) to read the real `usage.prompt_tokens`.
3. Request fields (`tools`, system prompt, `max_tokens`, message roles) and body sizes were
   compared across variants. Estimated tokens for non-replayed variants use the measured
   `5,882 tokens / 26,080 chars` scale of the baseline.

Scripts/raw data (scratch): `~/.capy/work/stage13_1_capture.py`, `stage13_1_capture2.py`,
`stage13_1_capture.json`, `stage13_1_tokens.json`, `stage13_1_body_*.json`.

---

## 2. Kilo 7.8.40 capability matrix

### 2.1 Modes

The ACP session advertises five modes: **`code`, `ask`, `debug`, `orchestrator`, `plan`**.
Each mode is a different prompt + tool set, not just a label.

| Mode | Tools sent | System prompt chars | Est. prompt tokens (exact where marked) | vs code |
|---|---:|---:|---:|---:|
| `code` | 6 (`bash, edit, glob, grep, read, write`) | 11,623 | **5,882 exact** | baseline |
| `plan` | 7 (adds `plan_exit`) | 11,623 | **7,001 exact** | +19% |
| `debug` | 6 (same as code) | 3,545 | ~4,061 | −31% |
| `ask` | 4 (`bash, glob, grep, read`) | 4,321 | ~3,548 | −40% |
| `orchestrator` | not measured | — | — | — |

**Finding:** `ask` is the cheapest interactive mode (~40% smaller prompt than `code`); `plan` is the
heaviest. Mode choice is a real, supported prompt lever.

### 2.2 Built-in agent override (`agent.code.*`)

`agent.<name>` accepts `prompt`, `permission`, `steps`, `model`, `temperature`, `top_p`, etc.

| Setting | Effect measured | Verdict |
|---|---|---|
| `agent.code.prompt: "You are a concise coding agent."` | System prompt **11,623 → 3,150 chars**; the built-in instruction block is **replaced** (the custom text appears; the environment/rules appendix stays). Exact prompt tokens **5,882 → 4,112 (−30.1%)**. | Supported, genuinely reduces the baseline — not merely adding another prompt. |
| `agent.code.steps: 3` | Request body **byte-for-byte identical** to the baseline (same 5,882-token prompt, same tools). `steps` is a runtime loop cap only. | Supported; no prompt cost / no prompt saving. |
| `permission: deny` for tools | Denying `edit, write, bash` (plus already-denied tools) removed their schemas: **6 → 3 tools** (`glob, grep, read`), tool JSON 14,171 → 4,964 chars. | Denying a tool **removes its schema from the request**, not just approval. |
| `limit.output: 1024` | Request carries **`max_tokens: 1024`**. | Forwarded to Ollama. |
| `limit.context: 8192` | Used by Kilo for its own trimming; it is not an Ollama runner option (the gateway pins `num_ctx` via `/api/generate`). | Works as trim limit; runner pinning stays in KALI. |
| Project `.kilocode/rules/*.md` | Injected verbatim into the system prompt (visible in captured body). | Supported; every rule token is paid on every request. |
| `model` / `provider.ollama.options.baseURL` / `models.<id>` | Honoured; session `set_model` switches cleanly. | Supported. |

### 2.3 Tool schema economy

Baseline code mode spends **~14.2 k chars (≈54% of the request body)** on 6 tool schemas.
Permission pruning removes schemas; each tool kept costs hundreds to thousands of chars
(`bash`/`edit`/`write` are the heavy ones; `glob`/`grep`/`read` are the cheapest).

### 2.4 What is not available in Kilo 7.8.40

- No per-tool schema text override or "compact schema" switch was found in config.
- No way to drop the built-in environment/rules block from the prompt (it is always appended).
- `tools`-style allowlist for a built-in agent is expressed through `permission`, which does
  remove the schema (see above). Mode switch is the native way to get a smaller prompt.

---

## 3. Ollama 0.40.21 capability matrix (this host)

| Capability | Status | Evidence |
|---|---|---|
| GPU / Vulkan acceleration | **Unavailable** | ARM64 build ships no `ggml-vulkan.dll`; startup discovers `id=cpu` only; `/api/ps` shows `size_vram: 0`, `runner: llamacpp`. `OLLAMA_VULKAN=1 OLLAMA_IGPU_ENABLE=1` did not change it. |
| Runner context / keep-alive | Available | `/api/ps` exposes `context_length`, `expires_at`; `/api/generate` accepts `options.num_ctx` + `keep_alive` (the KALI gateway pins both per request). |
| Prefix / KV cache reuse | Available, context-sensitive | Runner at 4,096 → truncation, no reuse (~180–199 s TTFT). Runner at 8,192 → 98.7% cached, 4.7 s warm TTFT. |
| Timing fields | Available | `/api/chat`: `prompt_eval_count`, `prompt_eval_duration`, `eval_count`, `eval_duration`, `load_duration`; `/v1` streaming `usage` exposes `prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`. |
| `/metrics` endpoint | **Not exposed** (HTTP 404) on this server | Probed `http://127.0.0.1:11434/metrics`. Metrics must come from response usage + `/api/ps` + server log. |
| CPU threading | Tuned default is already best | `num_thread=4` (physical cores) optimal; `num_thread=8` stalls > 600 s; `num_batch=512` matches default (Stage 18/19). |
| Concurrency | Server default | `OLLAMA_NUM_PARALLEL` is only controllable when KALI starts the server; the external tray server is what is running here. |
| Keep-alive | Configurable per request | `keep_alive: "1h"` forwarded in the model config; `/api/ps` shows the 1 h expiry. |

---

## 4. What the numbers say (latency model)

```
prompt tokens (mode + agent prompt + rules + tool schemas)
  × prefill cost  (CPU: ~20–70 tok/s depending on model/load)
+ output tokens × decode cost (~7–22 tok/s, context/load sensitive)
+ tool-round re-prefill of new tool results
```

Measured prompt sizes for the same one-word user message:

- `plan` 7,001 → `code` 5,882 → `debug` ~4,061 → `ask` ~3,548 tokens.
- Overriding `agent.code.prompt` cuts code to 4,112 tokens (−30%).
- Pruning tools by permission cuts schemas (e.g. 6 → 3 tools, −65% of tool JSON).

The cheapest supported combination is a mode (`ask`) or a compact built-in agent prompt plus a
minimal permission set; the built-in prompt is genuinely replaceable, so the ~4 k-token floor
assumed earlier is not a hard floor for `code`.

---

## 5. Optimization design for the following stages

| Stage | Lever (from this audit) | Expected effect | Cost / risk |
|---|---|---|---|
| **13.2 Prompt & context** | 1) Ship a compact `agent.code.prompt` (keep essential workflow/safety instructions, ~300–500 tokens). 2) Route Q&A to `ask` (already −40%). 3) Trim `.kilocode/rules` text. 4) Keep `permission` denies tight. | Code prompt 5,882 → ~4,100 tokens (−30%) measured upper bound; combination with tool pruning to be measured. | Prompt edits can degrade tool behavior — must pass the graded harness (granite 2/4 today, no regression allowed). |
| **13.3 Ollama runtime** | Keep gateway context pin at 8,192; keep keep-alive 1 h; no `num_thread` override; re-check Vulkan after Ollama upgrades. Consider 6,144 only as a measured experiment. | Preserves 98.7% cache hit / 4.7 s TTFT; avoids drift to 4,096 (180 s regressions). | Low. |
| **13.4 Native tool loops** | Use `agent.code.steps` (or per-mode steps) as a loop budget — no prompt cost; monitor tool rounds via gateway `round` field; tighten `tool_output` caps further only if rounds stay clean. | Bounds runaway multi-round turns. | Must not cut legitimate multi-file work. |
| **13.5 KALI app overhead** | Already ≤ 1 s on warm path (ACP prewarm, config fingerprint, gateway). Remaining: checkpoint baseline runs off-thread; keep telemetry/diagnostics reading the gateway ring. | Keeps UI responsive. | Low. |
| **13.6 Certification** | Re-run `scripts/bench_agent_grade.py` (4 tasks × models) + `scripts/bench_agent_latency.py --scenarios new_session_after_warm`; compare first-token, tool rounds, completion, pass rate. | Proves no regression before defaults change. | Host must be idle. |

**Recommended next step (13.2):** draft and trial a compact `agent.code.prompt` (starting from the
measured one-line prompt) plus keep the current 6-tool permission set; measure exact prompt tokens
and run the graded harness for granite before making it the project default. Do not combine this
with a model switch — evaluate separately.

---

## 6. Guardrails

- Kilo ACP + native tools + Ollama remain the only runtime; no custom MCP tool framework.
- No silent model switch/downloads; no forced CPU threads; no Vulkan assumptions.
- Prompt reductions must be validated against the graded tasks, not just token count.
- Measure first-token, first-meaningful-response and completed-task time separately.
