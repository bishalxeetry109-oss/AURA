# Stage 14 — Workspace isolation, agent session integrity and cross-workspace safety

_Date: 2026-12-29 · branch `feat/agent-chat-3d` (working tree kept dirty; no commits, pushes, resets or stashes)._

## 1. G-07 status

G-07 had already been **resolved for the main Kilo prompt path** by the previous
G-07 repair (`docs/workspace-switch-isolation-repair-2026-12-27.md`) and its 11
`ChatPanel` integration tests. The existing guard retires the active
`KiloWorker`, clears attached context/queued prompts/session associations, and
invalidates the coding task, plan, change-set, ACP registry and coordinator
state on workspace switch.

Certification found remaining side-path gaps that still crossed workspaces:

1. `ChatPanel.load_session` restored a saved `SessionRecord` without checking
   its `workspace_root`; a session id from workspace A could be rendered into
   workspace B.
2. Symbol/embedding index workers were not retired on a switch, their callbacks
   were not tied to the worker that produced them, and the panel caches were not
   cleared. A delayed A result could populate B's cache timestamps.
3. `_KiloConnectWorker` completion was not identity-checked, so a stale connect
   callback could clear or short-circuit a newer workspace's connection state.
4. Several Kilo worker signals (`_on_kilo_line`, `_on_kilo_status`,
   `_on_kilo_runtime_info`, `_on_kilo_client_ready`, `_on_kilo_permission_decided`
   and `_dispatch_acp_event`) lacked the other-workspace guard.
5. A background agent finishing after a switch still inserted its change-set
   review card and emitted the proposal-ready signal into the new workspace UI.

## 2. Root cause

Workspace identity was enforced on the main Kilo turn, but side paths relied on
panel-global state or untagged signals. A worker started in workspace A could
still deliver a queued callback after `state.workspace.root` had changed to B,
and panel caches were not reset. Session restoration trusted the id alone.
The repair was deliberately limited to identity checks, worker retirement and
cache invalidation; no new session manager, coordinator or context service was
added.

## 3. Files and methods changed

| File | Method | Change |
| --- | --- | --- |
| `src/aura/ui/widgets/chat_panel_session_store.py` | `load_session` | Reject a saved chat when its `workspace_root` is missing or does not resolve to the active workspace; keep the current feed untouched. |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_symbol_store_ready`, `_embedding_store_ready` | Bind worker `ready` callbacks to the worker instance. |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_on_symbol_index_ready`, `_on_embedding_index_ready` | Ignore results from a worker that is no longer the current context worker. |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_cancel_context_index_workers` | New helper: cancel and detach symbol/embedding workers and clear the cached indexes on workspace switch. |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `warm_context_indexes` | Validate the workspace root before warming and start both workers immediately (removed the 1.5 s `QTimer` deferral that broke `test_context_warm.py`). |
| `src/aura/ui/widgets/chat_panel.py` | `_on_workspace_changed_coding_tasks` | Call `_cancel_context_index_workers()` during the existing switch cleanup. |
| `src/aura/ui/widgets/chat_panel.py` | `_on_kilo_client_ready`, `_on_kilo_runtime_info`, `_on_kilo_status`, `_on_kilo_line`, `_on_kilo_permission_decided` | Drop events belonging to a retired workspace turn. |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_dispatch_acp_event` | Drop ACP events from a retired workspace turn before registry/coordinator updates. |
| `src/aura/ui/widgets/chat_panel_kilo_task.py` | `_start_kilo_task` | Connect `_KiloConnectWorker` signals through lambdas that capture the worker identity. |
| `src/aura/ui/widgets/chat_panel_kilo_session.py` | `_prewarm_kilo_client`, `_on_kilo_connect_ready`, `_on_kilo_connect_failed` | Same identity binding for prewarmed connections; stale callbacks cannot clobber a newer workspace's connect state. |
| `src/aura/ui/widgets/chat_panel_kilo_background.py` | `_finish_bg_run` | Only insert a change-set card, emit proposal-ready, set the status and scroll when the finished background run belongs to the active workspace; the run still finishes and its ChangeSet is still created for its original workspace. |
| `tests/ui/test_workspace_switch_isolation.py` | new tests | Eight new ChatPanel integration tests covering the gaps above. |

## 4. Isolation invariants

1. The active workspace root is the identity used for the panel; session
   restoration must match the saved record's `workspace_root`.
2. Every retired Kilo turn is identified by `_kilo_retired_worker` and its
   captured `_kilo_task_cwd`; all ACP/worker signals check that guard.
3. A worker callback is accepted only if its worker instance is still the
   panel's current worker (context index workers and connect workers).
4. Index caches and workers are workspace-scoped and cleared/cancelled on switch.
5. Background agent review UI is held back until its own workspace is active
   again; ChangeSet creation remains attributed to its original workspace.
6. Existing service-level guards keep working: coding tasks, plans, change
   sets, ACP session registrations and coordinator leases are invalidated for
   the old workspace, and pending old-workspace tasks are cancelled with
   `workspace changed`.
7. A prompt submitted in B composes context from B only; A's attachments,
   queued prompts, caches and session association are cleared.

## 5. Session and context handling

- `_refresh_kilo_session_choices` still lists only sessions for the active
  project id; `_on_kilo_session_selected` binds the selected session cwd to the
  active workspace.
- `load_session` now refuses foreign workspaces before touching the transcript
  or setting `_ide_session_id`.
- `_on_workspace_changed_coding_tasks` clears `_attached_contexts`,
  `_attachment_sources`, `_attachment_digests`, the context bar, queue, pending
  prompts, and now the symbol/embedding caches.
- Historical sessions are still stored and remain usable when returning to
  their original workspace.

## 6. Failure handling

- **Switch during active generation**: existing retirement/cancel behavior
  retained; new index-worker cancellation runs in the same switch handler.
- **Cancellation timeout / ignoring worker**: a worker that does not honour
  cancel stays retired, its session-ready and event callbacks are dropped, and
  no stale session id is reused.
- **Worker completion after switching**: completion, line, status, runtime,
  client-ready and permission callbacks are guarded.
- **Failed session restoration**: empty/unrenderable sessions return `False`
  and leave the B composer/transcript untouched.
- **Repeated workspace switching**: existing cleanup remains idempotent; index
  workers and caches are reset each time.
- **Invalid workspace**: existing `_start_kilo_task` path rejects a
  non-directory workspace before starting the agent.
- **Application shutdown during transition**: `_shutdown_kilo_client` sets the
  shutting-down flag and a subsequent `_start_kilo_task` refuses to start.
- **Returning to a previously used workspace**: stored sessions remain
  loadable there; session choices are rebuilt for that workspace.

## 7. Tests and actual results

New tests in `tests/ui/test_workspace_switch_isolation.py`:

1. `test_load_session_rejects_workspace_a_chat_in_workspace_b`
2. `test_switch_retires_context_index_workers_and_drops_stale_results`
3. `test_stale_connect_worker_cannot_clobber_workspace_b_connect_state`
4. `test_delayed_status_and_runtime_events_dropped_after_switch`
5. `test_background_agent_result_cannot_enter_workspace_b_ui`
6. `test_uncancellable_worker_stays_retired_and_cannot_reuse_session`
7. `test_shutdown_during_workspace_transition_blocks_new_submissions`
8. `test_failed_session_restore_leaves_current_workspace_chat_intact`

Deterministic results (offscreen Qt):

| Command | Result |
| --- | --- |
| `python -m pytest tests/ui/test_workspace_switch_isolation.py -q` | 19 passed |
| focused UI batch (`test_context_warm`, `test_stage06_5_1_coding_task_ui`, `test_stage06_5_4_recovery_ui`, `test_stage06_5_5_session_ui`, `test_stage06_5_8_qt_integration`, `test_stage06_7_1_integration_fixes`, `test_chat_panel_kilo_wiring`, `test_kilo_prewarm`, `test_sessions_sidebar`, `test_workspace_stage`, `test_close_workspace`, `test_multiroot_workspace`) | 51 passed |
| `python -m pytest tests/ui/test_background_fanout.py tests/ui/test_background_review_handoff.py -q` | 4 passed |
| `python -m pytest tests/unit/test_kilo_acp.py tests/unit/test_acp_protocol.py tests/unit/test_acp_transport.py tests/unit/test_acp_replay_pipeline.py tests/unit/test_kilo_process.py tests/ui/test_kilo_worker_mode.py tests/ui/test_kilo_permissions.py tests/ui/test_kilo_prewarm.py tests/ui/test_kilo_close_all.py tests/ui/test_kilo_ollama_probe.py -q` | 83 passed |
| `python -m pytest tests/unit/test_stage06_5_1_coding_tasks.py tests/unit/test_stage06_5_2_coding_plans.py tests/unit/test_stage06_5_4_durable_recovery.py tests/unit/test_stage06_5_5_acp_session_registry.py tests/unit/test_stage06_5_6_workspace_arbitration.py tests/unit/test_stage06_5_8_e2e_workflow.py tests/unit/test_workspace.py -q` | all passed |
| `python -m pytest tests/unit -q` | exit 0 (60.8 s) |
| `python -m ruff check src tests/ui/test_workspace_switch_isolation.py` | All checks passed |
| `python -m compileall -q src scripts` | exit 0 |

Live ACP: no live model/Kilo process run was required for this stage because the
repair is identity/ownership logic in the panel and storage layers, with no ACP
protocol or process changes. Deterministic ChatPanel tests exercise the real
signals and state transitions.

## 8. Remaining gaps

- The ACP client process is still reused across workspace switches; sessions
  carry their own cwd. A hard process recycle per workspace remains a possible
  future hardening if Kilo ever uses the process cwd instead of the session cwd.
- A retired worker that ignores cancellation continues in the background until
  it exits; its events are dropped and it cannot modify the new workspace, but
  new prompts wait in the queue until cleanup runs.
- Recovery cards remain a read-only global view across persisted tasks; the
  explicit continuation path still validates the task's recorded workspace and
  never auto-replays a prompt.
- No Stage 15 work was started.

## 9. Preservation confirmation

All pre-existing uncommitted changes from earlier stages were left in place; no
commit, push, reset, clean, stash, revert or branch switch was performed. The
only change to prior work was restoring immediate warm-index start in
`chat_panel_kilo.py` (removing the 1.5 s `QTimer` deferral) so the existing
`test_context_warm.py` passes again; that deferral had no measured benefit.
Unrelated dirty files were not touched.
