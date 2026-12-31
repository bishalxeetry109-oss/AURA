"""Motion frame budget: live ambient stays small and decorative widgets share frames."""

from __future__ import annotations

from aura.ui.qt import QColor, QImage, QPainter, QRect, Qt, QWidget
from aura.ui.widgets.ambient_backdrop import (
    _FRAME_CACHE,
    _FRAME_MAX_DIM,
    clear_ambient_cache,
    paint_ambient,
)


def test_live_ambient_frame_is_rasterized_at_a_capped_size(qapp) -> None:
    clear_ambient_cache()
    width, height = 1920, 1080
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.black)
    painter = QPainter(image)
    assert paint_ambient(painter, QRect(0, 0, width, height), "aurora", phase=1.5) is True
    painter.end()

    frames = list(_FRAME_CACHE.values())
    assert frames
    pixmap = frames[-1][1]
    assert max(pixmap.width(), pixmap.height()) <= _FRAME_MAX_DIM + 2
    # The capped bitmap is still upscaled over the whole surface.
    assert any(
        image.pixelColor(x, 320) != QColor(0, 0, 0) for x in range(100, width - 100, 100)
    )
    clear_ambient_cache()


def test_decorative_widgets_share_a_frame_instead_of_taking_turns(qapp) -> None:
    from aura.ui.motion import decorative_update, set_global_motion

    set_global_motion(False)
    host = QWidget()
    host.resize(320, 200)
    first = QWidget(host)
    second = QWidget(host)
    first.resize(40, 40)
    second.resize(40, 40)
    host.show()
    first.show()
    second.show()
    host.activateWindow()
    qapp.processEvents()
    try:
        first._decorative_update_at = 0.0
        second._decorative_update_at = 0.0
        assert decorative_update(first, min_interval=0.0) is True
        # The second widget advances in the same frame rather than waiting a turn.
        assert decorative_update(second, min_interval=0.0) is True
        # Neither widget repaints twice inside one shared frame.
        assert decorative_update(first, min_interval=0.0) is False
        second.hide()
        assert decorative_update(second, min_interval=0.0) is False
    finally:
        host.close()
