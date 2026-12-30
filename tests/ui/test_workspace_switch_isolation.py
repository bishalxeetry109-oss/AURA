"""Workspace-switch isolation for the Kilo coding agent (G-07).

These tests exercise the real ``ChatPanel`` signals and state transitions:
switching workspace must drop the previous workspace's attached context,
queued prompts, chat-to-ACP session association and in-flight worker, and
must prevent late events or completions from touching the new workspace.
"""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.coding_tasks import CodingTaskService, CodingTaskState
from aura.core.file_application import ApplicationStore
from aura.integrations.kilo_acp import AgentMessageDelta
from aura.integrations.kilo_cli import KiloStatus
from aura.storage.db import KiloSessionRecord, SessionRecord
from aura.ui.widgets.chat_panel import ChatPanel


class _StubWorker:
    """Minimal stand-in for a running KiloWorker."""

    def __init__(self, *, fail_cancel: bool = False) -> None:
        self.cancelled = False
        self.fail_cancel = fail_cancel

    def isRunning(self) -> bool:  # noqa: N802 (QThread API)
        return True

    def wait(self, timeout=None) -> bool:  # noqa: N802 (QThread API)
        return True

    def cancel(self) -> None:
        if self.fail_cancel:
            self.fail_cancel = False
            raise RuntimeError("cancel failed")
        self.cancelled = True


class _StubConnectWorker:
    def isRunning(self) -> bool:  # noqa: N802 (QThread API)
        return False

    def wait(self, timeout=None) -> bool:  # noqa: N802 (QThread API)
        return True


def _switch_workspace(app_state, new_root: Path) -> None:
    app_state.workspace.close_all()
    app_state.workspace.open(new_root)
    app_state.events.workspace_opened.emit(str(new_root))


def _panel_with_workspace_task(app_state, tmp_path, *, fail_cancel: bool = False):
    b_root = tmp_path / "workspace-b"
    b_root.mkdir(exist_ok=True)
    panel = ChatPanel(app_state)
    worker = _StubWorker(fail_cancel=fail_cancel)
    panel._kilo_worker = worker
    panel._kilo_task_id = "task-a"
    panel._kilo_task_cwd = str(app_state.workspace.root)
    panel._kilo_task_title = "Workspace A task"
    panel._kilo_session_id = "sess-a"
    panel._kilo_session_cwd = str(app_state.workspace.root)
    panel._kilo_resume_selected = True
    panel.attach_context("File: a.py", "TOPSECRET-A")
    return panel, worker, b_root


def test_switch_clears_attached_context(qapp, app_state, tmp_path):
    panel = ChatPanel(app_state)
    panel.attach_context("File: a.py", "TOPSECRET-A")
    assert panel._attached_contexts
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    _switch_workspace(app_state, b_root)
    assert panel._attached_contexts == []
    assert panel._context_bar.isHidden()
    panel.deleteLater()


def test_switch_invalidates_active_session_association(qapp, app_state, tmp_path):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    assert panel._kilo_session_id == "sess-a"
    _switch_workspace(app_state, b_root)
    assert panel._kilo_session_id == ""
    assert panel._kilo_session_cwd == ""
    assert panel._kilo_resume_selected is False
    panel.deleteLater()


def test_workspace_b_cannot_acquire_workspace_a_acp_session(qapp, app_state, tmp_path):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    _switch_workspace(app_state, b_root)
    # A delayed session-ready callback from workspace A must be ignored.
    panel._on_kilo_session_ready("sess-a", "7.8.40", {"configOptions": []})
    assert panel._kilo_session_id == ""
    panel.deleteLater()


def test_historical_workspace_a_sessions_remain_recoverable(qapp, app_state, tmp_path):
    root_a = Path(app_state.workspace.root)
    project_a = app_state.storage.get_or_create_project_id(str(root_a))
    app_state.storage.save_kilo_session(
        KiloSessionRecord(
            session_id="sess-hist-a",
            project_id=project_a,
            project_root=str(root_a),
            title="A history",
        )
    )
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    panel = ChatPanel(app_state)
    _switch_workspace(app_state, b_root)
    ids_b = {
        panel.kilo_session_combo.itemData(i)
        for i in range(panel.kilo_session_combo.count())
    }
    assert "sess-hist-a" not in ids_b
    # Returning to workspace A still lists its historical session.
    _switch_workspace(app_state, root_a)
    panel._refresh_kilo_session_choices()
    ids_a = {
        panel.kilo_session_combo.itemData(i)
        for i in range(panel.kilo_session_combo.count())
    }
    assert "sess-hist-a" in ids_a
    assert app_state.storage.list_kilo_sessions(project_a)
    panel.deleteLater()


def test_delayed_workspace_a_events_cannot_update_workspace_b(qapp, app_state, tmp_path):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    _switch_workspace(app_state, b_root)
    before = panel.transcript.toPlainText()
    panel._on_kilo_event(AgentMessageDelta(session_id="sess-a", text="late A output"))
    assert panel.transcript.toPlainText() == before
    assert panel._active_assistant is None
    panel.deleteLater()


def test_delayed_workspace_a_completion_is_discarded(qapp, app_state, tmp_path):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    _switch_workspace(app_state, b_root)
    assert worker.cancelled is True
    panel._on_kilo_done(0, "sess-a", "end_turn")
    assert panel._kilo_session_id == ""
    assert "Workspace changed" in panel._status_text
    assert panel._kilo_retired_worker is worker
    panel.deleteLater()


def test_workspace_a_task_cannot_attach_to_b(qapp, app_state, tmp_path):
    store = ApplicationStore(tmp_path / "app-data")
    tasks = CodingTaskService(workflow_store=store)
    root_a = Path(app_state.workspace.root)
    task = tasks.create_task(
        task_id="task-a-recovery",
        workspace_root=root_a,
        title="A task",
        request_summary="fix A",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    app_state.coding_task_service = tasks
    panel = ChatPanel(app_state)
    panel._kilo_task_id = task.task_id
    panel._kilo_task_cwd = str(root_a)
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    _switch_workspace(app_state, b_root)
    assert tasks.get(task.task_id).state is CodingTaskState.CANCELLED
    assert "workspace changed" in tasks.get(task.task_id).error
    assert panel._kilo_task_id == ""
    assert panel._kilo_task_cwd == ""
    panel.deleteLater()


def test_uncancellable_worker_stays_retired_and_cannot_reuse_session(
    qapp, app_state, tmp_path
):
    class _IgnoringCancelWorker(_StubWorker):
        def cancel(self) -> None:
            return

    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    panel = ChatPanel(app_state)
    worker = _IgnoringCancelWorker()
    panel._kilo_worker = worker
    panel._kilo_task_id = "task-a"
    panel._kilo_task_cwd = str(app_state.workspace.root)
    panel._kilo_session_id = "sess-a"
    panel._kilo_session_cwd = str(app_state.workspace.root)
    _switch_workspace(app_state, b_root)
    assert panel._kilo_retired_worker is worker
    assert panel._kilo_session_id == ""
    panel._on_kilo_session_ready("sess-a", "7.8.40", {"configOptions": []})
    assert panel._kilo_session_id == ""
    panel.deleteLater()


def test_shutdown_during_workspace_transition_blocks_new_submissions(
    qapp, app_state, tmp_path
):
    panel, _worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    _switch_workspace(app_state, b_root)
    panel._shutdown_kilo_client()
    assert panel._kilo_shutting_down is True
    status = KiloStatus(True, path="kilo", version="test", acp_supported=True)
    panel._start_kilo_task("prompt after shutdown", status)
    assert panel._kilo_worker is not None
    assert panel._status_text == "Shutting down"
    panel.deleteLater()


def test_failed_session_restore_leaves_current_workspace_chat_intact(
    qapp, app_state, tmp_path
):
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    panel = ChatPanel(app_state)
    _switch_workspace(app_state, b_root)
    app_state.storage.save_session(
        SessionRecord(
            id="sess-empty-b",
            workspace_root=str(b_root),
            mode="kilo",
            messages=[],
            updated_at=1.0,
            title="Empty",
        )
    )
    panel.input.setPlainText("draft for B")
    assert panel.load_session("sess-empty-b") is False
    assert panel.input.toPlainText() == "draft for B"
    panel.deleteLater()


def test_switch_during_active_prompt_prevents_cross_workspace_delivery(
    qapp, app_state, tmp_path, monkeypatch
):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    panel._kilo_queue.append({"text": "old A prompt", "full_prompt": "A-secret prompt"})
    _switch_workspace(app_state, b_root)
    assert worker.cancelled is True
    assert panel._kilo_queue == []
    # A prompt submitted in B is queued behind the retiring worker, but must
    # be composed only from workspace B state.
    routed: list[tuple[str, str]] = []
    monkeypatch.setattr(
        panel, "_route_prompt", lambda raw, full, deferred=None: routed.append((raw, full))
    )
    panel.input.setPlainText("what changed in this project?")
    panel.send_message()
    assert len(panel._kilo_queue) == 1
    queued = panel._kilo_queue[0]["full_prompt"]
    assert "TOPSECRET-A" not in queued
    assert "A-secret prompt" not in queued
    panel._cleanup_kilo_worker()
    assert len(routed) == 1
    assert routed[0][0] == "what changed in this project?"
    assert "TOPSECRET-A" not in routed[0][1]
    panel.deleteLater()


def test_failed_cancellation_does_not_allow_stale_session_reuse(
    qapp, app_state, tmp_path
):
    panel, worker, b_root = _panel_with_workspace_task(app_state, tmp_path, fail_cancel=True)
    _switch_workspace(app_state, b_root)
    assert panel._kilo_retired_worker is worker
    assert panel._kilo_session_id == ""
    panel._on_kilo_session_ready("sess-a", "7.8.40", {"configOptions": []})
    assert panel._kilo_session_id == ""
    panel.deleteLater()


def test_repeated_switches_do_not_accumulate_stale_state(qapp, app_state, tmp_path):
    root_a = Path(app_state.workspace.root)
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    panel = ChatPanel(app_state)
    for root in (b_root, root_a, b_root):
        _switch_workspace(app_state, root)
        panel.attach_context("File: a.py", "TOPSECRET-A")
        panel._kilo_session_id = "sess-stale"
        panel._kilo_queue.append({"text": "stale", "full_prompt": "stale"})
        _switch_workspace(app_state, b_root)
        assert panel._attached_contexts == []
        assert panel._kilo_session_id == ""
        assert panel._kilo_queue == []
    panel.deleteLater()


def test_load_session_rejects_workspace_a_chat_in_workspace_b(
    qapp, app_state, tmp_path
):
    root_a = Path(app_state.workspace.root)
    app_state.storage.save_session(
        SessionRecord(
            id="sess-foreign-a",
            workspace_root=str(root_a),
            mode="kilo",
            messages=[{"role": "user", "content": "TOPSECRET-A chat"}],
            updated_at=1.0,
            title="A chat",
        )
    )
    panel = ChatPanel(app_state)
    b_root = tmp_path / "workspace-b"
    b_root.mkdir()
    _switch_workspace(app_state, b_root)
    assert panel.load_session("sess-foreign-a") is False
    assert "TOPSECRET-A" not in panel.transcript.toPlainText()
    assert panel._ide_session_id == ""
    panel.deleteLater()


def test_stale_connect_worker_cannot_clobber_workspace_b_connect_state(
    qapp, app_state, tmp_path
):
    panel, _worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    worker_a = _StubConnectWorker()
    panel._kilo_connect_worker = worker_a
    panel._kilo_connect_pending = ("A prompt", None, "A prompt", None)
    _switch_workspace(app_state, b_root)
    worker_b = _StubConnectWorker()
    pending_b = ("B prompt", None, "B prompt", None)
    panel._kilo_connect_worker = worker_b
    panel._kilo_connect_pending = pending_b
    panel._on_kilo_connect_ready(object(), worker_a)
    assert panel._kilo_connect_worker is worker_b
    assert panel._kilo_connect_pending is pending_b
    panel.deleteLater()


def test_delayed_status_and_runtime_events_dropped_after_switch(
    qapp, app_state, tmp_path
):
    panel, _worker, b_root = _panel_with_workspace_task(app_state, tmp_path)
    _switch_workspace(app_state, b_root)
    before = panel.transcript.toPlainText()
    before_status = panel._status_text
    panel._on_kilo_line("late A line")
    panel._on_kilo_status("late A status")
    panel._on_kilo_runtime_info(
        {"version": "9.9.9", "auth_status": "unauthenticated", "auth_methods": ()}
    )
    panel._dispatch_acp_event(AgentMessageDelta(session_id="sess-a", text="late A event"))
    assert panel.transcript.toPlainText() == before
    assert panel._status_text == before_status
    panel.deleteLater()


def test_invalid_workspace_identity_prevents_agent_execution(
    qapp, app_state, tmp_path
):
    missing = tmp_path / "does-not-exist"
    app_state.workspace.close_all()
    app_state.workspace.root = missing
    panel = ChatPanel(app_state)
    status = KiloStatus(True, path="kilo", version="test", acp_supported=True)
    panel._start_kilo_task("hello", status)
    assert panel._kilo_worker is None
    assert panel._status_text == "Workspace unavailable"
    assert "no longer" in panel.transcript.toPlainText().lower()
    panel.deleteLater()
