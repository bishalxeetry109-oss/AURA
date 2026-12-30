"""Alt+Click adds a cursor; Alt+drag still creates a box selection."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent

from aura.ui.widgets.code_editor import CodeEditor


def _press(widget, point, modifiers, kind=QEvent.Type.MouseButtonPress):
    button = Qt.MouseButton.LeftButton
    buttons = Qt.MouseButton.LeftButton if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton
    event = QMouseEvent(
        kind,
        QPointF(point),
        QPointF(widget.mapToGlobal(point)),
        button,
        buttons,
        modifiers,
    )
    from PySide6.QtWidgets import QApplication

    QApplication.sendEvent(widget.viewport(), event)


def _point_at(widget, position: int) -> QPointF:
    cursor = widget.textCursor()
    cursor.setPosition(position)
    widget.setTextCursor(cursor)
    rect = widget.cursorRect(cursor)
    return QPointF(rect.center().x(), rect.center().y())


def _editor(qapp) -> CodeEditor:
    editor = CodeEditor(engine="native")
    editor.resize(600, 400)
    editor.show()
    qapp.processEvents()
    return editor


def test_alt_click_adds_cursor_without_moving_primary(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("abc\ndef\n")
    widget = editor.editor
    qapp.processEvents()
    point = _point_at(widget, 5)
    cursor = widget.textCursor()
    cursor.setPosition(1)
    widget.setTextCursor(cursor)
    _press(widget, point, Qt.KeyboardModifier.AltModifier)
    _press(widget, point, Qt.KeyboardModifier.AltModifier, QEvent.Type.MouseButtonRelease)
    ranges = widget.extra_cursor_ranges()
    assert ranges == [(5, 5)]
    assert widget.textCursor().position() == 1


def test_alt_drag_creates_box_selection(qapp) -> None:
    editor = _editor(qapp)
    editor.set_text("aaXXbb\nccXXdd\n")
    widget = editor.editor
    qapp.processEvents()
    start = _point_at(widget, 2)
    end = _point_at(widget, 10)
    _press(widget, start, Qt.KeyboardModifier.AltModifier)
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        end,
        QPointF(widget.mapToGlobal(end)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.AltModifier,
    )
    from PySide6.QtWidgets import QApplication

    QApplication.sendEvent(widget.viewport(), move)
    _press(widget, end, Qt.KeyboardModifier.AltModifier, QEvent.Type.MouseButtonRelease)
    assert widget.box_selection_text()
    assert widget.extra_cursor_ranges() == []
