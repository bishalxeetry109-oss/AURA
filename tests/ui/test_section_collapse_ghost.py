"""Open Editors collapse ghost: layout hides immediately, motion overlays."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from aura.ui.widgets.open_editors import OpenEditorsView
from aura.ui.widgets.outline_view import OutlineView
from aura.ui.widgets.section_motion import SectionCollapseGhost
from aura.ui.widgets.timeline_view import TimelineView


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def host(qapp):
    host = QWidget()
    host.resize(300, 320)
    view = OpenEditorsView(host)
    view.setGeometry(0, 0, 280, 200)
    view.set_editors(
        [
            (0, "main.py", False, True),
            (1, "notes.py", True, False),
            (2, "app.py", False, False),
        ]
    )
    host.show()
    qapp.processEvents()
    yield host, view
    host.deleteLater()


def test_collapse_hides_list_immediately_and_plays_ghost(host, qapp):
    host_widget, view = host
    assert view.list.isVisible()
    origin = view.list.mapTo(host_widget, QPoint(0, 0))
    expected = QRect(origin.x(), origin.y(), view.list.width(), view.list.height())
    view.set_collapsed(True)
    assert view.list.isHidden()
    ghosts = host_widget.findChildren(SectionCollapseGhost)
    assert len(ghosts) == 1
    assert ghosts[0].geometry() == expected
    assert ghosts[0].isVisible()
    QTest.qWait(240)
    qapp.processEvents()
    assert host_widget.findChildren(SectionCollapseGhost) == []


def test_expand_shows_list_without_ghost(host, qapp):
    _host_widget, view = host
    view.set_collapsed(True)
    QTest.qWait(220)
    qapp.processEvents()
    view.set_collapsed(False)
    assert view.list.isVisible()
    assert _host_widget.findChildren(SectionCollapseGhost) == []


def test_collapse_when_already_hidden_is_quiet(host, qapp):
    host_widget, view = host
    view.set_collapsed(True)
    QTest.qWait(240)
    qapp.processEvents()
    view.set_collapsed(True)
    assert host_widget.findChildren(SectionCollapseGhost) == []


def test_outline_collapse_plays_ghost(qapp):
    host = QWidget()
    host.resize(300, 320)
    view = OutlineView(host)
    view.setGeometry(0, 0, 280, 200)
    view.set_symbols([("function", "main", 1, "def main()")])
    host.show()
    qapp.processEvents()
    assert view.list.isVisible()
    view._toggle_collapsed()
    assert view.list.isHidden()
    assert host.findChildren(SectionCollapseGhost)
    QTest.qWait(220)
    qapp.processEvents()
    host.deleteLater()


def test_timeline_collapse_plays_ghost(qapp):
    host = QWidget()
    host.resize(300, 320)
    view = TimelineView(host)
    view.setGeometry(0, 0, 280, 200)
    view.set_events(
        [{"timestamp": 1.0, "kind": "local", "title": "Saved main.py", "detail": "main.py"}]
    )
    host.show()
    qapp.processEvents()
    assert view.list.isVisible()
    view._toggle_collapsed()
    assert view.list.isHidden()
    assert host.findChildren(SectionCollapseGhost)
    QTest.qWait(220)
    qapp.processEvents()
    host.deleteLater()
