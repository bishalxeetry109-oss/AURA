"""Stage 06.5.5 live ACP session UI, telemetry and explicit continuation."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.acp_session_registry import LiveACPSessionRegistry, SessionLifecycleState
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.qt import QLabel, QPushButton
from aura.ui.widgets.chat_panel import ChatPanel


def _setup(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    store = ApplicationStore(tmp_path / "app-data")
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    registry = LiveACPSessionRegistry(workflow_store=store)
    recovery = CodingRecoveryService(
        tasks, plans, change_sets, session_validator=registry.is_live_session
    )
    return root, store, tasks, plans, change_sets, registry, recovery


def _task(tasks, root, task_id: str, session_id: str = ""):
    task = tasks.create_task(
        task_id=task_id,
        workspace_root=root,
        title="Session task",
        request_summary="Return two",
        conversation_id="conv-1",
        session_id=session_id,
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    return task


def test_recovery_card_shows_live_session_actions_and_termination(
    qapp, app_state, tmp_path
):
    root, store, tasks, plans, change_sets, registry, recovery = _setup(tmp_path)
    task = _task(tasks, root, "task-live-ui", session_id="sess-live-ui")
    record = registry.register_session(
        workspace_root=root,
        task_id=task.task_id,
        process_id=222,
        acp_session_id="sess-live-ui",
    )
    registry.confirm_process(record.registration_id, 222)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    recovery.recover_on_startup()
    app_state.coding_recovery_service = recovery
    app_state.acp_session_registry = registry
    panel = ChatPanel(app_state)
    panel.show_coding_recovery()
    card = panel._recovery_cards["task-live-ui:resumable"]
    details = card.findChild(QLabel, "codingRecoveryDetails")
    assert "ACP session status: ready" in details.text()
    assert "Confirmed: True" in details.text()
    assert "Execution generation" in details.text()
    assert card.findChild(QPushButton, "viewAcpSessionDetailsButton") is not None
    assert card.findChild(QPushButton, "viewAcpEventHistoryButton") is not None
    assert card.findChild(QPushButton, "terminateAcpSessionButton") is not None
    assert panel._terminate_registered_session("task-live-ui") is True
    assert registry.get(record.registration_id).state is SessionLifecycleState.INVALIDATED
    assert panel._terminate_registered_session("task-live-ui") is True
    panel.deleteLater()


def test_resume_registers_fresh_session_without_replaying_prompt(
    qapp, app_state, tmp_path
):
    root, store, tasks, plans, change_sets, registry, recovery = _setup(tmp_path)
    task = _task(tasks, root, "task-resume-ui")
    recovery.recover_on_startup()
    record = registry.register_session(
        workspace_root=tmp_path,
        task_id="unrelated",
        process_id=88,
        acp_session_id="old-session-ui",
    )
    registry.confirm_process(record.registration_id, 88)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    app_state.coding_recovery_service = recovery
    app_state.acp_session_registry = registry
    panel = ChatPanel(app_state)
    panel._kilo_task_id = task.task_id
    panel._kilo_task_cwd = str(root)
    assert panel._resume_coding_analysis(task.task_id) is True
    continuation = registry.latest_for_task(task.task_id)
    assert continuation is not None
    assert continuation.registration_id != record.registration_id
    assert continuation.acp_session_id == ""
    assert continuation.state is SessionLifecycleState.STARTING
    assert continuation.valid is True
    assert task.state is CodingTaskState.INSPECTING
    assert panel._continuation_task_id == task.task_id
    panel.deleteLater()


def test_session_ui_does_not_show_active_for_stale_persisted_session(
    qapp, app_state, tmp_path
):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    store = ApplicationStore(tmp_path / "app-data")
    registry = LiveACPSessionRegistry(workflow_store=store)
    record = registry.register_session(
        workspace_root=root, task_id="task-old", process_id=50, acp_session_id="sess-old"
    )
    registry.confirm_process(record.registration_id, 50)
    registry.mark_ready(record.registration_id, runtime_confirmed=True)
    restored = LiveACPSessionRegistry(workflow_store=ApplicationStore(tmp_path / "app-data"))
    restored_record = restored.get(record.registration_id)
    assert restored_record.valid is False
    assert restored.is_live_session("sess-old") is False
    assert restored.list_active("task-old") == []
    panel = ChatPanel(app_state)
    app_state.acp_session_registry = restored
    assert panel._registry_record_for_task("task-old").valid is False
    panel.deleteLater()
