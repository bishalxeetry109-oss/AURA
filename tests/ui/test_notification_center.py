"""Notification center dialog lists, dismisses, and clears notifications."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QFrame, QPushButton, QToolButton


def _window(tmp_path: Path):
    from aura.core.state import AppState
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def _center(win):
    from aura.ui.widgets.notifications import NotificationCenter

    center = NotificationCenter(list(reversed(win._notifications)), win)
    center.dismissed.connect(win._dismiss_notification)
    center.clear_requested.connect(win._clear_notifications)
    return center


def test_notification_center_lists_newest_first(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.notify("First", "one", "info")
    win.notify("Second", "two", "success")
    win.notify("Third", "three", "warning")

    center = _center(win)
    rows = center.findChildren(QFrame, "notificationCenterItem")
    assert len(rows) == 3
    assert center.count_label.text() == "3 items"
    titles = [row.findChild(type(center.count_label), "notificationCenterItemTitle").text() for row in rows]
    assert titles == ["Third", "Second", "First"]
    assert win._notifications[-1]["time"]
    center.deleteLater()
    win.close()


def test_notification_center_dismiss_and_clear(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.notify("Keep me", "one", "info")
    win.notify("Dismiss me", "two", "error")

    center = _center(win)
    rows = center.findChildren(QFrame, "notificationCenterItem")
    assert len(rows) == 2
    rows[0].findChild(QToolButton, "notificationCenterDismiss").click()
    qapp.processEvents()
    assert [item["title"] for item in win._notifications] == ["Keep me"]
    assert center.count_label.text() == "1 item"

    center.findChild(QPushButton, "notificationCenterClear").click()
    qapp.processEvents()
    assert win._notifications == []
    assert center.count_label.text() == ""
    assert not center.empty_label.isHidden()
    assert not center.clear_button.isEnabled()
    center.deleteLater()
    win.close()


def test_notification_center_items_paint_as_raised_slabs(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    win.notify("Glass card", "Painted with the shared slab material.", "success")
    center = _center(win)
    center.show()
    qapp.processEvents()
    try:
        rows = center.findChildren(QFrame, "notificationCenterItem")
        assert len(rows) == 1
        rest = rows[0].grab().toImage()
        rows[0]._hovered = True  # noqa: SLF001
        rows[0].update()
        qapp.processEvents()
        hovered = rows[0].grab().toImage()
        assert not rest.isNull() and not hovered.isNull()
        assert rest != hovered
    finally:
        center.deleteLater()
        win.close()


def test_notification_center_and_hunk_dialog_mount_pointer_light(qapp, tmp_path: Path) -> None:
    from aura.ui.widgets.git_panel import _HunkStageDialog
    from aura.ui.widgets.living_chrome import ChromePointerLight

    win = _window(tmp_path)
    win.notify("Light", "Follows the pointer.", "info")
    center = _center(win)
    center.show()
    qapp.processEvents()
    light = center.findChild(ChromePointerLight)
    assert light is not None
    assert light.isVisible()
    center.close()
    win.close()

    hunk = _HunkStageDialog("src/app.py", "@@ -1 +1 @@\n-old\n+new\n", False)
    hunk.show()
    qapp.processEvents()
    hunk_light = hunk.findChild(ChromePointerLight)
    assert hunk_light is not None
    assert hunk_light.isVisible()
    hunk.close()


def test_show_notifications_menu_opens_center_and_clears_unread(qapp, tmp_path: Path, monkeypatch) -> None:
    from aura.ui.widgets import notifications as notifications_module

    win = _window(tmp_path)
    win.notify("Ping", "body", "info")
    assert win.notification_button.text() == "Notifications 1"

    opened: list[int] = []
    monkeypatch.setattr(
        notifications_module.NotificationCenter,
        "exec",
        lambda self: opened.append(len(self._entries)) or 0,
    )
    win._show_notifications_menu()
    qapp.processEvents()
    assert opened == [1]
    assert win._unread_notifications == 0
    assert win.notification_button.text() == "Notifications"
    win.close()
