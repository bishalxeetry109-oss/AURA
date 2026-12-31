# KALI Stage 20 — Model Decision on the Real Pipeline (Phase 3)

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.

Companion to `docs/kali-stage-18-agent-ollama-speed-plan-2026-12-30.md`
Phase 3.

## Goal

Pick the default local model on end-to-end evidence (pass rate first, then
warm TTFT and total time) rather than the older tool-bridge benchmark.

## Attempt 1 — Kilo `code` mode grading

`python scripts/bench_agent_grade.py --model ollama/qwen2.5-coder:3b
--model ollama/granite4.1:3b --model ollama/qwen2.5-coder:1.5b`
ran the four graded tasks through `KiloACPClient` → Kilo → Ollama with
edit/write/bash auto-approved.

- `qwen2.5-coder:3b`: **0/4**, every task `tools=0` (no tool calls emitted),
  and the workspace files were unchanged; TTFT 8–146 s (first task cold).
- `granite4.1:3b`: first task `tools=0`, then `session/new` failed with
  `ACP error -32603: Internal error: OpenCode service failure` when a second
  session was created on the same ACP client. The run stopped there.

The existing harness was committed earlier as "blocked on tool calls" for the
same reason; the smoke fixtures also show the same pattern (`0/1`, `tools=0`).

## Attempt 2 — harness improvements and `ask` mode

Changes made to `scripts/bench_agent_grade.py`:

- one workspace path per model, reset/recreated per task (`_reset_workspace`);
- a fresh `KiloACPClient` per task (avoids the same-client `session/new`
  failure);
- `--mode code|ask` (ask mode avoids the coding tool loop);
- grader fallback: if files were not edited, extract the last fenced Python
  block from the assistant text, write it to the task's target file, and
  grade again (`answer_mode` recorded as `tool` / `text` / `text_failed`).

Result (`--mode ask`, 12/12 tasks completed, **all 0/4**):

| Model | Score | Mean total | Failure pattern |
|---|---:|---:|---|
| `qwen2.5-coder:3b` | 0/4 | 116.1 s | Reply is a JSON tool call in text (````json {"name":"read"...}````) or un-fenceable code; no edit applied |
| `granite4.1:3b` | 0/4 | 111.2 s | Empty assistant text (1–2 tool events), no file content |
| `qwen2.5-coder:1.5b` | 0/4 | 31.6 s | Replies only `DONE`; no code, no edit |

In `ask` mode a text fallback can grade real answers, but these models did not
produce a clean final file answer: they either tried to call a tool through
Kilo (which asked for a tool call the harness did not complete as a file
write), replied `DONE`, or returned nothing. This is a harness/model
tool-calling limitation, not a reliable quality signal.

## Decision

Use the established quality gate (direct-answer grading, same four tasks) and
the real-pipeline warm latency measured in Stage 15/16:

| Model | Quality (Stage 16) | Warm TTFT (pipeline, ctx 8192) |
|---|---:|---:|
| `qwen2.5-coder:3b` | 4/4 | **11.9 s** |
| `granite4.1:3b` | 4/4 | 24.8 s |
| `qwen2.5-coder:1.5b` | 3/4 (failed `parse_semver`) | 6.2 s |

**`qwen2.5-coder:3b`** is the fastest model that meets 4/4 quality and is the
recommended default. It is already what the app selects on CPU-only machines
(`ChatPanel._preferred_default_ollama_model` ordering) and matches the active
project `.kilocode/kilo.json` — no model switch or download is needed.

`qwen2.5-coder:1.5b` stays un-recommended while it fails the quality gate.

## Remaining blocker

Real-pipeline file-edit grading still requires local models to emit structured
tool calls through Kilo ACP; with these Ollama models they currently return
tool-call JSON as message text or no content. The harness now records
`answer_mode` and `output_tail` so a future fix can be verified with:

```
python scripts/bench_agent_grade.py --model ollama/qwen2.5-coder:3b \
  --model ollama/granite4.1:3b --model ollama/qwen2.5-coder:1.5b \
  --mode ask --json-out ~/.capy/work/grade.json
```

Raw results: `~/.capy/work/stage20_grade.log`,
`~/.capy/work/stage20_grade_ask.log`,
`~/.capy/work/stage20_grade_ask.json`.


## Capability-gate correction (2026-12-30)

The tool-calling gate in `docs/kali-stage-20-model-tool-calling-2026-12-30.md`
supersedes the speed-only recommendation above: among the installed models,
only `granite4.1:3b` emits native `tool_calls` through Ollama's OpenAI API.
`qwen2.5-coder:3b` and `qwen2.5-coder:1.5b` return tool-call JSON as plain
text, so they cannot drive Kilo's native tools.

- The agent default stays **`granite4.1:3b`**; its slower warm TTFT (~24.8 s)
  is the price of working tools.
- `ChatPanel._preferred_default_ollama_model` on CPU-only machines now ranks
  `granite4.1:3b` first (ahead of `qwen2.5-coder:3b`), matching the active
  `.kilocode/kilo.json`.
- The pass-rate/TTFT table above remains useful only for tool-free paths.
