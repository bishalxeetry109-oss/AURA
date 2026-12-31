"""Stage 06.7.1 verified integration-gap remediation tests."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aura.core.acp_session_registry import LiveACPSessionRegistry
from aura.core.application_controller import ApplicationController
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService, RecoveryClassification
from aura.core.coding_tasks import (
    CodingTaskService,
    CodingTaskState,
    CodingTaskWorkspaceMismatch,
)
from aura.core.file_application import ApplicationStore
from aura.core.state import AppState
from aura.integrations.kilo_cli import KiloCLI
from aura.services.agent_coordinator import AgentCoordinator


def _workspace(tmp_path: Path, name: str = "workspace") -> Path:
    root = tmp_path / name
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    return root


def _changeset_service(app_data: Path) -> ChangeSetService:
    return ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=app_data
        )
    )


def _create_changeset(service: ChangeSetService, root: Path, task_id: str = "task-1"):
    return service.create_change_set(
        root,
        [
            {
                "file_path": "service.py",
                "original_content": "def run():\n    return 1\n",
                "proposed_content": "def run():\n    return 2\n",
                "summary": "Return two",
            }
        ],
        task_id=task_id,
        summary="Return two",
    )


def test_task_session_link_is_persisted_and_used_by_recovery(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    app_data = tmp_path / "app-data"
    store = ApplicationStore(app_data)
    tasks = CodingTaskService(workflow_store=store)
    task = tasks.create_task(
        task_id="task-session-link",
        workspace_root=root,
        title="Link session",
        session_id="",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    tasks.link_session(task.task_id, "sess-live-1", workspace_root=root)
    with pytest.raises(CodingTaskWorkspaceMismatch):
        tasks.link_session(task.task_id, "sess-other", workspace_root=tmp_path)

    restarted_store = ApplicationStore(app_data)
    restored = CodingTaskService(workflow_store=restarted_store).get(task.task_id)
    assert restored is not None
    assert restored.session_id == "sess-live-1"
    registry = LiveACPSessionRegistry(workflow_store=restarted_store)
    recovery = CodingRecoveryService(
        CodingTaskService(workflow_store=restarted_store),
        CodingPlanService(workflow_store=restarted_store),
        ChangeSetService(),
        session_validator=registry.is_live_session,
    )
    record = next(r for r in recovery.recover_on_startup() if r.task_id == task.task_id)
    assert record.classification is RecoveryClassification.WAITING_FOR_USER
    assert any("ACP session" in warning for warning in record.warnings)


def test_workspace_switch_invalidates_pending_changesets_and_persists(
    tmp_path: Path,
) -> None:
    root = _workspace(tmp_path, "old")
    other = _workspace(tmp_path, "new")
    app_data = tmp_path / "app-data"
    service = _changeset_service(app_data)
    change_set = _create_changeset(service, root)
    assert service.invalidate_workspace_change(other) == 1
    assert service.get(change_set.change_set_id).state is ChangeSetState.INVALIDATED
    restarted = _changeset_service(app_data)
    recovered = restarted.get_recovered(change_set.change_set_id)
    assert recovered is not None
    assert recovered.state == "invalidated"
    assert "workspace changed" in recovered.last_error


def test_controller_surfaces_startup_recovery_failures(tmp_path: Path, monkeypatch) -> None:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"

    def fail_recovery(self):
        raise RuntimeError("recovery journal unavailable")

    monkeypatch.setattr(ChangeSetService, "recover_unfinished", fail_recovery)
    controller = ApplicationController(state)
    try:
        assert any(
            failure["stage"] == "changesets"
            and "recovery journal unavailable" in failure["error"]
            for failure in controller.startup_recovery_failures
        )
        assert getattr(state, "startup_recovery_failures", [])
        assert any(
            record.classification is RecoveryClassification.RECOVERY_FAILED
            and "changesets" in record.title
            for record in controller.coding_recovery_service.last_records
        )
    finally:
        controller.shutdown()


@pytest.mark.live
@pytest.mark.skipif(shutil.which("kilo") is None, reason="Kilo CLI is not installed")
def test_installed_kilo_cli_reports_acp_capability() -> None:
    status = KiloCLI().status(timeout=10)
    if not status.available and "TimeoutExpired" in (status.error or ""):
        pytest.skip("Kilo CLI probe timed out under system load")
    assert status.available is True
    assert bool(status.version)
    assert status.acp_supported is True
