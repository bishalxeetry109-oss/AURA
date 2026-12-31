"""Dialog rise overlay and its hook from fade_window."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.motion import fade_window
from aura.ui.qt import QDialog, QLabel, QVBoxLayout
from aura.ui.widgets.dialog_motion import DialogRise


def _dialog(width: int = 520, height: int = 320) -> QDialog:
    dialog = QDialog()
    dialog.resize(width, height)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("Session History"))
    return dialog


def test_dialog_rise_paints_distinct_frames_and_cleans_up(qapp) -> None:
    dialog = _dialog()
    dialog.show()
    qapp.processEvents()
    rise = DialogRise(dialog, 160)
    rise.start()
    qapp.processEvents()
    try:
        assert rise.is_active()
        rise.set_progress(0.0)
        start = rise.grab().toImage()
        rise.set_progress(0.5)
        middle = rise.grab().toImage()
        rise.set_progress(1.0)
        end = rise.grab().toImage()
        assert not start.isNull()
        assert middle != start
        assert end != middle
        rise._finish()
        assert not rise.is_active()
    finally:
        dialog.close()


def test_fade_window_schedules_a_dialog_rise(qapp) -> None:
    dialog = _dialog()
    dialog.show()
    qapp.processEvents()
    fade_window(dialog, 150)
    for _ in range(6):
        qapp.processEvents()
    rises = dialog.findChildren(DialogRise)
    assert rises
    for item in rises:
        item.animation().stop()
        item._finish()
    dialog.close()


def test_small_windows_do_not_get_a_rise(qapp) -> None:
    dialog = _dialog(120, 90)
    dialog.show()
    qapp.processEvents()
    fade_window(dialog, 150)
    for _ in range(6):
        qapp.processEvents()
    assert not dialog.findChildren(DialogRise)
    dialog.close()


def test_history_dialog_rises_on_open(qapp, tmp_path) -> None:
    import time

    from aura.storage.db import Storage
    from aura.ui.dialogs.history_dialog import HistoryDialog

    dialog = HistoryDialog(Storage(tmp_path / "state.db"), str(tmp_path))
    dialog.show()
    deadline = time.monotonic() + 3.0
    rises = []
    while time.monotonic() < deadline and not rises:
        qapp.processEvents()
        rises = dialog.findChildren(DialogRise)
    assert rises
    for item in rises:
        item.animation().stop()
        item._finish()
    dialog.close()
