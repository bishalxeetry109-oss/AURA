"""Stage 06.7.1 Qt wiring for session binding and workspace ChangeSet invalidation."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.coding_tasks import CodingTaskService
from aura.core.file_application import ApplicationStore
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.widgets.chat_panel import ChatPanel


def _setup(tmp_path: Path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    app_data = tmp_path / "app-data"
    store = ApplicationStore(app_data)
    tasks = CodingTaskService(workflow_store=store)
    change_sets = ChangeSetService(
        ChangeProposalService(
            coordinator=AgentCoordinator(), application_root=app_data
        )
    )
    return root, tasks, change_sets


def test_chat_panel_session_ready_binds_task_session(qapp, app_state, tmp_path):
    root, tasks, change_sets = _setup(tmp_path)
    task = tasks.create_task(
        task_id="ui-gap-task",
        workspace_root=root,
        session_id="",
        title="Bind session",
    )
    app_state.coding_task_service = tasks
    app_state.change_set_service = change_sets
    panel = ChatPanel(app_state)
    panel._kilo_task_id = task.task_id
    panel._kilo_task_cwd = str(root)
    panel._on_kilo_session_ready("sess-bound-ui", "7.0", {})
    assert tasks.get(task.task_id).session_id == "sess-bound-ui"
    panel.deleteLater()


def test_chat_panel_workspace_switch_invalidates_pending_changeset(
    qapp, app_state, tmp_path
):
    root, tasks, change_sets = _setup(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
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
        task_id="ui-gap-task",
    )
    app_state.coding_task_service = tasks
    app_state.change_set_service = change_sets
    panel = ChatPanel(app_state)
    panel._on_workspace_changed_coding_tasks(other)
    assert change_sets.get(change_set.change_set_id).state is ChangeSetState.INVALIDATED
    panel.deleteLater()
