"""Quick Open: Ctrl+Enter opens the highlighted file to the side."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from aura.ui.widgets.command_palette import QuickOpenDialog


def _dialog(tmp_path) -> QuickOpenDialog:
    (tmp_path / "alpha.py").write_text("print('a')\n", encoding="utf-8")
    dialog = QuickOpenDialog(str(tmp_path), recent_files=[])
    dialog.input.setText("alpha.py")
    dialog._filter()
    return dialog


def test_ctrl_enter_opens_file_to_side(qapp, tmp_path) -> None:
    dialog = _dialog(tmp_path)
    opened: list[tuple[str, int]] = []
    dialog.file_side_selected = lambda path, line: opened.append((str(path), int(line)))
    assert dialog.list.currentItem() is not None
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier
    )
    QApplication.sendEvent(dialog.input, event)
    assert len(opened) == 1
    assert opened[0][0].endswith("alpha.py")


def test_side_open_falls_back_to_file_selected(qapp, tmp_path) -> None:
    dialog = _dialog(tmp_path)
    opened: list[str] = []
    dialog.file_selected = lambda path: opened.append(str(path))
    dialog._activate_current_side()
    assert len(opened) == 1 and opened[0].endswith("alpha.py")


def test_hint_mentions_open_to_side(qapp, tmp_path) -> None:
    dialog = _dialog(tmp_path)
    assert "Open to the Side" in dialog.hint.text()
