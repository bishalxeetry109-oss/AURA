"""Dock title bars paint as milled rail headers."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QImage, QPainter, QRectF
from aura.ui.widgets.rail_header import RailHeaderSlab, paint_rail_header


def _painted(width: int = 260, height: int = 32) -> QImage:
    image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    paint_rail_header(painter, QRectF(0, 0, width, height))
    painter.end()
    return image


def test_rail_header_lays_a_specular_lip_on_the_top_edge(qapp) -> None:
    image = _painted()
    assert image.pixelColor(48, 0).alpha() > 0


def test_rail_header_carries_an_accent_latch_under_the_lip(qapp) -> None:
    image = _painted()
    assert image.pixelColor(26, 3).alpha() > 0


def test_rail_header_grooves_the_bottom_edge(qapp) -> None:
    image = _painted()
    assert image.pixelColor(130, 31).alpha() > 0


def test_rail_header_face_stays_clear_so_the_title_reads(qapp) -> None:
    image = _painted()
    assert image.pixelColor(130, 16).alpha() <= 12


def test_rail_header_skips_tiny_rects(qapp) -> None:
    image = _painted(4, 4)
    assert image.pixelColor(1, 1).alpha() == 0


def test_rail_header_slab_paints_itself(qapp) -> None:
    slab = RailHeaderSlab()
    try:
        slab.resize(260, 32)
        slab.show()
        qapp.processEvents()
        assert not slab.grab().toImage().isNull()
    finally:
        slab.close()


def test_explorer_dock_header_is_a_rail_slab(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    try:
        assert isinstance(win.explorer_dock.titleBarWidget(), RailHeaderSlab)
    finally:
        win.close()
