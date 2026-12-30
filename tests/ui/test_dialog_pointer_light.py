"""Dialog headers share the shell's pointer-tracked light source."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QFrame, QPoint, QWidget
from aura.ui.theme.tokens import tokens_for
from aura.ui.widgets.living_chrome import ChromePointerLight, attach_pointer_light


def test_attach_pointer_light_auto_ticks_while_visible(qapp) -> None:
    host = QWidget()
    host.resize(360, 44)
    host.show()
    light = attach_pointer_light(host, tokens_for("aurora"))
    qapp.processEvents()
    try:
        assert isinstance(light, ChromePointerLight)
        assert light.is_auto_ticking()
        inside = host.mapToGlobal(QPoint(120, 20))
        for _ in range(14):
            light.tick_pointer(inside)
        x, alpha = light.pointer_state()
        assert alpha > 0.5
        assert abs(x - 120.0) < 24.0
    finally:
        host.close()


def test_auto_clock_stops_on_hide_and_reduced_motion(qapp) -> None:
    host = QWidget()
    host.resize(320, 40)
    host.show()
    light = attach_pointer_light(host, tokens_for("aurora"))
    qapp.processEvents()
    try:
        assert light.is_auto_ticking()
        host.hide()
        qapp.processEvents()
        assert not light.is_auto_ticking()
        host.show()
        qapp.processEvents()
        assert light.is_auto_ticking()
        light.set_animated(False)
        assert not light.is_auto_ticking()
        light.set_animated(True)
        assert light.is_auto_ticking()
    finally:
        host.close()


def test_attach_pointer_light_honours_reduced_motion(qapp, monkeypatch) -> None:
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    host = QWidget()
    host.resize(300, 40)
    host.show()
    light = attach_pointer_light(host, tokens_for("aurora"))
    qapp.processEvents()
    try:
        assert not light.is_auto_ticking()
        light.set_animated(True)
        assert light.is_auto_ticking()
    finally:
        host.close()


def test_version_diff_dialog_header_carries_the_pointer_light(qapp) -> None:
    from aura.ui.widgets.timeline_view import VersionDiffDialog

    dialog = VersionDiffDialog(
        None,
        path="src/main.py",
        title="src/main.py — 2 days ago",
        old_label="2 days ago",
        old_text="a = 1\n",
        new_label="Now",
        new_text="a = 2\n",
    )
    try:
        header = dialog.findChild(QFrame, "timelineDiffHeader")
        assert header is not None
        light = getattr(dialog, "_header_light", None)
        assert isinstance(light, ChromePointerLight)
        assert light.parent() is header
        dialog.show()
        qapp.processEvents()
        assert light.is_auto_ticking()
    finally:
        dialog.close()


def test_diff_review_dialog_header_carries_the_pointer_light(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.diff_review import DiffReviewDialog

    dialog = DiffReviewDialog(
        None,
        title="Review AI edit",
        path="/tmp/demo/sample.py",
        original="def value():\n    return 1\n",
        proposed="def value():\n    return 2\n",
        tokens=PALETTES["dark"],
    )
    try:
        header = dialog.findChild(QFrame, "reviewHeaderCard")
        assert header is not None
        light = getattr(dialog, "_header_light", None)
        assert isinstance(light, ChromePointerLight)
        assert light.parent() is header
    finally:
        dialog.close()
