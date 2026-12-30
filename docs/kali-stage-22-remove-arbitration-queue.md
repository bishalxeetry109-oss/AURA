# KALI Stage 22 — Remove the unused workspace arbitration queue

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–21 changes remain uncommitted)

Scope: after Stage 18–19 the workspace arbitration queue had no producer —
nothing in `src/` called `AgentCoordinator.acquire_workspace`. The parallel
agent tasks it arbitrated are gone, so the lease/queue API and its snapshots
came out. Task registration, file locks, orphan lock cleanup and coordination
telemetry stay.

## Removed

- `AgentCoordinator` arbitration API: `ArbitrationOutcome`, `WorkspaceLease`,
  `ArbitrationRequest`, `ArbitrationResult`; `acquire_workspace`,
  `release_arbitration`, `cancel_queued_task`, `process_arbitration_queue`,
  `queue_entries`, `workspace_leases`, `invalidate_workspace_switch`,
  `cancel_active_task`, `retry_arbitration`, `_workspace_conflict_locked`,
  `_queue_request_locked`.
- Queue constructor arguments (`max_queue_size`, `max_active_tasks`,
  `queue_timeout_seconds`) and their state; `coordination_snapshot()` now
  returns only active tasks, file locks, orphaned locks, events, telemetry
  error and resource warnings.
- The `coordinator.invalidate_workspace_switch(...)` call on workspace switch
  in `chat_panel.py`.
- `tests/unit/test_stage06_5_6_workspace_arbitration.py` — replaced by
  `tests/unit/test_coordinator_locks_telemetry.py` covering file lock
  conflicts, orphan lock release, telemetry persistence and the resource
  monitor warning.
- Arbitration calls in `tests/unit/test_stage06_5_8_e2e_workflow.py` and
  `tests/ui/test_stage06_5_8_qt_integration.py`; those tests now exercise
  `register_task` / `lock_files` / `unregister_task` instead.

## Not removed

- `register_task`, `unregister_task`, `set_task_state`, `active_tasks`,
  `active_models`, `has_active_kilo_task`, `lock_files`, `unlock_files`,
  `lock_owner`, `is_locked`, `note_acp_event`, `orphaned_locks`,
  `release_orphaned_locks`, `record_coordination_event`, `coordination_events`,
  `coordination_snapshot`, `resource_warnings`, `stats` and `shutdown` — the
  ChangeSet/proposal flow and the ACP event path still use them.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `test_coordinator_locks_telemetry.py`, `test_stage06_5_8_e2e_workflow.py`,
  `tests/ui/test_stage06_5_8_qt_integration.py` — 12 passed.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` — all
  tests passed (4 skipped).
