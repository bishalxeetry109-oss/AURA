"""File → Compare with File... opens a diff between the active file and a pick."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def _capture_diffs(win) -> list[tuple]:
    calls: list[tuple] = []
    win.editor_tabs.open_diff = lambda key, title, diff, icon_path=None: calls.append(
        (key, title, diff, icon_path)
    )
    return calls


def test_compare_active_with_file_opens_diff(qapp, tmp_path: Path, monkeypatch) -> None:
    from aura.ui import main_window as main_window_module

    left = tmp_path / "alpha.py"
    right = tmp_path / "beta.py"
    left.write_text("value = 1\n", encoding="utf-8")
    right.write_text("value = 2\n", encoding="utf-8")
    monkeypatch.setattr(
        main_window_module.MainWindow, "_check_provider_health", lambda self: None
    )
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(left))
    qapp.processEvents()
    calls = _capture_diffs(win)
    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(right), ""),
    )

    win._compare_active_with_file()
    qapp.processEvents()
    assert len(calls) == 1
    key, title, diff, icon_path = calls[0]
    assert key == f"compare-files:{left}:{right}"
    assert "alpha.py" in title and "beta.py" in title
    assert "-value = 1" in diff and "+value = 2" in diff
    assert icon_path == str(right)
    assert "Comparing alpha.py with beta.py" in win.statusBar().currentMessage()
    win.close()


def test_compare_cancelled_dialog_does_nothing(qapp, tmp_path: Path, monkeypatch) -> None:
    from aura.ui import main_window as main_window_module

    left = tmp_path / "one.py"
    left.write_text("x = 1\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    win.editor_tabs.open_file(str(left))
    qapp.processEvents()
    calls = _capture_diffs(win)
    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: ("", ""),
    )

    win._compare_active_with_file()
    qapp.processEvents()
    assert calls == []
    win.close()


def test_compare_with_file_requires_active_editor(qapp, tmp_path: Path, monkeypatch) -> None:
    import time

    from aura.ui import main_window as main_window_module

    win = _window(tmp_path)
    win.show()
    win.editor_tabs.close_all(force=True)
    called: list[int] = []
    monkeypatch.setattr(
        main_window_module.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: called.append(1) or ("", ""),
    )
    win._compare_active_with_file()
    deadline = time.monotonic() + 2.0
    while (
        time.monotonic() < deadline
        and "No file editor active" not in win.statusBar().currentMessage()
    ):
        qapp.processEvents()
    assert called == []
    assert "No file editor active" in win.statusBar().currentMessage()
    win.close()


def test_compare_with_selected_still_uses_shared_helper(qapp, tmp_path: Path) -> None:
    left = tmp_path / "src.py"
    right = tmp_path / "dst.py"
    left.write_text("a = 1\n", encoding="utf-8")
    right.write_text("a = 2\n", encoding="utf-8")
    win = _window(tmp_path)
    win.show()
    calls = _capture_diffs(win)
    win._select_for_compare(str(left))
    win._compare_with_selected(str(right))
    qapp.processEvents()
    assert len(calls) == 1
    assert calls[0][0] == f"compare-files:{left}:{right}"
    assert win._compare_path is None
    win.close()
