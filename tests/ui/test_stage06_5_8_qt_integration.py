"""Stage 06.5.8 Qt lifecycle integration across workflow, recovery and UI."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.acp_session_registry import LiveACPSessionRegistry
from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService
from aura.core.coding_plans import CodingPlanService
from aura.core.coding_recovery import CodingRecoveryService
from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.services.agent_coordinator import AgentCoordinator
from aura.ui.widgets import local_models_panel as lmp
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.local_models_panel import LocalModelsPanel


def _setup(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    store = ApplicationStore(tmp_path / "app-data")
    coordinator = AgentCoordinator(workflow_store=store)
    registry = LiveACPSessionRegistry(workflow_store=store)
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=coordinator, application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    recovery = CodingRecoveryService(
        tasks, plans, change_sets, session_validator=registry.is_live_session
    )
    return (
        root,
        store,
        coordinator,
        registry,
        tasks,
        plans,
        change_sets,
        recovery,
    )


def test_workspace_switch_cancels_queued_tasks_and_clears_old_ownership(
    qapp, app_state, tmp_path
):
    (
        root,
        store,
        coordinator,
        registry,
        tasks,
        plans,
        change_sets,
        recovery,
    ) = _setup(tmp_path)
    first = tasks.create_task(task_id="qt-task-1", workspace_root=root, title="One")
    second = tasks.create_task(task_id="qt-task-2", workspace_root=root, title="Two")
    for task in (first, second):
        tasks.transition(task.task_id, CodingTaskState.QUEUED)
        tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    coordinator.register_task("qt-task-1", cwd=str(root))
    coordinator.register_task("qt-task-2", cwd=str(root))
    app_state.agent_coordinator = coordinator
    app_state.acp_session_registry = registry
    app_state.coding_task_service = tasks
    app_state.coding_plan_service = plans
    app_state.change_set_service = change_sets
    panel = ChatPanel(app_state)
    other = tmp_path / "other"
    other.mkdir()
    panel._on_workspace_changed_coding_tasks(other)
    assert tasks.get("qt-task-1").state is CodingTaskState.CANCELLED
    assert tasks.get("qt-task-2").state is CodingTaskState.CANCELLED
    panel.deleteLater()


def test_closing_application_while_proposal_awaits_review_does_not_apply(
    qapp, app_state, tmp_path
):
    from aura.ui.main_window import MainWindow

    root = tmp_path / "workspace"
    root.mkdir()
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    live_registry = win.controller.acp_session_registry
    live_tasks = win.controller.coding_task_service
    task = live_tasks.create_task(
        task_id="qt-proposal", workspace_root=root, title="Proposal"
    )
    live_tasks.transition(task.task_id, CodingTaskState.QUEUED)
    live_tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    registration = live_registry.register_session(
        workspace_root=root,
        task_id=task.task_id,
        process_id=101,
        acp_session_id="sess-qt-close",
    )
    live_registry.confirm_process(registration.registration_id, 101)
    live_registry.mark_ready(registration.registration_id, runtime_confirmed=True)
    win.chat_panel._kilo_task_id = task.task_id
    win.chat_panel._kilo_task_cwd = str(root)
    for index in range(5):
        accepted, reason = live_registry.record_event(
            registration.registration_id,
            "ToolCallCompleted",
            task_id=task.task_id,
            workspace_root=root,
            execution_generation=registration.execution_generation,
            acp_session_id="sess-qt-close",
            sequence_id=f"qt-{index}",
        )
        assert accepted is True, reason
        qapp.processEvents()
    win.close()
    qapp.processEvents()
    assert win.isVisible() is False
    assert live_registry.is_live_session("sess-qt-close") is False
    assert (root / "service.py").read_text(encoding="utf-8") == "def run():\n    return 1\n"
    assert live_tasks.get(task.task_id).state is CodingTaskState.CANCELLED


def test_destroying_chat_widgets_while_events_arrive_is_safe(
    qapp, app_state, tmp_path
):
    (
        root,
        store,
        coordinator,
        registry,
        tasks,
        plans,
        change_sets,
        recovery,
    ) = _setup(tmp_path)
    task = tasks.create_task(task_id="qt-destroy", workspace_root=root, title="Destroy")
    recovery.recover_on_startup()
    app_state.agent_coordinator = coordinator
    app_state.acp_session_registry = registry
    app_state.coding_task_service = tasks
    app_state.coding_plan_service = plans
    app_state.coding_recovery_service = recovery
    panel = ChatPanel(app_state)
    panel.show_coding_recovery()
    registration = registry.register_session(
        workspace_root=root,
        task_id=task.task_id,
        process_id=202,
        acp_session_id="sess-destroy",
    )
    registry.confirm_process(registration.registration_id, 202)
    registry.mark_ready(registration.registration_id, runtime_confirmed=True)
    panel.deleteLater()
    qapp.processEvents()
    # Late events update only the registry and never touch the destroyed widget.
    accepted, reason = registry.record_event(
        registration.registration_id,
        "AssistantMessageReceived",
        task_id=task.task_id,
        workspace_root=root,
        execution_generation=registration.execution_generation,
        acp_session_id="sess-destroy",
    )
    assert accepted is True, reason
    qapp.processEvents()


def test_navigation_and_shutdown_while_hardware_probe_is_active(
    qapp, app_state, tmp_path, monkeypatch
):
    from aura.ui.main_window import MainWindow

    original_refresh = LocalModelsPanel.refresh
    monkeypatch.setattr(LocalModelsPanel, "refresh", lambda self: None)
    panel = LocalModelsPanel()
    monkeypatch.setattr(LocalModelsPanel, "refresh", original_refresh)
    status = SimpleNamespace(
        installed=False,
        executable="",
        version="",
        api_reachable=False,
        base_url="http://127.0.0.1:11434",
        managed_by_kali=False,
        managed_pid=None,
        running_models=[],
        models=[],
        error="",
    )
    panel._mgr = SimpleNamespace(
        base_url="http://127.0.0.1:11434",
        status=lambda: status,
        recover_managed_state=lambda: {},
    )
    monkeypatch.setattr(lmp, "build_compatibility_report", lambda url: None)
    monkeypatch.setattr(lmp, "KiloConfigManager", lambda path: SimpleNamespace(
        inspect_local_ollama=lambda: {},
    ))
    monkeypatch.setattr(lmp, "discover_rules", lambda root: [])
    monkeypatch.setattr(lmp, "discover_skills", lambda root: [])
    started = threading.Event()
    release = threading.Event()

    def blocked(generation=0, cancel_event=None):
        started.set()
        release.wait(2.0)

    monkeypatch.setattr(panel, "_refresh_worker", blocked)
    panel.refresh()
    assert started.wait(1.0)
    win = MainWindow(app_state)
    win.show()
    qapp.processEvents()
    for _ in range(5):
        for view in ("files", "git", "debug", "extensions"):
            win._open_sidebar_view(view)
            qapp.processEvents()
    win.close()
    qapp.processEvents()
    panel.shutdown()
    release.set()
    qapp.processEvents()
    assert panel._refresh_timer.isActive() is False
    panel.deleteLater()
