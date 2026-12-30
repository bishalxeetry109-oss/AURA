# KALI Stage 19 — Remove the workspace coordination service and dead panel

Date: 2026-12-30
Branch: `feat/agent-chat-3d` (Stage 01–18 changes remain uncommitted)

Scope: `WorkspaceCoordinationService` reconciled workspace leases that nothing
ever acquired (no caller of `AgentCoordinator.acquire_workspace` survives), and
its chat-panel card `show_coordination_overview` had no caller anywhere in
`src/`. The diagnostic panel was unreachable and the service only re-read
coordinator snapshots, so both are gone. The coordinator itself (task
registration, locks, arbitration queue, telemetry) stays.

## Removed

- `src/aura/core/coordination.py` — `WorkspaceCoordinationService`,
  `CoordinationIssue`, `CoordinationRecoveryClass`.
- `src/aura/ui/widgets/chat_panel_coordination.py` —
  `ChatPanelCoordinationMixin` and its validation/arbitration buttons.
- `ChatPanelCoordinationMixin` from `ChatPanel`'s bases and imports.
- Application controller: the coordination service construction, the
  `state.coordination_service` hand-off, the startup and shutdown
  `reconcile()` calls, and the `coordination` service-registry entry.
- QSS (`ui/theme/qss/agent_cards.py`): `workspaceCoordinationCard`,
  `workspaceCoordinationDetails` and the retry-arbitration button selectors.
- `tests/ui/test_stage06_5_6_coordination_ui.py` (whole file), the
  coordination UI wiring in `tests/ui/test_stage06_5_8_qt_integration.py`,
  the `workspaceCoordinationCard` and `retryCoordinationArbitrationButton`
  names in `tests/ui/test_agent_cards_surface.py`, the reconciliation test in
  `tests/unit/test_stage06_5_6_workspace_arbitration.py`, and the
  coordination service from `_stack()` in
  `tests/unit/test_stage06_5_8_e2e_workflow.py` (the invariants test now reads
  the coordinator snapshot directly).

## Not removed

- `AgentCoordinator` arbitration, queue, file locks, coordination telemetry and
  `coordination_snapshot()`/`coordination_events()` — still exercised by the
  arbitration and durable workflow suites.
- `chat_panel_recovery.py` and the change-set/plan/proposal review cards.

## Verification

- `python -m ruff check src tests scripts` — passed.
- `python -m compileall -q src scripts` — clean.
- Import scan — all `aura.*` modules import (0 failures).
- `tests/unit/test_stage06_5_6_workspace_arbitration.py`,
  `test_stage06_5_8_e2e_workflow.py`, `test_core.py`,
  `tests/ui/test_stage06_5_8_qt_integration.py`,
  `tests/ui/test_agent_cards_surface.py` — passed after the selector fix.
- Full `python -m pytest tests/unit -q` with `QT_QPA_PLATFORM=offscreen` —
  all tests passed (4 skipped).
