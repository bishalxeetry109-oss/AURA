# KALI Stage 18 — Remove the helper-lease stack from the coordinator

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–17 changes remain uncommitted)

Scope: the coordinator's direct-model helper leases (`acquire_helper`,
`release_helper`, `cancel_helper`, …) were only ever acquired by the removed
parallel agent stack, the removed AI assistance service and the removed Ollama
tool bridge. The two remaining `cancel_helpers_by_role("ghost_text")` calls in
the chat panel had nothing to cancel, so the whole lease surface came out.
Workspace arbitration, task registration, file locks and the change workflow
coordination stay.

## Removed

- `HelperLease` (dataclass), `HelperUnavailable`, `DuplicateInferenceError`,
  `WRITE_ROLES`, `DEFAULT_HELPER_TTL_SECONDS` and the `helper_ttl_seconds`
  constructor argument in `src/aura/services/agent_coordinator.py`.
- Coordinator helper state (`_helpers`, `_inflight`, `_helper_ttl`,
  `_cancelled_tokens`) and every helper method: `acquire_helper`,
  `release_helper`, `cancel_helper`, `cancel_all_helpers`,
  `cancel_helpers_by_role`, `helper_for_role`, `helper_cancelled`,
  `_expire_helpers_locked`.
- Helper-owner handling in `orphaned_locks`, `release_orphaned_locks`,
  `active_models`, `stats()` (`"helpers"` key) and `shutdown()`.
- The re-exports `DuplicateInferenceError`, `HelperLease`, `HelperUnavailable`
  in `src/aura/services/__init__.py`; exports are now `AgentCoordinator`,
  `CoordinatorError` and `FileLockConflict`.
- `coordinator.cancel_helpers_by_role("ghost_text")` calls in
  `chat_panel_kilo_task.py` and `chat_panel_kilo_completion.py`.
- The helper-lease portion of `tests/unit/test_core.py`
  (`test_agent_coordinator_locks_files_and_blocks_helpers` becomes
  `test_agent_coordinator_locks_files_for_active_task`, keeping the ACP
  event → lock → unregister coverage).

## Not removed

- `AgentCoordinator` workspace arbitration, bounded queue, task registration,
  file locks, event recording and `FileLockConflict` — still used by the
  ChangeSet/proposal workflow and the recovery service.
- `core/coordination.py` (`WorkspaceCoordinationService`) and
  `chat_panel_coordination.py` — they read the remaining snapshot fields.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `tests/unit/test_core.py`, `test_stage06_5_6_workspace_arbitration.py`,
  `test_stage06_5_8_e2e_workflow.py`,
  `tests/ui/test_stage06_5_6_coordination_ui.py`,
  `tests/ui/test_stage06_5_8_qt_integration.py`,
  `tests/ui/test_agent_frontend_upgrade.py` — 47 passed.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` —
  all tests passed (4 skipped).
