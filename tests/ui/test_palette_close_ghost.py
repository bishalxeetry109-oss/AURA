"""The command palette dissolves downward when it closes."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QWidget
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.command_palette import CommandPalette
from aura.ui.widgets.dialog_motion import OverlayDissolve


def test_overlay_dissolve_paints_and_fades(qapp) -> None:
    host = QWidget()
    host.setStyleSheet("background: #101226;")
    host.resize(520, 360)
    host.show()
    qapp.processEvents()
    pixmap = host.grab()
    from aura.ui.qt import QPoint

    ghost = OverlayDissolve(host, pixmap, QPoint(40, 30), tokens_for("aurora"), 160)
    ghost.start()
    qapp.processEvents()
    try:
        assert ghost.is_active()
        ghost.set_progress(0.0)
        start = ghost.grab().toImage()
        ghost.set_progress(0.5)
        middle = ghost.grab().toImage()
        ghost.set_progress(1.0)
        end = ghost.grab().toImage()
        assert not start.isNull()
        assert middle != start
        assert end != middle
        ghost._finish()
        assert not ghost.is_active()
    finally:
        host.close()


def test_palette_close_spawns_a_dissolve_ghost(qapp) -> None:
    host = QWidget()
    host.resize(900, 600)
    host.show()
    qapp.processEvents()
    palette = CommandPalette(host)
    palette.add_command("open", "Open File", lambda: None)
    palette.show()
    qapp.processEvents()
    try:
        palette.done(0)
        qapp.processEvents()
        ghosts = host.findChildren(OverlayDissolve)
        assert ghosts
        for item in ghosts:
            item.animation().stop()
            item._finish()
    finally:
        palette.close()
        host.close()
