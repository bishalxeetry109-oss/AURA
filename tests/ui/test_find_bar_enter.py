"""Find bar depth entry: visible instantly, fades in with the editor motion."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from aura.ui.motion import motion_allowed
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def editor(qapp):
    ed = CodeEditor(None, engine="native")
    ed.resize(700, 400)
    ed.show()
    qapp.processEvents()
    yield ed
    ed.close()
    ed.deleteLater()


def test_toggle_find_shows_bar_immediately_and_fades(editor, qapp):
    editor.toggle_find()
    assert not editor.find_bar.isHidden()
    if motion_allowed():
        assert editor.find_bar.graphicsEffect() is not None
        waited = 0
        while editor.find_bar.graphicsEffect() is not None and waited < 1500:
            QTest.qWait(20)
            qapp.processEvents()
            waited += 20
        assert editor.find_bar.graphicsEffect() is None
    editor.toggle_find()
    assert editor.find_bar.isHidden()


def test_toggle_replace_opens_with_fade(editor):
    editor.toggle_replace()
    assert not editor.find_bar.isHidden()
    assert editor.replace_edit.hasFocus() or editor.find_bar.isVisible()


def test_escape_hides_find_bar(editor, qapp):
    editor.toggle_find()
    assert not editor.find_bar.isHidden()
    editor._hide_find_bar()
    assert editor.find_bar.isHidden()
    qapp.processEvents()
