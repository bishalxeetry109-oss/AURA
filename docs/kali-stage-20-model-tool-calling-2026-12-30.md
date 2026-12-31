# KALI Stage 20 — Local Model Tool-Calling Gate

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs (Snapdragon X),
16 GB RAM, CPU-only Ollama 0.40.21, Kilo CLI 7.8.40.

Question: which installed Ollama model can actually drive the Kilo coding
agent? An agent without native tool calls can only reply with text.

## Method

One user message ("Use the bash tool to list the files in the current
directory.") and one `bash` function schema sent to
`http://127.0.0.1:11434/v1/chat/completions` with `stream: false`. A pass
means the response's `message.tool_calls` is populated.

## Results

| Model | Native `tool_calls` | Time | Response |
|---|---:|---:|---|
| `granite4.1:3b` | **yes** | 9.6 s | proper `bash` tool call |
| `qwen2.5-coder:3b` | no | 10.3 s | JSON tool call as plain text |
| `qwen2.5-coder:1.5b` | no | 5.3 s | JSON tool call as plain text |
| `qwen3:4b` | no | 19.6 s | empty message (thinking) |

`qwen3:4b` retried with thinking off:

| Request | Tool calls | Content |
|---|---:|---|
| `/api/chat` `think: false` | no | prose answer |
| `/v1/chat/completions` `think: false` | no | empty |
| `/v1/chat/completions` `reasoning_effort: "none"` | no | prose answer |

Full-prompt replay: the captured Kilo request (6 tools, ~27k chars) sent to
`qwen2.5-coder:3b` returned `{"name": "ls", "arguments": {"path": "."}}` as
text after 224.9 s — no native tool call. This is the same `malformed_tool_call`
pattern seen in `scripts/diagnose_agent.py --live`.

## Consequences

- Only `granite4.1:3b` among the installed models can drive Kilo's native
  tools. Stage 16's 4/4 quality win for `qwen2.5-coder:3b` was measured on
  plain code generation and did not cover tool calling; it must not be
  promoted to the agent default.
- The app's default model stays `granite4.1:3b`.
- Speed work stays on granite: the tools are correct, the latency is the
  CPU prefill cost (~4.1k-token prompt).
- `qwen2.5-coder:7b` was not probed (too slow for a quick check on this host).

## Raw commands

`~/.capy/work` has no separate capture: the probe was a one-off Python script
(`urllib.request` to `/v1/chat/completions` with one `bash` tool schema).
