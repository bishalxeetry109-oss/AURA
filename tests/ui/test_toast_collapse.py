"""Toasts collapse out instead of disappearing in one frame."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QWidget
from aura.ui.widgets.notifications import NotificationToast, ToastStack


def test_toast_collapses_before_closing(qapp) -> None:
    host = QWidget()
    host.resize(360, 200)
    host.show()
    qapp.processEvents()
    toast = NotificationToast("Saved", "main.py was saved", timeout_ms=0, parent=host)
    toast.resize(300, 60)
    toast.show()
    qapp.processEvents()
    closed = []
    toast.closed.connect(closed.append)
    toast.dismiss()
    qapp.processEvents()
    try:
        assert toast._closing is True
        anim = getattr(toast, "_close_anim", None)
        assert anim is not None
        assert anim.state().name == "Running"
        assert closed == []
        anim.stop()
        toast._finish_dismiss()
        assert closed == [toast]
    finally:
        host.close()


def test_reduced_motion_closes_toast_instantly(qapp, monkeypatch) -> None:
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    host = QWidget()
    host.resize(360, 200)
    host.show()
    toast = NotificationToast("Saved", "", timeout_ms=0, parent=host)
    toast.resize(300, 60)
    toast.show()
    qapp.processEvents()
    closed = []
    toast.closed.connect(closed.append)
    try:
        toast.dismiss()
        assert closed == [toast]
        assert not hasattr(toast, "_close_anim")
    finally:
        host.close()


def test_stack_over_capacity_collapses_the_oldest_toast(qapp) -> None:
    host = QWidget()
    host.resize(420, 400)
    host.show()
    qapp.processEvents()
    stack = ToastStack(host)
    stack.resize(320, 320)
    stack.show()
    qapp.processEvents()
    try:
        toasts = [stack.push(f"Notice {i}", timeout_ms=0) for i in range(5)]
        qapp.processEvents()
        assert toasts[0]._closing is True
        assert len(stack._toasts) == 4
        assert toasts[0] in [t for t in stack.findChildren(NotificationToast)]
    finally:
        stack.close()
        host.close()
