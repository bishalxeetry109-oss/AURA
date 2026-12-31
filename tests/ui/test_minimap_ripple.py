"""Minimap click ripple: expanding accent ring at the jump point."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aura.ui.motion import motion_allowed
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.code_editor import CodeEditor
from aura.ui.widgets.code_minimap import CodeMinimap


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def minimap(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("\n".join(f"line {i}" for i in range(200)))
    editor.resize(600, 300)
    widget = CodeMinimap(editor.editor, dict(active_tokens()))
    widget.resize(84, 240)
    widget.show()
    qapp.processEvents()
    yield widget
    widget.close()
    editor.close()
    widget.deleteLater()
    editor.deleteLater()


def _wait_for_ripple(minimap, qapp, timeout_ms: int = 1500) -> None:
    waited = 0
    while minimap.ripple_progress() < 1.0 and waited < timeout_ms:
        QTest.qWait(20)
        qapp.processEvents()
        waited += 20


def test_ripple_plays_and_finishes(minimap, qapp):
    minimap._play_ripple(40.0, 60.0)
    if motion_allowed():
        assert minimap.ripple_progress() < 1.0
        assert not minimap.grab().isNull()
        _wait_for_ripple(minimap, qapp)
    assert minimap.ripple_progress() >= 1.0


def test_click_triggers_ripple(minimap, qapp):
    QTest.mouseClick(minimap, Qt.MouseButton.LeftButton, pos=QPoint(42, 80))
    if motion_allowed():
        assert minimap.ripple_progress() < 1.0
        _wait_for_ripple(minimap, qapp)
    assert minimap.ripple_progress() >= 1.0


def test_ripple_paints_without_error(minimap):
    minimap._ripple_pos = QPointF(42.0, 60.0)
    minimap._ripple_t = 0.4
    assert not minimap.grab().isNull()
    minimap._ripple_t = 1.0
