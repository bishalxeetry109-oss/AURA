# KALI Stage 12 — Coding Agent Performance Audit

Date: 2026-12-30 · Branch: `feat/agent-chat-3d` · HEAD: `015ca96c`
Environment: Windows 11 ARM64, Snapdragon X (8 logical CPUs), 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40, model `ollama/granite4.1:3b`.

This is an investigation-only stage. No application code was changed for
instrumentation or optimization. Existing uncommitted changes were preserved:
`src/aura/ui/widgets/chat_panel_ollama.py` and
`tests/ui/test_send_path_throttle.py` (pre-audit keep-alive fix) plus the
unrelated `tests/unit/test_mcp_pack.py`. The only new file is this report.
No global Kilo or Ollama configuration was changed, no model was downloaded or
auto-switched, and no commit/branch operation was performed.

Measurement host note: `OneDrive.Sync.Service` was consuming roughly one full
CPU core (93% of one core in a 2 s sample) while measurements ran, with Chrome,
Capy and Viber also active. Other timings on this load-sensitive CPU are
reported as observed, not as a quiet-machine baseline.

---

## 1. Architecture and execution trace

```
Send (ChatPanel.send_message, chat_panel.py:2025)
  -> _compose_prompt_with_attachments (chat_panel.py:961)
     assemble_prompt(static attachments, no dynamic blocks, user_text)
  -> _route_prompt -> _send_kilo (chat_panel.py:974)
  -> _start_kilo_task (chat_panel_kilo_task.py:48)
       * Ollama model probe / keep-alive (chat_panel_ollama.py)
       * workspace + task rows, change tracker baseline + checkpoint (chat_panel_kilo_task.py:228-249)
       * project Kilo config sync + optional ACP client recycle (315-330)
       * KiloWorker on a thread -> ACP session/prompt (chat_workers.py:302)
  -> KiloACPClient.send_prompt (kilo_acp.py:613)
       JSON-RPC over stdio (ACPTransport, acp_transport.py), line-delimited
  -> Kilo ACP process (kilo.exe acp) -> Ollama at 127.0.0.1:11434
  -> ACP session/update notifications -> KiloACPClient._on_notification
  -> ChatPanel._on_kilo_event (chat_panel.py:1065): tool cards, text deltas
     (StreamBatcher flushes every 40 ms)
  -> KiloWorker.finished_ok -> ChatPanel._on_kilo_done (chat_panel.py:1637)
       * response inspection, proposal/plan handling, finalize changes
       * checkpoint for changed files, session title, UI finish
```

There is no longer a KALI-side model loop, MCP tool server, automatic repo-map /
semantic-search / diagnostics / Git context injection, or post-write agent
verify loop. KALI sends only explicit attachments plus the user message; Kilo
owns the system prompt, native tool catalogue, tool execution and session
history.

---

## 2. Actual runtime and model state

Measured at audit start:

- Active AI config: `provider=ollama`, `base_url=http://127.0.0.1:11434`,
  `model_name=granite4.1:3b`, `ollama_context_tokens=8192`,
  `ollama_output_tokens=2048`, `ollama_keep_alive=1h`,
  `temperature=0.2`, `top_p=1.0`.
- Project `.kilocode/kilo.json`: same model, limit context **8192**, output
  **2048**, keep_alive `1h`; no custom `agent` block (`default_agent` absent).
- Ollama `/api/ps`: one resident model, `granite4.1:3b`, context_length
  **8192**, size 2,937,334,004 bytes.
- Installed Kilo binary: `7.8.40`, ACP mode. Kilo process launch uses
  `--log-level ERROR --cwd <workspace>`.
- RAM at sample: 4,300 MB free / 15,983 MB total.
- A pre-existing KALI app process and a long-lived Kilo ACP process were
  running. One pre-audit change (uncommitted) had already fixed the keep-alive
  request so it no longer sends a conflicting `num_ctx`; that result is kept
  and verified by the focused test run below.

### Model load vs inference

Direct Ollama measurement (cold model unloaded, then one tiny prompt):

| Measurement | Value |
|---|---:|
| Model load duration | 2.20 s |
| Cold tiny prompt eval (13 tokens) | 0.50 s |
| Cold decode (2 tokens) | 0.05 s |
| Cold wall clock | 2.78 s |
| Warm identical tiny request wall clock | 0.24 s |

Model loading is not the bottleneck. Prompt prefill and the size of the prompt
sent on every turn dominate.

---

## 3. Methodology

Controlled harness: `~/.capy/work/stage12_bench.py` (external scratch file).
It created a temporary workspace containing only `README.md` and a local
`.kilocode/kilo.json` matching the active model settings, then drove the real
`KiloACPClient` (ACP JSON-RPC) against `ollama/granite4.1:3b` on the running
Ollama instance. It recorded monotonic timestamps for connect, initialize,
session_new, set_model, first event, first assistant delta and prompt
completion, and cross-checked token usage from Kilo's `kilo.db` message rows.

Limitations:
- Only one ACP process / one controlled workspace was used.
- Measurements were taken on a live desktop under CPU contention from OneDrive
  and background apps, so repeated warm timings differ substantially.
- Kilo's internal system prompt and exact tool-schema token split are not
  exposed through ACP; they are measured as a whole via provider token usage.

The KALI application's own telemetry (two existing entries in
`%LOCALAPPDATA%/AURA/AURA_IDE/agent-telemetry.jsonl`) and Kilo message rows for
prior sessions were used as independent real-app evidence.

---

## 4. Latency breakdown

### 4.1 Controlled Kilo ACP session (fresh process, tiny prompt)

ACP setup on an idle host:

| Stage | Measured |
|---|---:|
| `connect` (process launch) | 0.047 s |
| `initialize` | 3.676 s |
| `session/new` | 2.518 s |
| `set_model` | 0.000 s |
| Total cold ACP setup | **6.241 s** |

One historical app telemetry entry recorded `stage_connect_s = 26.133 s`
under a busy host; cold setup is therefore variable (6–26 s).

Controlled prompts, same session (workspace has **no** project rules):

| Prompt | Input tokens (Kilo) | Cache read | Output tokens | First text delta | Total | Notes |
|---|---:|---:|---:|---:|---:|---|
| 1. `Reply with exactly: OK` (22 chars) | 4,097 | 1 | 175 | **195.39 s** | **210.65 s** | model already resident (warm load) |
| 2. Same prompt again | 53 | 4,045 | 131 | **126.47 s** | **131.84 s** | same session; Kilo reports 4,045 cached |
| 3. "Read README.md..." | 53 | 4,045 | 120 | **32.01 s** | **42.38 s** | model did not emit a tool call |

Derived from prompt 1: prefill ≈ 4,097 / 195.39 s ≈ **21.0 tokens/s**;
decode ≈ 175 / 15.26 s ≈ **11.5 tokens/s**. The user text was 22 characters;
essentially all 4,097 input tokens are Kilo-owned system prompt / tool schemas /
environment context. Prompt 2/3 show Kilo's `cache.read` accounting says the
prefix is cached, yet observed first-token waits were still 126.5 s and 32.0 s;
either Ollama re-prefilled more than Kilo's token counter implies or host
contention dominated. This needs an Ollama-side `prompt_eval_count` check to
separate; it is listed as an unconfirmed hypothesis below.

### 4.2 Existing KALI app telemetry (real UI path)

From `agent-telemetry.jsonl`:

| Entry | Outcome | Duration | First response | Input tokens | Output tokens | Key stages |
|---|---|---:|---:|---:|---:|---|
| 2026-12-29 10:13 | completed | 274.47 s | 208.36 s | 17,926 | 417 | 5 tool calls, first tool call at 34.26 s; prompt sent at 6.63 s, first delta at 214.87 s |
| 2026-12-30 03:57 | cancelled | 419.54 s | never | 0 recorded | 0 | prompt sent at 31.93 s, `stage_connect_s=26.13 s`, cancelled after 419 s with no first delta |

The completed turn had 5 tool calls and 17,926 aggregate input tokens across
the loop, with first response at 208 s.

### 4.3 Existing Kilo message rows (real app sessions)

From `kilo.db`:

| Session / time | Input tokens | Output tokens | Model time |
|---|---:|---:|---:|
| `ses_d3b6a3185ffeZp0bw3usMS20oM`, 07:19 | 2,050 | 35 | — |
| `ses_d3b2586a5ffeQGyT4GglpJHeax`, 08:34 ("hiiii") | 2,050 | 159 | 121.48 s step elapsed |
| controlled `ses_d3b18cf8effejLSqrGyYzjykii` | 4,097 | 175 | 209.5 s (created→completed) |

Both real app sessions show `agent=code` on `granite4.1:3b`. The difference
between the older app sessions (2,050 input tokens) and the fresh controlled
session (4,097 input tokens) is larger than project rules can explain and must
be verified after an app restart; the active long-lived Kilo process may carry
different context/state than a newly launched one. Either way, the baseline is
2,050–4,097 tokens before any user content.

### 4.4 Cost accounting (top level)

| Component | Measured contribution |
|---|---:|
| KALI prompt construction (`assemble_prompt`, 3 attachments, 1,000 runs) | 2.02 ms total (~0.002 ms per call) |
| Project rules read by Kilo (`AGENTS.md` + two `.kilocode/rules` files) | 585 + 296 + 237 chars ≈ **279 tokens** |
| KALI user prompt in controlled run | 22 chars ≈ single-digit tokens |
| Kilo system prompt + native tool schemas + env context | ≈ **4,090 tokens** (by subtraction) |
| Cold ACP process/session setup | 6.24 s |
| Cold model load | 2.20 s |
| Model prefill (fresh baseline prompt) | 195.39 s to first token |
| Transport / stream batching | first `AgentMessageStart` at 0.004 s; UI flush 40 ms |
| Native tool execution (Kilo DB sample) | 0.0–0.4 s per call, read 0.1 s |

---

## 5. Prompt inflation analysis

KALI's current prompt path is `chat_panel.py:961-972`:

- `static` = explicit `_attached_contexts` only, sorted and wrapped in fences;
- `dynamic` = empty list;
- `user_text` = raw input;
- optional `_AUTONOMOUS_PREAMBLE` (568 chars in the old app session part, about
  140 tokens) when autonomous mode is on (`chat_composer.py:286`).

Automatic context injection (repo map, semantic chunks, diagnostics, Git
context, editor context, session digest, project memory) is gone from the
current send path. The old telemetry's `prompt_tokens_estimated` (142 and 749)
reflects KALI-authored content only; the provider-side input tokens were 4,097
(fresh controlled) and 2,050 (old app session).

Therefore prompt inflation today is **Kilo-owned**:
- Kilo default `code` agent system instructions;
- Kilo native tool schemas (full built-in catalogue);
- Kilo environment/session metadata;
- project rules (`AGENTS.md` 585 chars + `.kilocode/rules/workflow.md` 296 +
  `.kilocode/rules/autonomous-loop.md` 237 ≈ 279 tokens).

The compact `kali-local` agent and KALI MCP tools were deliberately removed in
commit `734c6fb1` / Stage 05; `kilo_config.py:_strip_legacy_custom_agent`
(around line 241) actively removes that agent. The consequence is that even
"hiiii" pays for Kilo's full code-agent prompt and tool catalogue.

### Repeated context / history growth

- KALI does not re-inject context blocks per turn (confirmed by source).
- The ACP session is reused when `_kilo_session_id` and `_kilo_session_cwd`
  match (`chat_panel_kilo_task.py:305-310`); controlled prompt 2 reused the
  same session (Kilo reported 4,045 cached read tokens).
- Multi-tool rounds grow the conversation: the telemetry turn used 17,926
  aggregate input tokens over 5 rounds and 417 output tokens. No KALI-side
  bound exists for Kilo native tool output because the old lean MCP output
  truncation (`output_truncate.py`) is no longer on this path.

---

## 6. ACP and Ollama bridge findings

- Transport is newline-delimited JSON-RPC on stdio; the reader thread dispatches
  notifications directly. In the controlled run the first `AgentMessageStart`
  arrived 0.004 s after `send_prompt`, so ACP transport does not delay the first
  event.
- `KiloACPClient._wait_for_prompt` polls future completion every ≤250 ms; this
  only bounds completion detection latency to roughly 0.25 s and is not on the
  token path.
- `StreamBatcher` flushes every 40 ms; first visible UI text adds at most ~40 ms
  beyond the model delta.
- Cold connection overhead is real but secondary: 6.24 s measured on an idle
  host, up to 26.1 s in one loaded-host telemetry entry. `_prewarm_kilo_client`
  warms `initialize` + `session/new` at startup; `_refresh_kilo_client_for_config`
  recycles the ACP process when the project Kilo config fingerprint changes,
  which discards the warm process.
- `_sync_kilo_project_config` is cached by a key of root/model/config fingerprint/
  AI settings, so repeated sends do not rewrite the config.
- `KiloWorker._prepare_local_model` runs per turn: it asks Ollama for running
  models (5 s cache) and unloads idle non-target models. It is a small HTTP
  check, not a material latency source.
- Candidate blocking issue (not reproduced under a busy Ollama): on a config-sync
  cache miss, `_write_kilo_ollama_config` calls
  `agent_thinking_option` → `OllamaRuntimeManager.show_model()` on the GUI thread
  (`chat_panel_ollama.py:306`; HTTP timeout 120 s). During an active inference
  Ollama queues HTTP calls, so this can freeze the window on the first send
  after a settings/model change. Marked as a hypothesis.

---

## 7. Native tool execution

Kilo's native tools run inside the Kilo subprocess; KALI only renders ACP tool
events. A historical Kilo session (`ses_d3e5fb50fffeyfI2trXEvcE9Ib`, 134 tool
parts: 133 `write`, 1 `read`) shows per-call execution durations of **0.0–0.4 s**
(one `read` 0.1 s). That session ran under a stub model and is used only for
tool execution cost, not model cost.

Tool-call overhead is therefore not tool execution itself. It is the extra model
round(s) and re-sent context: the 5-tool-call telemetry turn spent 17,926 input
tokens and 274 s end to end. Tool cards update incrementally and no blocking
work was found in the read-only event path.

Write-path integrity checks remain:
- `_verify_native_changes` / `_verify_pending_native_changes` hash only records
  in the native-change ledger (verification is required for approval integrity).
- `_start_kilo_task` creates a baseline + checkpoint for the whole workspace
  synchronously on the GUI thread (see §8).
- `_create_turn_checkpoint` snapshots changed files after completion.

---

## 8. Session / context lifecycle and UI-thread blocking

- Session reuse works when the same Kilo process and workspace are retained.
  The controlled run re-used one session across three prompts; prompt 2 and 3
  show only 53 new input tokens with 4,045 cache-read tokens reported by Kilo.
- Each `session/new` on a cold process costs 2.52 s after a 3.68 s initialize.
  Reusing the process avoids both.
- Stale sessions are not restored automatically when the panel/project state is
  lost; a new session is created. This is expected after app restart.
- **Measured UI-thread block per new task** (`_start_kilo_task` synchronously
  calls `_change_tracker.start_task`, `chat_panel_kilo_task.py:244-249`):
  - workspace metadata snapshot: **0.314 s** for 1,343 files;
  - full checkpoint creation (`CheckpointManager.create`): **0.753 s** to
    copy + hash 92.2 MB of files;
  - total **~1.07 s** on the GUI thread before the Kilo worker starts.
  This grows with workspace file count and size; on a cold/network-backed disk
  it will be worse. No UI repaint can occur during this interval.

---

## 9. Root-cause findings

### Critical / High

1. **Model prefill of a ~4,097-token Kilo-owned prompt dominates every turn.**
   - Files: `src/aura/integrations/kilo_config.py:241` (custom lean agent
     stripped), `src/aura/ui/widgets/chat_panel_kilo_task.py:363-410`
     (`KiloWorker` prompt), `src/aura/ui/widgets/chat_panel.py:961-972`.
   - Cause: every fresh Kilo `code` session sends Kilo's full system prompt,
     native tool catalogue and environment context. KALI user input is 22 chars
     in the controlled run.
   - Repro: controlled temp workspace, ACP `send_prompt("Reply with exactly: OK")`.
   - Measured: 4,097 input tokens; first token **195.39 s**; total 210.65 s;
     baseline prefill ≈ 21 tok/s on this CPU.
   - Expected impact if reduced to a compact Kilo-native toolset and short
     system instructions (~800–1,200 tokens): roughly 3–5× less prefill, i.e.
     tens of seconds saved per turn; larger with a faster model.
   - Proposed fix: configure a Kilo-native compact agent (native read/edit/
     write/search tools only, text prompt kept short) for local CPU models, or
     select a lighter Kilo mode, without reintroducing KALI MCP tools. Keep the
     static prefix stable for Ollama KV reuse.
   - Risk: custom agent config interacts with ACP mode/approval; must preserve
     KALI's approval routing and test with live ACP. The previous `kali-local`
     attempt was removed for tool/ACP reasons — do not copy that design; use
     Kilo's native tools only.
   - Tests to add/run: prompt-token or `TokenUsageUpdate` assertion on a fresh
     session; live approval/tool probe.

2. **Multi-round tool loops multiply the prompt cost.**
   - Files: `chat_panel.py:_on_kilo_event` (renders events only),
     `kilo_config.py` metadata; `output_truncate.py` no longer applies to Kilo
     native output.
   - Cause: each Kilo tool result is re-sent in the next model round; there is
     no KALI-side size bound on native `read`/search outputs.
   - Measured: 5-tool-call telemetry turn = 17,926 aggregate input tokens and
     274.47 s end to end (first response 208.36 s).
   - Proposed fix: cap Kilo's context/tool output via Kilo config/agent
     instructions (targeted file ranges, max lines) and keep context small so
     compaction does not add extra rounds. Do not remove approval or integrity
     checks.
   - Risk: too-small caps can make the agent ask for more reads; test coding
     tasks end-to-end.

3. **Synchronous workspace baseline + checkpoint blocks the GUI thread on every
   new task.**
   - Files: `src/aura/core/change_tracker.py:44-68` `start_task`;
     `src/aura/storage/checkpoints.py:81-143` `CheckpointManager.create`;
     caller `src/aura/ui/widgets/chat_panel_kilo_task.py:244-249`.
   - Measured on this workspace: 1,343 files / 92.2 MB -> snapshot 0.314 s +
     checkpoint copy/hash 0.753 s = **1.07 s** on the GUI thread.
   - Proposed fix: move baseline/checkpoint creation to the Kilo worker or a
     background thread; create the full checkpoint lazily or limit it to files
     the task can touch (e.g., git-tracked or dirty files). Preserve rollback
     correctness and hash verification.
   - Risk: background checkpoint racing with first edits; ensure task awaits
     baseline completion or restricts scope.

### Medium

4. **Cold ACP setup adds 6.24 s (measured) to 26.13 s (loaded telemetry) per new
   process.**
   - Files: `kilo_acp.py:441-480,563`, `chat_panel_kilo_session.py:35-89`.
   - Cause: Kilo process init + `initialize` + `session/new`; config fingerprint
     changes or lost client force recreation.
   - Proposed fix: keep prewarm, avoid unnecessary config rewrites/recycles,
     and retain the client across sends (already mostly done).
   - Risk: low; stale config after MCP/permission edits must still trigger
     recycle.

5. **Warm prefix-cache benefit is inconsistent and needs Ollama-side
   confirmation.**
   - Controlled warm prompts 2 and 3 reported 4,045 cached tokens and only 53
     new input tokens, yet first-token wait was 126.47 s and 32.01 s
     respectively. Prompt 1 (4,097 uncached) was 195.39 s.
   - Hypothesis: either Ollama re-evaluated more prefix than Kilo's accounting
     indicates (e.g., per-request parameter/message framing differences), or
     host CPU contention (OneDrive.Sync.Service 93% of one core) caused the
     variance.
   - Proposed fix/next measurement: record Ollama `prompt_eval_count`,
     `prompt_eval_duration` and `eval_duration` for each round through a local
     proxy or direct API replay of the exact Kilo prompt; keep static prompt
     prefix byte-stable.
   - Risk: none for measurement; do not change prompt ordering without data.

6. **Potential UI-thread HTTP block in config sync.**
   - Files: `chat_panel_ollama.py:306` -> `thinking_control.agent_thinking_option`
     -> `ollama_runtime.py:378` `show_model` / `605-620` `_post_json`
     (`timeout=120`).
   - Cause: called synchronously from `_write_kilo_ollama_config` on a cache
     miss; Ollama queues requests while busy.
   - Status: unconfirmed (not observed in this audit). Proposed fix: cache
     `/api/show` capabilities and run config sync off the GUI thread.
   - Risk: low.

### Low

7. `KiloACPClient._wait_for_prompt` polls every 250 ms for completion; at most
   ~0.25 s of extra completion-detection latency. Not on the token path.
8. `StreamBatcher` adds ≤40 ms to first visible text; acceptable.
9. Kilo CLI `opencode.log` had grown to ~91 MB in
   `~/.local/share/kilo/log/`; log size may add background I/O but was not
   measured as a causal contributor.

---

## 10. Benchmark summary

| # | Task | State | Prompt tokens | First token | Tool calls | Total | Notes |
|---|---|---|---:|---:|---:|---:|---|
| 1 | Simple coding question, no tools | cold process, warm model | 4,097 | 195.39 s | 0 | 210.65 s | temp workspace, 22-char prompt |
| 2 | Repeated prompt, same session | warm session | 53 new / 4,045 cached | 126.47 s | 0 | 131.84 s | load-sensitive variance |
| 3 | Read file prompt | same session | 53 new / 4,045 cached | 32.01 s | 0 (model asked for clarification) | 42.38 s | no tool call observed |
| 4 | Real 5-tool-call app turn | warm process | 17,926 aggregate | 208.36 s first response | 5 | 274.47 s | from KALI telemetry |
| 5 | Real app turn, cancelled | warm process | — | never | 0 | 419.54 s | connect stage 26.13 s |
| 6 | Cold ACP setup (fresh process) | cold | — | — | — | 6.24 s | connect 0.047 + init 3.676 + session 2.518 |
| 7 | Cold model load + tiny prompt | cold model | 13 | — | 0 | 2.78 s | direct Ollama, load 2.20 s |
| 8 | Warm tiny Ollama request | warm | 13 | — | 0 | 0.24 s | direct Ollama |
| 9 | Task baseline + checkpoint | — | — | — | — | 1.07 s GUI block | 1,343 files / 92.2 MB |
| 10 | Native tool execution sample | — | — | — | 134 | 0.0–0.4 s each | from Kilo DB session |

Benchmarks for multi-file search, multi-file modification, cancellation latency
and first request after app restart were not run as separate controlled live
tasks in this stage; the existing telemetry cancellation entry and tool-call
session are used instead. No measurements were fabricated or extrapolated
without labeling them.

---

## 11. Prioritized optimization roadmap

1. **Reduce prefill tokens (highest ROI):** a compact Kilo-native agent/toolset
   for local CPU models; keep static prompt prefix stable. Expected to cut the
   195 s first-token baseline substantially.
2. **Bound tool-loop output:** enforce targeted reads/ranges and avoid
   re-sending huge tool results; watch aggregate input tokens per turn.
3. **Move baseline/checkpoint off the GUI thread:** remove the measured ~1.07 s
   send freeze and scale with workspace size.
4. **Keep ACP process/session warm:** avoid unnecessary config writes/recycles;
   retain prewarmed process and reuse sessions.
5. **Move config-sync Ollama `/api/show` off the GUI thread and cache it** so a
   busy model cannot freeze the window.
6. **Instrument the full turn in KALI diagnostics:** capture prompt token
   count, Ollama `prompt_eval`/`eval` timings, first-delta latency, tool rounds
   and approval wait separately (the old `_turn_spans` dict currently has no
   consumer in the tree).
7. **Re-measure warm cache behavior with Ollama's own timing fields** before
   changing prompt ordering or cache strategy.
8. **Consider a faster local model or GPU/NPU backend** if hardware supports
   it; do not switch the default model silently.

Do not re-add the removed KALI MCP tool server or custom generation loop to
achieve these gains; stay within Kilo ACP + native tools + Ollama.

---

## 12. Files inspected

- `src/aura/ui/widgets/chat_panel.py`
- `src/aura/ui/widgets/chat_panel_kilo.py`
- `src/aura/ui/widgets/chat_panel_kilo_task.py`
- `src/aura/ui/widgets/chat_panel_kilo_session.py`
- `src/aura/ui/widgets/chat_panel_kilo_completion.py`
- `src/aura/ui/widgets/chat_panel_ollama.py`
- `src/aura/ui/widgets/chat_panel_context.py`
- `src/aura/ui/widgets/chat_workers.py`
- `src/aura/ui/widgets/chat_composer.py`
- `src/aura/integrations/kilo_acp.py`
- `src/aura/integrations/acp_transport.py`
- `src/aura/integrations/kilo_config.py`
- `src/aura/integrations/kilo_process.py`
- `src/aura/integrations/ollama_runtime.py`
- `src/aura/core/prompt_layout.py`
- `src/aura/core/stream_batcher.py`
- `src/aura/core/change_tracker.py`
- `src/aura/core/config.py`
- `src/aura/ai/thinking_control.py`
- `src/aura/storage/checkpoints.py`
- `.kilocode/kilo.json`, `AGENTS.md`, `.kilocode/rules/*.md`
- `scripts/diagnose_agent.py` (noted as stale: it imports removed
  `aura.core.agent_budget`)
- Kilo DB `~/.local/share/kilo/kilo.db`, `agent-telemetry.jsonl`, Ollama
  `/api/ps`, `/api/generate` direct probes.

No source files were modified for instrumentation. External scratch harness:
`~/.capy/work/stage12_bench.py` and `~/.capy/work/stage12_bench.out`.

---

## 13. Verification run

- `QT_QPA_PLATFORM=offscreen python -m pytest -q` on:
  `tests/ui/test_send_path_throttle.py`, `tests/ui/test_stream_batching.py`,
  `tests/unit/test_change_tracker_metadata.py`, `tests/unit/test_checkpoints.py`,
  `tests/unit/test_kilo_acp.py`, `tests/unit/test_acp_transport.py`,
  `tests/unit/test_latency_fast_path.py`, `tests/unit/test_speed_features.py`,
  `tests/unit/test_speedpack.py`, `tests/unit/test_performance_audit.py`
  → **83 passed**, 0 failed.
- `python -m ruff check src/aura/ui/widgets/chat_panel_ollama.py tests/ui/test_send_path_throttle.py`
  → all checks passed.
- `python -m compileall -q src/aura tests/ui/test_send_path_throttle.py`
  → exit 0.

## 14. Acceptance check

- Complete send → ACP → Ollama → tool → completion trace: **yes**.
- Latency measured per stage with cold/warm separation: **yes** (table in §4,
  §10).
- Model inference vs app overhead separated: **yes** (model prefill 195 s;
  prompt assembly ~0.002 ms; ACP 6.24 s; transport/stream <0.05 s; GUI
  checkpoint 1.07 s).
- Prompt inflation quantified: **yes** (4,097 baseline tokens, ~4,090
  Kilo-owned, 279 project-rule tokens, ~single-digit user tokens; older app
  session observation 2,050).
- Tool execution overhead measured: **yes** (sub-second per tool call; tool-loop
  model cost 17,926 tokens / 274 s).
- Root causes evidence-backed, hypotheses separated, prioritized plan
  delivered: **yes**.
- Architecture untouched; no unrelated frontend edits; uncommitted changes
  preserved: **yes**.
