"""Regression coverage for the notification-surface upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.notifications import NotificationCenter, NotificationToast


def test_notification_center_builds_header_and_footer_frames(qapp) -> None:
    from aura.ui.qt import QFrame

    entries = [
        {"title": "Agent run finished", "body": "Review the changes.", "kind": "success", "time": "12:42"},
        {"title": "Apply blocked", "body": "Save the buffer first.", "kind": "error", "time": "12:38"},
    ]
    center = NotificationCenter(entries)
    try:
        assert center.objectName() == "notificationCenter"
        assert center.findChild(QFrame, "notificationCenterHeader") is not None
        assert center.findChild(QFrame, "notificationCenterFooter") is not None
        assert center.count_label.text() == "2 items"
        cards = center.findChildren(QFrame, "notificationCenterItem")
        assert len(cards) == 2
        assert {card.property("kind") for card in cards} == {"success", "error"}
        center.set_entries([])
        assert center.empty_label.isVisibleTo(center)
        assert not center.clear_button.isEnabled()
    finally:
        center.close()


def test_notification_center_toast_keeps_its_contract(qapp) -> None:
    toast = NotificationToast("Saved", "File saved", kind="success", timeout_ms=0)
    try:
        assert toast.objectName() == "notificationToast"
        assert toast.title_label.text() == "Saved"
        assert toast.body_label.text() == "File saved"
        assert toast.property("kind") == "success"
    finally:
        toast.close()


def test_toast_pauses_and_lifts_on_hover(qapp) -> None:
    toast = NotificationToast("Saved", "File saved", kind="success", timeout_ms=50)
    try:
        assert toast._timer.isActive()
        toast.pause_for_hover()
        assert not toast._timer.isActive()
        toast.resume_after_hover()
        assert toast._timer.isActive()
    finally:
        toast.close()


def test_toast_hover_lift_respects_reduced_motion(qapp, monkeypatch) -> None:
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    toast = NotificationToast("Saved", "File saved", kind="success", timeout_ms=0)
    try:
        toast.pause_for_hover()
        assert toast._hover == 1.0
        assert toast._elev.blurRadius() >= 38.0
    finally:
        toast.close()


def test_notification_center_uses_depth_empty_state(qapp) -> None:
    center = NotificationCenter([])
    center.show()
    qapp.processEvents()
    try:
        assert center._empty_state.isVisibleTo(center)
        center.set_entries([{"title": "One", "body": "Body", "kind": "info"}])
        qapp.processEvents()
        assert not center._empty_state.isVisibleTo(center)
    finally:
        center.close()


def test_toast_stack_mounts_shared_pointer_light(qapp) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight
    from aura.ui.widgets.notifications import ToastStack

    stack = ToastStack()
    stack.push("Saved", "File saved", kind="success", timeout_ms=0)
    stack.show()
    qapp.processEvents()
    try:
        light = stack.findChild(ChromePointerLight)
        assert light is not None
        assert light.isVisible()
    finally:
        stack.close()


def test_notification_surface_qss_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Notification surface" in qss
        for marker in (
            "QDialog#notificationCenter",
            "QFrame#notificationCenterItem",
            'QFrame#notificationCenterItem[kind="success"]',
            "QLabel#notificationCenterItemTitle",
            "QToolButton#notificationCenterDismiss",
            "QPushButton#notificationCenterClear",
        ):
            assert marker in qss, marker
        if "Workbench panel views" in qss:
            assert qss.index("Notification surface") > qss.index("Workbench panel views")
