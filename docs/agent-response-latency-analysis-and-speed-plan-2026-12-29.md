# Agent response latency analysis and speed-up plan

_Date: 2026-12-29 · Windows ARM64 · Snapdragon X X126100 (8 cores), 15.6 GB RAM_
_Kilo CLI 7.8.40 · Ollama 0.40.21 · Active model: `ollama/qwen2.5-coder:7b`_

## Verdict

The agent is not primarily slow because of UI or ACP code. It is slow because
prompt prefill on this CPU-only machine is extremely expensive, and the app
sends a large prompt to a large model on every task:

- The active 7B model prefills at **~11 tokens/s** and decodes at **~3.1 tokens/s**.
- A realistic first prompt is **~4,000+ tokens** (34 tool schemas alone are
  ~2,787 tokens), which is **~6 minutes before the first token** on the 7B model.
- Each tool round resends the growing conversation, and a typical 500-token
  answer takes another ~2.5 minutes to decode.

Replacing the model and cutting the tool catalogue alone should reduce first
response from minutes to under a minute; keeping sessions warm and stripping
per-turn overhead keeps later turns fast.

## Measurements

Measured locally against Ollama `/api/chat` with `num_ctx=16384`, same prompt
size (~1,000 tokens), 24 output tokens:

| Model | Prompt tokens | Prefill tokens/s | Decode tokens/s | Time to first token |
| --- | ---: | ---: | ---: | ---: |
| `qwen2.5-coder:7b` (active) | 1,061 | 11.1 | 3.1 | 107.7 s |
| `granite4.1:3b` | 941 | 24.1 | 12.3 | 46.6 s |
| `qwen2.5-coder:3b` | 910 | ~27 | 16.5–18.5 | 33.8 s |
| `qwen2.5-coder:1.5b` | 1,061 | 55.1 | 28.0 | 24.1 s |

Model load time on a cold request is 4–12 s (4.2 s for 3B, 4.7 s for 1.5B,
7.1 s for Granite 3B, 12.0 s for 7B). Ollama prefix caching works: repeating
the exact 910-token prompt took 1.5 s total and only 63 ms of prefill.

Ollama's server log confirms real agent requests hit the same wall:

- 3,032 prompt tokens took 168.9 s of prefill before generating 28 tokens.
- 1,445 prompt tokens took 144.9 s of prefill.
- One 6,144-token prefill was still running at 658.6 s.

## Where the time goes

### 1. Prompt size (largest lever)

The reviewed local agent in `.kilocode/kilo.json` enables 34 tools. Measuring
the serialized schemas shipped by KALI:

| Tool group | Count | Est. schema tokens |
| --- | ---: | ---: |
| Full read-only context tools | 27 | 1,896 |
| Proposal tools | 5 | 628 |
| Task + command tools | 3 | 261 |
| **Full total** | **35** | **2,787** |
| Lean context tools + proposals + task/command | 13 | 1,169 |

Add the local agent prompt (~383 tokens), injected rules/AGENTS.md (~582
tokens), environment/session context and the user message, and the first turn
is comfortably over 4,000 tokens.

`lean_local_tools` exists (`src/aura/core/config.py`) but defaults to `False`
and is `False` in the active config. Turning it on removes ~1,600 tokens of
schema from every request — roughly 30 s saved even on the 1.5B model, and
about 2.5 minutes saved on the current 7B model.

### 2. Model size on CPU-only hardware

The device has a Snapdragon X CPU and no discrete GPU path detected in these
runs. The 7B model's 11 tokens/s prefill means a full prompt is impractical.
The 1.5B model is about **5× faster at prefill** and **9× faster at decode**.
The 3B model is the quality compromise (~2.5× prefill, ~5× decode vs 7B).

### 3. Per-turn and cold-start overhead

- Cold Kilo ACP handshake measured today: `initialize` **5.65 s**,
  `session/new` **2.56 s** (MCP servers spawn inside `session/new`).
- `prewarm` is enabled in config, but any config change causes
  `_refresh_kilo_client_for_config()` to shut the client down
  (`chat_panel_ollama.py`) and forces a fresh handshake and session.
- `_start_kilo_task()` checks and potentially rewrites Kilo config and scans
  for tasks on every send (`chat_panel_kilo_task.py`, `chat_panel_ollama.py`).
- Auto-verify runs after completed edits and can trigger up to 3 more agent
  turns (`chat_panel_kilo_verify.py`).
- Background embedding/symbol indexing can compete with Ollama for CPU during
  a turn.
- `ollama_output_tokens` is 8192 and `ollama_context_tokens` is 16384; both
  are generous for a CPU-only 8-core machine.

## Speed-up plan

### P0 — configuration changes now (no code)

1. **Switch the coding agent to `ollama/qwen2.5-coder:1.5b`** for a fast default,
   or `ollama/qwen2.5-coder:3b` if quality needs it. Expected: 9× faster
   generation and 5× faster prefill on 1.5B.
2. **Enable Lean tools** (`ai.lean_local_tools = true`). Cuts tool schema from
   ~2,787 to ~1,169 estimated tokens.
3. **Lower limits** for local models: `ollama_context_tokens = 8192`,
   `ollama_output_tokens = 2048`. Reduce auto-verify retries to 1 (or turn off
   while measuring speed).
4. **Keep the model resident** (`ollama_keep_alive = "1h"`) and avoid switching
   models mid-session so Ollama's KV cache stays reusable.

Estimated result with the 1.5B model + lean tools: first-turn prompt drops to
roughly 2.5k tokens → ~45 s prefill, plus ~10 s for a 300-token answer. That
is a ~7–10× improvement in time-to-first-token over the current 7B setup.

### P1 — code changes (highest ROI)

1. **Make lean tools automatic for local CPU providers.** Default to the lean
   profile when `provider == "ollama"`/local model is selected, or when the
   capability probe shows no accelerator. Keep full tools for remote models.
2. **Stop cycling the Kilo client on every send.** Compute the config
   fingerprint once and only restart when the actual tool/MCP list changes;
   cache task discovery; avoid rewriting config files when content is
   unchanged (`chat_panel_ollama.py`, `chat_panel_kilo_task.py`).
3. **Preserve session prefix caching.** Reuse the open session without replay,
   keep system prompt/tool order stable, and append changing context at the
   end so Ollama can reuse the KV prefix. Prewarm both the ACP handshake and
   the selected model with the exact agent prompt prefix at workspace open.
4. **Truncate tool results and cap output.** Limit file reads/search results
   sent back to the model (for example 4k chars), and cap per-turn output
   tokens at 2048. This directly prevents context growth on tool-loop rounds.
5. **Move auto-verify off the critical path.** Show the answer first, run
   targeted verification in the background, and keep the retry budget at 1 for
   local models. Skip verification when no files changed.
6. **Throttle background indexing during generation.** Pause embedding/symbol
   index workers while a model request is active, or lower their priority so
   they do not steal CPU from prefill/decode.
7. **Add latency telemetry.** Record `prompt_eval_count`,
   `prompt_eval_duration`, decode tokens/s, ACP connect time and tool-loop
   count per turn; show them in Agent diagnostics. Add a benchmark that fails
   when a full local turn exceeds a token/time budget.

### P2 — deeper architecture

1. Reduce the proposal suite from 5 separate schemas to a single compact
   multi-action proposal tool (or load proposals lazily only in edit mode).
2. Add fast/balanced routing: 1.5B for explanation/Q&A, 3B for edits, 7B or a
   remote provider only when explicitly chosen.
3. If Ollama exposes an ARM64 GPU/NPU backend on this device, enable it; that
   changes the prefill economics far more than app-level tuning.
4. Consider a native in-process Ollama streaming loop for simple chat instead
   of the Kilo ACP + MCP round trip, keeping Kilo for tool-using coding tasks.

## Verification plan

- Run `python scripts/diagnose_agent.py --model <model> --live --json` before
  and after each change and compare `initialize`, `session_new`, first-event
  delay and total time.
- Watch Ollama's `server.log` for `prompt eval time` and `eval time`; confirm
  that tool schema tokens drop when Lean tools is enabled.
- Add a small live timing harness (send → first streamed token, send → done)
  and record it in CI/opt-in live tests so regressions are visible.

Targets: warm TTFT under 10 s for a short lean prompt on the 1.5B model, under
30 s for a typical first turn, and under 90 s for a multi-tool coding turn.

## Applied 2026-12-29

P0 settings applied to the active user config (backup:
`config.json.bak-speed-20261229`):

- main model changed from `qwen2.5-coder:7b` to `granite4.1:3b` (tool-call
  verified; 7B was 11 tok/s prefill / 3 tok/s decode, Granite 3B is 24 / 12)
- `role_fast_assistant = qwen2.5-coder:1.5b` for the direct, tool-free Ask path
- `lean_local_tools = true`
- `ollama_context_tokens = 8192`, `ollama_output_tokens = 2048`
- `auto_verify_max_retries = 1`
- project `.kilocode/kilo.json` synced to 10 lean tools (5 context, 2 combined
  proposal, 2 task, 1 command)

Code changes:

- Prewarm now syncs the Kilo project config and records the config fingerprint,
  so the first send reuses the prewarmed ACP client instead of cycling it
  (`chat_panel_kilo_session.py`, `chat_panel_ollama.py`).
- Prompt composition no longer starts symbol/embedding index workers; they are
  refreshed on workspace open instead, avoiding CPU contention with model
  prefill (`chat_panel.py`, `chat_panel_kilo.py`).
- The lean local-agent prompt is now compact (824 chars vs 1,532 chars), saving
  roughly 180 tokens per turn while keeping the proposal workflow contract.
- **Direct local Ask path:** Ask/review mode with an Ollama model now streams
  directly from Ollama using `LocalChatWorker`, skipping Kilo ACP startup, MCP
  tool schemas, and injected project rules. It reuses the existing chat stream
  and completion handling. Live direct call measured 9.64 s TTFT on a busy
  host (18.77 s cold) versus 40.19 s through the full Kilo agent path.
  Covered by `tests/ui/test_local_fast_chat.py`. Direct Ask prompts also skip
  automatic repo-map, semantic, diagnostics, Git, digest and project-memory
  blocks, keeping explicit attachments and editor context only. The same skip
  applies to Code mode when `lean_local_tools` is explicitly enabled, since the
  read/search tools cover the context on demand.

Live verification: `scripts/diagnose_agent.py --model ollama/qwen2.5-coder:1.5b
--live --prompt "Reply with exactly: OK"` returned `OK` with first response at
**40.19 s** and total 41.10 s. This is consistent with the lean prompt still
being roughly 2k tokens at ~55 tokens/s prefill; further gains need the P1/P2
work above (fewer tools/rules and a lighter prompt).
