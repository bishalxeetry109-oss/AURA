# KALI Stage 03 — Kilo rules and first-turn prompt optimization

Date: 2026-12-29
Scope: reduce KALI-side, project-authored prompt overhead for CPU-only local
models without changing Kilo's internal system prompt, security boundaries,
the configured default model, or global Ollama settings.

## 1. What is actually visible to KALI

Kilo ACP is the sole execution runtime. ACP exposes session/prompt results and
events, not Kilo's internal system prompt or the exact MCP schema payload it
serializes. The measurements below therefore cover only inputs KALI owns or
authors:

- project-authored rules that Kilo loads from the workspace:
  `AGENTS.md`, `.kilocode/rules/workflow.md`,
  `.kilocode/rules/autonomous-loop.md`;
- `.kilo/agents/*.md` subagent definitions (only loaded when a subagent is
  referenced);
- KALI mode contracts in `src/aura/core/agent_instructions.py`;
- KALI auto-injected prompt blocks in `chat_panel.py` (repo map, semantic
  chunks, diagnostics, git context, editor context, session digest, project
  memory);
- MCP catalogs exposed by `ide_context_server.py` and
  `proposal_tool_server.py` (the local-agent allowlist itself was left
  unchanged).

Kilo's internal system prompt, its own built-in tool schemas, and its
internal prefill behavior are not exposed over ACP and were not measured.

## 2. Redundancy found

1. **Project rules repeated the same workflow twice.**
   `.kilocode/rules/workflow.md` and `.kilocode/rules/autonomous-loop.md`
   both listed orient → inspect → test → finish steps. The loop file added
   duplicated orient/inspect/baseline steps on top of workflow.
2. **`AGENTS.md` listed workspace noise** (`.ideavo/`, `.cloud-attachments/`)
   and did not state the agent safety invariant explicitly.
3. **KALI's plan and proposal contracts were verbose.** Both repeated the
   read-before-draft/read-only rules in prose around the JSON schemas.
4. **First-turn auto-context was unbounded per block.** The repo map used
   `limit=20` (3,033 bytes / ~759 tokens for a typical query in this repo),
   semantic chunks used `limit=12` (1,895 bytes / ~474 tokens), and the
   editor-context and project-memory blocks had no explicit character cap.
5. **Manual "Attach Kilo rules / AGENTS.md" remains an explicit opt-in
   duplicate** of rules Kilo already loads. It is not injected on normal
   first turns, so it was left intact rather than changing user-initiated
   behavior.

## 3. Changes made

### Project-authored rules (consolidated, security kept explicit)

- `.kilocode/rules/workflow.md` — single concise workflow: orient once,
  full reads, batched searches, grouped edits, targeted tests, final check.
- `.kilocode/rules/autonomous-loop.md` — now only the autonomy boundary,
  self-heal loop, destructive-command prohibition, and subagent delegation;
  the duplicated orient/inspect/baseline steps were removed.
- `AGENTS.md` — trimmed generated workspace noise and added an explicit
  security invariant: Kilo ACP is the only agent runtime; edits are
  reviewable drafts applied only after explicit user approval; no direct
  file-write, shell, or Git-mutating tools.
- `src/aura/core/repo_rules.py` — generator templates updated so newly opened
  workspaces receive the same compact rules and explicit security line.

### KALI mode prompt contracts

- `src/aura/core/agent_instructions.py` — tightened `plan_request_instruction`
  and `proposal_request_instruction`; all JSON fields, tool names, the
  read-before-draft requirement, fallback envelope, and plan provenance
  remain. `ask`/`debug`/`review` were left unchanged.

### First-turn context caps

- `src/aura/core/prompt_layout.py` — added `clip_block(body, max_chars)`
  with a truncation marker.
- `src/aura/ui/widgets/chat_panel.py`:
  - repo map: `limit=20` → `12`, capped at 2,000 chars;
  - semantic chunks: `limit=12` → `6`, capped at 1,600 chars;
  - editor context capped at 2,400 chars;
  - project memory capped at 1,500 chars.
  - Repeat turns in the same Kilo session still skip repo map, semantic
    chunks, diagnostics, and git context as before.

### Measurement harness and tests

- `scripts/measure_prompt_overhead.py` — reports rule bytes/tokens, mode
  instruction sizes, MCP catalog counts/schema bytes, first/repeat prompt
  composition bytes/tokens/timing, and optionally probes Ollama with
  `--ollama-model` to separate model load, prompt prefill, and generation.
- `tests/unit/test_stage03_prompt_optimization.py` — enforces compact rules,
  security lines, bounded mode contracts, clipping, and prompt block order.

## 4. Measurements

Command: `python scripts/measure_prompt_overhead.py --index`
(CPU-only machine; Ollama ports 11434/11455 were unresponsive during this
stage, so live model load/prefill/decode timings were not captured).

### Project-authored rules loaded by Kilo

| File | Before | After |
| --- | ---: | ---: |
| `AGENTS.md` | 627 B / ~156 tok | 741 B / ~186 tok |
| `.kilocode/rules/workflow.md` | 780 B / ~195 tok | 486 B / ~122 tok |
| `.kilocode/rules/autonomous-loop.md` | 969 B / ~242 tok | 539 B / ~135 tok |
| **Total (rules)** | **2,376 B / ~594 tok** | **1,766 B / ~443 tok** |

Net: **−610 bytes / −151 estimated tokens (−25.7%)** in project rules, while
adding the explicit security invariant to `AGENTS.md`.

### KALI mode instructions

| Contract | Before | After |
| --- | ---: | ---: |
| plan | 1,559 chars / ~389 tok | 1,373 chars / ~344 tok |
| proposal | 1,929 chars / ~482 tok | 1,595 chars / ~399 tok |

### First-turn auto-context on this repository

| Block | Before | After |
| --- | ---: | ---: |
| repo map | 3,033 B / ~759 tok (`limit=20`) | 1,796 B / ~449 tok (`limit=12`, ≤2,000 chars) |
| semantic chunks | 1,895 B / ~474 tok (`limit=12`) | 986 B / ~247 tok (`limit=6`, ≤1,600 chars) |
| editor context | uncapped | ≤2,400 chars |
| project memory | uncapped (12 × 300 chars) | ≤1,500 chars |

Measured first-turn auto-context reduction: **~537 estimated tokens** on this
repository. Combined with rules and a plan-mode contract, the first-turn
KALI-authored overhead drops by roughly **~690–730 estimated tokens**. At
the previously measured Granite 3B prefill rate of ~24 tokens/s on this CPU,
that is on the order of **~29–31 seconds** less first-turn prefill; the actual
value must be confirmed live once Ollama is responsive.

### Prompt composition timing

Pure Python prompt assembly is not the bottleneck: `assemble_prompt` measured
**0.004 ms** (first turn) and **0.002 ms** (repeat turn). The existing
`stage_compose_s` telemetry span in `chat_panel.py` continues to record real
composition time in live runs.

### MCP catalog size

- `kali-ide-context`: 30 advertised tools, 8,630 bytes of JSON schemas
  (~2,158 estimated tokens).
- `kali-ide-proposals`: 6 advertised tools, 3,959 bytes (~990 estimated
  tokens).

The compact agent allowlist was not changed. Kilo's internal filtering of
these catalogs before it builds its own prompt is not observable through
ACP, so those schema tokens are reported as catalog overhead, not as a
measured model prompt contribution.

## 5. Security verification

- Read-only MCP restrictions, explicit approval, ChangeSet review/apply, and
  the prohibition on shell/direct file writes are unchanged.
- No edits to `.kilocode/kilo.json`, `LOCAL_AGENT_PROMPT` /
  `LEAN_LOCAL_AGENT_PROMPT`, MCP permission maps, or global Kilo config.
- No changes to Kilo's internal system prompt or global Ollama settings.
- The configured default model remains untouched.
- `AGENTS.md` and the generated-rules template now state the security
  boundary explicitly.

## 6. Tests run

- `python -m ruff check ...` — all checks passed.
- Targeted unit/UI prompt and rules tests: 40 passed.
  - `test_stage03_prompt_optimization.py`, `test_repo_rules.py`,
    `test_agent_instructions.py`, `test_prompt_tool_consistency.py`,
    `test_auto_context_blocks.py`, `test_stage02_incremental_context.py`,
    `test_stream_batching.py`, `test_project_memory_teach.py`,
    `test_chat_editor_context.py`.
- Lifecycle/approval/ChangeSet regression tests: 58 passed, 1 skipped
  (`test_stage05_prompt_lifecycle.py`,
  `test_stage06_2_controlled_application.py`,
  `test_stage06_3_change_sets.py`, `test_kilo_permissions.py`,
  `test_kilo_config.py`).

Live Kilo/Ollama end-to-end verification (real model turn, approval flow,
rollback, cancellation) was not repeated here because the local Ollama
endpoints did not respond while the prior task was running on the machine.

## 7. Remaining bottlenecks and next step

- **Model load time, first-turn prefill, and decode are still unmeasured
  separately in a clean live run.** Use:
  `python scripts/measure_prompt_overhead.py --index --ollama-model <configured-model>`
  once Ollama is idle. It reports `load_s`, `prefill_s`, and `generation_s`
  separately from the Ollama response.
- **MCP schema catalog** is larger than the local agent allowlist (30
  context + 6 proposal tools advertised). If Kilo includes non-allowlisted
  schemas in its prompt, a future stage can add a server-side lean catalog
  without weakening permissions.
- **`kilo_rules` manual attachment** still duplicates rules Kilo loads
  automatically; keeping it is an intentional explicit user action.
