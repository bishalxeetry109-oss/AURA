"""Status shelf completion sweep: a one-shot aurora pulse along the hairline."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from aura.ui.widgets.living_chrome import StatusAuroraLine, StatusBeacon
from aura.ui.widgets.main_window_status import MainWindowStatusMixin


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def line(qapp):
    widget = StatusAuroraLine({"aurora": ["#6c8cff", "#8b5cf6", "#22d3ee"]})
    widget.resize(640, 2)
    yield widget
    widget.deleteLater()


def test_pulse_starts_and_finishes(line):
    assert not line.is_pulsing()
    line.pulse()
    assert line.is_pulsing()
    assert 0.0 <= line.pulse_progress() < 1.0
    line._pulse_started = line._clock.elapsed() / 1000.0 - 5.0
    assert not line.is_pulsing()
    assert line.pulse_progress() == 0.0


def test_pulse_paints_without_error(line):
    line.show()
    line.pulse()
    image = line.grab()
    assert image.width() > 0
    assert image.height() >= 2
    line.hide()


def test_pulse_restarts_after_finishing(line):
    line.pulse()
    line._pulse_started -= 4.0
    assert not line.is_pulsing()
    line.pulse()
    assert line.is_pulsing()


class _StatusHost(QWidget, MainWindowStatusMixin):
    def __init__(self) -> None:
        super().__init__()
        self.agent_label = QLabel(self)
        self.status_beacon = StatusBeacon("idle")
        self.status_aurora = StatusAuroraLine(
            {"aurora": ["#6c8cff", "#8b5cf6", "#22d3ee"]}, self
        )


def test_working_to_idle_fires_completion_sweep(qapp):
    host = _StatusHost()
    try:
        host._set_agent_status("Running tests")
        assert host.status_beacon.state() == "working"
        assert not host.status_aurora.is_pulsing()
        host._set_agent_status("done")
        assert host.status_beacon.state() == "idle"
        assert host.status_aurora.is_pulsing()
    finally:
        host.deleteLater()


def test_idle_status_does_not_pulse(qapp):
    host = _StatusHost()
    try:
        host._set_agent_status("idle")
        assert not host.status_aurora.is_pulsing()
        host._set_agent_status("Ready")
        assert not host.status_aurora.is_pulsing()
    finally:
        host.deleteLater()
