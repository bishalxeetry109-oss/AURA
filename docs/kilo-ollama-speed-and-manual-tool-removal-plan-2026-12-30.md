# Kilo + Ollama speed and manual-tool removal — analysis and implementation plan

_Date: 2026-12-30 · Host: Windows 11 ARM64 (Snapdragon X, 8 logical CPUs), 16 GB RAM,
CPU-only Ollama 0.40.21, Kilo CLI 7.8.40 · active model `ollama/granite4.1:3b`,
context 8192, output 1024, keep-alive 1h._

_Runtime path: KALI UI → Kilo ACP (JSON-RPC/stdio) → Kilo native tools → loopback
gateway → Ollama._

This document covers what remains after the Stage 12–23 work (see
`docs/kilo-ollama-latency-analysis-and-plan-2026-12-30.md`): the last model-bound
costs on the hot path, and the removal of the remaining KALI-side "manual" AI tools
(prompt enhancer and similar) that duplicate Kilo and add code, UI and CPU overhead.

---

**Status (2026-12-31):** S1 done (tool output caps 80 lines / 4,000 B + narrow-read
rule). R1 done: the unwired Ctrl+K inline prompt (bar, signal chain, shortcut) and
the legacy non-ACP text runner were removed; `agent_response` stays because it still
guards ACP text responses. R2 done: deleted `ai/tool_call_validation.py` and the
Local Models "Validate tool calls", "Smoke test" and "Embed test" actions. R3 done:
starter tiles, editor AI action menus/palette commands, the editor "Agent Actions"
context submenu and prompt-injecting slash commands (`/code /plan /ask /debug
/review /diff /context`) were removed; `/new`, `/fork`, `/steer`, `/undo`, `/stop`,
`/export`, `/clear`, `/help`, `/kilo` remain. R4 done: removed the old custom-chat
usage/budget stack (`ai/usage.py`, `ai/pricing.py`, `ai/usage_tracker.py`), its
status-bar indicator and the "Session budget" setting, and stripped the disabled
MCP entries from `.kilocode/kilo.json`. Plan cards (`coding_plans.py`) and the model
dialog/provider stack are intentionally kept — they are still used by the
proposal/safety flow and model management.

**S2 (2026-12-31):** tested `llama3.2:3b` (installed, tool-capable) through the real
Kilo pipeline → **1/4** (`fix_binary_search` passed; three tasks failed on tool
output quality), versus granite's 3/4. Not promoted; default remains
`granite4.1:3b`. Report: `~/.capy/work/s2_llama.json`.

**S4:** no `agent-turns.jsonl` exists yet (no live app turns recorded), so the
1024→512 output-cap change is not justified; leave it at 1024.

**S5:** no new Ollama build; GPU path stays negative (`size_vram: 0`).

**S3 (2026-12-31):** tuned server env (`OLLAMA_FLASH_ATTENTION=1`,
`OLLAMA_KV_CACHE_TYPE=q8_0`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_CONTEXT_LENGTH=8192`,
`OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_KEEP_ALIVE=1h`) measured against the default
server on `granite4.1:3b`, ctx 8192, median of 3: tuned 24.0 / 14.2 tok/s vs
default 24.1 / 15.8 tok/s (prefill/decode) — no prefill gain, so `MANAGED_OLLAMA_ENV`
is unchanged; `runtime_profile` keeps the non-managed-server warning and `expected_env`.

---

## 1. Verdict

The runtime is **model-compute bound** and the non-model path is already fast:

- Warm prefix hit: **TTFT 11.3 s**, total 11.76 s, cached ratio **0.987**
  (granite, clean server, 8192 ctx). Non-model portion is ≤ 1 s.
- Cold prefix (no cache): ~150–180 s; the warm lifecycle now covers eviction,
  compaction, model switch and pre-send freshness.
- CPU thread/batch tuning is done (defaults are optimal; `num_thread=8` stalls).
- GPU path is a negative on this Ollama build (no Vulkan backend).
- Prompt floor is **4,098 tokens**, Kilo-owned; tool-allowlist cut only 5.5%.

So the remaining leverage is (a) fewer new tokens per tool round (each round is
prefilled at **27–70 tok/s**), (b) a faster model that still emits native tool calls,
(c) a tighter best-case output cap, and (d) deleting the dead/custom tool layers
(which also removes idle work and confusion).

**Prompt enhancer status:** already deleted in Stage 10 (no `enhance` code or
slashes remain in `src/`; only a stale `.pyc`). The plan below removes the
remaining custom tool surfaces.

---

## 2. Remaining latency budget

```
turn = warm-prefix TTFT (6–25 s, model-dependent)
     + decode (output_tokens ÷ 18–40 tok/s)
     + N tool rounds × prefill(new tool tokens ÷ 27–70 tok/s)
```

| Cost | Current | Why it still hurts |
|---|---:|---|
| First-token after warm prefix | 6–25 s | 4,098-token Kilo prompt is fixed; context 8192 is needed |
| Decode | 18–40 tok/s | output cap 1024; typical turns are 59–126 tokens |
| Tool-round re-prefill | up to ~73 s per 2k new tokens (granite) | tool output cap is 120 lines / 8,000 B ≈ 2k tokens |
| Model load after eviction | 7–20 s | mitigated by 1h keep-alive + 30 s watcher |
| Non-model UI/ACP path | ≤ 1 s warm | already optimized |

Measured model throughput (`scripts/bench_ollama.py`, ctx 8192):

| Model | Prefill tok/s | Decode tok/s | Warm TTFT | Pipeline grade |
|---|---:|---:|---:|---:|
| `granite4.1:3b` | 27.2 | 18.2 | 24.8 s (11.3 s clean) | **3/4** (only model with native tool calls) |
| `qwen2.5-coder:3b` | 36.3 | 21.7 | 11.9 s | 0/4 (no native tool calls) |
| `qwen2.5-coder:1.5b` | 70.1 | 39.5 | 6.2 s | 0/4 (no native tool calls) |

---

## 3. Speed implementation plan

Ordered by expected win ÷ effort. Each phase is independently shippable and must
keep the test suite green.

### S1 — Tool-round token diet (P0, ~2 h)

**Target:** the dominant remaining per-turn cost is prefilling new tool output.
Every 1,000 new tokens costs ~37 s on granite (27.2 tok/s) or ~28 s on qwen3b.

Steps:
1. Lower `tool_output` defaults in `src/aura/integrations/kilo_config.py`
   (`ensure_tool_output_limits`) from 120 lines / 8,000 B to **80 lines / 4,000 B**
   ≈ 1k tokens max per result, and update `.kilocode/kilo.json` to match.
2. Add 3 lines to `.kilocode/rules/workflow.md` (currently ~70 tokens):
   read with `offset`/`limit`, prefer ranged `grep` with a narrow glob, batch
   independent reads in one round. This trades a few prompt tokens for fewer
   rounds, which is the bigger cost.
3. Keep the gateway `round` + `tool_result_tokens_est` telemetry and compare
   `agent-turns.jsonl` before/after (mean rounds, mean tool tokens, p95 total).

**Acceptance:** `scripts/bench_agent_grade.py` pass rate unchanged, mean
`tool_result_tokens_est` per turn down ≥ 30 %, or revert the caps.
**Expected win:** 30–60 s on multi-round turns.

### S2 — Tool-capable model bake-off (P0/P1, ~2–3 h, measurement only)

**Target:** granite is the only model that emits native tool calls, and it is the
slowest 3B at prefill. A model that passes the pipeline at ≥ 1.5× throughput cuts
both TTFT and decode on every turn.

Steps:
1. On an idle host (only the test model resident), run:
   `python scripts/bench_agent_grade.py --model ollama/granite4.1:3b
   --model ollama/qwen2.5-coder:3b --model ollama/qwen2.5-coder:1.5b`
   and add any installed/new tool-capable candidate (e.g. `llama3.2:3b`,
   `qwen3:4b` with thinking disabled via `thinking_control`).
2. Record pass rate, warm TTFT, total, tool calls, rounds per model.
3. Promote only a model with pass rate ≥ granite and ≥ 1.5× end-to-end speed;
   otherwise keep `granite4.1:3b` and document the negative result.

**Acceptance:** decision table in a Stage 24 report; no silent model switch.
**Expected win:** up to 1.5–2× TTFT/decode if a tool-capable candidate exists.

### S3 — External-Ollama parity check (P1, ~1 h)

**Target:** gateway pins context per request, but flash attention and q8_0 KV
cache only apply when KALI starts Ollama (`MANAGED_OLLAMA_ENV`). An externally
started server can silently run a slower profile.

Steps:
1. Add a read-only check in `ollama_runtime` diagnostics (`runtime_profile` /
   Local Models panel) that flags a non-managed server and states the recommended
   env (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`,
   `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_CONTEXT_LENGTH=8192`, keep-alive 1h).
2. Do **not** force `num_thread` (Stage 19: 8 threads stalls).
3. Measure flash-attention + q8_0 KV on/off once with
   `scripts/bench_ollama.py` and keep the recommendation only if prefill improves.

**Acceptance:** diagnostic visible; no runtime behaviour change without a measured win.

### S4 — Output budget 1024 → 512 (P2, ~1 h, measurement-gated)

- Observed outputs are 59–126 tokens, so the cap rarely binds; lowering it only
  trims the worst-case tail (47 s → 24 s on qwen3b). Apply only if the last
  20 `agent-turns.jsonl` records show a tail above 600 completion tokens.

### S5 — Prompt floor and hardware (P2, no code)

- Kilo's 4,098-token prompt is Kilo-owned: the 6-tool allowlist saved only 5.5 %.
  Do not retry.
- Re-test GPU acceleration only after an Ollama upgrade ships an ARM64 Vulkan
  backend (`/api/ps` still reports `size_vram: 0`).

---

## 4. Manual-tool removal plan

"Manual tools" = KALI-side AI helpers that duplicate or sit beside Kilo. They add
UI code, tests, idle background work and prompts that can invalidate the warm
prefix. The goal is a single runtime: **KALI chat UI → Kilo ACP → Kilo native tools
→ Ollama**.

### 4.1 Already removed (verified in source)

Prompt enhancer (`/enhance`), parallel subagent fan-out, `.kilo/agents/*` templates,
KALI MCP tool servers (`ide_*`, `proposal_*`), custom MCP manager, Ollama tool-call
bridge, auto prompt-context injection, custom prompt budget, model-capability
verification stack, dead embedding cache, provider-env plumbing.

### 4.2 Remaining inventory

| Surface | Where | Evidence | Disposition |
|---|---|---|---|
| Inline AI prompt / diff preview (`Ctrl+K`) | `code_editor_inline.py`, `code_editor.py` signals, `editor_tabs.py`, `monaco_editor.py` | `inline_edit_requested` is emitted but never connected at main-window level — unwired | **Delete (dead)** |
| Tool-call validation probe | `ai/tool_call_validation.py`, `local_models_panel.py` "Validate tool calls" | Tests a model outside Kilo; duplicate of pipeline grading harness | **Delete** |
| Legacy non-ACP Kilo path | `chat_workers.py` `legacy` branch, `kilo_cli.py` text runner, `chat_panel_kilo_task.py` `use_legacy` | Second execution path kept only for pre-ACP CLI | **Delete** |
| Legacy assistant response parser | `ai/agent_response.py` (`inspect_assistant_response`), `chat_panel.py` imports | Parses JSON tool calls from the legacy text path | **Delete with legacy path** |
| Editor AI action menu / starter tiles | `main_window_ai_actions.py` prompt maps, `chat_panel_ui.py` starter grid, `chat_panel_kilo.py` `_trigger_starter`, `editor_context.CHAT_ACTIONS` | Prompt-template duplication; not a runtime | **Remove or keep as plain text only** |
| Custom slash commands that inject prompts/modes | `/code /plan /ask /debug /review /diff /context /fork /steer /undo /export` in `chat_panel.py`, `chat_panel_ui.py` | Overlays behavior on Kilo sessions; `/steer`, `/stop`, `/new` are session control | **Remove prompt-injecting ones; keep session control** |
| Local-model test tools | `local_models_panel.py` "Smoke test", "Validate tool calls", "Embed test", "Create / Modelfile" | Model-management experiments, not agent runtime | **Remove test tools; keep pull/select/apply** |
| Custom plan extraction / retry cards | `coding_plans.py`, `chat_panel_plans.py`, `plan_panel.py` | Parses plan text outside Kilo's own ACP plan events | **Remove after verifying ACP emits plan events** |
| Disabled MCP leftovers | `.kilocode/kilo.json` `mcp.context7`, `mcp.playwright` + `context7_*`/`playwright_*` permissions | Disabled entries for never-used tools; `suggest`, `board_*`, `goal_report` etc. permission denials | **Strip from project config** |
| Unused AI provider stack after above | `ai/providers/*`, `ai/model_manager.py`, `ai/model_catalog.py`, `ai/model_registry.py`, `ai/pricing.py`, `ai/usage*.py`, `services/provider_health_service.py` | Only used by the validation probe and model list/smoke paths | **Trim to the minimal Ollama client** |

**Keep (not manual tools):** Kilo ACP transport/session, `kilo_config` permissions,
ChangeSet / native change review / integrity / checkpoint safety, workspace
isolation, `agent_capabilities` permission model, Ollama runtime lifecycle and the
loopback gateway, turn telemetry, benchmark scripts.

### 4.3 Removal phases

#### R1 — Delete dead inline AI prompt and legacy runner (P0, ~1–2 h)

1. Delete `src/aura/ui/widgets/code_editor_inline.py` (classes used only by the
   inline prompt) and its imports/attrs: `_InlinePromptBar`, `_InlineDiffPreview`,
   `inline_edit_requested` signal in `code_editor.py`, `editor_tabs.py`,
   `monaco_editor.py`, `_on_inline_submit`, `_accept_inline_edit`,
   `_pending_ai_edits`, `_on_monaco_inline_action`.
2. Delete the `legacy` parameter/branch from `KiloWorker`
   (`chat_workers.py`), `use_legacy` handling and the ACP-unavailable warning in
   `chat_panel_kilo_task.py`, and `KiloCLI` text run path in `kilo_cli.py`
   (keep status/version/available_models probes used by discovery).
3. Delete `ai/agent_response.py` and the `inspect_assistant_response` block in
   `chat_panel.py`, plus legacy-only tests.

Verify: `grep -rn "legacy\|inline_edit_requested\|agent_response" src/aura` is
empty; `pytest tests/unit tests/ui -q` green.

#### R2 — Delete custom model-probe tools (P1, ~1 h)

1. Delete `src/aura/ai/tool_call_validation.py` and the Local Models
   "Validate tool calls" button/handler ("Validate tool calls" is a duplicate of
   `scripts/bench_agent_grade.py`).
2. Remove "Smoke test" and "Embed test" actions and their handlers from
   `local_models_panel.py`; keep Refresh / Pull / Load / Unload / Apply-to-Kilo.
3. Delete `tests/unit/test_tool_call_validation.py` and the
   `test_stage05_4_tool_calling.py` cases that call it.

#### R3 — Remove prompt-template "tools" (P1, ~2 h)

1. Remove editor AI actions and starter tiles:
   `_trigger_starter`, starter grid in `chat_panel_ui.py` (`StarterTile`),
   `editor_context.CHAT_ACTIONS`, the Run-menu "Agent: Explain/Review/Docstrings"
   items in `main_window_menu.py`, and their handlers in
   `main_window_ai_actions.py` (keep the non-AI parts: git diff tab, run checks).
   The user can still type the same request in chat.
2. Remove prompt-injecting slash commands and keep only session control:
   `/new`, `/fork`, `/stop`, `/steer`, `/clear`, `/help`.
   Drop `/code /plan /ask /debug /review /diff /context` and their prefill logic.
3. Update tests referencing removed commands/actions.

#### R4 — Remove custom plan cards and trim the AI stack (P2, ~2 h)

1. Delete `coding_plans.py`, `chat_panel_plans.py`, `plan_panel.py` if ACP
   `PlanUpdate` events are the only plan surface left; replace the plan card with
   the ACP event renderer.
2. After R1–R3, rerun an import-reachability scan (`grep -rl "aura.ai.<mod>"`)
   and delete modules with zero remaining callers (expected: `model_registry.py`,
   `pricing.py`, `usage.py`, `usage_tracker.py`, `provider_health_service.py`,
   possibly `providers/ollama_openai.py`). Keep one thin Ollama client for the
   model list/pull panel in `local_models_panel.py`.
3. Strip the disabled `mcp` block and its permission keys from `.kilocode/kilo.json`.
4. Delete stale `__pycache__` files for removed modules.

#### R5 — Verification and docs

- `python -m ruff check .`
- `python -m pytest tests/unit -q`
- `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n auto`
- `python scripts/bench_agent_latency.py --scenarios new_session_after_warm --threshold 25`
- `grep -rn "enhance\|validate_tool\|inline_edit\|use_legacy" src/aura` → empty
- Update README/docs that still mention removed surfaces.

---

## 5. Sequence and expected outcome

| Order | Phase | Effort | Expected win |
|---:|---|---|---|
| 1 | S1 tool-round token diet | 2 h | 30–60 s on multi-round turns |
| 2 | R1 dead inline/legacy paths | 1–2 h | less code, no idle legacy work |
| 3 | S2 tool-capable model bake-off | 2–3 h | up to 1.5–2× if a model passes |
| 4 | R2 custom probe tools | 1 h | simpler UI |
| 5 | R3 prompt-template tools | 2 h | more cache-stable prompts |
| 6 | S3 external-Ollama parity | 1 h | keeps flash-attn/q8 KV profile |
| 7 | R4 plan cards + AI stack trim | 2 h | smaller surface / startup |
| 8 | S4/S5 measurement-only | 1 h | worst-case tail only |

**Bottom line:** the path is fast when the KV cache is warm (≈ 11 s TTFT on a clean
host); the only large speed levers left are fewer tool-round tokens and a faster
tool-capable model. Deleting the remaining custom tool layers is safe, removes
second execution paths, and keeps all prompts byte-stable so the warm prefix stays
valid.


---

## 6. Implementation status

### S1 — done (2026-12-31)

- `ensure_tool_output_limits` defaults lowered from 120 lines / 8,000 bytes to
  **80 lines / 4,000 bytes** in `src/aura/integrations/kilo_config.py`;
  `.kilocode/kilo.json` updated to match.
- `.kilocode/rules/workflow.md` now instructs ranged reads, narrow-glob greps
  and batching independent reads in one round.
- Tests updated and passing: `tests/unit/test_kilo_config.py` (tight-value
  preservation now uses 60/3000) and `tests/ui/test_chat_panel_kilo_wiring.py`
  (80/4000) — 11 passed.
- Pass-rate / mean tool-token acceptance must be re-measured over real turns;
  the gateway records `round` and `tool_result_tokens_est` in
  `agent-turns.jsonl` for that comparison.


### R1 — done (2026-12-31)

- Removed the dead inline AI diff preview from `code_editor.py`
  (`_InlineDiffPreview`, `_pending_ai_edits`, `_ensure_inline_preview`,
  `_on_monaco_inline_action`, and the native preview methods; Monaco preview
  delegates remain) and the Monaco `inline_edit_requested` signal.
- Removed the legacy `KiloCLI.run_stream` / `terminate_current` /
  `cancel_current` text runner path and its shutdown hook.
- Deleted `src/aura/ai/agent_response.py` and the chat-panel response-issue
  inspection block; removed/updated tests that covered the deleted paths
  (`test_kilo_cli.py`, `test_stage05_4_tool_calling.py`,
  `test_stage05_7_qwen3_runtime.py`, `test_stage06_4_kilo_change_proposals.py`,
  `test_acp_replay_pipeline.py`, `test_monaco_editor.py`).
- Verified: targeted unit tests 37 passed; editor/wiring UI tests 19 passed;
  ruff clean.


### R2 — done (2026-12-31)

- Verified `tool_call_validation.py`, the Local Models "Validate tool calls" /
  "Smoke test" / "Embed test" buttons and their tests were already removed from
  the tree.
- Removed the remaining dead `OllamaRuntimeManager.smoke_test` method and its
  unit test, and updated the compatibility diagnostic text so it no longer
  points at the removed validation control.
- `tests/unit/test_ollama_integration.py` passes (12 tests); ruff clean.
