"""UI tests for loading a stored session and the history dialog."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aura.ui.widgets import chat_panel_kilo

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_acp import (
    ACPOption,
    AgentMessageDelta,
    PermissionRequest,
    ToolCallComplete,
    ToolCallStart,
)
from aura.integrations.kilo_cli import KiloCLI
from aura.storage.db import KiloSessionRecord, SessionRecord, Storage
from aura.ui.dialogs.history_dialog import HistoryDialog, session_title
from aura.ui.qt import QTimer
from aura.ui.widgets.chat_panel import ChatPanel, KiloWorker


def _saved(storage: Storage, root: Path, session_id: str = "h1") -> SessionRecord:
    record = SessionRecord(
        id=session_id,
        workspace_root=str(root),
        mode="code",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "Fix the login bug"},
            {"role": "assistant", "content": "I patched it."},
            {"role": "tool", "content": "tests passed"},
        ],
    )
    storage.save_session(record)
    return record


def test_chat_panel_renders_kilo_acp_messages_and_tool_results(qapp, app_state) -> None:
    panel = ChatPanel(app_state)

    panel._on_kilo_event(
        AgentMessageDelta("kilo-session", "I will run the focused test.")
    )
    panel._on_kilo_event(
        ToolCallStart(
            "kilo-session",
            "call-1",
            "Run tests",
            {"command": "pytest"},
        )
    )
    panel._on_kilo_event(
        ToolCallComplete(
            "kilo-session",
            "call-1",
            "Run tests",
            "2 passed",
        )
    )

    transcript = panel.transcript.toPlainText()
    assert "I will run the focused test." in transcript
    assert "Run tests" in transcript
    assert "2 passed" in transcript
    panel.close()


def test_chat_panel_lists_and_selects_saved_kilo_sessions(qapp, app_state, tmp_path: Path) -> None:
    storage = app_state.storage
    project_id = storage.get_or_create_project_id(str(tmp_path))
    storage.save_kilo_session(
        KiloSessionRecord(
            session_id="kilo-s1",
            project_id=project_id,
            project_root=str(tmp_path),
            title="Fix parser",
            status="completed",
        )
    )
    panel = ChatPanel(app_state)

    panel._refresh_kilo_session_choices()
    panel.kilo_session_combo.setCurrentIndex(1)

    assert panel.kilo_session_combo.itemText(1) == "Fix parser"
    assert panel._kilo_session_id == "kilo-s1"
    assert panel._kilo_resume_selected is True
    panel.close()


def test_kilo_permission_audit_does_not_store_raw_tool_input(
    qapp, app_state
) -> None:
    storage = app_state.storage
    panel = ChatPanel(app_state)
    request = PermissionRequest(
        request_id="permission-1",
        session_id="kilo-s1",
        tool_call={
            "toolCallId": "call-1",
            "kind": "terminal",
            "rawInput": {"command": "pytest --secret-value"},
        },
        options=(),
    )

    panel._audit_kilo_permission(
        request,
        ACPOption("allow-once", "Allow once", "allow_once"),
    )

    with storage._connect() as conn:
        row = conn.execute(
            "SELECT args_json, result_json, approved FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert "secret-value" not in row[0]
    assert row[2] == 1
    panel.close()


def test_kilo_worker_keeps_qt_event_loop_responsive(qapp) -> None:
    class _Client:
        connected = True
        initialized = True
        auth_status = "unknown"
        on_event = None
        on_permission = None

        def get_capabilities(self):
            return SimpleNamespace(
                runtime_version="7.8.12",
                protocol_version=1,
                auth_status=False,
                auth_methods=(),
            )

        def get_auth_status(self):
            raise AssertionError("unsupported auth status must not be queried")

        def create_session(self, _cwd, **_kwargs):
            return {"sessionId": "kilo-s1"}

        def set_model(self, _session_id, _model, **_kwargs):
            return {"sessionId": "kilo-s1"}

        def send_prompt(self, session_id, _prompt):
            time.sleep(0.08)
            self.on_event(AgentMessageDelta(session_id, "response"))
            return SimpleNamespace(
                exit_code=0,
                session_id=session_id,
                stop_reason="end_turn",
            )

    worker = KiloWorker(
        cli=KiloCLI(),
        client=_Client(),
        prompt="hello",
        model="model",
        cwd=".",
    )
    completed: list[tuple[int, str, str]] = []
    worker.finished_ok.connect(lambda *args: completed.append(args))
    timer_fired = threading.Event()
    QTimer.singleShot(5, timer_fired.set)

    worker.start()
    deadline = time.monotonic() + 2
    while worker.isRunning() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.002)
    worker.wait(1000)
    qapp.processEvents()

    assert timer_fired.is_set()
    assert completed == [(0, "kilo-s1", "end_turn")]


def test_history_dialog_lists_and_filters(qapp, tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    _saved(storage, tmp_path, "h1")
    second = _saved(storage, tmp_path, "h2")
    second.messages[1]["content"] = "Add dark mode"
    storage.save_session(second)
    storage.save_session(SessionRecord(
        id="draft", workspace_root=str(tmp_path), mode="code",
        messages=[{"role": "system", "content": "sys"}],
    ))

    dialog = HistoryDialog(storage, str(tmp_path))
    assert dialog.table.rowCount() == 2
    assert session_title(second) == "Add dark mode"
    dialog.filter.setText("login")
    assert dialog.table.rowCount() == 1
    dialog.filter.setText("")
    dialog.close()


def test_history_dialog_empty_without_project(qapp, tmp_path: Path) -> None:
    dialog = HistoryDialog(Storage(tmp_path / "state.db"), "")
    assert dialog.table.rowCount() == 0
    assert "Open a project" in dialog.note.text()
    dialog.close()


def test_budget_chip_tracks_attachments_history_and_thresholds(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    assert hasattr(panel, "budget_chip")
    # Empty session, empty draft: zero tokens, no state colour.
    assert panel.budget_chip.text() == "~0 tok (0%)"
    assert panel.budget_chip.property("state") == ""

    # Attachments are capped at 16k chars each: 40k chars -> 4,000 tokens (12%).
    panel.attach_context("File: big.py", "x" * 40_000)
    assert "4k" in panel.budget_chip.text()
    assert panel.budget_chip.property("state") == ""

    # Shrink the window to 16k and pile up attachments: 12k of 16k = 73% -> warn.
    panel.ctx_combo.setCurrentIndex(1)
    panel.attach_context("File: mid.py", "y" * 40_000)
    panel.attach_context("File: more.py", "z" * 40_000)
    assert panel.budget_chip.text().startswith("~12")
    assert panel.budget_chip.property("state") == "warn"

    # Draft text counts too: 400 chars -> 100 tokens (12k + 100 -> "12.1k").
    panel.input.setPlainText("w" * 400)
    assert "12.1k" in panel.budget_chip.text()
    panel.close()


def test_permission_combo_emits_and_syncs_without_loop(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    assert panel.permission_combo.count() == 3
    assert panel.permission_combo.itemData(0) == "supervised"

    received: list[str] = []
    panel.permission_mode_changed.connect(received.append)
    panel.permission_combo.setCurrentIndex(2)  # user picks "Advanced"
    assert received == ["advanced"]

    # Programmatic sync must not re-emit.
    panel.set_permission_mode("trusted")
    assert panel.permission_combo.currentData() == "trusted"
    assert received == ["advanced"]
    panel.close()


def test_followup_bar_shows_after_completion_and_prefills(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    assert not panel.followup_bar.isVisible()

    panel._finish_task("Completed")
    assert panel.followup_bar.isVisible()

    # Clicking the "Add unit tests" chip prefills the composer.
    from aura.ui.qt import QPushButton

    chips = [
        b for b in panel.followup_bar.findChildren(QPushButton) if b.text() == "Add unit tests"
    ]
    assert len(chips) == 1
    chips[0].click()
    assert "unit tests" in panel.input.toPlainText()

    # A stopped turn and a new chat both hide the bar again.
    panel._finish_task("Failed")
    assert not panel.followup_bar.isVisible()
    panel._finish_task("Completed")
    panel.clear_chat()
    assert not panel.followup_bar.isVisible()
    panel.close()


def test_history_dialog_pin_archive_rename_fork(qapp, tmp_path: Path) -> None:
    storage = Storage(tmp_path / "state.db")
    _saved(storage, tmp_path, "h1")
    dialog = HistoryDialog(storage, str(tmp_path))
    assert dialog.table.rowCount() == 1
    dialog.table.selectRow(0)

    # Pin → title gets the pin marker and the button flips to "Unpin".
    dialog.pin_btn.click()
    assert storage.load_session("h1").pinned  # type: ignore[union-attr]
    assert dialog.pin_btn.text() == "Unpin"
    assert dialog.table.item(0, 0).text().startswith("◆")

    # Archive hides the row unless "Show archived" is checked.
    dialog.archive_btn.click()
    assert storage.load_session("h1").archived  # type: ignore[union-attr]
    assert dialog.table.rowCount() == 0
    dialog.show_archived.setChecked(True)
    assert dialog.table.rowCount() == 1
    assert "(archived)" in dialog.table.item(0, 0).text()
    dialog.table.selectRow(0)  # reload clears the selection
    assert dialog.archive_btn.text() == "Unarchive"

    # Fork copies the messages into a new session.
    dialog.fork_btn.click()
    sessions = storage.list_sessions(str(tmp_path))
    assert len(sessions) == 2
    fork = next(s for s in sessions if s.id != "h1")
    assert fork.title.startswith("Fork of ")
    dialog.close()


def test_history_dialog_export_and_import_round_trip(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = Storage(tmp_path / "state.db")
    _saved(storage, tmp_path, "h1")
    dialog = HistoryDialog(storage, str(tmp_path))
    dialog.table.selectRow(0)

    export_path = tmp_path / "export.json"
    monkeypatch.setattr(
        "aura.ui.dialogs.history_dialog.QFileDialog.getSaveFileName",
        staticmethod(lambda *a, **k: (str(export_path), "JSON (*.json)")),
    )
    dialog.export_btn.click()
    payload = json.loads(export_path.read_text(encoding="utf-8"))
    assert payload["format"] == "kali-session"
    assert payload["session"]["messages"][1]["content"] == "Fix the login bug"

    storage.delete_session("h1")
    monkeypatch.setattr(
        "aura.ui.dialogs.history_dialog.QFileDialog.getOpenFileName",
        staticmethod(lambda *a, **k: (str(export_path), "JSON (*.json)")),
    )
    dialog.import_btn.click()
    sessions = storage.list_sessions(str(tmp_path))
    assert len(sessions) == 1
    imported = sessions[0]
    assert imported.title == "Fix the login bug"
    assert imported.workspace_root == str(tmp_path)
    assert imported.id != "h1"  # import always allocates a fresh id
    assert dialog.table.rowCount() == 1
    dialog.close()


def test_history_dialog_import_rejects_non_session_json(
    qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = Storage(tmp_path / "state.db")
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    dialog = HistoryDialog(storage, str(tmp_path))
    monkeypatch.setattr(
        "aura.ui.dialogs.history_dialog.QFileDialog.getOpenFileName",
        staticmethod(lambda *a, **k: (str(bad), "JSON (*.json)")),
    )
    # The rejection path opens a modal warning box; stub it so the click returns.
    monkeypatch.setattr(
        "aura.ui.dialogs.history_dialog.QMessageBox.warning",
        staticmethod(lambda *a, **k: None),
    )
    dialog.import_btn.click()
    assert storage.list_sessions(str(tmp_path)) == []
    dialog.close()


def test_autonomous_mode_wraps_prompt_and_forces_verify(qapp, app_state) -> None:
    from aura.ui.widgets.chat_panel import _AUTONOMOUS_PREAMBLE

    panel = ChatPanel(app_state)
    panel.input.setPlainText("fix the login bug")
    captured: dict[str, str] = {}
    panel._route_prompt = lambda raw, full, **kw: captured.update(raw=raw, full=full)  # type: ignore[assignment]

    panel.kilo_autonomous.setChecked(True)
    panel.send_message()

    assert captured["raw"] == "fix the login bug"
    assert captured["full"].startswith(_AUTONOMOUS_PREAMBLE)
    assert "fix the login bug" in captured["full"]

    enabled, retries = panel._auto_verify_settings()
    assert enabled
    assert retries >= 3

    # Verify-loop follow-ups routed directly must not be re-wrapped.
    captured.clear()
    panel._route_prompt("verify follow-up", "verify follow-up")
    assert not captured["full"].startswith(_AUTONOMOUS_PREAMBLE)
    panel.close()


def test_worktree_agent_session_creates_worktree_and_requests_open(
    qapp, app_state, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "t"], check=True)
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.py"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "init"], check=True, capture_output=True)

    from aura.ui.qt import QInputDialog

    monkeypatch.setattr(
        QInputDialog, "getText", staticmethod(lambda *a, **k: ("feat-x", True))
    )
    panel = ChatPanel(app_state)
    emitted: list[str] = []
    panel.open_workspace_requested.connect(emitted.append)

    panel._new_worktree_agent_session()

    target = tmp_path / ".worktrees" / "feat-x"
    assert target.is_dir()
    assert emitted == [str(target)]
    assert ".worktrees/" in (tmp_path / ".gitignore").read_text(encoding="utf-8")
    panel.close()


def test_background_agent_runs_parallel_worker_with_card(
    qapp, app_state, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aura.ui.qt import QObject, Signal
    from aura.ui.widgets import chat_panel as cp

    class FakeWorker(QObject):
        line = Signal(str)
        finished_run = Signal(int)
        finished = Signal()
        failed = Signal(str)
        instances: list[FakeWorker] = []

        def __init__(self, prompt, **kwargs):
            super().__init__(kwargs.get("parent"))
            self.prompt = prompt
            self.kwargs = kwargs
            self.cancelled = False
            FakeWorker.instances.append(self)

        def start(self):
            self.finished_run.emit(0)

        def cancel(self):
            self.cancelled = True

    monkeypatch.setattr(chat_panel_kilo, "_BackgroundAgentWorker", FakeWorker)
    panel = ChatPanel(app_state)
    panel.kilo_autonomous.setChecked(True)
    panel.input.setPlainText("fix the bug")

    panel._run_prompt_in_background()

    assert len(FakeWorker.instances) == 1
    worker = FakeWorker.instances[0]
    assert "[Autonomous run" in worker.prompt
    assert "fix the bug" in worker.prompt
    assert worker.kwargs["cwd"] == str(tmp_path)
    assert panel._bg_agents == {}  # finished synchronously -> entry popped
    assert any(isinstance(child, cp._BackgroundAgentCard) for child in panel.findChildren(cp._BackgroundAgentCard))
    panel.close()


def test_background_agent_isolated_runs_in_git_worktree(
    qapp, app_state, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "t"], check=True)
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "a.py"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "init"], check=True, capture_output=True)

    from aura.ui.qt import QObject, Signal

    class FakeWorker(QObject):
        line = Signal(str)
        finished_run = Signal(int)
        finished = Signal()
        failed = Signal(str)
        instances: list[FakeWorker] = []

        def __init__(self, prompt, **kwargs):
            super().__init__(kwargs.get("parent"))
            self.prompt = prompt
            self.kwargs = kwargs
            FakeWorker.instances.append(self)

        def start(self):
            self.finished_run.emit(0)

        def cancel(self):
            pass

    monkeypatch.setattr(chat_panel_kilo, "_BackgroundAgentWorker", FakeWorker)
    panel = ChatPanel(app_state)
    panel.input.setPlainText("fix the bug")

    panel._run_prompt_in_background(isolated=True)

    assert len(FakeWorker.instances) == 1
    worker = FakeWorker.instances[0]
    worktree = Path(worker.kwargs["cwd"])
    assert worktree.is_dir()
    assert worktree.parent == tmp_path / ".worktrees"
    assert worktree.name.startswith("bg-fix-the-bug-")
    # The worktree is a real checkout on its own branch.
    branch = subprocess.run(
        ["git", "-C", str(worktree), "branch", "--show-current"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    assert branch == worktree.name
    assert panel._bg_agents == {}
    panel.close()


def test_bg_agent_self_heals_then_stops_on_identical_failure(
    qapp, app_state, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aura.ui.qt import QObject, Signal
    from aura.ui.widgets import chat_panel as cp

    class FakeWorker(QObject):
        line = Signal(str)
        finished_run = Signal(int)
        finished = Signal()
        failed = Signal(str)
        prompts: list[str] = []

        def __init__(self, prompt, **kwargs):
            super().__init__(kwargs.get("parent"))
            self.prompt = prompt
            FakeWorker.prompts.append(prompt)

        def start(self):
            pass

        def cancel(self):
            pass

    monkeypatch.setattr(chat_panel_kilo, "_BackgroundAgentWorker", FakeWorker)
    panel = ChatPanel(app_state)
    card = cp._BackgroundAgentCard("t", parent=panel.chat_body)
    panel._bg_agents["r1"] = {
        "worker": None,
        "verify_worker": None,
        "card": card,
        "cwd": str(tmp_path),
        "retries": 0,
        "last_sig": "",
    }
    output = (
        "=== short test summary info ===\n"
        "FAILED tests/unit/test_x.py::test_a - assert False\n"
    )

    panel._on_bg_verify_done("r1", 1, "pytest -q", output)
    assert FakeWorker.prompts and "verification gate" in FakeWorker.prompts[-1]
    assert panel._bg_agents["r1"]["retries"] == 1

    # Same failure signature again -> identical-failure guard stops the loop.
    panel._on_bg_verify_done("r1", 1, "pytest -q", output)
    assert "r1" not in panel._bg_agents
    panel.close()


def test_bg_agent_card_open_button_emits_worktree(qapp) -> None:
    from aura.ui.widgets import chat_panel as cp

    paths: list[str] = []
    card = cp._BackgroundAgentCard("t", worktree="/tmp/wt", parent=None)
    card.open_requested.connect(paths.append)
    assert not card.open_btn.isHidden()
    card.open_btn.click()
    assert paths == ["/tmp/wt"]

    plain = cp._BackgroundAgentCard("t2")
    assert plain.open_btn.isHidden()


def test_bg_agent_finish_writes_audit_entry(qapp, app_state, tmp_path: Path) -> None:
    from aura.ui.widgets import chat_panel as cp

    panel = ChatPanel(app_state)
    card = cp._BackgroundAgentCard("t", parent=panel.chat_body)
    panel._bg_agents["r1"] = {
        "worker": None,
        "verify_worker": None,
        "card": card,
        "cwd": str(tmp_path),
        "worktree": "",
        "retries": 0,
        "last_sig": "",
        "title": "fix bug",
        "prompt": "fix the bug",
    }
    panel._finish_bg_run("r1", True, "done")

    with app_state.storage._connect() as conn:
        rows = conn.execute(
            "SELECT tool_name, approved FROM audit_log"
        ).fetchall()
    assert ("background_agent", 1) in rows
    panel.close()


def test_stop_all_bg_agents_cancels_workers_and_verifiers(qapp, app_state, tmp_path: Path) -> None:
    from aura.ui.widgets import chat_panel as cp

    class FakeRunning:
        def __init__(self) -> None:
            self.cancelled = False

        def isRunning(self) -> bool:
            return True

        def cancel(self) -> None:
            self.cancelled = True

    panel = ChatPanel(app_state)
    worker, verifier = FakeRunning(), FakeRunning()
    for rid, w, vw in (("r1", worker, None), ("r2", None, verifier), ("r3", None, None)):
        panel._bg_agents[rid] = {
            "worker": w,
            "verify_worker": vw,
            "card": cp._BackgroundAgentCard(rid, parent=panel.chat_body),
            "cwd": str(tmp_path),
            "retries": 0,
            "last_sig": "",
        }

    panel._stop_all_bg_agents()

    assert worker.cancelled and verifier.cancelled
    assert panel.status_label.text() == "Stopping 2 background agent(s)"
    panel.close()
