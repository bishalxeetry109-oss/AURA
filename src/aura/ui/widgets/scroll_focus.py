"""Depth-lit scroll thumbs — the focused surface brightens its scroll handle.

Qt has no stylesheet selector for "this scroll bar belongs to the widget that
holds keyboard focus", so the main window's focus-change hook tags the focused
``QAbstractScrollArea``'s scroll bars with a ``depthFocus`` property. The glass
stylesheet keys its brighter thumb gradient off that property, making the
reading surface you are actually in read as the lit plane.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import QAbstractScrollArea, QApplication, QEvent, QObject, QTimer

FOCUS_PROPERTY = "depthFocus"
PULSE_PROPERTY = "depthPulse"


def scroll_area_for(widget: Any) -> QAbstractScrollArea | None:
    """Walk up from a focused widget to its enclosing scroll area, if any."""
    probe = widget
    for _ in range(64):
        if probe is None:
            return None
        if isinstance(probe, QAbstractScrollArea):
            return probe
        probe = probe.parentWidget() if hasattr(probe, "parentWidget") else None
    return None


def _set_focus_property(bar: Any, on: bool) -> None:
    if bar is None or bar.property(FOCUS_PROPERTY) == on:
        return
    bar.setProperty(FOCUS_PROPERTY, on)
    style = bar.style()
    if style is not None:
        style.unpolish(bar)
        style.polish(bar)
    bar.update()


def sync_scroll_focus(active_bars: list, focused: Any) -> list:
    """Tag the focused scroll area's bars and untag the previous ones.

    Returns the new list of highlighted bars so the caller can remember it.
    """
    area = scroll_area_for(focused) if focused is not None else None
    bars: list = []
    if area is not None:
        for bar in (area.verticalScrollBar(), area.horizontalScrollBar()):
            if bar is not None and bar not in bars:
                bars.append(bar)
    for bar in active_bars:
        if bar not in bars:
            _set_focus_property(bar, False)
    for bar in bars:
        _set_focus_property(bar, True)
    return bars


def _repolish(bar: Any) -> None:
    style = bar.style()
    if style is not None:
        style.unpolish(bar)
        style.polish(bar)
    bar.update()


def pulse_scroll_thumbs(widget: Any, duration_ms: int = 420) -> list:
    """Briefly brighten a scroll area's handles while the user is typing.

    Each bar gets a ``depthPulse`` property that the glass stylesheet lights up
    with the stronger hover gradient; a single-shot timer clears it again so
    the highlight reads as a soft keypress echo.
    """
    area = scroll_area_for(widget)
    if area is None:
        return []
    bars: list = []
    for bar in (area.verticalScrollBar(), area.horizontalScrollBar()):
        if bar is not None and bar not in bars:
            bars.append(bar)
    for bar in bars:
        was_pulsing = bool(bar.property(PULSE_PROPERTY))
        bar.setProperty(PULSE_PROPERTY, True)
        if not was_pulsing:
            _repolish(bar)
        timer = getattr(bar, "_depth_pulse_timer", None)
        if timer is None:
            timer = QTimer(bar)
            timer.setSingleShot(True)
            bar._depth_pulse_timer = timer
        else:
            timer.stop()
            try:
                timer.timeout.disconnect()
            except Exception:
                pass

        def _clear(target=bar) -> None:
            try:
                if target.property(PULSE_PROPERTY):
                    target.setProperty(PULSE_PROPERTY, False)
                    _repolish(target)
            except RuntimeError:
                pass

        timer.timeout.connect(_clear)
        timer.start(max(60, int(duration_ms)))
    return bars


class ScrollPulseFilter(QObject):
    """App-level event filter: a keypress inside a scroll area pulses its thumb."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        try:
            kind = event.type()
            if kind == QEvent.Type.KeyPress and isinstance(obj, QAbstractScrollArea):
                if not event.isAutoRepeat():
                    pulse_scroll_thumbs(obj)
            elif kind == QEvent.Type.Wheel:
                area = scroll_area_for(obj)
                if area is not None:
                    pulse_scroll_thumbs(area)
        except RuntimeError:
            pass
        return False


def install_scroll_pulse_filter() -> ScrollPulseFilter | None:
    """Install the keypress→thumb-pulse filter once per application."""
    app = QApplication.instance()
    if app is None:
        return None
    existing = getattr(app, "_depth_scroll_pulse_filter", None)
    if existing is not None:
        return existing
    flt = ScrollPulseFilter(app)
    app.installEventFilter(flt)
    app._depth_scroll_pulse_filter = flt
    return flt
