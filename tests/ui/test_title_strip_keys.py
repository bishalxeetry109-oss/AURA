"""Title strip: menu items are keycaps and the brand mark lifts on hover."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QColor, QPixmap
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.brand_mark import GlowLogo


def _block(qss: str, selector: str) -> str:
    return qss.split(selector, 1)[1].split("}", 1)[0]


def test_menu_items_light_up_with_the_status_keycap_face() -> None:
    qss = build_qss("aurora")
    assert (
        "QMenuBar::item:selected {\n"
        "    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,\n"
        "        stop:0 rgba(255, 255, 255, 0.125), stop:1 rgba(255, 255, 255, 0.085));\n"
        "    border: 1px solid rgba(139, 123, 255, 0.45);\n"
        "    border-top-color: rgba(255, 255, 255, 0.24);"
    ) in qss


def test_menu_items_sink_while_their_menu_opens() -> None:
    qss = build_qss("aurora")
    block = _block(qss, "QMenuBar::item:pressed {")
    assert "stop:0 rgba(0, 0, 0, 0.32)" in block
    assert "padding-top: 5px" in block


def test_menu_keycaps_keep_balanced_braces_in_every_theme() -> None:
    for theme in ("aurora", "light", "solar", "sakura", "obsidian"):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "QMenuBar::item:pressed {" in qss


def test_brand_mark_lifts_a_backplate_on_hover(qapp) -> None:
    pixmap = QPixmap(16, 16)
    pixmap.fill(QColor("#8b5cf6"))
    logo = GlowLogo(pixmap)
    try:
        logo.set_animated(False)
        logo.show()
        qapp.processEvents()
        rest = logo.grab().toImage()
        logo._hover = 1.0
        logo.update()
        qapp.processEvents()
        hovered = logo.grab().toImage()
        assert rest != hovered
        assert logo._hover == 1.0
    finally:
        logo.close()


def test_brand_mark_hover_animation_targets_the_full_lift(qapp) -> None:
    logo = GlowLogo()
    try:
        logo._animate_hover(1.0)
        assert logo._hover_anim.endValue() == 1.0
        logo._animate_hover(0.0)
        assert logo._hover_anim.endValue() == 0.0
    finally:
        logo.close()


def test_brand_mark_emits_clicked_on_left_release(qapp) -> None:
    from aura.ui.qt import QEvent, QMouseEvent, QPointF, Qt

    logo = GlowLogo()
    try:
        logo.resize(34, 24)
        hits: list[bool] = []
        logo.clicked.connect(lambda: hits.append(True))
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            QPointF(12.0, 12.0),
            QPointF(12.0, 12.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        logo.mouseReleaseEvent(event)
        assert hits == [True]
    finally:
        logo.close()


def test_brand_mark_activates_from_the_keyboard(qapp) -> None:
    from aura.ui.qt import QEvent, QKeyEvent, Qt

    logo = GlowLogo()
    try:
        logo.resize(34, 24)
        hits: list[bool] = []
        logo.clicked.connect(lambda: hits.append(True))
        assert logo.focusPolicy() == Qt.FocusPolicy.StrongFocus
        logo.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier))
        assert hits == [True]
    finally:
        logo.close()
