# KALI Stage 24 — Tool-capable model bake-off

_Date: 2026-12-31 · Host: Windows 11 ARM64 (Snapdragon X, 8 logical CPUs),
16.8 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40 · context 8192,
output 1024, keep-alive 1h._

Follow-up to the S2 phase in
`docs/kilo-ollama-speed-and-manual-tool-removal-plan-2026-12-30.md`.
Measurement only; no default model was changed.

## Method

1. **Tool-call gate** — one user message and one `bash` function schema sent to
   `/v1/chat/completions` (and `/api/chat` for confirmation) with `stream: false`;
   a pass means the response contains native `message.tool_calls`.
2. **Throughput** — `python scripts/bench_ollama.py --model <m> --ctx 8192 --tokens 64`.
3. **Pipeline grading** — `python scripts/bench_agent_grade.py` over the four
   graded tasks (`fix_dedupe`, `parse_semver`, `is_balanced`,
   `fix_binary_search`) in code mode. The harness now warms the Ollama KV prefix
   with a muted throwaway session before the timed turn (`_warm_prefix`, still
   skippable with `--no-warm`), matching the app's warm path.

## Tool-call gate

| Model | Native `tool_calls` | `/v1` time | `/api/chat` time |
|---|---:|---:|---:|
| `granite4.1:3b` | **yes** (1 `bash` call) | 8.2 s | — |
| `qwen2.5:3b` (new) | **yes** | 8.8 s | 1.0 s |
| `llama3.2:3b` (new) | **yes** | 12.9 s | 1.2 s |
| `qwen2.5-coder:3b` | no — JSON as text | 10.5 s | — |
| `qwen2.5-coder:1.5b` | no — fenced JSON text | 6.5 s | — |
| `qwen3:4b` (`think:false`) | no — prose | — | 19.5 s |

`qwen2.5:3b` and `llama3.2:3b` were pulled for this bake-off; they are the only
new models that pass the tool-call gate. `qwen2.5-coder:3b` exposes `.Tools` in
its template but still emits the call as plain text.

## Throughput (ctx 8192)

| Model | Prefill tok/s | Decode tok/s |
|---|---:|---:|
| `qwen2.5:3b` | **35.7** | **21.0** |
| `granite4.1:3b` | 27.2 | 18.2 |
| `llama3.2:3b` | 23.6 | 14.3 |

## Warmed 4-task grading (`code` mode)

| Task | `granite4.1:3b` | `qwen2.5:3b` | `llama3.2:3b` |
|---|---|---|---|
| fix_dedupe | FAIL (0 tools, `text_failed`) 56 s | FAIL (2 tools, `tool_failed`) 54 s | FAIL (3 tools, `tool_failed`) 68 s |
| parse_semver | **PASS** (1 tool) 86 s | FAIL (0 tools) 30 s | FAIL (1 tool) 125 s |
| is_balanced | **PASS** (1 tool) 68 s | FAIL (0 tools) 24 s | FAIL (0 tools) 67 s |
| fix_binary_search | FAIL (2 tools) 75 s | FAIL (4 tools) 221 s | FAIL (1 tool) 221 s |
| **Score** | **2/4** | **0/4** | **0/4** |
| Mean total | **71.3 s** | 82.2 s | 120.3 s |

Per-task TTFT now reflects the warm app path: granite 26–77 s, mean total 71 s
(cold harness runs were 170–360 s before the prefix warm).

## Decision

`granite4.1:3b` remains the default — it is the only model that both passes the
tool-call gate and passes graded tasks. `qwen2.5:3b` is faster per token but
0/4; `llama3.2:3b` is slower and 0/4. Both stay installed for later re-testing.

## Raw results

- `C:\Users\Bishal\.capy\work\grade_matrix_warm.json` (granite + qwen2.5:3b)
- `C:\Users\Bishal\.capy\work\grade_matrix_warm_llama32_3b.json` (llama3.2:3b)
- `C:\Users\Bishal\.capy\work\grade_warm_granite.json` (prefix-warm smoke)
- `C:\Users\Bishal\.capy\work\probe_tools.py` (tool-call gate probe)
