"""Stage 06.5.7 Qt lifecycle, hardware probe and animation teardown tests."""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui import motion
from aura.ui.qt import QLabel
from aura.ui.widgets import local_models_panel as lmp
from aura.ui.widgets.local_models_panel import LocalModelsPanel


class _Mgr:
    base_url = "http://127.0.0.1:11434"

    def status(self):
        return SimpleNamespace(models=[], running_models=[])


def _panel(monkeypatch) -> LocalModelsPanel:
    original_refresh = LocalModelsPanel.refresh
    monkeypatch.setattr(LocalModelsPanel, "refresh", lambda self: None)
    panel = LocalModelsPanel()
    monkeypatch.setattr(LocalModelsPanel, "refresh", original_refresh)
    panel._mgr = _Mgr()
    monkeypatch.setattr(lmp, "build_compatibility_report", lambda url: {})
    monkeypatch.setattr(lmp, "KiloConfigManager", lambda path: SimpleNamespace(
        inspect_local_ollama=lambda: {}
    ))
    monkeypatch.setattr(lmp, "discover_rules", lambda root: [])
    monkeypatch.setattr(lmp, "discover_skills", lambda root: [])
    return panel


def test_hardware_probe_success_and_failure_are_marshalled_without_gui_access(
    qapp, monkeypatch
) -> None:
    panel = _panel(monkeypatch)
    monkeypatch.setattr(lmp, "detect_hardware", lambda: SimpleNamespace(gpu_name="Mock GPU"))
    panel._refresh_worker(generation=0, cancel_event=threading.Event())
    generation, payload, error = panel._refresh_results.get_nowait()
    assert error == ""
    assert payload["hardware"].gpu_name == "Mock GPU"

    def fail():
        raise RuntimeError("probe failed")

    monkeypatch.setattr(lmp, "detect_hardware", fail)
    panel._refresh_worker(generation=0, cancel_event=threading.Event())
    _generation, payload2, error2 = panel._refresh_results.get_nowait()
    assert "probe failed" in payload2["hardware_error"]
    panel.deleteLater()


def test_cancelled_or_stale_hardware_probe_result_is_discarded(
    qapp, monkeypatch
) -> None:
    panel = _panel(monkeypatch)
    called = []

    def probe():
        called.append(True)
        return SimpleNamespace(gpu_name="Late GPU")

    monkeypatch.setattr(lmp, "detect_hardware", probe)
    cancel = threading.Event()
    cancel.set()
    panel._refresh_worker(generation=1, cancel_event=cancel)
    assert panel._refresh_results.empty()
    assert called == []
    panel._refresh_generation = 5
    panel._refresh_worker(generation=4, cancel_event=threading.Event())
    assert panel._refresh_results.empty()
    assert called
    panel.deleteLater()


def test_duplicate_refresh_is_prevented_while_worker_runs(qapp, monkeypatch) -> None:
    panel = _panel(monkeypatch)
    started = threading.Event()
    release = threading.Event()
    calls = []

    def blocked(generation=0, cancel_event=None):
        calls.append(generation)
        started.set()
        release.wait(2.0)

    monkeypatch.setattr(panel, "_refresh_worker", blocked)
    panel.refresh()
    worker = panel._refresh_thread
    assert worker is not None
    assert started.wait(1.0)
    panel.refresh()
    panel.refresh()
    assert len(calls) == 1
    release.set()
    worker.join(timeout=2.0)
    panel._poll_refresh_result()
    assert panel._refreshing is False
    panel.deleteLater()


def test_repeated_navigation_starts_bounded_probe_not_duplicate(
    qapp, monkeypatch
) -> None:
    panel = _panel(monkeypatch)
    started = threading.Event()
    release = threading.Event()
    calls = []

    def blocked(generation=0, cancel_event=None):
        calls.append(generation)
        started.set()
        release.wait(2.0)

    monkeypatch.setattr(panel, "_refresh_worker", blocked)
    for _ in range(10):
        panel.refresh()
    assert started.wait(1.0)
    assert len(calls) == 1
    release.set()
    panel._refresh_thread.join(timeout=2.0)
    panel._poll_refresh_result()
    panel.deleteLater()


def test_widget_destruction_and_shutdown_with_active_probe_is_safe(
    qapp, monkeypatch
) -> None:
    panel = _panel(monkeypatch)
    started = threading.Event()
    release = threading.Event()

    def blocked(generation=0, cancel_event=None):
        started.set()
        release.wait(2.0)

    monkeypatch.setattr(panel, "_refresh_worker", blocked)
    panel.refresh()
    assert started.wait(1.0)
    panel.shutdown()
    panel.shutdown()
    assert panel._shutdown_requested is True
    release.set()
    qapp.processEvents()
    panel._mark_destroyed()
    qapp.processEvents()
    assert panel._refresh_timer.isActive() is False
    panel.deleteLater()


def test_fade_in_replacement_and_target_destruction_are_safe(qapp) -> None:
    widget = QLabel("fade")
    first = motion.fade_in(widget, 200)
    assert first is not None
    second = motion.fade_in(widget, 100)
    assert second is not None
    assert first.state() == first.State.Stopped
    assert getattr(widget, "_kali_fade_animation", None) is second
    motion.stop_animation(widget)
    assert widget.graphicsEffect() is None
    # Destroying the widget while an animation is active must not crash or
    # touch a deleted Qt object.
    third = motion.fade_in(widget, 500)
    assert third is not None
    from shiboken6 import delete as qt_delete

    qt_delete(widget)
    qapp.processEvents()
    assert motion.is_widget_alive(widget) is False
    assert motion.fade_in(widget, 100) is None


def test_stagger_fade_timer_target_destroyed_before_fire(qapp) -> None:
    a = QLabel("a")
    b = QLabel("b")
    from shiboken6 import delete as qt_delete

    motion.stagger_fade([a, b], step=0, duration=100)
    qt_delete(a)
    qapp.processEvents()
    assert motion.fade_in(a) is None
    qt_delete(b)
    qapp.processEvents()


def test_rapid_sidebar_switch_and_shutdown_do_not_touch_deleted_widgets(
    qapp, app_state
) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    for _ in range(5):
        for view in ("files", "git", "debug", "extensions", "search"):
            win._open_sidebar_view(view)
            qapp.processEvents()
    # Close while fade animations may be active.
    page = win.workspace_stack.currentWidget()
    if page is not None:
        motion.fade_in(page, 300)
    win.close()
    qapp.processEvents()
    from shiboken6 import delete as qt_delete

    qt_delete(win)
    qapp.processEvents()
    assert motion.is_widget_alive(win) is False
