"""Living Chrome pass: animated title-strip light and the status beacon."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.main_window import MainWindow
from aura.ui.qt import QImage, QPainter, QRect, Qt, QWidget
from aura.ui.theme.palettes import PALETTES, THEMES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.living_chrome import (
    ChromePointerLight,
    ChromeSweep,
    DockRevealWash,
    StatusBeacon,
    paint_beacon,
    paint_chrome_sweep,
    paint_pointer_glow,
)


def _sweep_frame(
    phase: float,
    *,
    still: bool = False,
    theme: str = "aurora",
    size: tuple[int, int] = (900, 32),
) -> QImage:
    image = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_chrome_sweep(
        painter,
        QRect(0, 0, size[0], size[1]),
        phase,
        PALETTES[theme],
        still=still,
    )
    painter.end()
    return image


def _beacon_frame(phase: float, state: str, theme: str = "aurora") -> QImage:
    image = QImage(36, 36, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_beacon(painter, 36, phase, state, PALETTES[theme])
    painter.end()
    return image


def test_chrome_sweep_animates_and_rest_frame_is_still(qapp) -> None:
    early = _sweep_frame(1.2)
    mid = _sweep_frame(2.6)
    assert early != mid
    # The specular band actually visits the middle of the strip.
    row = [mid.pixelColor(x, 10).lightness() for x in range(0, 900, 30)]
    assert max(row) > min(row)
    # Reduced motion freezes the light regardless of phase.
    assert _sweep_frame(1.2, still=True) == _sweep_frame(7.9, still=True)
    assert _sweep_frame(1.2, still=True) != mid
    # Light theme uses its own palette instead of inverting the dark frame.
    assert _sweep_frame(2.6, theme="light") != mid


def test_beacon_states_are_distinct_and_working_orbits(qapp) -> None:
    idle = _beacon_frame(0.4, "idle")
    working = _beacon_frame(0.4, "working")
    error = _beacon_frame(0.4, "error")
    assert idle != working
    assert working != error
    assert idle != error
    assert _beacon_frame(0.4, "working") != _beacon_frame(1.1, "working")
    assert _beacon_frame(0.4, "idle") != _beacon_frame(1.7, "idle")
    unknown = _beacon_frame(0.4, "nonsense")
    assert unknown == idle


def test_chrome_sweep_widget_tracks_host_and_motion(qapp) -> None:
    host = QWidget()
    host.resize(640, 300)
    sweep = ChromeSweep(host, PALETTES["aurora"])
    assert sweep.width() == 640
    assert sweep.height() == 32
    host.resize(820, 300)
    sweep.follow_host()
    assert sweep.width() == 820
    assert sweep.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    sweep.set_animated(False)
    assert not sweep.is_animating()
    host.show()
    qapp.processEvents()
    assert not sweep.is_animating()
    sweep.set_animated(True)
    assert sweep.is_animating()
    host.close()


def test_status_beacon_widget_switches_state(qapp) -> None:
    beacon = StatusBeacon("idle", PALETTES["aurora"])
    assert beacon.state() == "idle"
    beacon.set_state("working")
    assert beacon.state() == "working"
    beacon.set_state("not-a-state")
    assert beacon.state() == "idle"
    beacon.set_animated(False)
    assert not beacon.is_animating()
    beacon.set_state("error")
    assert beacon.state() == "error"


def test_beacon_state_reads_agent_status_text() -> None:
    assert MainWindow._beacon_state_for("Ready") == "idle"
    assert MainWindow._beacon_state_for("Ready · Ollama") == "idle"
    assert MainWindow._beacon_state_for("Generating…") == "working"
    assert MainWindow._beacon_state_for("Executing tool…") == "working"
    assert MainWindow._beacon_state_for("Kilo failed") == "error"
    assert MainWindow._beacon_state_for("Kilo unavailable for proposal retry") == "error"
    assert MainWindow._beacon_state_for("") == "idle"


def test_main_window_mounts_living_chrome(qapp, app_state) -> None:
    win = MainWindow(app_state)
    win.resize(1500, 900)
    win.show()
    qapp.processEvents()
    try:
        sweep = win.chrome_sweep
        assert sweep.parentWidget() is win
        assert sweep.width() == win.width()
        assert sweep.height() == 32
        assert sweep.is_animating()
        assert win.status_beacon.parentWidget() is win.statusBar()
        win._set_agent_status("Generating…")
        assert win.status_beacon.state() == "working"
        win._set_agent_status("Ready")
        assert win.status_beacon.state() == "idle"
        win.resize(1700, 900)
        qapp.processEvents()
        assert win.chrome_sweep.width() == win.width()
    finally:
        win.close()


def test_pointer_glow_follows_cursor_x_and_respects_intensity(qapp) -> None:
    def frame(pointer_x: float, intensity: float = 1.0):
        image = QImage(520, 44, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.black)
        painter = QPainter(image)
        painted = paint_pointer_glow(
            painter,
            QRect(0, 0, 520, 44),
            pointer_x,
            PALETTES["aurora"],
            intensity=intensity,
        )
        painter.end()
        return painted, image

    left_ok, left = frame(90)
    right_ok, right = frame(430)
    assert left_ok and right_ok
    assert left != right
    assert left.pixelColor(90, 20).lightness() > left.pixelColor(300, 20).lightness()
    off_ok, off = frame(90, intensity=0.0)
    assert off_ok is False
    blank = QImage(520, 44, QImage.Format.Format_ARGB32)
    blank.fill(Qt.GlobalColor.black)
    assert off == blank


def test_chrome_pointer_light_tracks_pointer_and_motion(qapp) -> None:
    from aura.ui.qt import QPoint

    host = QWidget()
    host.resize(420, 44)
    light = ChromePointerLight(host, PALETTES["aurora"])
    host.show()
    qapp.processEvents()
    try:
        assert light.parentWidget() is host
        assert light.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        center = host.mapToGlobal(QPoint(210, 22))
        for _ in range(20):
            light.tick_pointer(center)
        x, alpha = light.pointer_state()
        assert 180.0 < x < 240.0
        assert alpha > 0.5
        away = host.mapToGlobal(QPoint(-400, -400))
        for _ in range(30):
            light.tick_pointer(away)
        assert light.pointer_state()[1] < alpha
        light.set_animated(False)
        assert light.pointer_state() == (0.0, 0.0)
    finally:
        host.close()


def test_main_window_mounts_pointer_lights_on_chrome(qapp, app_state) -> None:
    win = MainWindow(app_state)
    win.resize(1500, 900)
    win.show()
    qapp.processEvents()
    try:
        lights = win.findChildren(ChromePointerLight)
        assert len(lights) >= 3
        assert all(light.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents) for light in lights)
        for light in lights:
            assert light._animated == bool(win._motion_ok)  # noqa: SLF001
    finally:
        win.close()


def test_dock_reveal_wash_animates_an_accent_edge(qapp) -> None:
    host = QWidget()
    host.resize(320, 220)
    host.show()
    qapp.processEvents()
    wash = DockRevealWash(host, "left", PALETTES["aurora"])
    try:
        assert wash.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        wash.set_progress(0.1)
        early = wash.grab().toImage()
        wash.set_progress(0.5)
        peak = wash.grab().toImage()
        wash.set_progress(0.99)
        done = wash.grab().toImage()
        assert early != peak
        assert peak != done
        assert peak.pixelColor(0, 110).alpha() > early.pixelColor(0, 110).alpha()
    finally:
        wash.close()
        host.close()


def test_dock_reveal_edge_follows_dock_side(qapp, app_state) -> None:
    win = MainWindow(app_state)
    try:
        assert win._dock_reveal_edge(win.explorer_dock) == "right"
        assert win._dock_reveal_edge(win.chat_dock) == "left"
        assert win._dock_reveal_edge(win.terminal_dock) == "top"
    finally:
        win.close()


def test_living_chrome_qss_is_balanced_everywhere() -> None:
    for theme in THEMES:
        if theme not in PALETTES:
            continue
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}"), theme
        assert "QWidget#statusBeacon" in qss
        assert "QToolButton#commandCenter" in qss
