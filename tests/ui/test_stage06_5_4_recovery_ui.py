"""Stage 06.5.4 recovery card, explicit actions and shutdown persistence UI."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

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
    return root, store, tasks, plans, change_sets


def test_recovery_card_shows_classification_and_only_justified_actions(
    qapp, app_state, tmp_path
):
    root, store, tasks, plans, change_sets = _setup(tmp_path)
    task = tasks.create_task(
        task_id="task-rec-ui",
        workspace_root=root,
        title="Interrupted coding task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    recovery.recover_on_startup()
    app_state.coding_recovery_service = recovery
    panel = ChatPanel(app_state)
    panel.show_coding_recovery()
    panel.show_coding_recovery()
    assert len(panel._recovery_cards) == 1
    card = next(iter(panel._recovery_cards.values()))
    details = card.findChild(QLabel, "codingRecoveryDetails")
    assert details is not None
    assert "Recovery classification: resumable" in details.text()
    assert "Interrupted coding task" in details.text()
    assert card.findChild(QPushButton, "viewCodingRecoveryButton") is not None
    assert card.findChild(QPushButton, "revalidateRecoveryWorkspaceButton") is not None
    assert card.findChild(QPushButton, "resumeCodingAnalysisButton") is not None
    assert card.findChild(QPushButton, "abandonRecoveryTaskButton") is not None
    assert panel._resume_coding_analysis("task-rec-ui") is True
    assert tasks.get("task-rec-ui").state is CodingTaskState.INSPECTING
    panel.deleteLater()


def test_stale_workspace_does_not_offer_resume(qapp, app_state, tmp_path):
    root, store, tasks, plans, change_sets = _setup(tmp_path)
    tasks.create_task(
        task_id="task-stale-ui",
        workspace_root=root,
        title="Stale workspace task",
        request_summary="Return two",
    )
    root.rename(tmp_path / "moved")
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    recovery.recover_on_startup()
    app_state.coding_recovery_service = recovery
    panel = ChatPanel(app_state)
    panel.show_coding_recovery()
    card = panel._recovery_cards["task-stale-ui:stale_workspace"]
    assert "Recovery classification: stale_workspace" in card.findChild(
        QLabel, "codingRecoveryDetails"
    ).text()
    assert card.findChild(QPushButton, "resumeCodingAnalysisButton") is None
    assert panel._revalidate_recovery_workspace("task-stale-ui") is False
    panel.deleteLater()


def test_shutdown_persists_interrupted_task_for_next_startup(
    qapp, app_state, tmp_path
):
    root, store, tasks, plans, change_sets = _setup(tmp_path)
    app_state.coding_task_service = tasks
    app_state.coding_plan_service = plans
    app_state.change_set_service = change_sets
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-shutdown-ui"
    panel._kilo_task_cwd = str(root)
    panel._start_coding_task(
        root=root,
        title="Shutdown task",
        request_summary="Return two",
        conversation_id="conv-ui",
    )
    panel.shutdown_coding_workflow()
    persisted = CodingTaskService(
        workflow_store=ApplicationStore(tmp_path / "app-data")
    ).get("task-shutdown-ui")
    assert persisted is not None
    assert persisted.state is CodingTaskState.CANCELLED
    assert "application shutdown" in persisted.error
    panel.deleteLater()


def test_workspace_switch_cancels_old_pending_task(qapp, app_state, tmp_path):
    root, store, tasks, plans, change_sets = _setup(tmp_path)
    app_state.coding_task_service = tasks
    app_state.coding_plan_service = plans
    app_state.change_set_service = change_sets
    panel = ChatPanel(app_state)
    panel._kilo_task_id = "task-switch-ui"
    panel._kilo_task_cwd = str(root)
    panel._start_coding_task(
        root=root,
        title="Switch task",
        request_summary="Return two",
        conversation_id="conv-ui",
    )
    other = tmp_path / "other"
    other.mkdir()
    panel._on_workspace_changed_coding_tasks(other)
    task = tasks.get("task-switch-ui")
    assert task.state is CodingTaskState.CANCELLED
    assert "workspace changed" in task.error
    panel.deleteLater()
