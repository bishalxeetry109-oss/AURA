# KALI IDE — Full Agent Upgrade Plan v2

> **Superseded (2026-12-16):** this proposal audits a web IDE (`server.ts` /
> `client/`) and an in-house agent runtime that no longer ship. The current
> architecture is Aura (PySide6 shell) → Kilo ACP (agent engine) → Ollama
> (local models), with Kilo-native subagents in `.kilo/agent/`. See
> `docs/LOCAL_AGENT_PLAN.md` (Phases 0–6 landed) and `docs/SUBAGENTS.md`.
> Kept for history; do not implement from this document.

Status: proposal, v2. Supersedes the unshipped phases of `NEXT_LEVEL_AGENT_UPGRADE_PLAN.md` (v1, M1–M4 already shipped and verified there).
Baseline: audited from `server.ts` (3,741 lines), `server/{patch,subagents,terminal,texttools}.ts`, and `client/src` on the current `main`.

---

## 1. Where we are today (audited, not assumed)

### Shipped and working
| Area | State |
|---|---|
| Backends | Ollama native (stream, tools, catalog, pull/create/copy/embed, load/unload, capability probes), Kilo CLI one-shot (`kilo run --auto` JSON events), **hybrid router with fallback**, `/enhance` prompt rewriter |
| Agent tools (10) | `list_files`, `read_file`, `search_code`, `git_status`, `git_diff`, `write_file`, `edit_file`, `apply_patch` (3-tier fuzzy SEARCH/REPLACE), `run_check` (tsc/lint/build/py_tests/git) |
| Loop | 24 steps, 10-min wall clock, 80k token budget, stall detection (identical signatures), `stopReason` on every exit, verification gate (2 repair cycles) after edits, parallel read-only tool batches |
| Weak-model support | `texttools.ts` recovers tool calls emitted as fenced JSON; patch parser has tolerant matching |
| Permissions | `supervised / trusted / autonomous` (+ read-only mode enforcement), per-file `.bak` backups, restore endpoint, protected paths (`.git`, `.env`, keys, `node_modules`) |
| Subagents | plan → ≤4 subtasks → ≤3 concurrent workers (full agent turns) → review verdict; task board dock, cancel, timeouts |
| Modes/Roles | modes `code/plan/ask/debug`; roles `code/architect/orchestrator/code_review/documentation` with per-role prompts |
| Git | status/diff/stage/unstage/commit/branches/remotes/fetch/pull/push/log + AI review endpoint |
| Terminal | node-pty sessions, SSE stream/replay/input/resize, xterm dock |
| Context | `@file` mentions, `/diff` attach, rules preview (`.kilorules`/`AGENTS.md`), role prompts, workspace summary |
| Client | chat-first docks, editor, diff view, sessions fork/branch, command palette, audit viewer, 3D spatial view, Kilo MCP/rules/skills manager, model catalog + Modelfile creator |

### The real gaps (validated against Cline, Roo/Kilo Code, Claude Code, Cursor, Aider, Continue, Zed)
1. **No checkpoint system** — only per-file `.bak`; no workspace snapshot timeline, no one-click "revert this task".
2. **Subagents can collide** — parallel workers share one workspace; two coders editing the same file corrupt each other. No DAG, no per-worker model/role, no worktree isolation.
3. **No context accounting** — token usage is counted for budgets but the prompt is never compacted; long sessions overflow `num_ctx` silently.
4. **No repo map / retrieval** — `search_code` is a naive substring walk; embeddings endpoint exists and is unused; no symbol index.
5. **Edit format is fixed** — small models that can't produce SEARCH/REPLACE fail instead of downgrading to whole-file writes (Aider's biggest lever).
6. **Approvals are all-or-nothing per mode** — competitors expose per-category auto-approve (reads/writes/commands/MCP) with caps.
7. **No MCP client** — Kilo MCP manager writes config; the agent can't call MCP tools.
8. **No per-role model routing** — one model does chat, edits, review, enhance, planning.
9. **No tab autocomplete** — the cheapest big UX win for a local model.
10. **No background tasks** — the agent blocks on its own long commands; no parallel chat sessions running simultaneously; no git-worktree parallel lanes.
11. **No hooks / memory service / diagnostics injection** (`@problems`) / cost HUD.

---

## 2. Milestones

Order chosen by (impact on autonomy × how much it unblocks later milestones). Each milestone is independently shippable.

### M5 — Checkpoints & edit control (safety floor for everything autonomous)
- **Workspace checkpoint service** (`server/checkpoints.ts`): before every mutating turn, snapshot the touched file set (content-addressed, stored under `.kali/checkpoints/`, git-ignored). Extend the existing `backups` array into a real timeline: `checkpoint_create / checkpoint_restore / checkpoint_list` routes.
- **Checkpoint timeline dock**: per task, list snapshots → restore-all, restore-per-file, diff-against-current. Replaces the ad-hoc restore endpoint UI.
- **Per-hunk approve/reject** in `supervised`: `patch.ts` already reports per-hunk success; surface hunks as individually acceptable cards in the diff dock before commit-to-disk.
- **Auto-commit option**: after the verification gate passes in `autonomous`, optionally `git commit` with a generated message (Aider's "every edit is a commit" undo pattern).
- **Exit criteria**: any autonomous task is fully reversible in ≤2 clicks, including multi-file edits.

### M6 — Weak-model reliability & context meter (make free models fast *and* correct)
- **Edit-format ladder with auto-downgrade**: on `apply_patch` parse failure → retry once with a repair hint → fall back to `edit_file` → fall back to `write_file` (whole file). Record which format the model succeeded with, per model, in a capability profile; start the loop at the best known format (Aider's diff→whole downgrade).
- **Per-model capability profiles**: the existing `/api/ollama/validate-tools` + `capability-test` probes already measure streaming/JSON/tools/loop; persist results and drive loop parameters from them (edit format, max steps, whether to batch parallel reads, whether to use structured output).
- **Token accounting + context meter**: count prompt tokens per turn against the model's `num_ctx` (from `/api/ollama/show`); show a live meter in the chat header; warn at 70%, auto-compact at 85%.
- **Architect/worker split for free models**: in `plan` mode, offer "plan with best available model, execute with the fast one" — planner output becomes the worker's system prompt (cheap plan/execute split, works even with one model by using temperature/role separation).
- **Exit criteria**: a 3B local model completes a multi-file edit task it currently fails, and the user can see why (format downgrades, token meter).

### M7 — Context engine: repo map, ripgrep, embeddings, compaction
- **Ripgrep search backend**: replace the substring walk in `search_code` with `rg --json` (fallback to the current walk if `rg` is absent).
- **Repo map tool** (`repo_map`): token-budgeted ranked tree of files + top-level symbols. Start with regex/heuristic symbol extraction (TS/Py/MD), upgrade to tree-sitter later. Inject a compact map into the system prompt each turn — the single highest-value context feature for small-context local models.
- **Semantic index**: chunk files at function/class boundaries → `/api/ollama/embed` → vectors in SQLite (cosine). `search_semantic` tool + hybrid `@`-mention search. **Incremental sync** via a file watcher (chokidar): re-embed only changed files.
- **Context compaction**: when over threshold, summarize old turns/tool outputs with the fast model into a pinned "current task state" block; keep the last N turns verbatim.
- **`.agentignore`** (respect `.gitignore` + `.kiloignore`): keep lockfiles/build artifacts out of search, indexing, and repo maps.
- **Exit criteria**: hour-long sessions stay within context; `repo_map` + semantic search cut the read-loop tool calls per task by ≥50%.

### M8 — Parallelism v2: real multi-work
- **Subagent DAG**: replace the flat ≤4 parallel subtasks with a dependency graph — planner emits `{steps, depends_on}`; run ready-steps as workers complete. Fix the collision problem.
- **Per-worker model + role**: each subtask specifies model and role (researcher/planner/coder/tester/reviewer/fixer); researcher and tester default to the small fast model.
- **Worktree lanes for coders**: coder workers that may touch overlapping files get a git worktree + branch each (worktree tools already planned in v1 Phase 2.5); orchestrator merges lanes and owns the final commit; reviewer verdict can block the merge.
- **Background tasks**: long-running commands (dev server, watch tests) become `task_start/task_read` background shells that notify on completion instead of blocking the loop.
- **Concurrent chat sessions**: the server already keys streams by `requestId`; make session state server-side per session so 2–3 chats + a subagent swarm run simultaneously (React store keeps UI per-pane).
- **Exit criteria**: one prompt → research + 2 coder lanes (worktrees) + tester + reviewer running concurrently, visible on the task board, merged by the orchestrator.

### M9 — Approvals, hooks, and guardrails
- **Auto-approve tiers**: inside each permission mode, per-category toggles with caps — file reads (unlimited), file writes (N per task), commands (allowlist patterns), MCP calls, mode switches. Persist per project.
- **Command policy**: allowlist/denylist regexes for shell commands; hard-deny patterns (`rm -rf`, `curl | sh`, sudo, credential paths) ported conceptually from the Python `policy.py` design.
- **Hooks**: user-defined `pre_tool` / `post_tool` shell or config hooks — format-on-edit, test-on-edit, deny patterns, notifications. A hook can veto a tool call (Claude Code's deterministic guardrail pattern).
- **Audit dock upgrade**: the audit log exists; add filtering, per-task grouping, and redaction of secrets.
- **Exit criteria**: a user can run `autonomous` mode with confidence: writes capped, dangerous commands hard-blocked, every action audited and reversible (M5).

### M10 — Free-model fleet, Kilo deep integration, MCP
- **Provider registry**: Ollama native (primary), any OpenAI-compatible endpoint (LM Studio, vLLM, llama.cpp server), optional free remote tiers (OpenRouter `:free`, Groq, Gemini free) — all disabled in Local-Only mode by default.
- **Per-role model routing**: config maps roles (`chat / edit / apply / plan / review / enhance / autocomplete / embed`) to models; router picks by capability profile + latency; fallback chain local → local-small → error, surfaced via the existing `route_reason` event.
- **Persistent Kilo ACP sessions**: replace the one-shot `kilo run` with ACP over stdio (JSON-RPC) — session resume, mid-task model/mode switch, server-side permission requests mapped into the approval flow; Kilo workers become first-class subagents in the task board.
- **Real MCP client**: ingest configured MCP servers' tool lists into the agent tool registry (namespaced, permission-tiered). The Kilo MCP manager stays as the config UI.
- **Exit criteria**: model-agnostic fleet with automatic fallback; MCP tools callable inside the loop; Kilo usable as a long-lived subagent.

### M11 — Editor, autocomplete, diagnostics UX
- **CodeMirror 6** replaces the textarea+highlight mirror (real editing: multi-cursor, search, LSP-ready).
- **Real diff editor** in the diff dock: split + inline, per-hunk accept/reject wired to M5.
- **Tab autocomplete**: separate small local model (e.g. a 1.5–3B coder) on a `/api/autocomplete` route using FIM-style prompts, debounced, ghost-text in CodeMirror. No agent loop involved — instant UX win.
- **Problems dock + `@problems`**: parse tsc/eslint/pytest output into structured diagnostics (file, line, message) — the verification gate already produces these; persist and display them, and let the agent (or the user via `@problems`) inject them into context for the fixer role.
- **Cost/latency HUD**: per-turn tokens, model, ms, format downgrades in the status bar.
- **Exit criteria**: editor feels native; diagnostics close the loop: gate failure → Problems dock → fixer subagent.

### M12 — Persistence, memory, skills, headless
- **Server-side sessions** (SQLite): sessions, messages, tasks, tool calls, usage, audit; one-time import from localStorage; resume any session after server restart; resumable agent turns (reload mid-task reattaches to the stream).
- **Project memory service**: facts the agent learns (build commands, conventions, gotchas) persisted per project, editable in a dock, auto-injected into the system prompt (complements `.kilorules`/`AGENTS.md`, which are already read).
- **Skills**: read `.kilo/skills/` and `.kilocode/rules/` as invocable prompt templates; `/skill <name>` slash command + auto-suggestion in `plan` mode.
- **Headless CLI mode**: `node server.ts --headless "task"` running the same agent loop with output to stdout — CI and scripting reuse everything.
- **Exit criteria**: history survives restarts; the agent gets smarter about *your* project over time; the same brain runs in CI.

---

## 3. Parity after v2

| Capability | Cursor | Claude Code | Cline/Kilo | KALI today | KALI after v2 |
|---|---|---|---|---|---|
| Checkpoints / one-click undo | Yes | Partial | Yes | per-file .bak | M5 |
| Edit-format downgrade for weak models | — | — | Partial | fixed format | M6 |
| Context meter + compaction | Yes | Yes | Yes | No | M6/M7 |
| Repo map / semantic retrieval | Yes | Partial | Partial | No | M7 |
| Parallel agents w/ isolation | Partial | Partial | Partial (worktrees) | collision-prone | M8 |
| Background tasks | Yes | Yes | Partial | No | M8 |
| Per-category auto-approve + hooks | Partial | Yes | Yes | mode-level only | M9 |
| Free/local model fleet + routing | No | No | Partial | single-model | M10 |
| MCP tools in-loop | Yes | Yes | Yes | config only | M10 |
| Tab autocomplete (local model) | Yes | No | No | No | M11 |
| Diagnostics → agent loop | Yes | Partial | `@problems` | gate only | M11 |
| Server-side sessions + resume | Yes | Yes | Yes | localStorage | M12 |

---

## 4. Suggested build order and why

```
M5 → M6 → M7 → M8 → M9 → M10 → M11 → M12
      └──────┬──────┘
        M6+M7 can overlap (different modules:
        agent-loop vs search/index)
```

- **M5 first**: everything more autonomous depends on reversibility.
- **M6 second**: weak-model reliability multiplies the value of every later feature, and the capability profiles it produces feed the M8/M10 routers.
- **M7 before M8**: parallel workers on small-context models need repo maps and compaction or they drown.
- **M9 can slot anywhere after M5**; do it before enabling wide `autonomous` use.
- M11 (editor UX) is independent — good parallel-track work while M8/M10 are in flight.

Fast-track wins if you want visible progress in a weekend: ripgrep backend (M7.1, ~1 day), token/context meter (M6.3, ~1 day), per-role model config (M10.2 skeleton, ~1 day), `@problems` injection (M11.4, ~half day — the verification gate already parses diagnostics).

## 5. Risks
- **Patch fuzzy-matching regressions**: build a corpus of good/bad SEARCH/REPLACE test cases before changing `patch.ts` (it is the highest-bug-risk file).
- **Worktree lanes on Windows**: `git worktree` + node-pty + OneDrive-synced paths can conflict — test M8 lanes outside OneDrive-synced directories or recommend excluding the workspace from sync.
- **Embeddings cost on CPU**: cap index size, embed lazily per opened folder, store in SQLite WAL — do not index `node_modules`.
- **Session migration**: keep localStorage as fallback read-only after the SQLite import so nothing is lost on a bad migration.
- **Ollama context limits**: `num_ctx` is per-model and often 2k–8k by default; the M6 meter must read it from `/api/ollama/show` rather than assuming.
