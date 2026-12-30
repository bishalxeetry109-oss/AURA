# KALI Stage 17 — Token Diet Spike (Phase 5)

Date: 2026-12-30 · Host: Windows 11 ARM64, 8 logical CPUs, 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40, `granite4.1:3b`.

Goal: reduce Kilo's ~4,096-token prompt with a Kilo-native, agent-scoped tool
allowlist. Acceptance from the speed plan: **≥ 25% prompt-token reduction with
grading unchanged**, or record a negative finding and write no config.

## What was measured

A loopback proxy in front of Ollama recorded the real `/v1/chat/completions`
request Kilo sends and the `usage.prompt_tokens` Ollama returns.

Baseline (`code` mode):

- 17 tools (`agent_manager_models`, `bash`, `board_post`, `board_read`, `edit`,
  `glob`, `goal_report`, `grep`, `kilo_local_recall`, `question`, `read`,
  `skill`, `suggest`, `task`, `todowrite`, `webfetch`, `write`)
- request body 54,479 bytes (tools 40,852 chars, messages 14,192 chars)
- **Ollama prompt_tokens = 4,098**

Agent-scoped allowlist (`agent.kali-fast` in `kilo.json`, with a short prompt
and `tools` keeping only `read`, `edit`, `write`, `glob`, `grep`, `bash`):

- 6 tools, request body **16,681 bytes** (3.3× smaller)
- **Ollama prompt_tokens = 3,871** — only **5.5% fewer** than baseline

| Mode | Tools | Body bytes | Prompt tokens |
|---|---:|---:|---:|
| `code` (baseline) | 17 | 54,479 | 4,098 |
| `kali-fast` (allowlist) | 6 | 16,681 | **3,871** |

So the request body shrink is mostly token-dense JSON serialization and does
not translate into prompt-size reduction: Kilo's base system prompt accounts
for almost the whole 4K-token baseline. Time to first text was 275.3 s
(baseline) vs 235.5 s (custom) on this loaded host — not a reliable comparison
and not attributed to the change.

## Decision

- **Acceptance not met** (5.5% < 25%). No `agent` block, setting, or config is
  written; the tool allowlist is not shipped.
- `tool_output` caps stay at 200 lines / 12,000 bytes (no change).
- A custom Kilo agent's `tools` field does reduce the serialized request size,
  but not the Ollama token count enough to matter. The ~4,096-token floor is
  Kilo-owned and cannot be lowered with this knob.

## Raw evidence

- `~/.capy/work/stage16_capture_request.py` / `stage16_capture_agent.py` —
  request-shape capture (54,480 → 16,688 bytes, 17 → 6 tools).
- `~/.capy/work/stage16_prompt_tokens.py` / `.out` — forwarding proxy with
  Ollama-measured `usage.prompt_tokens`.
