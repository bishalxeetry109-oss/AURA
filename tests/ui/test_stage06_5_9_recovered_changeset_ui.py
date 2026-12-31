"""Stage 06.5.9 recovered ChangeSet details and safe explicit actions."""
from __future__ import annotations

from pathlib import Path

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


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    app_data = tmp_path / "app-data"
    store = ApplicationStore(app_data)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    task = tasks.create_task(
        task_id="task-ui-059",
        workspace_root=root,
        conversation_id="conv-ui-059",
        session_id="sess-ui-059",
        title="Recovered ChangeSet task",
        request_summary="Return two",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    proposals = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=app_data
    )
    change_sets = ChangeSetService(proposals)
    return root, app_data, tasks, plans, change_sets


def _approved(change_sets, root):
    change_set = change_sets.create_change_set(
        root,
        [
            {
                "file_path": "service.py",
                "original_content": "def run():\n    return 1\n",
                "proposed_content": "def run():\n    return 2\n",
                "summary": "Return two",
            }
        ],
        task_id="task-ui-059",
    )
    change_sets.review_all(change_set.change_set_id, actor="user", workspace_root=root)
    change_sets.approve(change_set.change_set_id, actor="user", workspace_root=root)
    return change_set


def test_recovered_changeset_card_shows_history_and_only_safe_actions(
    qapp, app_state, tmp_path, monkeypatch
):
    root, app_data, tasks, plans, change_sets = _setup(tmp_path)
    change_set = _approved(change_sets, root)
    store = ApplicationStore(app_data)
    restarted_tasks = CodingTaskService(workflow_store=store)
    restarted_plans = CodingPlanService(workflow_store=store)
    restarted = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=app_data
        )
    )
    recovery = CodingRecoveryService(restarted_tasks, restarted_plans, restarted)
    recovery.recover_on_startup()
    app_state.coding_task_service = restarted_tasks
    app_state.coding_plan_service = restarted_plans
    app_state.change_set_service = restarted
    app_state.coding_recovery_service = recovery
    panel = ChatPanel(app_state)
    emitted: list[object] = []
    panel.change_set_review_requested.connect(emitted.append)
    panel.show_coding_recovery()
    panel.show_coding_recovery()
    assert len(panel._recovery_cards) == 1
    card = next(iter(panel._recovery_cards.values()))
    details = card.findChild(QLabel, "codingRecoveryDetails")
    assert details is not None
    text = details.text()
    assert "Recovered ChangeSet metadata: needs_user_review" in text
    assert "Historical approval: approved" in text
    assert "Fresh approval required after restart: yes" in text
    assert "no file content was restored" in text.lower()
    assert card.findChild(QPushButton, "viewRecoveredChangeSetButton") is not None
    assert card.findChild(QPushButton, "requestFreshProposalButton") is not None
    assert card.findChild(QPushButton, "openRecoveryProposalReviewButton") is None
    assert card.findChild(QPushButton, "resumeCodingAnalysisButton") is None

    from aura.ui.qt import QMessageBox

    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    panel._open_recovery_proposal(change_set.change_set_id)
    assert emitted == []
    assert restarted.get(change_set.change_set_id) is None
    panel._request_fresh_proposal(change_set.change_set_id)
    assert restarted.get(change_set.change_set_id) is None
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
    panel.deleteLater()
