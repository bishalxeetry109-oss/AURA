"""Split reveal: a newly opened editor pane materialises from its split edge."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import MainWindow
from aura.ui.qt import QImage, QPainter, QRect, Qt, QWidget
from aura.ui.theme.palettes import PALETTES
from aura.ui.widgets.living_chrome import (
    SplitReveal,
    paint_split_reveal,
    paint_split_settle,
)


def _reveal_frame(progress: float, theme: str = "aurora", size=(640, 320)) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    pane = QRect(size[0] // 2, 0, size[0] // 2, size[1])
    assert paint_split_reveal(painter, QRect(0, 0, size[0], size[1]), pane, progress, PALETTES[theme])
    painter.end()
    return image


def test_split_reveal_frames_settle_and_reject_finished_state(qapp) -> None:
    start = _reveal_frame(0.0)
    mid = _reveal_frame(0.5)
    assert start != mid
    image = QImage(64, 64, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    pane = QRect(32, 0, 32, 64)
    assert not paint_split_reveal(painter, QRect(0, 0, 64, 64), pane, 1.0, PALETTES["aurora"])
    assert not paint_split_reveal(painter, QRect(0, 0, 64, 64), QRect(0, 0, 2, 2), 0.2, PALETTES["aurora"])
    painter.end()
    assert _reveal_frame(0.3, theme="light") != _reveal_frame(0.3)


def test_split_reveal_widget_plays_and_stops(qapp) -> None:
    host = QWidget()
    host.resize(600, 300)
    host.show()
    qapp.processEvents()
    reveal = SplitReveal(host, PALETTES["aurora"], duration=120)
    assert not reveal.is_playing()
    reveal.play(QRect(300, 0, 300, 300))
    assert reveal.is_playing()
    assert reveal.isVisible()
    assert reveal.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    qapp.processEvents()
    reveal.stop()
    assert not reveal.is_playing()
    assert not reveal.isVisible()
    # Degenerate panes are ignored.
    reveal.play(QRect(0, 0, 1, 1))
    assert not reveal.is_playing()
    host.close()


@pytest.fixture()
def window(qapp, app_state):
    win = MainWindow(app_state)
    win.resize(1440, 900)
    win.show()
    qapp.processEvents()
    yield win
    for group in (
        getattr(win, "editor_tabs", None),
        getattr(win, "editor_tabs_b", None),
        getattr(win, "editor_tabs_c", None),
        getattr(win, "editor_tabs_d", None),
        getattr(win, "editor_tabs_e", None),
    ):
        if group is not None:
            group.close_all(force=True)
    win.close()


def test_split_open_plays_the_reveal_overlay(window, qapp) -> None:
    window._toggle_split_editor()
    qapp.processEvents()
    qapp.processEvents()
    overlay = getattr(window, "_split_reveal", None)
    assert overlay is not None
    assert overlay.parentWidget() is window.editor_split_container
    assert overlay.is_playing() or overlay.progress() >= 1.0


def test_split_reveal_is_skipped_for_reduced_motion(window, qapp) -> None:
    window._motion_ok = False
    window._toggle_split_editor()
    qapp.processEvents()
    qapp.processEvents()
    overlay = getattr(window, "_split_reveal", None)
    assert overlay is None or not overlay.is_playing()


def _settle_frame(progress: float, theme: str = "aurora", size=(640, 320)) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    pane = QRect(size[0] // 2, 0, size[0] // 2, size[1])
    assert paint_split_settle(painter, QRect(0, 0, size[0], size[1]), pane, progress, PALETTES[theme])
    painter.end()
    return image


def test_split_settle_fades_out_and_rejects_finished_state(qapp) -> None:
    assert _settle_frame(0.0) != _settle_frame(0.5)
    assert _settle_frame(0.0) != _reveal_frame(0.0)
    image = QImage(64, 64, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    pane = QRect(32, 0, 32, 64)
    assert not paint_split_settle(painter, QRect(0, 0, 64, 64), pane, 1.0, PALETTES["aurora"])
    assert not paint_split_settle(painter, QRect(0, 0, 64, 64), QRect(0, 0, 2, 2), 0.2, PALETTES["aurora"])
    painter.end()
    assert _settle_frame(0.3, theme="light") != _settle_frame(0.3)


def test_split_close_plays_the_settle_overlay(window, qapp) -> None:
    window._toggle_split_editor()
    qapp.processEvents()
    qapp.processEvents()
    window._toggle_split_editor()
    qapp.processEvents()
    qapp.processEvents()
    overlay = getattr(window, "_split_reveal", None)
    assert overlay is not None
    assert overlay._closing is True
    assert overlay._survivor.width() > 0
    assert overlay.is_playing() or overlay.progress() >= 1.0


def test_settle_flashes_the_survivor_pane(qapp) -> None:
    size = (640, 320)
    pane = QRect(320, 0, 320, 320)
    survivor = QRect(0, 0, 640, 320)

    def _frame(with_survivor: bool) -> QImage:
        image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        assert paint_split_settle(
            painter,
            QRect(0, 0, size[0], size[1]),
            pane,
            0.3,
            PALETTES["aurora"],
            survivor if with_survivor else None,
        )
        painter.end()
        return image

    assert _frame(True) != _frame(False)
