# KALI Stage 21 — Pipeline Quality Gate (Phase D)

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.

Companion to `docs/kilo-ollama-latency-analysis-and-plan-2026-12-30.md`
Phase D and `docs/kali-stage-18-agent-ollama-speed-plan-2026-12-30.md` Phase 3.

## What was blocking

The earlier harness runs had `tools=0` for every model: the assistant replied
with tool-call JSON as plain text or prose. The separate tool-calling gate
(`docs/kali-stage-20-model-tool-calling-2026-12-30.md`) showed only
`granite4.1:3b` emits native `tool_calls` through Ollama's OpenAI API.

## Harness fixes

`scripts/bench_agent_grade.py` now:

- reuses one workspace path per model and resets its Python files per task
  (keeps the Kilo prefix/cwd stable so the warmed KV cache is reused);
- creates a fresh `KiloACPClient` per task (avoids the second-session
  `OpenCode service failure`);
- supports `--mode code|ask`;
- records assistant text and, when files were not edited, falls back to
  grading the last fenced Python block from the reply;
- supports `KALI_GRADE_VERBOSE=1` to log tool events and permission requests.

Verified permission handling in code mode: Kilo sends
`options=['allow_once', 'allow_always', 'reject_once']`; the harness selects
`allow_once` and granite performs `read`, `edit`, and `write` tool calls.

## Results

`KALI_GRADE_VERBOSE=1 python scripts/bench_agent_grade.py --model
ollama/granite4.1:3b --mode code`

| Task | Result | Tools | TTFT | Total |
|---|---|---:|---:|---:|
| `fix_dedupe` | PASS in isolated run; combined run hit `ACPRequestTimeout` (request 1) | 3 | 367.0 s | 385.6 s |
| `parse_semver` | PASS | 1 (`write`) | 230.4 s | 237.1 s |
| `is_balanced` | PASS | 1 (`write`) | 56.2 s | 61.6 s |
| `fix_binary_search` | FAIL | 3 (`read`, `edit`, `write`) | 87.9 s | 89.6 s |

- The `fix_binary_search` failure is a model output defect: the file was
  written with line-number prefixes (`1: def binary_search(...)`).
- The combined-run `fix_dedupe` failure was an ACP startup timeout on a loaded
  host, not a grading failure; the same task passed when run alone.

`qwen2.5-coder:3b` and `qwen2.5-coder:1.5b` remain 0/4 because they do not
emit native tool calls (`tools=0`, replies are JSON tool-call text or `DONE`).

## Decision

- **Default stays `granite4.1:3b`**: it is the only installed model that can
  drive Kilo's native tools, and it passes 3/4 graded tasks through the real
  pipeline (direct-answer quality was 4/4).
- `qwen2.5-coder:3b` is not promoted despite its faster warm TTFT; tool
  calling is a hard requirement for the coding agent.
- `ChatPanel._preferred_default_ollama_model` on CPU-only hosts now ranks
  granite first (test: `test_cpu_only_platform_prefers_native_tool_capable_granite`).
- Tool rounds show why latency adds up: 1–3 model requests per task, each
  re-prefilling the appended tool output; this reinforces the 1024-token
  output cap and 120-line/8 KB tool-output caps.

## Raw evidence

- `~/.capy/work/stage21_granite_grade.log`
- `~/.capy/work/stage21_granite_grade.json`
- `~/.capy/work/stage21_verbose.json`
