# KALI — Coding Agent Integration Architecture Audit

_Date: 2026-12-27 (snapshot ~10:37 NST) · Host: Windows ARM64, Python 3.13.4, PySide6 6.11.0, httpx 0.28.1, Kilo CLI 7.8.40, Ollama 0.40.21_
_Scope: read-only audit of the existing KALI IDE agent path, one small repair, and a prioritised register._
_No commits, pushes, resets, cleans, stashes or branch switches were performed._

> **Closure:** every gap in this register (G-04…G-13, G-16) was repaired and re-verified with
> tests; see [`docs/coding-agent-integration-closure-2026-12-27.md`](coding-agent-integration-closure-2026-12-27.md)
> for the closeout evidence, the live multi-file certification pass, and the remaining
> model/hardware limits.

> **Concurrency notice.** The working tree was being edited by another agent during this audit
> (`chat_panel.py`, `chat_panel_kilo.py`, `chat_workers.py`, `chat_panel_ui.py`, `flow_layout.py`,
> `tokens.py`, `chat_qss.py`, `sessions_sidebar.py`, `chat_composer.py`, `chat_cards.py`,
> `starter_tile.py`, `main_window.py`, `app.py`, `ollama_tool_bridge.py` — mtimes 10:09–10:35).
> Every finding below is a snapshot. Claims that depend on moving code are marked
> **snapshot-verified** and should be re-read before acting. One repair was made in
> `flow_layout.py` (last modified 10:28, untouched at edit time).

---

## 1. Repository state (Section 1)

| Item | Value |
| --- | --- |
| Branch / HEAD | `main`, `2cf13abe` (unchanged, ahead of origin/main by 14) |
| Working tree | dirty: 60 modified, 617 untracked entries (large pre-existing body of untracked work) |
| Python package | `src/aura` (`kali-ide`), entry `aura.app:main` |
| Test infra | `tests/unit` (pytest), `tests/ui` (offscreen Qt), `tests/integration` (opt-in live) |
| Lint / compile | `python -m ruff check src scripts tests` → all checks passed |
| Agent runtime | Kilo ACP (`aura.integrations.kilo_acp`) — only runtime |
| Model bridge | `aura.integrations.ollama_tool_bridge` (localhost OpenAI-compatible proxy) |
| Read-only tools | `aura.integrations.ide_context_server` (MCP stdio, 13 tools) |
| Prior audits present | `docs/coding-agent-investigation-2026-12-26.md`, `docs/stage-06-8-coding-agent-audit.md`, `docs/stage-06-9-live-proposal-certification.md`, `docs/stage-06-9-1-native-tool-call-certification.md` |

---

## 2. Actual architecture map (Sections 2, 3)

```
MainWindow (ui/main_window.py)
 ├─ ChatPanel (ui/widgets/chat_panel.py, ~4640 lines + mixins)
 │   ├─ chat_panel_ui.py        widget construction (composer, header, selector row, strip)
 │   ├─ chat_panel_kilo.py      Kilo task start, session sync, verify loop, context bindings
 │   ├─ chat_workers.py         KiloWorker (thread), _KiloConnectWorker, _KiloControlWorker,
 │   │                           _VerifyWorker, index workers
 │   ├─ chat_cards.py           thought/tool/fan-out/background-agent cards
 │   ├─ chat_composer.py        input, @-mentions, slash autocomplete
 │   └─ diff_review.py / plan_panel.py   ChangeSet review dialog, plan rail
 ├─ EditorAgentService (services/editor_agent_service.py)  Ctrl+K inline edit → diff preview
 ├─ ChangeSetReviewDialog / _open_change_set_review (main_window.py)
 └─ _attach_workspace_context(kind)  active_file / editor_context / diagnostics /
      selection / git_diff / workspace / kilo_rules  → chat_panel.attach_context()

Services: agent_coordinator, workspace_service, indexing_service, ai_assistant_service,
          provider_health_service
Core: coding_tasks · coding_plans · kilo_change_proposals · change_proposals ·
      change_sets · file_application (transaction engine) · application_controller ·
      acp_session_registry · coding_recovery · agent_budget · agent_instructions ·
      prompt_layout · editor_context · change_tracker · verify_loop · targeted_tests
Integrations: kilo_acp · acp_transport (newline JSON-RPC, reader threads) ·
      acp_protocol (schema validation) · kilo_process (spawn) · kilo_cli (version/probe) ·
      kilo_config (project .kilocode/kilo.json write) · ollama_tool_bridge ·
      ide_context_server · mcp_client (workspace MCP + read-only allowlist) · git
AI: model_compatibility · model_capabilities · agent_capability · agent_response
```

### Request → application trace (verified in source)

1. `ChatPanel.send_message()` → `_handle_slash_command()` → `_compose_prompt_with_attachments()`
   (repo-map from `symbol_index` + semantic snippets from `embedding_cache` + user-attached
   context blocks) → `_route_prompt()` → `_send_kilo()` → `_start_kilo_task()`.
2. `_start_kilo_task()` (chat_panel_kilo.py): model capability gate → mode normalisation →
   `/plan` contract prefix → `_fit_prompt_to_budget()` → project Kilo config
   (`KiloConfigManager.ensure_local_ollama/ensure_local_agent`) → MCP specs → `KiloWorker`.
3. `KiloWorker.run()` (plain thread): `connect` → `initialize` → `ensure_session`
   (load or new) → `set_model` → `set_mode` → `send_prompt`.
4. ACP reader → `KiloACPClient._map_update()` → events → `KiloACPClient.on_event` =
   `ChatPanel._dispatch_acp_event` → Qt signal `acp_event` → `_on_kilo_event()` (stream deltas,
   thought cards, tool cards, usage) → `_on_kilo_done()`.
5. `inspect_assistant_response()` → `_handle_kilo_plan()` / `_handle_kilo_change_proposal()`.
6. Accepted plan → proposal → `ChangeSet` → review dialog → **user** approval →
   `ChangeSetTransactionEngine` (backup, apply, verify) → rollback or checkpoint.
7. Auto-verify: `_maybe_auto_verify()` → `_VerifyWorker` → on failure, compact failures + LSP
   diagnostics are fed back into a bounded Kilo retry.

### Kilo ACP lifecycle — verified good

- Process: `kilo acp` spawned with workspace cwd; initialize handshake (no unsupported
  `initialized` notification); capability discovery (`load_session`, `set_model`, `set_mode`).
- Sessions: `create_session` / `load_session` / `ensure_session` with load→recreate fallback;
  session registry persisted and reconciled at startup (reconciliation only, no auto-apply).
- Modes: live probe on this machine returned `code, ask, debug, orchestrator, plan`
  (`session/new` default `code`); `session/set_mode` accepted all five.
- Models: `session/set_config_option` + explicit model-mismatch refusal in `KiloWorker`.
- Streaming: `session/update` notifications (message deltas, thought deltas, tool call
  start/update/complete, usage_update, current_mode_update) mapped to typed events.
- Cancellation: `session/cancel` + grace fallback, UI Stop button; cancelled tool updates
  render terminal.
- Permissions: resolved only against options offered by Kilo; callback errors cancel rather
  than auto-allow.
- Tool calls: tool name/args/result correlation is kept by ACP request ids; proj
  tool cards keyed by ACP tool call id.

**Live probe executed in this audit** (`~/.capy/work/kali_modes_probe.py`, production
`KiloACPClient`, temp workspace): initialize 14.0 s, session create 18.8 s, five modes readable
and `set_mode` accepted for each. This is live evidence for the mode path.

---

## 3. Component status summary

| Component | File(s) | Status |
| --- | --- | --- |
| Chat → Kilo ACP prompt path | chat_panel.py, chat_panel_kilo.py, chat_workers.py | WORKING |
| ACP transport / protocol | acp_transport.py, acp_protocol.py, kilo_acp.py | WORKING (unit suite; prior live cert) |
| Ollama text/native tool-call bridge | ollama_tool_bridge.py | WORKING (21 unit tests; prior live cert) |
| Read-only MCP server (13 tools) | ide_context_server.py | WORKING |
| Workspace MCP manager / allowlist | mcp_client.py | WORKING |
| Kilo config writer (agent permissions) | kilo_config.py | WORKING (deny `*`, allow 13 tools only) |
| Plan contract + validator | agent_instructions.py, coding_plans.py | WORKING (model-limited) |
| Proposal → ChangeSet → apply → verify | kilo_change_proposals.py, change_sets.py, file_application.py | WORKING |
| Session persistence / recovery | acp_session_registry.py, coding_recovery.py, storage/db.py | WORKING |
| Agent modes | chat_panel.py, chat_panel_kilo.py, chat_workers.py, kilo_acp.py | WORKING (snapshot; mode passed to worker + set on session) |
| Active editor auto-context | main_window.py `_attach_workspace_context` | PARTIALLY INTEGRATED (manual/starter only) |
| Unsaved buffer visibility | editor_context.py, ide_context_server.py | PARTIALLY INTEGRATED |
| Diagnostics in chat context | main_window.py, chat_panel_kilo.py | PARTIALLY INTEGRATED |
| Workspace-switch context reset | chat_panel.py `_on_workspace_changed_coding_tasks` | PARTIALLY / BROKEN edge |
| Editable agent diagnostics/test/deps tools | ide_context_server.py | MISSING |
| Chat UI controls | chat_panel_ui.py, chat_composer.py | WORKING (34 focused UI tests) |
| Inline edit (Ctrl+K) | editor_agent_service.py, main_window.py | PARTIALLY (wired; model-limited) |

---

## 4. Editor and workspace integration (Section 4)

Everything the agent can currently see:

| Context | Mechanism | Production wired? |
| --- | --- | --- |
| Active workspace root | `KiloWorker.cwd`, tools `root`, `ide_list_files` | Yes |
| Project structure / file discovery | `ide_project_outline`, `ide_list_files`, `ide_find_files` | Yes |
| File content | `ide_read_file` (disk, bounded 512 KB / 800 lines) | Yes |
| Code search | `ide_search_code` (ripgrep) + background fallback | Yes |
| Project metadata / manifests | `ide_project_outline`, `ide_project_facts` | Yes |
| Symbols | `ide_symbol_search`, `ide_repo_map`, repo-map in prompt | Yes |
| Semantic search | `ide_semantic_search` + embedding snippets in prompt | Yes |
| Git status / diff | `ide_git_status`, `ide_git_diff`; manual attach | Yes (branch name not auto) |
| Default Git branch/commit snapshot | git strip in chat + manual attach | Partially |
| Active editor file text | `EditorContext` via attach button / starter prompt | Manual only |
| Selection / cursor | `EditorContext.selection` | Manual only |
| Unsaved (dirty) buffer text | `collect_editor_context` (buffer text) at attach time | Snapshot only |
| Diagnostics | attach button; auto-verify retry injection | Partial |
| Test results | attached via follow-up chip | Partial |
| LSP symbols / diagnostics | tool list has no LSP endpoint | Missing as tool |
| Open tabs | `/context` workspace attach & starter | Partial |

**Conclusion:** the agent "understands" the repository only through files it reads from disk
and through what the user manually attaches. The actual live editor state (active file,
selection, cursor, unsaved buffer, diagnostics) is **not** automatically part of a chat turn.

---

## 5. Context management (Section 5)

- Prompt assembly: `_compose_prompt_with_attachments()` → `aura.core.prompt_layout.assemble_prompt`
  with stable ordering (static blocks sorted) for prompt-prefix reuse.
- Static blocks: repo-map (20 symbols) + semantic snippets (12) + attached contexts (each capped
  at 16 000 chars in `attach_context` / 24 000 by attachment UI).
- Budget: `_fit_prompt_to_budget()` (chat_panel_kilo.py) uses `agent_budget.compute_prompt_budget`
  (model context, configured, runtime Ollama context; conservative 4096 when runtime unknown,
  output reserve). Does not invent limits.
- Conversation history: ACP session holds the agent-side history; session resume via
  `session/load`; transcript persisted by IDE sessions sidebar.
- Freshness: symbol/embedding indexes rebuilt off-thread when older than 30 s; manual attached
  blocks are frozen at attach time (stale after any subsequent edit).
- Dedup: attachments are de-duplicated by label only; repo-map/semantic chunks are not deduped
  against attachments.
- Project rules: `.kilocode/rules/*` and `AGENTS.md` read by Kilo itself; optional manual
  "Kilo Rules" attach.
- Per-turn usage display exists (usage_update mapped to `UsageUpdate`; `ctx` chip).

---

## 6. MCP and tool orchestration (Section 6)

Live inventory (`ide_context_server.TOOLS`, all read-only, allowlisted in `kali-local`):

| Tool | Purpose |
| --- | --- |
| `ide_read_file` | read text file with line numbers, bounded |
| `ide_list_files` | bounded file listing |
| `ide_find_files` | path search |
| `ide_project_outline` | languages/dirs/manifests |
| `ide_project_facts` | stored project facts |
| `ide_search_code` | ripgrep content search |
| `ide_git_status` | branch + status |
| `ide_git_diff` | unified diff |
| `ide_symbol_search` | symbol index search |
| `ide_repo_map` | signature map |
| `ide_preview_search_replace` | dry-run patch/diff (never writes) |
| `ide_semantic_search` | embedding + keyword search |
| `ide_list_checkpoints` | checkpoint metadata |

- Argument aliases handled (`path`/`filePath`/`file_path`); unknown tool → JSON-RPC -32602.
- All paths resolved under `IdeContext(root)` containment; secret-like files refused;
  output bounded; `ide_preview_search_replace` never writes.
- Workspace MCP servers (user config) exposed read-only; `kali-local` agent denies `*`/`read`
  and enables only explicitly allowlisted tool names (`KiloConfigManager.ensure_local_agent`).
- Cancellation per tool is not exposed in ACP (turn-level `session/cancel` only); tool failures
  surface as events/cards.

**Missing read-only tools that would improve coding-agent performance:**
diagnostics retrieval, test-result retrieval, dependency inspection, editor open-file/selection
retrieval (all read-only, workspace-scoped, and consistent with the security boundary).

---

## 7. Coding workflow integration (Section 7)

Steps verified individually: request → task creation (`CodingTaskService`) → context →
agent investigation (MCP tools) → plan (`CodingPlanService`, user accept/reject/revise, bounded
retry on rejection) → proposal (`kilo_change_proposals`) → `ChangeSet` →
`ChangeSetReviewDialog` → user approval → transaction engine (backup outside workspace, patch
application) → verify (`_VerifyWorker`, targeted tests, auto-verify retries) → final report.

Evidence status:
- Live-certified (prior stage, single file, disposable workspace, `granite4.1:3b` and
  `qwen2.5-coder:7b` runs): plan with read tool → accept → proposal → change set → approve →
  apply → verify → rollback → restart reconciliation.
- **Not live-certified:** multi-file ChangeSet apply on a real repo; only unit/UI tests cover
  multi-file cases.
- No API path lets the model approve, apply, verify or roll back (enforced by actors in
  `change_proposals` / `change_sets` / `file_application`).

---

## 8. Chat UI control audit (Section 8)

Verified wiring in code + focused UI tests (34 passed): Send (with queue while running), Stop
(`session/cancel`), model selector (`session/set_config_option`), mode combo
(`session/set_mode`), session selector/fork/close, context attach chips, streaming deltas,
thought/tool/fan-out cards, plan card (accept/reject/revise/retry), proposal card & diff review
dialog, approval bar, auto-verify controls, error notifications, loading/phase indicator,
retry actions, params bar (temperature/ctx/keep-alive), model compatibility chip.

The chat panel is a ~4.6k-line module plus mixins; the active concurrent redesign is already
underway (docs/agent-frontend-upgrade.md).

---

## 9. Agent mode architecture (Section 9)

| Mode | Kilo mode id | Implementation | Status |
| --- | --- | --- | --- |
| ASK | `ask` | combo → `session/set_mode`; slash `/ask` sets label → `_kilo_mode_id()` | WORKING (session exists) |
| PLAN | `plan` | `session/set_mode` + explicit plan JSON contract + validator + retry | WORKING |
| CODE | `code` | default Kilo mode; proposal path only on explicit plan acceptance | WORKING |
| DEBUG | `debug` | Kilo mode; no dedicated prompt contract | PARTIAL (no KALI debug prompt) |
| REVIEW | mapped to `ask` in `/review` | no dedicated Kilo mode | PARTIAL (slash maps to ask + git diff attach) |

`KiloWorker.run()` now receives the selected mode (`chat_panel_kilo.py` → `KiloWorker(mode=...)`)
and applies `set_mode` when it differs from the session's current mode (**snapshot-verified at
10:31**). Kilo also advertises `orchestrator`, surfaced in the combo but not as a slash command.

---

## 10. Session, task, memory integration (Section 10)

- ACP session registry: persisted registrations with workspace root, generation, state;
  `invalidate_for_workspace_change` marks active sessions for a different root; startup
  reconciliation only classifies, never applies.
- Task store: `CodingTaskService` transitions queued → inspecting → planning → awaiting review
  → applying → verifying → completed/failed. Durable records in `storage/db.py`.
- Plans/proposals/change sets are keyed by task id and workspace root; hash re-read locally
  before apply; workspace mismatch rejects.
- Session list scoped to project id (`list_kilo_sessions(project_id)`).

Inconsistencies (verified):
1. `_attached_contexts` is **not cleared on workspace switch** (`chat_panel.py` only clears it
   on send and the clear-context control). Attaching a file in workspace A and then opening
   workspace B keeps A's contents queued for the next prompt.
2. `_on_workspace_changed_coding_tasks` does not clear `_kilo_session_id` /
   `_kilo_resume_selected`. A prompt in workspace B can first attempt `session/load` of the
   old workspace's session id; `ensure_session` recovers by recreating, but the stale id is
   carried into the attempt (and the session combo is reset silently with blocked signals).

---

## 11. Performance and reliability (Section 11)

Verified/observed:
- Prompt compose uses background index workers (non-blocking) with a 30 s staleness window.
- Streaming uses batched flush timers (`StreamBatcher`) to bound repaints.
- KiloWorker is a plain daemon thread (Windows QThread+subprocess issue avoided).
- Known environment bottleneck (prior measurements + this probe): cold Kilo init ~10–14 s,
  cold `session/new` ~19–35 s, prefill ~100 s per ~2.1k tokens on this CPU host; `qwen3:4b`
  reasoning turns exceed prompt timeout and are excluded from auto selection.
- `KiloACPClient` serialises prompts (`KiloACPBusy`) — one prompt per client at a time.
- Cancellation is turn-level; long tool operations depend on ACP cancel.

---

## 12. Security and trust boundaries (Section 12)

Preserved and verified:
- Kilo ACP is the sole agent runtime; `kali-local` compact agent denies `*` and `read` and
  allows only the 13 `kali-ide-context_*` tools.
- MCP server: containment via resolved root, secret-file refusal, bounded output, no writing
  tool, `ide_preview_search_replace` never writes.
- Bridge normalises tool-call transport only; `parse_plain_text_tool_calls` drops unknown tool
  names and invalid arguments (security tests cover `shell_exec`, `write_file`, unknown names).
- Approval requires user actor; apply goes through the transaction engine with backup; startup
  recovery never auto-applies.
- No model-controlled shell/terminal, git mutation, automatic proposal approval or ChangeSet
  application.

---

## 13. Integration gap register (Section 13)

Status vocabulary: WORKING · PARTIALLY INTEGRATED · BROKEN · NOT CONNECTED · MISSING ·
MODEL-LIMITED · ENVIRONMENT-BLOCKED.

| ID | Sev | Status | Component / file | Current | Expected | Root cause | Required repair | Tests |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| G-01 | P0 | WORKING | ACP transport/lifecycle (kilo_acp.py, acp_transport.py, acp_protocol.py) | init/session/stream/tool/cancel/close verified | same | — | — | unit + live probe (this audit) |
| G-02 | P0 | WORKING | Tool bridge (ollama_tool_bridge.py) | native + text + fenced calls normalized | same | previously fixed in tree | — | 21 unit tests; live cert docs |
| G-03 | P0 | WORKING | Read-only MCP + allowlist (ide_context_server.py, kilo_config.py) | 13 allowlisted tools; containment | same | — | — | security unit tests |
| G-04 | P1 | BROKEN (fixed this pass) | FlowLayout (flow_layout.py) | `_add_recovery_card` crashed: `FlowLayout` had no `addStretch` | recovery card renders | concurrent FlowLayout swap missed `addStretch` | added no-op `addStretch` to `FlowLayout` | `tests/ui/test_stage06_5_5_session_ui.py` now passes |
| G-05 | P1 | PARTIALLY INTEGRATED | Active editor context (main_window.py `_attach_workspace_context`) | active file/selection attached only on attach button, starter or `/context` | current editor context available automatically per turn (compact) | no provider callback from chat to editor | add an editor-context provider on ChatPanel (path, language, cursor/selection excerpt, dirty flag, truncated buffer or diff); include only when it fits budget | new UI test; acceptance test 1 |
| G-06 | P1 | PARTIALLY INTEGRATED | Unsaved buffers | `ide_read_file` reads disk; attachment snapshots buffer | agent sees latest unsaved content | no overlay feeding MCP server | add read-only unsaved-buffer overlay (in-memory) consulted by `ide_context_server._read`, or attach live-context snapshot on send | unit test for overlay precedence |
| G-07 | P1 | PARTIALLY INTEGRATED | Workspace switch reset (chat_panel.py `_on_workspace_changed_coding_tasks`) | attached context and `_kilo_session_id` survive workspace change | cleared on workspace change | not included in handler | clear `_attached_contexts`/context bar, reset `_kilo_session_id`, `_kilo_resume_selected` on workspace switch | new UI test |
| G-08 | P2 | MISSING | Tools for diagnostics / test results / deps / open editors | agent can only rely on attachments | read-only MCP tools: `ide_diagnostics`, `ide_test_results`, `ide_dependencies`, `ide_open_editors` | scope of current 13-tool set | add workspace-scoped read-only tools + allowlist + security tests | unit + security tests |
| G-09 | P2 | PARTIALLY INTEGRATED | Diagnostics in chat context | via attach button or auto-verify retry only | diagnostics available on demand / included when relevant | `_lsp_diagnostics_provider` only called in verify flow | surface current diagnostics as attachable/auto block on error-related prompts | UI test |
| G-10 | P2 | PARTIALLY INTEGRATED | Git context | tools + manual attach; branch shown in chat strip | branch/status included automatically | no automatic context injection | add compact git state block to prompt when repo exists | unit test |
| G-11 | P2 | PARTIALLY INTEGRATED | Open tabs/workspace overview | manual `/context` only | available on demand as tool | no MCP tool | covered by G-08 `ide_open_editors` | unit test |
| G-12 | P2 | PARTIALLY INTEGRATED | Agent modes | code/ask/debug/plan/orchestrator real in Kilo; `/review` maps to Ask; no REVIEW/DEBUG contracts | modes change prompt + tool policy + output contract | modes except PLAN have no KALI-side contract | add prompt contracts for ASK/DEBUG/REVIEW; document mode → Kilo mapping | UI/unit tests |
| G-13 | P2 | PARTIALLY INTEGRATED | Context freshness | indexes refresh in background; attachments frozen | stale attachment detection | no version/dirty tracking of attachments | record mtime/hash/version per attachment; refresh or warn when editor changes | unit test |
| G-14 | P2 | BROKEN (concurrent WIP) | FlowLayout wrap (`tests/ui/test_agent_frontend_upgrade.py::test_flow_layout_wraps_actions_inside_a_narrow_card`) | narrow-card wrap test sees 1 row | wraps into >= 2 rows | FlowLayout minimumSize reports width 0 and `_do_layout` wrap depends on effective width | fix FlowLayout width hint/wrap logic (owner: concurrent frontend work) | that test |
| G-15 | P3 | PARTIALLY INTEGRATED | Model params bar | temperature/ctx/keep-alive persisted & forwarded | same | — | — | prior live capture + UI tests |
| G-16 | P3 | FLAKY TEST | `test_bridge_rejects_oversized_request_body` | failed under full-suite load with WinError 10053; passes 21/21 in isolation | deterministic 413 or tolerant client | server closes connection on oversized body; httpx raises on connection reset under load | keep 413 response and drain/close gracefully; harden test client retry or assert either 413 or reset | bridge suite |
| G-17 | — | MODEL-LIMITED | `qwen3:4b`, small 3B planners | timeouts / contract violations | n/a | model/hardware | keep excluded from auto-selection (already) | live measurements |
| G-18 | — | ENVIRONMENT-BLOCKED | CPU prefill latency, cold ACP session | 19–35 s session, ~100 s/2.1k tokens | n/a | local hardware | documented; context tiers already | prior measurements |
| G-19 | P3 | PARTIALLY INTEGRATED | Chat panel maintainability | 4.6k-line module + mixins | unchanged scope | historical growth | incremental extraction (not this pass) | — |

Separated: G-01..G-04, G-16 are verified by execution; G-05..G-15 are verified by code reading;
G-17/G-18 are measurements from prior audits and this probe.

---

## 14. Target architecture (Section 14)

Recommendations that reuse existing services (no duplicate engines):

1. **Editor context provider (P1)** — `ChatPanel` gains a callable provider
   `active_editor_context_provider` set by `MainWindow` (two lines, mirrors
   `_lsp_diagnostics_provider`). `_compose_prompt_with_attachments()` inserts a compact
   `<editor-context>` block (path, language, cursor, selection snippet up to N lines, dirty
   flag, buffer hash) unless the user already attached the same file. Owner: `chat_panel.py` +
   `main_window.py`. Security: read-only, capped, no secrets. Tests: UI prompt-compose test.
2. **Read-only unsaved overlay (P1)** — `IdeContext` accepts an optional JSON snapshot path
   written by the IDE (temp file in app data, refreshed on send) and overlays it in `_read` /
   `search`; owner `ide_context_server.py` + `workspace_service.py`. Security: overlay limited
   to workspace-relative paths and markdown secret checks. Tests: overlay precedence, no disk
   write.
3. **Workspace reset (P1)** — `_on_workspace_changed_coding_tasks` clears attached contexts
   and Kilo session id. Owner `chat_panel.py`. Tests: UI workspace-switch test.
4. **Additional read-only tools (P2)** — `ide_diagnostics`, `ide_test_results`,
   `ide_dependencies`, `ide_open_editors`; allowlisted in `kilo_config`; owner
   `ide_context_server.py`. Tests: security + tool tests.
5. **Mode contracts (P2)** — `agent_instructions.py` gains `ask_instruction`,
   `debug_instruction`, `review_instruction`; owner `agent_instructions.py` +
   `chat_panel_kilo.py`. Tests: prompt assembly.
6. **Prompt-latency tiering (P3)** — keep lean profile default on CPU; expose per-turn toggle.
   Owner `chat_panel_kilo.py`.

Security implication for all: none weaken the current boundary; every addition is read-only,
workspace-contained, explicitly allowlisted, and inaccessible to approval/apply/verify.

---

## 15. Repairs completed (Section 15)

| Repair | File | Change | Verification |
| --- | --- | --- | --- |
| FL-01 · P1 · Recovery card crash | `src/aura/ui/widgets/flow_layout.py` | Added `FlowLayout.addStretch()` (no-op; flow wraps) so `_add_recovery_card`'s trailing `buttons.addStretch(1)` no longer raises `AttributeError` | `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_stage06_5_5_session_ui.py -q` → passes |

No other file was modified. All other gaps are listed with repair plans for the next stages,
deliberately not implemented in one pass (and because the affected files were under concurrent
edit).

---

## 16. Verification evidence (Section 16)

| Command | Result | Kind |
| --- | --- | --- |
| `python -m pytest tests/unit -q` | all passed except 1 failure: `test_ollama_tool_bridge.py::test_bridge_rejects_oversized_request_body` (WinError 10053 under full-suite load; 3 skipped in suite) | deterministic, with 1 flaky |
| `python -m pytest tests/unit/test_ollama_tool_bridge.py -q` | **21 passed** | deterministic |
| `python -m pytest tests/unit/test_kilo_acp.py test_acp_protocol.py test_ollama_tool_bridge.py test_ide_context_server.py test_mcp_client.py test_editor_context.py test_editor_agent_service.py test_agent_instructions.py -q` | **94 passed** | deterministic |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_chat_panel_kilo_wiring.py tests/ui/test_kilo_worker_mode.py tests/ui/test_stage06_5_2_plan_ui.py tests/ui/test_stage06_4_chat_proposal_ui.py tests/ui/test_stage06_1_proposal_ui.py tests/ui/test_stage06_2_application_ui.py tests/ui/test_stage06_3_change_set_ui.py tests/ui/test_stage06_5_1_coding_task_ui.py -q` | **34 passed** | deterministic offscreen Qt |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_stage06_5_5_session_ui.py tests/ui/test_agent_frontend_upgrade.py -q` | 8 passed + 1 failing: `test_flow_layout_wraps_actions_inside_a_narrow_card` (concurrent WIP, G-14) | deterministic offscreen Qt |
| `python -m ruff check src scripts tests` | **All checks passed!** | lint |
| Live ACP probe `~/.capy/work/kali_modes_probe.py` | init 14.0 s, session 18.8 s, modes `code, ask, debug, orchestrator, plan`, `set_mode` accepted for all | **live** |

Prior live certifications (recorded in `docs/stage-06-9-*`, not re-run in this pass):
plan → accept → proposal → change set → approve → apply → verify → rollback → restart recovery
for a single file with `granite4.1:3b` and `qwen2.5-coder:7b`.

Not re-run in this pass: full offscreen UI suite (~100 files, ~16 min historically), opt-in
live model workflow (`KALI_STAGE06_9_LIVE=1`), `compileall` (no production source except
`flow_layout.py` changed; ruff passed).

---

## 17. Acceptance-test readiness (from the brief)

| Acceptance test | Readiness | Notes |
| --- | --- | --- |
| 1. Agent understands currently open file | **GAP** (G-05/G-06) | Manual attach / starter / read tool only; unsaved edits invisible |
| 2. Investigate a bug across files via real tools | **READY** | live-certified tool path |
| 3. Structured plan grounded in the project | **READY with model caveat** | read-before-plan validator + retry; 3B models unreliable |
| 4. Correct reviewable multi-file proposal | **PARTIAL** | single-file live-certified; multi-file only unit/UI-tested |
| 5. Approve → apply → verify → report | **READY** | live-certified (single file) |

---

## 18. Prioritised roadmap (Sections 15, 17)

1. **Stage 1 — P1 integration fixes (next, after concurrent frontend edits settle):**
   G-07 workspace reset; G-05 active editor provider; G-06 unsaved-buffer overlay;
   G-14 FlowLayout wrap (frontend owner).
2. **Stage 2 — P2 IDE awareness:** G-08 four read-only tools; G-09 diagnostics context;
   G-10 git auto-context; G-12 ASK/DEBUG/REVIEW contracts; G-13 attachment freshness.
3. **Stage 3 — live multi-file certification:** one disposable multi-file workspace, tool-read
   → plan → proposal → change set (2+ files) → apply → verify → rollback; record pass/fail.
4. **Stage 4 — P3 polish:** G-16 flaky bridge test; G-19 panel decomposition; latency tiers.

**Bottom line:** KALI's agent is *connected and executes reliably* (ACP, bridge, read-only MCP,
plan/proposal/ChangeSet/verify, sessions, modes, cancellation are all production-wired).
It is **not yet fully integrated as an IDE agent** because live editor state (active file,
selection, unsaved buffer, diagnostics) is not automatically in the conversation, workspace
switching does not clear stale context/session state, and the tool surface lacks read-only
accessors for editor/test/dependency state. The single verified defect found in this pass
(FlowLayout crash in the recovery card) was repaired and re-tested.
