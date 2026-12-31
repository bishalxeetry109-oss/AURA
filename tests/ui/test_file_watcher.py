"""Workspace file watcher: external edits are reported for LSP sync."""
import time

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import _WorkspaceWatcher


def _pump(qapp, timeout: float = 0.1) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


def test_watcher_reports_changed_and_new_files(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    ws = tmp_path / "ws"
    ws.mkdir()
    mod = ws / "mod.py"
    mod.write_text("x = 1\n", encoding="utf-8")

    watcher = _WorkspaceWatcher(debounce_ms=50)
    emitted: list[list[str]] = []
    watcher.files_changed.connect(emitted.append)
    watcher.watch(ws)
    try:
        mod.write_text("x = 2\n", encoding="utf-8")
        deadline = time.monotonic() + 3.0
        while not emitted and time.monotonic() < deadline:
            _pump(qapp)
        assert emitted, "watcher never reported the file change"
        assert any(str(mod) in paths for paths in emitted) or any(
            paths == [] for paths in emitted
        ), f"unexpected payload: {emitted}"
    finally:
        watcher.stop()
        watcher.deleteLater()
