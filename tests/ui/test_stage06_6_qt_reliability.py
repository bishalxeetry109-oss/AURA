"""Stage 06.6 deterministic Qt animation, teardown, and font reliability."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_bundled_fonts_load_for_offscreen_layout_metrics(qapp) -> None:
    from aura.ui.qt import QFontDatabase
    from aura.ui.theme.tokens import load_fonts

    assert load_fonts() >= 2
    families = set(QFontDatabase.families())
    assert "Plus Jakarta Sans" in families
    assert "JetBrains Mono" in families


def test_shared_animation_helper_replaces_and_survives_target_destruction(
    qapp,
) -> None:
    from shiboken6 import delete as qt_delete

    from aura.ui import motion
    from aura.ui.qt import QWidget

    widget = QWidget()
    first = motion.animate_property(
        widget,
        widget,
        b"maximumHeight",
        0,
        80,
        500,
        key="_test_anim",
    )
    assert first is not None
    second = motion.animate_property(
        widget,
        widget,
        b"maximumHeight",
        0,
        40,
        200,
        key="_test_anim",
    )
    assert second is not None
    assert first.state() == first.State.Stopped
    qt_delete(widget)
    qapp.processEvents()
    assert motion.is_widget_alive(widget) is False
    assert (
        motion.animate_property(
            widget,
            widget,
            b"maximumHeight",
            0,
            20,
            100,
            key="_test_anim",
        )
        is None
    )


def test_widget_scoped_single_shot_never_fires_after_target_deletion(qapp) -> None:
    from shiboken6 import delete as qt_delete

    from aura.ui import motion
    from aura.ui.qt import QLabel

    label = QLabel("timer target")
    called: list[int] = []
    motion.single_shot(label, 0, lambda: called.append(1))
    qt_delete(label)
    qapp.processEvents()
    assert called == []


def test_chat_panel_rapid_message_animations_and_shutdown_are_safe(
    qapp, app_state
) -> None:
    from shiboken6 import delete as qt_delete

    from aura.ui import motion
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    panel = win.chat_panel
    panel._show_streaming_indicator()
    bubbles = [panel._add_bubble("KALI", f"message {index}") for index in range(8)]
    qapp.processEvents()
    panel._hide_streaming_indicator()
    win._pulse_theme_change()
    win.close()
    qapp.processEvents()
    qt_delete(win)
    qapp.processEvents()
    assert motion.is_widget_alive(win) is False
    assert all(not motion.is_widget_alive(bubble) for bubble in bubbles)


def test_execution_trace_can_finish_updating_while_panel_closes(
    qapp, app_state
) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.chat_panel import _ExecutionTrace

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    panel = win.chat_panel
    assistant = panel._add_bubble("KALI", "", kind="assistant")
    panel._active_assistant = assistant
    trace = panel._ensure_trace()
    assert isinstance(trace, _ExecutionTrace)
    panel._add_tool_row("read_file", "src/example.py", ok=True)
    panel._add_tool_row("run_command", "pytest -q", ok=True)
    assert trace.event_count == 2
    win.close()
    qapp.processEvents()
    assert not win.isVisible()


def test_repeated_chat_panel_navigation_with_active_animations_is_bounded(
    qapp, app_state
) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    try:
        for _ in range(4):
            for view in ("files", "git", "debug", "extensions", "search"):
                win._open_sidebar_view(view)
                qapp.processEvents()
        win._fade_panel_tab(0)
        qapp.processEvents()
    finally:
        win.close()
        qapp.processEvents()


def test_widget_hidden_and_deleted_during_fade_is_safe(qapp) -> None:
    from shiboken6 import delete as qt_delete

    from aura.ui import motion
    from aura.ui.qt import QWidget

    widget = QWidget()
    widget.resize(120, 48)
    widget.show()
    qapp.processEvents()
    animation = motion.fade_in(widget, 80)
    assert animation is not None
    widget.hide()
    qapp.processEvents()
    qt_delete(widget)
    qapp.processEvents()
    assert motion.is_widget_alive(widget) is False


def test_late_worker_signal_after_panel_deletion_is_ignored(qapp, app_state) -> None:
    from PySide6.QtCore import QObject, Signal
    from shiboken6 import delete as qt_delete

    from aura.integrations.kilo_acp import AgentMessageDelta
    from aura.ui.main_window import MainWindow

    class _LateWorker(QObject):
        acp_event = Signal(object)

    worker = _LateWorker()
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    panel = win.chat_panel
    worker.acp_event.connect(panel._on_kilo_event)
    win.close()
    qapp.processEvents()
    qt_delete(win)
    qapp.processEvents()
    worker.acp_event.emit(
        AgentMessageDelta(session_id="late-session", text="late streaming delta")
    )
    qapp.processEvents()
    qt_delete(worker)
    qapp.processEvents()


def test_font_loading_is_idempotent_and_keeps_metrics(qapp) -> None:
    from aura.ui.qt import QFont, QFontDatabase, QFontMetrics
    from aura.ui.theme.metrics import FONT_STACK, MONO_STACK
    from aura.ui.theme.tokens import load_fonts

    assert "Plus Jakarta Sans" in FONT_STACK
    assert "JetBrains Mono" in MONO_STACK
    assert load_fonts() >= 2
    assert load_fonts() >= 2
    families = set(QFontDatabase.families())
    assert {"Plus Jakarta Sans", "JetBrains Mono"} <= families
    metrics = QFontMetrics(QFont("Plus Jakarta Sans"))
    assert metrics.horizontalAdvance("KALI agent rail") > 0
