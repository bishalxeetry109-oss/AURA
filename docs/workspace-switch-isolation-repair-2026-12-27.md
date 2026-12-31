# G-07 — Workspace switch isolation repair

_Date: 2026-12-27 · Branch `main`, HEAD `2cf13abe` (no commits, pushes, resets or stashes)._

## Root cause

`ChatPanel._on_workspace_changed_coding_tasks` invalidated service-level stores but left the
panel's own per-workspace state intact:

- `_attached_contexts` (composed prompt context from workspace A) survived the switch and was
  included in the next workspace-B prompt.
- `_kilo_session_id` / `_kilo_session_cwd` / `_kilo_resume_selected` still referenced
  workspace A's ACP session. `_start_kilo_task`'s cwd check was the only guard; after a
  session-ready for a task started before the switch, the stale id could be re-associated.
- `_kilo_queue`, `_kilo_pending_prompt`, `_kilo_connect_pending` could deliver prompts
  composed for workspace A after the switch.
- A running `KiloWorker` was neither retired nor cancelled; its late events (`session_ready`,
  deltas, tool events, permissions) and its `_on_kilo_done` / `_on_kilo_failed` handlers could
  write into workspace B's transcript, sessions, tasks and auto-verify flow.
- `_finalize_kilo_changes` used `state.workspace.root` (now B) instead of the task's own
  workspace for change tracking.

## Isolation invariant

Every Kilo turn belongs to the workspace root it was started in (`_kilo_task_cwd`, captured at
`_start_kilo_task`). After a workspace switch:

1. Attached context, queued/pending prompts and the chat-to-ACP session association are cleared.
2. The in-flight worker is marked retired (`_kilo_retired_worker`) and cancelled through the
   existing `KiloWorker.cancel()` (`session/cancel` path).
3. All ACP events, permission requests, session-ready/prompt-started notices and completion
   callbacks check `_kilo_task_belongs_to_other_workspace()` and are dropped/denied for a
   retired turn.
4. Task/plan/change-set/session-registry/coordinator invalidation still runs (unchanged),
   so old pending tasks are cancelled with reason "workspace changed" and historical sessions
   are preserved under their original project id.
5. New submissions while the retired worker is winding down are queued and composed only from
   the new workspace's state; they run after the worker cleans up.
6. Below the panel, Kilo task start refuses a workspace root that is not a directory
   ("Workspace unavailable") and does not start the agent.

## Files and methods modified

| File | Method | Change |
| --- | --- | --- |
| `src/aura/ui/widgets/chat_panel.py` | `__init__` | added `_kilo_retired_worker` |
| `src/aura/ui/widgets/chat_panel.py` | `_workspace_root_text`, `_kilo_task_belongs_to_other_workspace`, `_discard_retired_kilo_turn` | new helpers |
| `src/aura/ui/widgets/chat_panel.py` | `_on_workspace_changed_coding_tasks` | retires/cancels in-flight worker, clears queue/pending prompts/attached contexts, clears session association, refreshes session choices, keeps existing invalidation |
| `src/aura/ui/widgets/chat_panel.py` | `_on_kilo_event`, `_on_kilo_prompt_started`, `_on_kilo_session_ready`, `_on_kilo_permission`, `_on_kilo_done`, `_on_kilo_failed` | ownership guard; stale permission requests are denied; stale completions run minimal UI cleanup only |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_start_kilo_task` | rejects a non-directory workspace root |
| `src/aura/ui/widgets/chat_panel_kilo.py` | `_finalize_kilo_changes` | change tracking uses the task's workspace root |
| `tests/ui/test_workspace_switch_isolation.py` | new | 10 ChatPanel/workspace-switch tests |

No new session manager, coordinator or transaction engine was added. Security boundary
(read-only MCP, user-only approval, ChangeSet boundary) is unchanged.

## Failure and cancellation handling

- `worker.cancel()` exceptions are caught; the retired worker marker and cleared session id
  remain, so a failed cancellation cannot let stale session/turn state be reused.
- Retired turn cleanup (`_discard_retired_kilo_turn`) flushes the stream buffer, stops the
  task timer, hides the streaming indicator, clears pending permissions, restores the send
  button, marks the old session record `cancelled` and emits `run_finished`.
- `_cleanup_kilo_worker` then clears `_kilo_worker` and releases the coordinator task; the queue
  is drained only with prompts composed for the new workspace.

## Tests added (`tests/ui/test_workspace_switch_isolation.py`)

1. `test_switch_clears_attached_context`
2. `test_switch_invalidates_active_session_association`
3. `test_workspace_b_cannot_acquire_workspace_a_acp_session`
4. `test_historical_workspace_a_sessions_remain_recoverable`
5. `test_delayed_workspace_a_events_cannot_update_workspace_b`
6. `test_delayed_workspace_a_completion_is_discarded`
7. `test_workspace_a_task_cannot_attach_to_b` (service-backed: task cancelled, panel task cleared)
8. `test_switch_during_active_prompt_prevents_cross_workspace_delivery`
9. `test_failed_cancellation_does_not_allow_stale_session_reuse`
10. `test_repeated_switches_do_not_accumulate_stale_state`
11. `test_invalid_workspace_identity_prevents_agent_execution`

Service-level coverage also exists in `tests/unit/test_stage06_5_1_coding_tasks.py`,
`test_stage06_5_2_coding_plans.py`, `test_stage06_5_5_acp_session_registry.py`,
`test_stage06_5_6_workspace_arbitration.py`.

## Test results (deterministic, offscreen Qt where applicable)

| Command | Result |
| --- | --- |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui/test_workspace_switch_isolation.py -q` | 11 passed |
| focused related UI tests (session UI, recovery UI, scope UI, slash autocomplete, chat panel wiring, kilo worker mode, capability gate, plan retry, stage06_7_1) | 47 passed |
| `python -m pytest tests/unit -q` | exit 0 (all passed; 3 skipped) |
| `QT_QPA_PLATFORM=offscreen python -m pytest tests/ui -q` | exit 0 (all passed; 831 s) |
| `python -m ruff check ...` on changed files | All checks passed |
| `python -m compileall -q` on changed modules | OK |

No live ACP/model run was needed for this repair: the workspace association and event
ownership paths are deterministic and exercised by `ChatPanel` integration tests. Prior
live ACP certification (Stage 06.9/06.9.1) still stands for the agent runtime itself.

## Concurrent modification conflicts

The working tree was under active concurrent editing during this repair
(`chat_panel.py` 10:56, `chat_panel_ui.py` 10:56, `chat_qss.py` 10:57,
`chat_panel_kilo.py` 10:44, `flow_layout.py` 10:43). The edits above are surgical insertions
that do not overlap the other agent's changes; the full unit + UI suites passed on the merged
tree. No unrelated repository changes were overwritten or reverted.

## Remaining limitations

- The ACP client process is reused across workspace switches (sessions carry their own
  `cwd`); a hard process recycle per workspace could be added later if Kilo ever resolves
  paths from the process cwd rather than the session cwd.
- A retired worker that ignores `session/cancel` continues in the background until it exits;
  its output/events are discarded and it cannot affect the new workspace's UI or state.
- Skipped per the brief: G-05 editor context, G-06 unsaved-buffer overlay, G-08 extra tools.
