"""Stage 06.4.3 asynchronous Git strip refresh and stale-result tests."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.git import GitStatus, GitStatusEntry
from aura.ui.main_window import MainWindow
from aura.ui.widgets.chat_panel import ChatPanel


def _wait(qapp, predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return bool(predicate())


def _status(branch: str, dirty: int = 1) -> GitStatus:
    entries = [GitStatusEntry(f"file{i}.py", "M", " ") for i in range(dirty)]
    return GitStatus(branch=branch, entries=entries)


def test_git_refresh_runs_off_gui_thread_and_updates_pill(
    qapp, app_state, monkeypatch
) -> None:
    main_thread = threading.get_ident()
    calls: list[tuple[int, str]] = []

    class FakeGitAdapter:
        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            calls.append((threading.get_ident(), "is_repo"))
            return True

        def status(self) -> GitStatus:
            calls.append((threading.get_ident(), "status"))
            return _status("main")

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    panel = ChatPanel(app_state)
    try:
        assert _wait(
            qapp,
            lambda: "main" in panel.git_pill.text()
            and "· 1" in panel.git_pill.text(),
        )
        assert calls
        assert all(tid != main_thread for tid, _ in calls)
    finally:
        panel.close()


def test_git_failure_is_recoverable_on_next_refresh(
    qapp, app_state, monkeypatch
) -> None:
    class FakeGitAdapter:
        fail = True

        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            return True

        def status(self) -> GitStatus:
            if type(self).fail:
                raise RuntimeError("simulated git failure")
            return _status("recovered")

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    panel = ChatPanel(app_state)
    try:
        assert _wait(qapp, lambda: "unavailable" in panel.git_pill.text())
        FakeGitAdapter.fail = False
        panel._refresh_git_strip()
        assert _wait(qapp, lambda: "recovered" in panel.git_pill.text())
    finally:
        panel.close()


def test_duplicate_refreshes_coalesce_and_newer_refresh_supersedes(
    qapp, app_state, monkeypatch
) -> None:
    class FakeGitAdapter:
        calls: list[str] = []
        started = threading.Event()
        release = threading.Event()
        block = False

        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            return True

        def status(self) -> GitStatus:
            name = Path(self.cwd).name
            type(self).calls.append(name)
            if type(self).block:
                type(self).started.set()
                type(self).release.wait(5.0)
            return _status(f"branch-{len(type(self).calls)}")

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    panel = ChatPanel(app_state)
    try:
        assert _wait(qapp, lambda: "branch-1" in panel.git_pill.text())
        FakeGitAdapter.calls.clear()
        FakeGitAdapter.block = True
        FakeGitAdapter.started.clear()
        FakeGitAdapter.release.clear()
        panel._refresh_git_strip()
        assert FakeGitAdapter.started.wait(2.0)
        panel._refresh_git_strip()
        panel._refresh_git_strip()
        assert len(FakeGitAdapter.calls) == 1
        FakeGitAdapter.release.set()
        assert _wait(
            qapp,
            lambda: len(FakeGitAdapter.calls) == 2
            and "branch-2" in panel.git_pill.text(),
        )
    finally:
        FakeGitAdapter.block = False
        FakeGitAdapter.release.set()
        panel.close()


def test_old_workspace_result_is_rejected_and_reopen_refreshes(
    qapp, app_state, tmp_path, monkeypatch
) -> None:
    class FakeGitAdapter:
        calls: list[str] = []
        started = threading.Event()
        release = threading.Event()
        block = False

        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            return True

        def status(self) -> GitStatus:
            name = Path(self.cwd).name
            type(self).calls.append(name)
            if type(self).block:
                type(self).started.set()
                type(self).release.wait(5.0)
            return _status(name)

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    panel = ChatPanel(app_state)
    try:
        assert _wait(qapp, lambda: "· 1" in panel.git_pill.text())
        other = tmp_path.parent / f"{tmp_path.name}-other"
        other.mkdir()
        FakeGitAdapter.calls.clear()
        FakeGitAdapter.block = True
        FakeGitAdapter.started.clear()
        FakeGitAdapter.release.clear()
        panel._refresh_git_strip()
        assert FakeGitAdapter.started.wait(2.0)
        app_state.workspace.root = other
        panel._refresh_git_strip()
        FakeGitAdapter.release.set()
        assert _wait(
            qapp,
            lambda: len(FakeGitAdapter.calls) == 2
            and other.name in panel.git_pill.text(),
        )
        FakeGitAdapter.block = False
        app_state.workspace.root = tmp_path
        panel._refresh_git_strip()
        assert _wait(qapp, lambda: tmp_path.name in panel.git_pill.text())
    finally:
        FakeGitAdapter.block = False
        FakeGitAdapter.release.set()
        panel.close()


def test_closed_chat_panel_rejects_late_git_result(
    qapp, app_state, monkeypatch
) -> None:
    class FakeGitAdapter:
        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            return True

        def status(self) -> GitStatus:
            return _status("normal")

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    panel = ChatPanel(app_state)
    try:
        assert _wait(qapp, lambda: "normal" in panel.git_pill.text())
        panel._shutdown_git_refresh()
        before = panel.git_pill.text()
        panel._on_git_strip_done(
            {
                "root": str(Path(app_state.workspace.root)),
                "generation": 999,
                "is_repo": True,
                "branch": "late",
                "dirty": 9,
            }
        )
        assert panel.git_pill.text() == before
    finally:
        panel.close()


def test_main_window_close_blocks_late_git_worker_update(
    qapp, app_state, monkeypatch
) -> None:
    class FakeGitAdapter:
        started = threading.Event()
        release = threading.Event()
        block = False

        def __init__(self, cwd) -> None:
            self.cwd = cwd

        def is_repo(self) -> bool:
            return True

        def status(self) -> GitStatus:
            if type(self).block:
                type(self).started.set()
                type(self).release.wait(5.0)
            return _status("normal")

    monkeypatch.setattr("aura.integrations.git.GitAdapter", FakeGitAdapter)
    window = MainWindow(app_state)
    try:
        panel = window.chat_panel
        assert _wait(qapp, lambda: "normal" in panel.git_pill.text())
        FakeGitAdapter.block = True
        FakeGitAdapter.started.clear()
        FakeGitAdapter.release.clear()
        panel._refresh_git_strip()
        assert FakeGitAdapter.started.wait(2.0)
        before = panel.git_pill.text()
        window.close()
        FakeGitAdapter.release.set()
        for _ in range(20):
            qapp.processEvents()
            time.sleep(0.01)
        assert panel.git_pill.text() == before
        assert panel._git_strip_closed
    finally:
        FakeGitAdapter.block = False
        FakeGitAdapter.release.set()
        window.close()


def test_closing_main_window_releases_top_level_widgets(
    qapp, app_state
) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window = MainWindow(app_state)
    window.close()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not any(isinstance(widget, MainWindow) for widget in qapp.topLevelWidgets())
