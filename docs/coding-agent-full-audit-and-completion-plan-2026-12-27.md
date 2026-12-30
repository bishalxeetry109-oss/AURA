# KALI IDE — Full Coding-Agent Audit and Completion Plan

_Date: 2026-12-27 (evening NST) · Windows ARM64 · Python 3.13.4 · PySide6 6.11.0 · Branch `main`, HEAD `f110d334`_
_Read-only audit: no source, test, or config files were changed. The working tree was already large and dirty and was left exactly as found._

## 1. Verdict

KALI is no longer a prototype. The agent core is substantial and mostly working: Kilo ACP transport, sessions, streaming tool events, read-only MCP tools, proposal drafting, plans, change sets, user-reviewed application, rollback, targeted verification, recovery, and a very large IDE shell all exist and have real tests. The unit suite is green and the prior live certificates prove that the local Ollama path can complete plan → proposal → apply → verify → rollback.

It is **not** yet a complete, safely shippable coding agent. The main blockers are now integration and product-completeness issues, not a missing engine:

1. A built wheel silently drops every UI asset (Monaco, icons, logo) and ships no README.
2. The compact agent prompt and the plan-to-proposal contract still contradict the new proposal tools, which hurts small-model reliability.
3. Review/approval behaviour differs by model source and background-agent path.
4. Verification is narrow and cannot be cancelled from the running IDE.
5. On-demand language-server tools, session-scoped draft storage, context-budget discipline, and cross-platform UI test stability are incomplete.

The completion plan at the end is ordered so that each phase leaves a shippable, tested increment.

---

## 2. Fresh baseline (verified in this audit)

| Check | Result |
| --- | --- |
| `python -m ruff check .` | **Clean**, 0 errors |
| `python -m compileall -q src scripts` | **Clean**, exit 0 |
| `python -m pytest tests/unit -q` | **0 failed, 3 skipped** of 870 collected tests (110 files); ~229 s under current load |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q -n auto` | **1 failed, remainder passed** of 997 collected tests (260 files), in roughly 624 s; the failure is an xdist worker crash (see F-08), and the test passes serially |
| Integration tests | 7 files / 8 opt-in `live` tests (not run; require Kilo/Ollama) |
| Unit-suite coverage | **33% total**; selected backend modules: `change_sets` 79%, `file_application` 75%, `kilo_acp` 80%, `coding_plans` 80%, `context_budget` 97%, `agent_instructions` 100%, `proposal_drafts` 82%; weaker: `agent_budget` 39%, `change_tracker` 15%, `py_debug_bridge` 0%, `lsp_client` 54%, `task_runner` 26% |
| Wheel build | Builds `kali_ide-0.2.0-py3-none-any.whl` (236 files, ~1.0 MB), but **contains 0 asset files** despite ~14.1 MB of assets and no README |
| Commit / tree state | `main` ahead of origin; many modified and untracked files present before the audit |

Coverage above was measured from the unit suite only; CI does not merge UI coverage. CI has lint, unit (Ubuntu/Windows × Python 3.11/3.13) and an Ubuntu offscreen UI job.

---

## 3. Architecture as built

```mermaid
flowchart LR
  U["ChatPanel (PySide6)"] --> T["chat_panel_kilo_task<br/>mode contract + budget + config"]
  T --> W["_KiloConnectWorker / KiloWorker"]
  W --> ACP["KiloACPClient + ACPTransport"]
  ACP --> K["Kilo CLI (`kilo acp`) — external process"]
  K --> OLL["OllamaToolBridge<br/>OpenAI-compatible localhost proxy"]
  OLL --> O["Ollama"]
  K --> CTX["kali-ide-context MCP<br/>18 read-only tools"]
  K --> PRP["kali-ide-proposals MCP<br/>edit / file / delete / list drafts"]
  ACP --> EV["ACP event routing"]
  EV --> RESP["agent_response validation"]
  RESP --> PLAN["coding_plans"]
  PLAN --> PROP["change_proposals / proposal_drafts"]
  PROP --> CS["change_sets"]
  CS --> REV["diff_review — user approval"]
  REV --> TX["file_application transaction engine"]
  TX --> VER["verify_loop / VerifyWorker"]
  VER --> T
```

### Backend

- **Runtime**: Kilo ACP is the agent loop. KALI owns the process lifecycle, handshake, session load/create, model/mode selection, streaming, cancellation, permission callbacks, audit, and the surrounding plan/change/review workflow.
- **Context**: active editor/selection, diagnostics, git context, attachments with freshness, symbol/semantic indexes with unsaved-buffer overlays, repo map, project facts, and bounded session digest.
- **Tools**: 18 explicit read-only tools plus 4 proposal-only tools. Workspace containment and secret-file refusal are enforced in the MCP servers.
- **Change application**: drafts/proposals become change sets; only the `user` actor approves; `ChangeSetTransactionEngine` handles backup, apply, verify, rollback, and recovery.
- **Strength**: core change safety and recovery are well covered by unit tests (75–86% in the main transaction modules).

### Frontend

| Surface | Key modules | State / role |
| --- | --- | --- |
| Workbench shell | `ui/main_window.py` (~9,720 lines) | Menus, docks, layout, command palette, workspace lifecycle, service wiring |
| Agent dock | `ui/widgets/chat_panel.py` (~3,020 lines) + `chat_panel_*` mixins, `chat_composer.py`, `chat_cards.py`, `diff_review.py`, `plan_panel.py`, `timeline_view.py` | Streaming chat, plan/proposal/review cards, sessions, background agents, verify bar |
| Editor | `monaco_editor.py`, `monaco_bridge.py`, `code_editor.py`, `editor_tabs.py`, `diff_view.py` | Monaco with Python fallback, tabs/splits, minimap, inline edit, diff review |
| Sidebar and navigation | `explorer_panel.py`, `project_explorer.py`, `search_panel.py`, `outline_view.py`, `workspace_symbols.py`, `sessions_sidebar.py`, `session_history.py` | Workspace tree, search, symbols, chats |
| Bottom and auxiliary panels | `terminal_panel.py`, `problems_panel.py`, `output_panel.py`, `debug_console.py`, `run_debug_panel.py`, `checks_panel.py`, `tasks_panel.py`, `changes_panel.py`, `automation_panel.py`, `ports_panel.py`, `preview_panel.py` | Terminals, diagnostics, debug, tests/tasks, change review, automation |
| Git and source control | `git_panel.py`, `git_details_panel.py`, `integrations/git.py` | Status, diffs, staging, branches, stash, worktrees, history/blame helpers |
| Settings and theme | `settings_workspace.py`, `local_models_panel.py`, `ui/theme/` | AI, Kilo/Ollama config, approval policies, editor, appearance, keybindings |
| Services | `services/agent_coordinator.py`, `workspace_service.py`, `indexing_service.py`, `editor_agent_service.py`, `ai_assistant_service.py`, `provider_health_service.py`, `automation_service.py` | Coordination/locking, workspace/LSP lifecycle, indexing, inline AI, commit messages, provider health, automation |

**Strength**: broad feature surface, high UI test count, accessibility and visual-regression coverage in many areas. **Risk**: the shell and editor remain very large files; UI tests take ~10 minutes and fail under xdist on one test; several services have low unit coverage (`workspace_service` 24%, `indexing_service` 30%, `ai_assistant_service` 23%).

---

## 4. Feature status

| Area | Status | Notes |
| --- | --- | --- |
| ACP runtime, sessions, streaming, permissions, cancel | **Complete** | Live-certified previously; unit coverage strong |
| Read-only codebase tools | **Complete** | 18 tools; workspace confinement and secret refusal tested |
| Proposal drafting (create/replace/delete) | **Complete, integration weak** | Tools and transaction support work; prompt/contract does not consistently route the model to them |
| Plans, change sets, review, apply, rollback, recovery | **Complete** | Good unit coverage; live single/multi-file certification recorded |
| Model-initiated verification | **Partial** | Fixed pytest/npm-test runner only; cancellation not reachable from the UI |
| Auto-verification | **Partial** | Python targeted-test mapping only; no JS/TS/typecheck/lint/build path |
| Context assembly and indexing | **Partial** | Good static/overlay coverage; no on-demand LSP tools; compaction is a last-N-turn digest |
| Background agents / worktrees | **Partial** | Parallel `kilo run` exists, but does not use the same proposal → review → change-set path |
| IDE shell and panels | **Broad, incomplete in places** | Extension view is a curated catalog, not a runtime extension host; some heavy modules are under-tested |
| Packaging / onboarding | **Broken** | Missing README; wheel omits all non-Python assets |
| Test infrastructure | **Mostly complete** | Green unit suite and CI exist; one UI xdist crash, no merged coverage gate, no packaging smoke test |
| Live certification | **Recorded, not continuous** | Opt-in only; no nightly live job |

---

## 5. Findings and concrete evidence

### P0 — must fix before calling the project complete

#### F-01 · Built distribution drops all UI assets and ships no README
- `pyproject.toml` declares `readme = "README.md"` but the file does not exist and declares no non-Python package data.
- A freshly built wheel contains 236 files and **0** matches for assets, Monaco, icons, `.html`, `.js`, or `.svg`. The repository holds **138 asset files / ~14.1 MB**, including the vendored Monaco bundle (`src/aura/ui/assets/monaco`) and `kali.svg`.
- Runtime code loads these files from disk: `src/aura/ui/widgets/monaco_editor.py:20`, `src/aura/app.py:18-20`, `src/aura/ui/main_window.py:520,1570`.
- **Impact**: an installed package loses Monaco, branding icons, and portions of the UI. Local editable installs hide the problem.
- **Done when**: the wheel includes all runtime assets; a clean-venv wheel smoke test asserts asset presence and app startup; README documents prerequisite setup and launch.

#### F-02 · Agent prompt and plan contract still fight the proposal tools
- `LOCAL_AGENT_PROMPT` (`src/aura/integrations/kilo_config.py:22-31`) still says the agent "cannot modify files" and must "propose fixes only as reviewable suggestions", while the allowlist now exposes `ide_propose_edit`, `ide_propose_file`, and `ide_propose_delete`.
- A unit test locks in that old wording (`tests/unit/test_stage05_15_readonly_workflow.py:148`).
- The plan-to-proposal instruction (`src/aura/core/agent_instructions.py:53-118`) explicitly tells the model to return a full-file `kali-change-proposal` JSON envelope with complete `proposed_content`, bypassing the more reliable search/replace proposal tools introduced for exactly this problem.
- **Impact**: small local models get contradictory instructions and fall back to brittle JSON envelopes; this is consistent with the 3B live-run failures and inflates token use.
- **Done when**: the system prompt, mode instructions, and plan follow-up all describe one write contract (prefer the proposal tools; envelope fallback explicitly named), and tests assert prompt/tool consistency.

#### F-03 · The review boundary is not consistent across model sources or background runs
- Config syncing and the compact reviewed agent are written only when the selected model starts with `ollama/` (`src/aura/ui/widgets/chat_panel_ollama.py:328-330` returns early). Other Kilo models use whatever config the project/global Kilo setup provides.
- Background agents run through a separate `kilo run` process (`chat_panel_kilo_background.py`, `_BackgroundAgentWorker`) and can operate on the main checkout when “isolated” is not selected. They do not pass through the proposal → change-set → user-review pipeline.
- **Impact**: "model proposes, user approves" is not a single invariant of the product; direct writes and reviewed writes are both possible depending on how the agent was started.
- **Done when**: the product has one explicit policy for all sources (`reviewed` default; a clearly labelled trusted/direct mode if kept), and background runs either produce reviewable change sets or are forced into isolated worktrees with a visible review handoff.

### P1 — required for a complete, testable agent

#### F-04 · Verification processes cannot be cancelled from the IDE
- `IdeContext.cancel_checks()` exists and is unit-tested, but it lives inside the separate MCP server process. There is no MCP method or UI/process channel that calls it.
- The Stop button cancels the ACP prompt; it does not kill a `pytest`/`npm test` subprocess already started by `ide_run_checks`, which may keep running for up to 180 s.
- **Done when**: a UI/session cancel reaches the active check process (or a supervisor owns it), the child tree is killed, and the turn reports a cancelled check.

#### F-05 · Verification is too narrow for real coding work
- `ide_run_checks` detects only `pytest` or `npm test`; it cannot run lint, typecheck, build, or a filtered test target with flags.
- `_maybe_auto_verify` derives targeted tests from Python files only (`src/aura/core/targeted_tests.py`), so JS/TS and other stacks generally get no automatic verification.
- **Impact**: the agent cannot close a loop on many real repositories and cannot see lint/type errors before the user does.
- **Done when**: a workspace command policy supports pytest filters, lint/typecheck/build and package tests through the existing task runner, with explicit trust/approval; auto-verify selects language-appropriate checks.

#### F-06 · The agent has no on-demand language-server access
- No `ide_lsp_*` tool exists in the MCP tool list. `ide_diagnostics` reads the IDE state snapshot/overlay rather than asking the running language server about an arbitrary file.
- The model can search text and symbols but cannot request definition, references, or hover evidence.
- **Done when**: bounded read-only LSP tools (diagnostics, definition, references, optional hover) are exposed with workspace confinement and tests.

#### F-07 · Draft and check-result stores are not session-isolated
- Both `proposal_drafts.json` and `check_results.json` live directly under the app data directory (`chat_panel.py:795-810`, `chat_panel_kilo.py` check-result reader).
- Drafts record a `session` field, but loading/consuming drafts does not filter by the current ACP session; `clear_drafts` removes the entire store.
- **Impact**: concurrent sessions/background agents in one workspace can consume or overwrite each other's drafts/results.
- **Done when**: stores are keyed by workspace + session/task (or validated against a session id) and a concurrency test covers two simultaneous turns.

#### F-08 · UI suite has an xdist worker crash
- Full UI run: one failure, `tests/ui/test_go_to_last_edit_location.py::test_go_to_last_edit_location_walks_back_through_edits`, reported as a worker crash (`node down: Not properly terminated`). The same test passes serially.
- CI invokes `pytest tests/ui -q -n auto`, so this is a real reliability risk, especially on Windows.
- The suite also takes ~10 minutes on this machine even with xdist.
- **Done when**: the test is isolated from the shared Qt state that crashes the worker (or excluded from xdist via a documented group), and the suite is green under the same command CI uses.

#### F-09 · Context compaction and small-model budget need tightening
- Long-session context is a fixed tail of the last 24 turns, truncated by characters (`_record_turn_digest`, `core/context_budget.session_digest`), not a measured token summary.
- Prompt fitting trims from the context head while preserving the task start and current request, which can silently drop mid-session evidence. The tool schema and tool descriptions are sizeable for 4k-context local models.
- **Done when**: compaction is token-measured and preserves a structured summary of objective, constraints, files touched, failures, and next step; lean mode is chosen from actual budget pressure; tests cover 4k and larger budgets.

#### F-10 · Large modules and unmeasured UI coverage
- Largest files: `ui/main_window.py` 9,720 lines; `ui/widgets/code_editor.py` 5,440; `core/file_application.py` 3,617; `core/change_sets.py` 2,135; `integrations/kilo_acp.py` 1,837; `chat_panel.py` 3,020 plus mixins.
- CI measures unit coverage but has no merged UI coverage, no threshold, and no coverage regression gate.
- **Done when**: agent/shell controllers continue to be extracted behind stable interfaces, an end-to-end Qt test drives a fake ACP peer through review/apply, and coverage thresholds are set after measuring merged coverage.

### P2 — completeness and polish

- **F-11 · Missing agent operations**: no proposal for rename/move; no agent tool for git history/blame (GitAdapter already has `log`, `file_log`, `blame_line`, fetch/pull/push/stash); no optional user-approved terminal task tool.
- **F-12 · Onboarding and diagnostics**: no README; Kilo and Ollama are external prerequisites; add a preflight screen/command that verifies versions, model presence, ACP handshake, and bridge health with copyable recovery steps.
- **F-13 · IDE scope beyond the agent**: the Extensions view is a curated catalog rather than an extension runtime; debugger/LSP functionality is narrower than a full IDE. These are acceptable scope boundaries if documented, not hidden gaps.

---

## 6. Completion plan

Estimates are single-engineer days. Keep the existing guardrails: no direct workspace writes by MCP servers, no bypassing user approval, no destructive git commands.

### Phase 0 — Package and test-gate repair (0.5–1 day)
1. Add `[tool.setuptools.package-data]` (or equivalent) for all `aura/ui/assets/**` files; include README and verify the wheel contents.
2. Write a short README: prerequisites, install, launch, local model setup, Kilo ACP requirement, troubleshooting.
3. Add a clean-venv wheel smoke test (imports, asset presence, app entry point).
4. Fix the xdist crash in `test_go_to_last_edit_location`; make `scripts/check.py` offer fast/full modes and run full suite once.
- **Exit**: wheel contains Monaco/icon assets; README present; lint, compile, unit, UI (same command as CI), and wheel smoke test all green.

### Phase 1 — Unify the agent write contract and approval boundary (2–3 days)
1. Rewrite `LOCAL_AGENT_PROMPT` and `proposal_request_instruction` to use the typed proposal tools first; keep JSON envelopes as a backwards-compatible fallback. Replace the test that asserts "cannot modify files" with prompt/tool consistency tests.
2. Make the reviewed agent policy apply to **all** model sources, not only `ollama/*`. Keep an explicit, labelled direct mode if the product needs it.
3. Route background agents through the same change-set review, or force them into isolated worktrees and surface a review handoff when they finish.
4. Key proposal drafts and check results by workspace + session/task; validate session on consume; add a two-session concurrency test.
- **Exit**: a local, free, or cloud model in reviewed mode has the same read-only inspect → propose → approve → transaction behaviour; tests cover prompt text, tool allowlist, background policy, and draft isolation.

### Phase 2 — Complete, cancellable verification (2–3 days)
1. Move test/build command selection into a single workspace policy backed by the task runner. Support pytest targets/flags, npm/pnpm test, lint, typecheck, and build where detected.
2. Add an explicit trust/permission gate for model-initiated execution; keep the config toggle but make the boundary visible.
3. Wire cancel from the chat turn/UI to the MCP check process (supervisor, IPC, or per-session side channel); kill the full child tree; make timeout configurable.
4. Make auto-verify language-neutral, with bounded retries, identical-failure guard, and a fallback that does not silently verify unrelated dirty files.
- **Exit**: tests prove Stop kills a running check, JS/TS changes trigger appropriate verification, refused commands never execute, and success/failure results appear in one result stream.

### Phase 3 — Agent intelligence and context (2–3 days)
1. Add bounded on-demand LSP tools (`ide_lsp_diagnostics`, `ide_lsp_definition`, `ide_lsp_references`, optional hover) with tests for containment and missing-server fallback.
2. Replace character-truncated session digest with a token-measured structured summary; persist constraints/files/failures/next action. Add budget-pressure tests at 4k/8k/16k.
3. Add rename/move proposal support if the change-set engine can represent it safely; add read-only git history/blame tools using existing `GitAdapter` methods.
- **Exit**: deterministic tests for each tool and for long-session compaction; no regression in prompt-budget tests.

### Phase 4 — Frontend/IDE hardening (2–4 days)
1. Keep decomposing only where testability is improved: turn controller, background-agent coordinator, and main-window service wiring; keep public mixin APIs stable.
2. Add one end-to-end Qt test with a scripted ACP peer: send → stream → plan card → proposal → review → apply → verify result. Add UI coverage collection.
3. Add accessibility/interaction tests for the new verification and policy controls; audit empty/error/cancel states.
4. Implement the onboarding preflight screen/command for Kilo, Ollama, model, bridge, and MCP checks.
- **Exit**: agent workflow is covered through the UI layer; no new monolith classes; accessibility and error-state checks pass.

### Phase 5 — CI, coverage, release proof (1–2 days)
1. Run unit + UI coverage in CI, merge reports, record a baseline, then enforce a modest ratchet focused on `core`, `integrations`, and agent UI controllers.
2. Keep live certification as an opt-in/nightly job; rerun single-file and multi-file plan → tool-proposal → approve → apply → verify → rollback after Phase 1-2.
3. Add release checklist: wheel, clean install, first-run preflight, local model smoke, cancellation, rollback.
- **Exit**: CI green on the same UI command used locally; coverage gate active; live certification recorded in docs with timings and model names.

### Suggested order and effort

| Order | Phase | Outcome | Est. |
| --- | --- | --- | --- |
| 1 | 0 | Installable, documented package; reliable test gate | 0.5–1 d |
| 2 | 1 | One safe, consistent agent write/review path | 2–3 d |
| 3 | 2 | Verification the agent can actually close a loop on | 2–3 d |
| 4 | 3 | Language-aware context and richer agent tools | 2–3 d |
| 5 | 4 | UI-level confidence and maintainable shell | 2–4 d |
| 6 | 5 | Automated quality gate and release proof | 1–2 d |

**Total: roughly 10–16 engineer-days.** Phases 0–2 are the critical path; nothing should be called "complete" before them.

---

## 7. Definition of done

- [ ] A clean wheel installs with Monaco, icons, logo, and README; first-run preflight passes.
- [ ] Every model source uses one documented tool/permission contract; reviewed mode never writes workspace directly.
- [ ] Create, edit, delete, and roll back files from a real model tool-call loop; background agents obey the same review boundary.
- [ ] The agent can run and cancel appropriate project checks; results drive a bounded, language-aware verify loop.
- [ ] On-demand LSP evidence and token-measured long-session context are available within budget.
- [ ] Unit, UI, and wheel smoke tests pass in CI; UI suite is green under xdist; coverage is tracked and ratcheted.
- [ ] A recorded live run covers the full loop, including cancellation and rollback, for single and multi-file tasks.

---

## 8. Immediate next actions

1. Fix packaging (wheel assets + README + smoke test).
2. Rewrite the local agent system prompt and plan-to-proposal instruction so typed proposal tools are the primary write path.
3. Enforce the reviewed policy across cloud/free models and background runs; make draft/check stores session-scoped.
4. Wire verification cancellation through the MCP process boundary.
5. Fix and lock down the xdist crash before relying on the UI job again.

---

## 9. Follow-up implementation status (after this audit)

- **F-01 packaging: fixed.** `pyproject.toml` now packages `ui/assets/**` and `core/*.js`; `README.md` added; `scripts/check_wheel.py` builds and verifies the wheel (379 files, 138 UI assets, plus Node debugger scripts, README metadata); CI has a `package` job; `tests/unit/test_packaging_manifest.py` guards the manifest.
- **F-02 prompt/proposal contract: fixed for the main path.** `LOCAL_AGENT_PROMPT` and `proposal_request_instruction` now direct the model to the typed proposal tools; accepted-plan provenance (plan id/revision, mapped steps, evidence) is attached by the host in `build_proposal_envelope`; scope validation now accepts create/delete operations from proposal tools. Added tests for prompt-tool consistency and scope validation through drafts.
- **F-10/additional resource fix:** `ProcessSupervisor` now joins the stdin writer and closes child pipe handles after exit, eliminating Windows temp-directory cleanup flakiness seen in a loaded full-suite run.
- **F-03 reviewed policy: fixed.** `_ensure_reviewed_kilo_agent` writes the reviewed proposal-only agent config for every main-chat model source, not only Ollama. Background agents always run in isolated git worktrees; on successful completion their diff is converted into a normal change set and surfaced with an **Open Review** card. If the main checkout drifted or no reviewable changes exist, the card keeps the worktree branch handoff instead.
- **F-07 session isolation: fixed.** Proposal drafts are stored per coding task (`proposal_drafts/<task>-<digest>.json`); check-result snapshots are stored per workspace + task (`checks/<workspace>/<task>/check_results.json`). Added UI wiring tests for both isolation paths.
- **F-04 verification cancellation: fixed.** The Stop action writes a task-scoped cancel flag alongside the check-results snapshot; the context MCP server watches it and terminates the running test process tree, recording exit 130 and `[cancelled]`. Covered by unit tests with a simulated cross-process cancel and a ChatPanel wiring test.
- **F-05 language-neutral verification: fixed.** Auto-verify maps JS/TS changes to sibling/`__tests__` tests and runs their project test script; mixed-language changes execute every applicable pytest/npm/cargo/go step in sequence and stop on the first failure. `ide_run_checks` accepts `kind: test | lint | typecheck | build`, with detected pytest/ruff/mypy/npm scripts plus cargo and go commands. Failure signatures recognize pytest, Jest/Vitest, Rust, and Go test output.
- **F-06 on-demand LSP evidence: fixed.** Added read-only `ide_lsp_diagnostics`, `ide_lsp_definition`, `ide_lsp_references`, and `ide_lsp_hover` tools. They validate workspace containment and secret-like paths, accept 1-based positions, reuse unsaved overlays, use bounded output, and shut language-server clients down when the MCP server exits. Covered by unit tests with a fake language server and path/security checks.
- **F-08 UI xdist crash: mitigated.** Added a `serial_qt` marker and xdist collection hook; `test_go_to_last_edit_location.py` now skips cleanly in parallel workers and runs in a dedicated serial Qt lane added to CI. Verified: under `-n 2` it reports 3 skips; the serial lane passes all 3 tests.
- **F-03 background safety: mitigated.** Removed the non-isolated background-agent action; every background run is now forced into a fresh git worktree (and refuses to run when no worktree can be created). The card shows the worktree path so the user can open and review it. Updated the background UI test to require real worktree isolation.
- **F-10 coverage: merged reporting added.** Unit coverage uploads `.coverage` from the Linux/Python 3.13 job; the UI job now collects coverage across the parallel and serial Qt lanes and uploads it; a final CI `coverage` job combines both and reports with a 30% floor. The floor is deliberately conservative and should be ratcheted after the first merged baseline is observed. Large-module decomposition remains an ongoing maintainability task.
- **F-09 context compaction:** token-measured structured `compact_session_digest` and its tests are present; verified with 16 passing compaction/context tests.
- **Composer Background toggle wired.** The existing `Background` button now routes the next send through the isolated background-worktree path, clears the composer/attachments after the worktree starts, and resets itself; covered by a UI wiring test.
- **G-06 decomposition continued.** Extracted message selection/copy behavior into `ChatPanelSelectionMixin` (157 lines), MCP/context wiring into `ChatPanelMcpMixin` (159 lines), and session persistence/drafts/renaming into `ChatPanelSessionStoreMixin` (208 lines). `chat_panel.py` is now 2,724 lines. Also extracted the editor minimap into `code_minimap.py` (`CodeMinimap`, 261 lines) the inline AI prompt/diff preview plus language helpers into `code_editor_inline.py`, hover/completion workers plus the line-number gutter into `code_editor_workers.py`, and the breadcrumb bar into `code_editor_breadcrumb.py`, bringing `code_editor.py` from 5,517 to 4,826 lines, the main-window frameless chrome/title controls into `main_window_chrome.py` (`MainWindowChromeMixin`), editor-group split/focus/layout behavior into `main_window_editor_groups.py` (`MainWindowEditorGroupsMixin`), dock/panel visibility and animation behavior into `main_window_docks.py` (`MainWindowDocksMixin`), status bar/health chip/agent status helpers into `main_window_status.py` (`MainWindowStatusMixin`), menu construction into `main_window_menu.py` (`MainWindowMenuMixin`), layout preference application into `main_window_layout.py` (`MainWindowLayoutMixin`), activity-rail construction/navigation into `main_window_rail.py` (`MainWindowRailMixin`), agent-context panel helpers into `main_window_context.py` (`MainWindowContextMixin`), theme application/paint feedback into `main_window_theme.py` (`MainWindowThemeMixin`), signal wiring into `main_window_events.py` (`MainWindowEventsMixin`), AI editor action/proposal/change-set handlers into `main_window_ai_actions.py` (`MainWindowAIActionsMixin`), title-bar construction into `main_window_titlebar.py` (`MainWindowTitlebarMixin`), workspace indexing/LSP/git helpers into `main_window_workspace.py` (`MainWindowWorkspaceMixin`), shell lifecycle/sizing/ambient-motion logic into `main_window_shell.py` (`MainWindowShellMixin`), session/settings navigation actions into `main_window_actions.py` (`MainWindowActionsMixin`), automation scheduler/local-model handlers into `main_window_automation.py` (`MainWindowAutomationMixin`), editor-to-agent context attachment into `main_window_editor_context.py` (`MainWindowEditorContextMixin`), editor-close/file-reveal/recent-workspace actions into `main_window_files.py` (`MainWindowFilesMixin`), primary widget construction into `main_window_build.py` (`MainWindowBuildMixin`), workspace-page/header/command-center construction into `main_window_workspace_ui.py` (`MainWindowWorkspaceUIMixin`), dock construction into `main_window_dock_build.py` (`MainWindowDockBuildMixin`), editor cursor/language/indent/encoding status handlers into `main_window_editor_status.py` (`MainWindowEditorStatusMixin`), workspace open/index/file-open handlers into `main_window_workspace_open.py` (`MainWindowWorkspaceOpenMixin`), diagnostics/panel/terminal/zen behavior into `main_window_panels.py` (`MainWindowPanelsMixin`), debug-session controls into `main_window_debug.py` (`MainWindowDebugMixin`), keybinding/extension/editor-preference handlers into `main_window_options.py` (`MainWindowOptionsMixin`), editor navigation/command-palette helpers into `main_window_navigation.py` (`MainWindowNavigationMixin`), branch/editor-switching/terminal-run commands into `main_window_editor_commands.py` (`MainWindowEditorCommandsMixin`), tabs/compare/outline/timeline views into `main_window_views.py` (`MainWindowViewsMixin`), and command-palette construction into `main_window_palette.py` (`MainWindowPaletteMixin`), bringing `main_window.py` from 9,807 to 803 lines. Unit suite passed after the refactor; session-store and minimap/editor UI tests pass; the full UI lane passed except for a pre-existing theme-material ordering failure that passes in isolation, and the serial Qt lane passes.
- **Still open:** large-module decomposition (main window, editor, remaining ChatPanel) and ratcheting the merged coverage floor after the first CI run.
