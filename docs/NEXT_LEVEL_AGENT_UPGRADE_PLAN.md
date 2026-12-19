# KALI IDE — Next-Level Autonomous Coding Agent: Upgrade Plan

> **Superseded (2026-12-16):** this proposal targets a web IDE (`client/` +
> `server.ts`) design that did not ship. The current architecture is Aura
> (PySide6 shell) → Kilo ACP (agent engine) → Ollama (local models), with
> Kilo-native subagents in `.kilo/agent/`. See `docs/LOCAL_AGENT_PLAN.md`
> (Phases 0–6 landed) and `docs/SUBAGENTS.md`. Kept for history; do not
> implement from this document.

Status: proposal, v1 (2026)
Scope: Web IDE (`client/` + `server.ts`) as the primary surface; the Python desktop agent (`src/aura/`) is the design donor (its ACP client, policy engine, and checkpoint system are ahead of the web side).

---

## 1. Where we are today (audit summary)

### Web backend (`server.ts`, 3,442 lines, ~50 routes)
- Ollama native streaming + Kilo CLI **one-shot subprocess** (`kilo run --format json`), hybrid router with fallback.
- Agentic tool loop: 8 steps max, tools `list_files/read_file/search_code/git_*/write_file/edit_file/run_check`. Read-only tools batch in parallel — the only concurrency in the system.
- Edits: exact-substring `replace()`, full-file writes; diff is **display-only** (80-line preview, no hunk application). Approvals in `supervised`, no gate at all in `autonomous`.
- **No terminal** (allowlisted `execFileAsync`, 35 s timeout), no PTY, no file watcher, no LSP/diagnostics, no server-side session persistence, no task queue, no subagents.
- Loop termination: fixed step cap only. No token/time budget, no stall detection, no verification gate.
- Context: role prompt + 4 rule previews + 1,200-char workspace summary. No retrieval, no compaction, no token accounting → long sessions silently overflow `num_ctx`.

### Web frontend (`client/src/App.tsx` 1,465 lines, `ChatAgentPane.tsx` 2,583 lines)
- Sidebar-centric layout: `SidebarExplorer` always visible beside chat + editor.
- Solid chat foundations: SSE-over-fetch streaming, thought/tool/approval/plan/route events, backups + restore, message edit/branch/fork/export, slash commands, `@`-mentions, drag-drop context.
- Editor is a textarea+highlight mirror (no Monaco/CodeMirror); diff is a text render of `git diff`.
- No store: every streamed token re-renders all panes; sessions serialized to localStorage each change.

### Python desktop agent (`src/aura/`)
- Stronger core: ACP v1 client (sessions, fork, resume, server-side permission requests), SQLite persistence (sessions/tasks/usage/audit), content-addressed checkpoints with restore, policy engine with hard-deny patterns, automation engine (triggers/actions), per-role models.
- Same gaps: no parallel subagents, exact-string `edit_file` only, no verification loop, `ContextBudgeter` exists but is not wired into the run loop.

---

## 2. Target architecture

```text
client (React, chat-first, docks)          server.ts (v2, modularized)
┌─────────────────────────────┐            ┌──────────────────────────────────┐
│  Chat (full screen)         │   SSE      │  routes/        (thin HTTP layer) │
│  ├ transcript               │◄──────────►│  agent/                           │
│  ├ composer (@, /, drop)    │            │    ├ orchestrator.ts  task graph  │
│  └ [docks: tabs]            │            │    ├ loop.ts  plan/act/verify     │
│    terminal git diff files  │            │    ├ tools/   incl. apply_patch   │
│    editor problems subagents│            │    ├ subagents.ts  worker pool    │
│    plan checkpoints         │            │    ├ termination.ts  budgets      │
└─────────────────────────────┘            │    ├ context.ts  compact+retrieve │
                                           │    ├ router.ts  free-model chain  │
                                           │    └ kilo/acp.ts  persistent ACP  │
                                           │  terminal/  node-pty + xterm bridge│
                                           │  git/       watch, worktree, stash│
                                           │  store/     SQLite sessions/tasks │
                                           │  watchers/  chokidar → diagnostics│
                                           └──────────────────────────────────┘
```

Key decision: **move the agent brain fully into `server.ts` v2** (split into modules, keep `server.ts` as entry), porting the Python runtime's proven designs (policy, checkpoints, ACP client) to TypeScript. The web app then runs standalone with zero Python dependency, and the desktop IDE remains as an alternative client.

---

## 3. Phase plan

### Phase 1 — Chat-first UI (no sidebar), docks inside chat  *(the visible upgrade)*
1. Delete the sidebar from the agent view: `ChatAgentPane` becomes the full-screen center. `SidebarExplorer`'s file tree moves into a dock.
2. New `DockSystem` component: a slim tab rail (icons: Files, Search, Git, Diff, Editor, Terminal, Problems, Subagents, Plan, Checkpoints) + bottom/right/overlay drawers, resizable, collapsible, keyboard-toggleable (like VS Code's panel). Each dock re-homes an existing component verbatim — they are already self-contained.
3. Chat↔dock wiring: `@`-mention opens the file dock; tool approval cards open the diff dock; "Fix with AI" from Problems queues into chat; plan dock shows live `plan_steps` with checkable progress; subagent dock shows the task board.
4. Top views (3D, Models, History) become palette commands + status-bar buttons; sessions history becomes a chat-header dropdown.
5. Performance prerequisites: extract a chat store (zustand or context + reducer) so token streaming doesn't re-render docks; memoize transcript; stop full-file re-tokenization per keystroke.
6. Editor upgrade: embed CodeMirror 6 (small, fast, TS-friendly) replacing the textarea mirror; real diff editor (split + inline) in the diff dock.

**Exit criteria:** full-screen chat, all dev tools reachable from the dock rail in ≤1 click, no layout sidebar, 60 fps streaming.

### Phase 2 — Real developer features in the agent
1. **Terminal**: `node-pty` + `xterm.js` in a dock, one PTY per session, agent can read terminal output as tool output (`terminal_read`), run commands with approval tiers. Replaces the 35 s allowlist for interactive workflows (installs, test watchers, REPLs).
2. **Diff-based code changes** (`apply_patch` tool):
   - Accept SEARCH/REPLACE blocks *and* unified diffs; multi-hunk application; fuzzy match with normalization (indentation, trailing whitespace) + unique-anchor relocation like Claude Code/Cline; report per-hunk success/failure; atomic apply with checkpoint before write.
   - Reviewable patch object: every edit becomes a first-class patch (id, hunks, status) that the diff dock can show, and the user can accept/reject per hunk in `supervised` mode.
3. **Permissions v2** (port Python `policy.py`): modes `supervised | trusted | autonomous` + per-tool/per-path allow-deny rules + hard-deny patterns (`rm -rf /`, `curl|sh`, sudo…); autonomous mode still checkpoints before every mutation and feeds the rollback dock.
4. **File watcher** (chokidar) → workspace events feed the agent (file changed externally, build output appeared) and refresh the explorer/git docks live.
5. **Git automation**: agent tools for branch, stage, commit (generated messages), stash, worktrees for parallel agent lanes; conflict surfacing in the diff dock.

**Exit criteria:** agent can edit via reviewable patches, drive a real terminal, run under a real permission model with one-click rollback of any change.

### Phase 3 — Subagents & parallel work
1. **Orchestrator + worker pool**: orchestrator decomposes a goal into a task graph (DAG); workers run concurrently (default 2–4, configurable), each with its own session, role prompt, and tool scope.
2. **Worker types**: `researcher` (read-only recon), `planner`, `coder` (one lane per worktree/feature), `tester` (writes/runs tests), `reviewer` (diff review, can block merge), `fixer` (consumes diagnostics).
3. **Task board dock**: live view of every subagent (status, current tool, streamed thought tail, diff produced), with steer/cancel per task and human approval gates on the critical path.
4. **Inter-agent protocol**: shared task store (SQLite), messages passed as tool results (`task_result`), reviewer verdicts as required inputs; orchestrator merges results and owns the final commit.
5. **Model routing per subagent**: heavy roles on the biggest local model, fast roles on a small model — all free/local by default.

**Exit criteria:** one prompt → parallel implementation + tests + review lanes visible in the task board, merged by the orchestrator.

### Phase 4 — Autonomy: loop termination, verification, planning
1. **Loop controller** (replaces the 8-step cap):
   - Budgets: max steps, wall-clock, output tokens per turn; hard stop with a reason surfaced in chat.
   - Stall detection: repeated identical tool calls, no-diff edit attempts, ping-ponging between two states → escalate (re-plan prompt or stop-and-ask).
   - Completion criteria: task ends only when (a) the model asserts done, **and** (b) the verification gate passes.
2. **Verification gate**: after code changes, auto-run the relevant checks (tsc/lint/tests — configurable, learned from the repo's scripts); failures are fed back as diagnostics for self-repair (bounded retries, e.g. 3), then escalated to the user.
3. **Diagnostics feedback**: parse tsc/eslint/pytest output into structured diagnostics (file, line, message) stored server-side; Problems dock + agent tools (`get_problems`); fixer subagent consumes them.
4. **Plan mode as a state machine**: `/plan` produces a structured plan object (steps, files, acceptance criteria, risk) persisted server-side; execution tracks per-step status; plan dock shows live progress; re-planning is an explicit transition, not a silent drift.
5. **Reflection step**: cheap pass after every N steps ("what's blocked? what's the next best action?") using the small fast model.

**Exit criteria:** long tasks terminate with a reason, self-repair from real compiler/test errors, plan execution is visible and steerable.

### Phase 5 — Context, retrieval, and speed
1. **Token accounting**: count tokens per message/tool result against `num_ctx`; compact when >70%.
2. **Context compaction**: summarize old turns/tool outputs (small model), keep a pinned "current task state" block — port + actually wire the Python `ContextBudgeter` design.
3. **Retrieval**: Ollama embeddings (endpoint already exists, unused) over chunked repo files → vector store (SQLite + cosine); agent gets a `search_semantic` tool; `@`-mention search becomes hybrid (substring + semantic).
4. **Faster search**: replace the naive substring walk with ripgrep (`rg --json`) and add an AST-lite index (tree-sitter for defs/references) for `find_definition`/`find_references` tools.
5. **Streaming perf**: server emits deltas coalesced per frame (~30 Hz); client store applies patches without re-rendering docks.

**Exit criteria:** hour-long sessions stay within context with compaction, semantic search finds relevant code, streaming stays smooth with docks open.

### Phase 6 — Free-model fleet + Kilo deep integration
1. **Provider registry**: Ollama (native), llamacpp/vLLM (OpenAI-compat), plus free-tier remote APIs (OpenRouter `:free` models, Groq free tier, Gemini free tier) — all optional, disabled in Local-Only privacy mode.
2. **Router**: capability + latency aware — per-role assignment (coding/review/fast/docs/enhance), automatic fallback chain (local → fast remote → error), `route_info` surfaced in chat; benchmark/capability probes already exist (`/api/ollama/capability-test`) — promote them into a router health table.
3. **Kilo ACP sessions** (port from Python `kilo_acp.py`): persistent ACP session over JSON-RPC instead of one-shot CLI runs — session resume, fork, mode/model switching mid-task, server-side permission requests mapped into our approval flow, Kilo as an *alternative subagent runtime* (a Kilo worker in the task board).
4. **Rules & memory**: read `AGENTS.md`, `.kilocode/rules/`, `.kilo/skills/` into the system prompt (rules already partially read); add a project memory service (facts the agent learns, persisted, editable in a dock).
5. **MCP client**: real MCP support (not just config writing) — expose configured MCP servers' tools into the agent tool registry; Kilo's MCP manager stays the config UI.

**Exit criteria:** model-agnostic fleet with automatic fallback, Kilo usable as a persistent subagent, MCP tools callable in-loop.

### Phase 7 — Reliability, persistence, polish
1. **Server-side sessions**: SQLite (mirror of Python `storage/db.py`): sessions, messages, tasks, tool calls, usage, audit; localStorage becomes a cache; resume any session after restart.
2. **Checkpoints**: content-addressed snapshots before every mutation (port Python `checkpoints.py`); timeline dock with restore-all/per-file, diff-against.
3. **Audit log**: every tool dispatch redacted + queryable dock.
4. **Automation** (port `automation/`): file-changed → lint, interval → test run, manual recipes; results feed Problems + agent.
5. **Resumable streams**: agent turns persist their state so a page reload mid-task reattaches instead of losing the run.
6. **Hooks**: user-defined pre/post tool hooks (format-on-edit, deny patterns, notifications).

### Phase 8 — Differentiators (post-1.0 ideas)
- **Cost/latency HUD** per turn (tokens, model, ms) in the status bar.
- **Image input** (screenshots → UI fix tasks) via multimodal Ollama models.
- **Spec-driven workflows**: issue/PRD file → plan → parallel lanes → PR with generated description.
- **Voice steering** of the orchestrator.
- **Agent marketplace**: import Kilo skills / MCP packs per project.
- **Multi-root workspaces** and remote container workspaces.

---

## 4. Feature parity table

| Capability | Cursor | Claude Code | Cline | KALI today | KALI after plan |
|---|---|---|---|---|---|
| Chat-first, tools-in-chat | Yes | Yes (CLI) | Yes | No (sidebar) | Phase 1 |
| Real terminal + agent reads it | Yes | Yes | Yes | No | Phase 2 |
| Diff-based edits, reviewable patches | Yes | Yes | Yes | Display-only | Phase 2 |
| Parallel subagents / task board | Partial | Yes | Partial | No | Phase 3 |
| Loop budgets + termination reasons | Partial | Yes | Partial | Step cap only | Phase 4 |
| Self-verification (tests/lint in-loop) | Yes | Yes | Partial | Manual only | Phase 4 |
| Context compaction + semantic retrieval | Yes | Yes | Partial | No | Phase 5 |
| Free/local models + fallback router | No | No | Partial | Ollama+Kilo one-shot | Phase 6 |
| Persistent ACP (Kilo) sessions | — | — | — | One-shot CLI | Phase 6 |
| MCP tools in-loop | Yes | Yes | Yes | Config only | Phase 6 |
| Checkpoints/rollback timeline | Yes | Partial | Yes | Single backup | Phase 7 |
| Server-side session resume | Yes | Yes | Yes | localStorage only | Phase 7 |

---

## 5. Suggested build order (first 4 milestones)

> **Status: M1–M4 shipped and verified** (tsc clean, vite build clean, live E2E tested against Ollama `qwen2.5-coder:3b`). See §5.1 for what landed.

1. **M1 (Phase 1)** — chat-first layout + dock system + chat store refactor. Visible immediately, unlocks everything else's UI.
2. **M2 (Phase 2.1–2.3)** — node-pty terminal dock, `apply_patch` tool, permissions v2 + checkpoints.
3. **M3 (Phase 4.1–4.3)** — loop controller, verification gate, diagnostics feedback. This is what makes it *autonomous* rather than *looping*.
4. **M4 (Phase 3)** — orchestrator + worker pool + task board dock, per-role free-model routing.

Milestones 2–3 can partially overlap (different modules: `terminal/`+`agent/tools/` vs `agent/loop.ts`).

### 5.1 Shipped (M1–M4)

- **M1 — Chat-first layout**: sidebar removed from the agent view; `ChatAgentPane` is full-width. Developer tools moved into a resizable dock drawer (`client/src/components/DevDocks.tsx`) with a rail of tabs: files, terminal, subagents, context, git. Dock state persists in localStorage. Shortcuts: Ctrl+` terminal, Ctrl+B files.
- **M2 — Real terminal + safe patching**: `server/terminal.ts` (node-pty sessions with SSE stream/replay/input/resize, routes via `registerTerminalRoutes`); xterm.js TerminalDock with StrictMode-safe mount. `server/patch.ts` SEARCH/REPLACE parser/applyer with 3-tier matching (exact → line-trimmed → whitespace-stripped) and ambiguity detection, wired as the `apply_patch` tool. `server/texttools.ts` recovers tool calls the model emitted as fenced JSON text (essential for small free models like qwen2.5-coder:3b). Protected-path write guard blocks `.git`, `.env`, key/cert files, `node_modules`.
- **M3 — Autonomous loop**: step cap (24), wall-clock budget (10 min), token budget (80k), stall detection (3 identical step signatures → one nudge → terminate with `stall_detected`); every stop carries a `stopReason` detail. Verification gate on `end_turn` after changes: runs `tsc` (or py_tests preset), feeds diagnostics back for up to 2 repair cycles, emits `verification` SSE event shown in chat.
- **M4 — Subagent orchestrator**: `server/subagents.ts` — `POST /api/subagents/run` (goal → model-produced JSON plan → ≤4 subtasks → parallel workers, ≤3 concurrent, each a full agent turn via `/api/chat/stream` → review phase → status), `GET /api/subagents/status`, `POST /api/subagents/cancel`. Timeouts, task cap (20), cancel support. `client/src/components/SubagentsDock.tsx` task board: Ctrl+Enter launch, 2.5s polling, per-subtask status chips, review verdict, cancel.
- **Live E2E verification**: orchestrator ran a 2-subtask goal on `qwen2.5-coder:3b` (tool calls recovered from text), both workers completed with 2 tool calls each, review phase returned a verdict, created files verified on disk then removed.

## 6. Risks
- `node-pty` on Windows requires build tooling — pin prebuilt binaries, fall back to ConPTY via `@lydell/node-pty`.
- Ollama tool-calling quality varies by model — keep the Kilo fallback and add per-model tool-call validation (probes already exist).
- Diff fuzzy-matching is the highest-bug-risk component — build a corpus of patch tests first (good/bad SEARCH/REPLACE cases) before shipping autonomous mode.
- Migrating sessions from localStorage to SQLite needs a one-time import path so users keep history.
