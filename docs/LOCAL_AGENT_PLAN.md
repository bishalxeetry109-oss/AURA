# Local Agent Plan — Devin/Qoder-grade behaviour on Aura + Kilo + Ollama

Status: implemented 2026-12-16 — Phases 0–7 landed
(bench script, speed env/context tiers/small_model, generated repo rules,
per-command ACP permissions + bounded auto-verify loop,
`.kilo/agent/{explorer,tester,reviewer}.md` + rewritten `docs/SUBAGENTS.md`,
inline FIM ghost-text via `qwen2.5-coder:1.5b`,
Context7 MCP enabled / Playwright disabled-by-default in `.kilocode/kilo.json`,
per-task git worktrees via GitAdapter + Git panel,
superseded banners on stale agent docs + README tier table).
Full gate `python scripts/check.py` (ruff + pytest + compileall): passed.

Goal: "fast like a premium IDE locally", "works like Devin/Qoder", "subagents
working", "autonomous execution loop" — inside **this** repo, on **this** machine.

> Generic advice assuming a 16–32 GB discrete GPU does **not** apply here.
> Every model tier, context size, and phase below is sized from measurements
> taken on the target machine (Section 2) and from the current code (Section 3).

---

## 1. Architectural decision (read first)

**Do not rebuild an in-house agent runtime.**

Commit `7437c28` ("refactor(agent): remove in-house runtime, wire Kilo ACP +
IDE context MCP") deliberately deleted `aura/agent/` (1,571-line `runtime.py`)
and `aura/tools/` because the app could not start while `chat_panel.py` still
dereferenced them. The current, working architecture is:

```mermaid
flowchart LR
  UI["Aura UI shell<br/>chat_panel.py · main_window.py"] -->|ACP| KILO["Kilo 7.8.40<br/>code / plan / debug / ask<br/>+ explore / general subagents"]
  KILO -->|tool calls| OLLAMA["Ollama 0.40<br/>127.0.0.1:11434"]
  KILO -->|MCP stdio| IDECTX["kali-ide-context MCP<br/>ide_context_server.py"]
  KILO -->|MCP stdio| USERMCP["User MCP servers<br/>Context7 / Playwright (opt.)"]
  UI -->|checks| CHECKS["ChecksPanel presets<br/>+ diagnostics"]
  UI -->|facts| MEM["ProjectMemory<br/>project_index.scan_project"]
```

Consequences for all phases below:

- Devin-style autonomy, subagents, plan mode, and tool calling are **Kilo's
  job**. Aura's job is: fast local inference config, repo rules/memory,
  per-command permissions, post-turn verification, worktrees, and UI surfacing.
- New Aura code is limited to those five surfaces. No new agent loop, no new
  tool dispatcher, **no new pip dependencies** (ARM64 wheel risk stays zero).
- Stale docs describing the deleted runtime (`docs/SUBAGENTS.md`,
  `docs/AGENT_LAYER_PLAN.md` §1/§4, `DEVELOPMENT_ROADMAP.md` Phase 11) are
  superseded by this plan and get banners/rewrites in Phase 7.

## 2. Measured baseline (this machine, 2026-12-16)

| Item | Measured value |
|---|---|
| OS / CPU | Windows 11 ARM64, Qualcomm 8-core |
| GPU | Adreno X1-45 iGPU, VRAM unknown/shared → Ollama runs **100% CPU** (`ollama ps`) |
| RAM | 16 GB total, ~3.6 GB available with IDE+Ollama resident |
| Disk free | ~177 GB |
| Ollama / Kilo | 0.40.21 / 7.8.40 (`kilo agent list`: ask, code, debug, plan, orchestrator + explore, general subagents) |
| Installed models | `qwen2.5-coder:3b` (1.9 GB), `qwen2.5-coder:7b` (4.7 GB, pulled 2026-12-16), `qwen2.5-coder:1.5b` (986 MB), `nomic-embed-text` |
| 3B speed (warm, num_ctx 32768) | **~22 tok/s decode, ~18 tok/s prefill** (128 tok in 5.7 s eval; 40 tok prompt in 2.2 s) |
| 3B speed @16k (unique prompt, `scripts/bench_ollama.py`) | ~38 tok/s prefill, ~23 tok/s decode; first request at a new num_ctx pays runner-reload wall time |
| 3B capability probe (`OllamaRuntimeManager.capability_probe`) | chat/stream/json **OK**, **`tool_call_ok=False`** (emits tool JSON as text via `/api/chat`) — Tier-B promotion trigger; live Kilo ACP smoke (`KALI_KILO_OLLAMA_SMOKE=1 pytest tests/integration/test_kilo_ollama_smoke.py`) passes end-to-end (no-tool prompt) |
| 7B speed @16k (`scripts/bench_ollama.py`, 64 tok) | ~11.8 tok/s prefill, **~8.2 tok/s decode**, wall 24.5 s — ~3× slower decode than 3B |
| 7B capability probe + `/v1` tool probe (2026-12-16) | chat/stream/json **OK**, **`tool_call_ok=False`** via `/api/chat` **and** OpenAI-compat `/v1` (emits `{"name": "get_weather", ...}` as text content, no structured `tool_calls`) — identical failure to 3B on both transports; probe wall 38.0 s vs 3B 12.3 s |
| 1.5b FIM speed @4k (`scripts/bench_ollama.py`, 32 tok) | **~64 tok/s prefill, ~36 tok/s decode**, wall 4.0 s — fast enough for <1 s ghost-text warm |

**Tier-B verdict (measured, 2026-12-16): do NOT promote 7B to default.** The promotion
trigger (3B failing tool-calling) fires for 7B too — both models emit tool JSON as
plain text instead of structured `tool_calls` on `/api/chat` and `/v1` — while 7B
decodes ~3× slower (8.2 vs ~23.5 tok/s). 7B stays an opt-in manual switch for hard
single-shot tasks; default remains 3B @16k. Structured-tool-calling failure is a
model/template property, not a size property, on this Ollama build.

Implications:

- Prefill is the agent-loop cost: every Kilo step re-sends system + tools +
  growing history. At ~18 tok/s, a 4k-token step costs ~4 min of pure prefill
  if the KV prefix is not reused — this, not decode, is why the pasted log took
  5m47s for small edits. Fixes are prefix stability (Section 3, rules files),
  smaller `num_ctx`, and not re-reading files (rules), in that order.
- A 7B Q4 model will land near ~10 tok/s decode; anything ≥14B is unusable for
  multi-step loops here, and ≥20B does not fit 16 GB RAM at all.

### Model tiers for this machine (replaces generic VRAM table)

| Tier | Model | Pull | num_ctx | Role | Status |
|---|---|---|---|---|---|
| A (default) | `qwen2.5-coder:3b` | installed | **16384** (32768 opt-in) | coding agent, all subagents, ask/debug | measured above; stays default per Tier-B verdict (2026-12-16) |
| B (optional, not default) | `qwen2.5-coder:7b` | installed (4.7 GB) | 16384 | manual opt-in for hard single-shot tasks only | **measured: 8.2 tok/s decode, tool-calling fails same as 3B — not promoted**; only one of {A,B} resident (`OLLAMA_MAX_LOADED_MODELS=1` while B active) |
| C (completion/small) | `qwen2.5-coder:1.5b` | installed (986 MB) | 8192 (FIM: **4096**) | inline ghost-text, title/summary (`small_model`) | **measured @4k FIM: ~64 prefill / ~36 decode tok/s, wall 4.0 s**; co-resident with A only |
| Never here | `qwen3-coder:30b`, `devstral:24b`, `codestral:22b`, `gpt-oss:20b` | — | — | — | weights+KV exceed 16 GB RAM or decode <3 tok/s on CPU; catalog already flags `ram_gb_min` 24–32, UI must hard-warn |

Rule: **all subagents pin the same resident model as the parent.** Pointing a
subagent at a different Ollama model forces unload/reload (tens of seconds on
CPU) per delegation and destroys the loop.

## 3. Current-state audit (verified in code, not docs)

### Already working — do not rebuild

| Capability | Where |
|---|---|
| Kilo ACP streaming, mode/model switch, sessions, fork | `integrations/kilo_acp.py` (`KiloACPClient`), `ui/widgets/chat_panel.py:2774` (`_send_kilo`) |
| Plan card, thought/tool/diff cards, execution trace | `chat_panel.py` `_PlanCard:727`, `_ThoughtCard:682`, `_ExecutionTrace:790` |
| Permission request plumbing (ACP → card → resolve) | `chat_panel.py:144` (`KiloWorker._request_permission`), `core/permissions.py` |
| Permission policy tiers supervised/trusted/advanced, command classification, deny patterns | `core/permissions.py:221,304,353`, `core/config.py:82` (`ApprovalSettings`) |
| Ollama lifecycle: detect/start/stop/pull/load (`keep_alive=-1`), model warm thread at task start | `integrations/ollama_runtime.py:262`, `chat_panel.py:2837` |
| Capability probe (chat/stream/json/tool/loop) gating model selection | `core/capability_probe.py:97`, `ui/main_window.py:872` |
| Hardware-fit catalog + recommendations + role assignment UI | `ai/model_catalog.py:202`, `ui/widgets/local_models_panel.py:259,284` |
| Kilo config writer (atomic, backup, MCP upsert, rules/skills discovery) | `integrations/kilo_config.py:144,201,265` |
| IDE-context MCP (outline/facts/search/git/checkpoints), registered first per session | `integrations/ide_context_server.py:274`, `chat_panel.py:2326` (`_kilo_mcp_specs`) |
| User MCP manager (stdio, trusted flag, `/mcp reload`) | `integrations/mcp_client.py` |
| Project facts/memory (`/memory`, `/forget`) | `core/project_index.py:152,221`, `chat_panel.py:3590` |
| Checks presets + parsed diagnostics with jump-to-line | `ui/widgets/checks_panel.py:38`, `core/diagnostics.py:36` |
| Manual "Fix verification failures" follow-up chip | `chat_panel.py:1509` |
| Checkpoints + per-task change tracking | `storage/checkpoints.py`, `core/change_tracker.py` |
| Test suite collects (`unit/`, `ui/`, `integration/test_kilo_ollama_smoke.py`) | `tests/` |

### Partial — fix in phases below

| Gap | Evidence |
|---|---|
| Speed env incomplete: only `KEEP_ALIVE=1h`, `NUM_PARALLEL=2`; no flash-attention/KV-cache tuning | `ollama_runtime.py:30` (`MANAGED_OLLAMA_ENV`) |
| `num_ctx=32768` hardcoded for every model incl. 3B on CPU | `core/config.py:65`, `.kilocode/kilo.json:14`, `local_models_panel.py:1181`, `ai/model_catalog.py` (all profiles) |
| No `small_model` in project Kilo config → title/summary/compaction may stall or fall back | `.kilocode/kilo.json` (model only) |
| Auto-approve is all-or-nothing bool + warning dialog **on every send** | `chat_panel.py:2872`, `KiloWorker._request_permission:144` ignores `core/permissions.decide()` |
| Verification is manual: user must click "Fix verification failures"; checks preset runs whole pytest suite | `chat_panel.py:1509`, `checks_panel.py:42` |
| No repo rules in repo → Kilo rediscovers layout every session (repeated `ls`/reads in pasted log) | no `AGENTS.md`, no `.kilocode/rules/`; `kilo_config.discover_rules:265` finds nothing |
| Project facts exist in DB/MCP but Kilo is never told to read them first | `ide_context_server.py:284` tool exists; no rule references it; no generated wiki file |
| Custom project subagents: none (only Kilo built-ins explore/general) | no `.kilo/agent/`; `docs/SUBAGENTS.md` describes deleted `spawn_subagents` |

### Missing — net-new Aura code (small, isolated)

| Feature (Qoder/Devin parity) | Why it matters |
|---|---|
| Inline FIM ghost-text in editor | `ui/widgets/code_editor.py` has no completion at all — biggest Qoder gap |
| Automatic verify→fix loop (bounded retries) | Devin feel: edit → test → self-fix without a click per round |
| `@agent` mentions in composer | subagents reachable from Aura UI, not only via model delegation |
| Git worktree per task | parallel tasks/sessions without file conflicts |
| Playwright/Context7 MCP (opt-in) | browser verification + current docs; gated by model tier |

## 4. Phases

Order is deliberate: speed + rules first (they make every later step cheaper),
then autonomy, then subagents, then completion, then reach. Each phase ends
with `python scripts/check.py` green. **Phase 0 gate:** commit or finish the
current uncommitted WIP (`main_window.py`, `chat_panel.py`, `tests/ui/test_shell.py`)
first — `chat_panel.py` (4,027 lines) is the highest-conflict file in Phases 3–5.

### Phase 0 — Measure & freeze baseline (~0.5 d)

- Add `scripts/bench_ollama.py`: per model, prompt-eval + decode tok/s at
  num_ctx 8192/16384/32768 (calls `/api/generate`, reads `eval_count/eval_duration`),
  prints a table; record results in this doc's successor (model panel tooltip).
- Run `capability_probe` on `qwen2.5-coder:3b`; store result (already persisted
  via `ModelCapabilityStore`). If tool-calling fails, Tier B pull is promoted.
- Baseline: `python scripts/check.py` on committed tree.
- Acceptance: numbers recorded; no behaviour change.

### Phase 1 — Speed pack (~1 d, highest ROI)

Files: `integrations/ollama_runtime.py`, `ai/model_catalog.py`, `core/config.py`,
`integrations/kilo_config.py`, `ui/widgets/local_models_panel.py`,
`ui/widgets/checks_panel.py`, `.kilocode/kilo.json`.

1. Extend `MANAGED_OLLAMA_ENV` (user env still wins via `setdefault`):
   `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`,
   `OLLAMA_MAX_LOADED_MODELS=2`. Note in docs: this only affects an
   Aura-managed `ollama serve`; a tray-started Ollama needs the same vars in
   its environment + restart (documented, not silently assumed).
2. Per-tier context helper `default_context_for(model_id)` in `model_catalog.py`
   (1.5b→8192, 3b→16384, 7b→16384, embed→8192) used by
   `KiloConfigManager.ensure_local_ollama` call sites and
   `local_models_panel.py:1181` (replace hardcoded 32768); `AISettings.ollama_context_tokens`
   stays the user override. Add missing modern profiles only if bench-validated;
   mark ≥20B profiles `too_heavy` on <24 GB RAM in `recommend_profiles`.
3. Project `.kilocode/kilo.json`: add `"small_model": "ollama/qwen2.5-coder:3b"`
   (same resident model; 1.5b after Phase 5) and keep `model` = Tier A/B.
4. Checks: add targeted preset "Python Tests (changed)" —
   `python -m pytest -q <derived paths>` — alongside existing full preset
   (`checks_panel.py:42`); derivation: changed files → `tests/ui/test_<mod>.py`
   / `tests/unit/test_<mod>.py` if present, else the changed test files, else full.
5. Extend `tests/unit/test_latency_fast_path.py` + `test_kilo_config.py`
   (env dict contents, context helper, kilo.json small_model).
- Acceptance: cold-vs-warm first-token on a fixture prompt drops vs Phase 0
  numbers at 16k; targeted preset runs < full suite on a one-file change.

### Phase 2 — Repo rules + wiki (Qoder memory) (~1 d)

Files (new): `AGENTS.md`, `.kilocode/rules/architecture.md`,
`.kilocode/rules/workflow.md`, `.kilocode/rules/autonomous-loop.md`;
generator: `scripts/gen_repo_rules.py` (+ optional button later).

1. Generator reuses `core/project_index.scan_project()` facts (manifests,
   README, layout) + hand-written Aura specifics (run: `python scripts/dev.py`,
   check: `python scripts/check.py`, targeted pytest, PySide6 notes) and writes
   the three rule files via `kilo_config.save_rule_file()` semantics (atomic).
2. `workflow.md` encodes the anti-fragmentation rules from the pasted 5m47s log:
   read whole file / 300+ line block in **one** call; batch edits per file into
   one edit; targeted tests during iteration, full suite once at end; check
   `pyproject.toml`/layout once per task.
3. `autonomous-loop.md`: orient (`git status`, pyproject) → inspect fully →
   baseline targeted tests → implement → targeted tests → fix loop → summarize
   (root cause, files, final results). Also: "read `ide_project_outline` +
   `ide_project_facts` before exploring by hand".
- Acceptance: fresh Kilo session trace shows no repeated directory/pyproject
  discovery; `discover_rules()` lists all files (`/context` or panel).

### Phase 3 — Autonomous loop in Aura (Devin feel) (~2–3 d)

Files: `ui/widgets/chat_panel.py` (`KiloWorker:80,144`, `_on_kilo_done` hook),
`core/permissions.py` (reuse, minor mapping helpers), `core/config.py`
(`AISettings.auto_verify_max_retries=3`, `auto_verify_targeted=True`),
`ui/widgets/checks_panel.py` (headless runner extraction).

1. **Per-command ACP permissions.** In `_request_permission`, replace the
   all-or-nothing `auto_approve` bool with `permissions.decide()` /
   `check_command_policy()` keyed by `ApprovalSettings.mode`
   (supervised/trusted/advanced) + `auto_approve_tools` + `deny_patterns`:
   read/edit/test-class tools auto-allow in trusted; delete/install/push ask;
   blocked patterns deny. Map `PermissionRequest.operation/title` → tool name,
   using command text when the ACP payload carries it; unknown → ask (safe).
   Keep checkbox as a shortcut that sets mode=trusted for the session; warning
   dialog only on first auto task per session, not per send (today: `:2872`).
2. **Automatic verify→fix loop.** On Kilo turn completion: if files changed
   (`core/change_tracker` snapshot) and `ai.auto_verify`, run targeted checks
   (Phase 1 preset) via the extracted headless runner; parse with
   `core/diagnostics.parse_diagnostics`. On failure and retries left: send one
   follow-up Kilo prompt containing only the compact failure list
   (file:line + message) — reusing the existing `_fix_verification_btn` text
   (`chat_panel.py:1517`). Identical failure signature twice → stop, surface
   the manual chip. Cap = `auto_verify_max_retries`.
3. Tests: fake ACP events + fake check runner (pattern:
   `tests/unit/test_latency_fast_path.py`, `tests/ui/test_execution_trace.py`)
   proving: trusted auto-allows pytest, asks on `git push`, auto-refollowup
   ≤ cap, stops on repeated identical failure. No live model.
- Acceptance demo: fixture bug task completes plan→edit→targeted-test→fix→green
  with zero clicks after the initial prompt; stuck task aborts with reason.

### Phase 4 — Subagents pack (~1 d)

Files (new): `.kilo/agent/explorer.md`, `.kilo/agent/tester.md`,
`.kilo/agent/reviewer.md`; `ui/widgets/chat_panel.py` (composer `@` popup
extension at `:453`); rewrite `docs/SUBAGENTS.md`.

- All three pin `model: ollama/qwen2.5-coder:3b` (Tier A resident model;
  change together when default tier changes), `temperature: 0.1`,
  `mode: subagent`. Validate frontmatter with `kilo agent list`.
- `tester`: edit allow only `tests/**`, bash allow `python -m pytest*` /
  `pytest*`, everything else ask/deny. `reviewer`/`explorer`: edit deny,
  bash deny. Prompts per ready-to-drop snippets (Section 5).
- Aura `@agent` mention: extend `_TaskInput` mention popup with agent names;
  sending `@tester …` forwards the prompt to Kilo (parent model delegates via
  its task tool — built-in mechanism, verified in smoke). No new Aura runtime.
- Typical flows documented: explorer→plan→coder+tester→reviewer (parent-led).
- Acceptance: tester subagent cannot edit `src/**` (permission proof in smoke
  log); parallel explorer+tester returns summaries only, main context clean.

### Phase 5 — Inline completion (Qoder tab-complete) (~2–3 d)

Files: `ui/widgets/code_editor.py`, new `ui/widgets/completion_controller.py`
(Qt-free core for testability), `core/config.py`
(`EditorSettings.completion_enabled/completion_model="qwen2.5-coder:1.5b"`).

1. Debounce 400 ms after typing stops; build FIM prompt (prefix = text before
   cursor capped ~2k chars + current-line context, suffix = next ~1k chars);
   `POST /api/generate` with `num_ctx=4096`, `num_predict=64`, `temperature=0.2`,
   `stop` at newline-blank/indent-break heuristics. Background `QThread`
   (pattern: `checks_panel._CheckWorker`); cancel superseded requests.
2. Render grey ghost text via extra selections / overlay; `Tab` accepts,
   `Esc` dismisses, any other key dismisses. Never steal focus.
3. Guards: disabled while a Kilo task runs (`ChatPanel.is_running()`), when
   model not pulled (offer pull in Local Models), or when RAM headroom low.
   Tier C co-resident with A only (`MAX_LOADED_MODELS=2`, Phase 1).
- Tests: controller unit tests with fake poster (prompt shaping, truncation,
  stop rules); UI smoke: ghost appears/disappears/accepts in `test_components`.
- Acceptance: <1 s ghost latency warm on 3B-class machine for typical line;
  zero interference with an active agent turn.

### Phase 6 — MCP pack + worktrees (optional, ~2 d)

Files: `.kilocode/kilo.json` (mcp section), `integrations/kilo_config.py`
(already has upsert), `integrations/git.py`, `ui/widgets/git_panel.py`.

1. Context7 MCP (`npx -y @upstash/context7-mcp`): allow in trusted mode —
   current library docs without burning local context.
2. Playwright MCP: **off by default** on Tier A (DOM dumps overwhelm a 3B
   context and prefill at 18 tok/s is prohibitive); enable per-task only on
   Tier B+ via Local Models MCP toggle (`MCPManager` add/enable already exists,
   `mcp_client.py:242`). `kali-ide-context` stays first in `_kilo_mcp_specs`.
3. Worktrees: `GitAdapter.worktree_add/remove/list` (`git worktree add`) +
   "New task in worktree" action → new Kilo session with that cwd (sessions are
   already cwd-scoped: `chat_panel.py:2948`). Cleanup = remove worktree +
   branch keep.
- Acceptance: `/mcp` lists servers/tools; worktree task diff isolated from main.

### Phase 7 — Hardening & docs (~1 d)

- `docs/SUBAGENTS.md` rewritten in Phase 4; add superseded banners to
  `AGENT_LAYER_PLAN.md`, `FULL_AGENT_UPGRADE_PLAN_V2.md`,
  `NEXT_LEVEL_AGENT_UPGRADE_PLAN.md`; fix `DEVELOPMENT_ROADMAP.md` Phase 11
  (deleted `spawn_subagents`/`update_plan` claims) to point here.
- README "Local Models" gains the measured tier table + bench command.
- Full gate: `python scripts/check.py`; live smoke in
  `tests/integration/test_kilo_ollama_smoke.py` (skip without Ollama).

## 5. Ready-to-drop snippets (used by Phases 2 & 4)

`.kilocode/rules/autonomous-loop.md`:

```markdown
# Autonomous Execution Loop
Work end-to-end without stopping until targeted tests pass:
1. Orient: `git status`, pyproject layout, ide_project_outline/facts first.
2. Inspect: read each target file fully, in ONE read call. No repeated listings.
3. Baseline: run the targeted test file for the area you will touch.
4. Implement: batch edits per file into single edits; smallest correct change.
5. Self-heal: run targeted tests; on failure read traceback, fix, re-run (max 3 rounds).
6. Finish: summarize root cause, files changed, final test result only.
```

`.kilo/agent/tester.md`:

```markdown
---
description: Writes and runs tests for a target module; never edits app source
mode: subagent
model: ollama/qwen2.5-coder:3b
temperature: 0.1
permission:
  edit:
    "tests/**": allow
    "*": deny
  bash:
    "python -m pytest*": allow
    "pytest*": allow
    "*": ask
---
You are a QA engineer. Write focused tests in the project's existing test
layout, run them targeted-first, iterate on your own test code until green or
the failure is a real product bug (report it, do not weaken product code).
Report failures with exact file:line.
```

`.kilo/agent/reviewer.md`:

```markdown
---
description: Read-only review of diffs for bugs, edge cases, security flaws
mode: subagent
model: ollama/qwen2.5-coder:3b
temperature: 0.1
permission:
  edit: deny
  bash: deny
---
You are a senior reviewer. Inspect the diff read-only; return findings grouped
Critical / Warning / Suggestion with file:line and a one-line fix each.
Never edit files.
```

`.kilo/agent/explorer.md`: same shape as reviewer, prompt = locate code, map
call paths, report compact `file:line` summary, flag unconfirmed items.

Project `.kilocode/kilo.json` deltas (Phase 1/6): `small_model` pinned to the
resident tier model; context per tier table; optional `mcp.context7` +
`mcp.playwright` (playwright present but disabled until Tier B).

## 6. Risks & non-goals

- **3B tool-calling reliability** is the main risk. Mitigations already in code:
  capability-probe gate (`main_window.py:872`), rule files, compact failure
  feedback. If probes fail persistently, promote Tier B (7B) — phases unchanged.
- **RAM pressure**: total 16 GB. One big model resident at a time; completion
  co-residency only with Tier A; bench + probe before defaulting any pull.
- **Ollama env vars** don't reach a tray-started server. Aura-managed serve
  gets them automatically; tray path is documented in Phase 1, not faked.
- **Kilo ACP limits**: subagent invocation is model-driven (task tool / `@`
  mention), not an Aura API call. Aura verifies via smoke traces, and falls
  back to prompt wording in rules if delegation is flaky on Tier A.
- Non-goals: rebuilding `aura/agent` or `aura/tools`; cloud-required features;
  ≥14B local models on this machine; new pip dependencies.

## 7. Definition of done (demo script)

On a fixture repo, one prompt — *"Fix the failing parser test, add a regression
test"* — with zero clicks after send:

1. Kilo orients from rules/facts (no repeated discovery reads in trace).
2. Plan card shows steps; edits appear as diff cards; `@tester`/`@explorer`
   delegation visible if used.
3. Targeted tests run during iteration; full suite once at end.
4. A deliberately broken first attempt is auto-fixed by the verify loop (≤3),
   or aborts with a clear reason — never an infinite loop.
5. `python scripts/check.py` green; ghost-text completion works in editor
   while no task is running.

Estimated total: ~7–10 focused days; Phases 1–3 (speed → rules →
autonomy) deliver the Devin/Qoder feel and should land first; Phases 5–6 are parity polish.
