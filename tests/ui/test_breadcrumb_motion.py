"""Breadcrumb path enter: chips settle in when a new file path is set."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from aura.ui.motion import motion_allowed
from aura.ui.widgets.code_editor_breadcrumb import _BreadcrumbBar


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def bar(qapp):
    host = QWidget()
    host.resize(520, 40)
    bar = _BreadcrumbBar(host)
    bar.setGeometry(0, 0, 500, 28)
    host.show()
    qapp.processEvents()
    yield host, bar
    host.deleteLater()


def test_path_renders_segments(bar):
    _host, bar = bar
    bar.set_path("/tmp/proj/src/main.py", "/tmp/proj")
    texts = [
        bar._row.itemAt(i).widget().text()
        for i in range(bar._row.count())
        if bar._row.itemAt(i).widget() is not None
        and hasattr(bar._row.itemAt(i).widget(), "text")
    ]
    assert any("src" in text for text in texts)
    assert bar.isVisible()


def test_path_change_fades_in(bar, qapp):
    _host, bar = bar
    bar.set_path("/tmp/proj/src/main.py", "/tmp/proj")
    if motion_allowed():
        assert bar.graphicsEffect() is not None
        QTest.qWait(220)
        qapp.processEvents()
        assert bar.graphicsEffect() is None


def test_rapid_path_changes_do_not_leave_effects(bar, qapp):
    _host, bar = bar
    for name in ("a.py", "b.py", "c.py"):
        bar.set_path(f"/tmp/proj/src/{name}", "/tmp/proj")
    QTest.qWait(220)
    qapp.processEvents()
    assert bar.graphicsEffect() is None
    assert bar.isVisible()


def test_empty_path_hides_bar(bar):
    _host, bar = bar
    bar.set_path("/tmp/proj/src/main.py", "/tmp/proj")
    bar.set_path("", "")
    assert not bar.isVisible()
