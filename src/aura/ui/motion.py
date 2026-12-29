"""Motion primitives for the Aurora Glass shell.

Small helpers that animate the shell: page cross-fades, palette fades and toast
entrances. Every helper is a no-op when the user asked for reduced motion
(``AppConfig.reduce_motion`` or ``AURA_REDUCED_MOTION=1``).
"""
from __future__ import annotations

import os
import time
import weakref
from typing import Any

from aura.ui.qt import (
    QEasingCurve,
    QEvent,
    QGraphicsOpacityEffect,
    QObject,
    QPropertyAnimation,
    QSize,
    QTimer,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.metrics import MOTION_MS

try:
    from shiboken6 import isValid as _qt_is_valid
except Exception:  # pragma: no cover - non-Qt test environments
    def _qt_is_valid(_obj: Any) -> bool:
        return True

_REDUCED_ENV = "AURA_REDUCED_MOTION"
_TRUTHY = ("1", "true", "yes", "on")

# Central animation configuration: every shell transition reads these instead
# of scattering one-off durations and curves through widgets.
DURATIONS: dict[str, int] = {
    "instant": MOTION_MS["fast"],
    "quick": MOTION_MS["normal"],
    "panel": MOTION_MS["slow"],
    "toast": 180,
    "pulse": 150,
}
EASING: dict[str, QEasingCurve.Type] = {
    "enter": QEasingCurve.Type.OutCubic,
    "exit": QEasingCurve.Type.InCubic,
    "standard": QEasingCurve.Type.InOutCubic,
}


def easing(name: str = "enter") -> QEasingCurve.Type:
    """Resolve a named easing curve with an OutCubic fallback."""
    return EASING.get(str(name), EASING["enter"])


# The shell publishes the user's "Reduce motion" preference here so widgets
# that animate on their own (swatch hovers, palettes, toasts) honour it without
# being handed the config service.
_GLOBAL_MOTION_OK = True

# Decorative timers pause briefly after keyboard/mouse input so their repaints
# never queue ahead of typing or clicks in the GUI event loop.
_INPUT_QUIET_SECONDS = 0.35
_LAST_INPUT_AT = 0.0
_INPUT_WATCHER: Any = None


class _InputPulse(QObject):
    """App-wide filter that timestamps typing and clicks."""

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        global _LAST_INPUT_AT
        try:
            et = event.type()
            if et in (
                QEvent.Type.KeyPress,
                QEvent.Type.MouseButtonPress,
                QEvent.Type.Wheel,
            ):
                _LAST_INPUT_AT = time.monotonic()
        except Exception:
            pass
        return False


def install_input_pulse(app: Any = None) -> None:
    global _INPUT_WATCHER
    if _INPUT_WATCHER is not None:
        return
    try:
        from aura.ui.qt import QApplication

        instance = app or QApplication.instance()
        if instance is None:
            return
        watcher = _InputPulse()
        instance.installEventFilter(watcher)
        _INPUT_WATCHER = watcher
    except Exception:
        _INPUT_WATCHER = None


def input_recently_active(seconds: float = _INPUT_QUIET_SECONDS) -> bool:
    return (time.monotonic() - _LAST_INPUT_AT) < seconds


def set_global_motion(enabled: bool) -> None:
    """Record the shell's reduced-motion state for widgets without a config."""
    global _GLOBAL_MOTION_OK
    _GLOBAL_MOTION_OK = not bool(enabled)
    install_input_pulse()


def global_motion_enabled() -> bool:
    return _GLOBAL_MOTION_OK


def motion_allowed(config_service: Any = None) -> bool:
    """False when the user asked for reduced motion via config or environment."""
    if os.environ.get(_REDUCED_ENV, "").strip().lower() in _TRUTHY:
        return False
    if config_service is None:
        return _GLOBAL_MOTION_OK
    config = getattr(config_service, "config", None)
    return not bool(getattr(config, "reduce_motion", False))


def is_widget_alive(widget: Any) -> bool:
    """True only while the Qt C++ object behind ``widget`` still exists."""
    if widget is None:
        return False
    try:
        return bool(_qt_is_valid(widget))
    except Exception:
        return False


def stop_animation(widget: Any, key: str = "_kali_fade_animation") -> None:
    """Stop and detach an animation owned by ``widget`` safely."""
    if not is_widget_alive(widget):
        return
    animation = getattr(widget, key, None)
    if animation is not None:
        try:
            animation.stop()
        except RuntimeError:
            pass
        try:
            setattr(widget, key, None)
        except RuntimeError:
            pass
    if key != "_kali_fade_animation":
        return
    try:
        effect = widget.graphicsEffect()
        if effect is not None and effect is getattr(widget, "_kali_fade_effect", None):
            widget.setGraphicsEffect(None)
    except RuntimeError:
        pass
    try:
        widget._kali_fade_effect = None
    except RuntimeError:
        pass


_DECORATIVE_MIN_INTERVAL = 0.22
# Shared frame cadence for decorative painting (~8 fps). Widgets are aligned to
# the same frame buckets so every animation advances together at a steady rate
# instead of taking turns one widget per interval (which starved most of them).
_DECORATIVE_FRAME_INTERVAL = 0.12


def decorative_update(widget: Any, min_interval: float = _DECORATIVE_MIN_INTERVAL) -> bool:
    """True when a decorative widget should repaint on this timer tick.

    Decorative glow/shimmer loops run on many widgets at 20-25 fps each, which
    adds up to constant full-window repaints. All of them share one low frame
    cadence, skip hidden widgets, and pause while the window is not focused or
    reduced motion is on.
    """
    if os.environ.get(_REDUCED_ENV, "").strip().lower() in _TRUTHY:
        return False
    if not global_motion_enabled():
        return False
    try:
        if not widget.isVisible():
            return False
        window = widget.window()
        if window is not None and window.isVisible() and not window.isActiveWindow():
            return False
    except RuntimeError:
        return False
    if input_recently_active():
        return False
    now = time.monotonic()
    frame = int(now / _DECORATIVE_FRAME_INTERVAL)
    if getattr(widget, "_decorative_frame", -1) == frame:
        return False
    if now - getattr(widget, "_decorative_update_at", 0.0) < min_interval:
        return False
    try:
        widget._decorative_update_at = now
        widget._decorative_frame = frame
    except RuntimeError:
        return False
    return True


def single_shot(owner: Any, msec: int, callback: Any) -> None:
    """Schedule a callback that cannot run after ``owner`` is destroyed."""
    if owner is None or not is_widget_alive(owner):
        return
    owner_ref = weakref.ref(owner)

    def _run() -> None:
        target = owner_ref()
        if target is None or not is_widget_alive(target):
            return
        try:
            callback()
        except RuntimeError:
            pass

    try:
        QTimer.singleShot(int(msec), owner, _run)
    except TypeError:
        QTimer.singleShot(int(msec), _run)


def _start_managed_animation(
    owner: Any,
    animation: QPropertyAnimation,
    *,
    key: str,
    on_finished: Any = None,
) -> QPropertyAnimation | None:
    if owner is None or not is_widget_alive(owner):
        try:
            animation.deleteLater()
        except RuntimeError:
            pass
        return None
    previous = getattr(owner, key, None)
    if previous is not None and previous is not animation:
        try:
            previous.stop()
        except RuntimeError:
            pass
    owner_ref = weakref.ref(owner)
    done = [False]

    def _finished(*_args: Any) -> None:
        if done[0]:
            return
        done[0] = True
        target = owner_ref()
        if target is None or not is_widget_alive(target):
            return
        try:
            if getattr(target, key, None) is animation:
                setattr(target, key, None)
        except (RuntimeError, AttributeError):
            return
        if on_finished is not None:
            try:
                on_finished()
            except RuntimeError:
                pass

    try:
        setattr(owner, key, animation)
    except (RuntimeError, AttributeError):
        return None
    animation.finished.connect(_finished)
    animation.destroyed.connect(_finished)
    try:
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    except RuntimeError:
        try:
            if getattr(owner, key, None) is animation:
                setattr(owner, key, None)
        except Exception:
            pass
        return None
    return animation


def animate_property(
    owner: Any,
    target: Any,
    property_name: bytes,
    start: Any,
    end: Any,
    duration: int,
    *,
    key: str = "_kali_animation",
    easing_name: str = "enter",
    on_finished: Any = None,
) -> QPropertyAnimation | None:
    """Create and own a property animation tied safely to live Qt objects."""
    if (
        owner is None
        or target is None
        or not is_widget_alive(owner)
        or not is_widget_alive(target)
    ):
        return None
    try:
        animation = QPropertyAnimation(target, property_name, owner)
        animation.setDuration(int(duration))
        animation.setStartValue(start)
        animation.setEndValue(end)
        animation.setEasingCurve(easing(easing_name))
    except (RuntimeError, TypeError, AttributeError):
        return None
    callback = None
    if on_finished is not None:
        target_ref = weakref.ref(target)

        def callback() -> None:
            obj = target_ref()
            if obj is not None and is_widget_alive(obj):
                on_finished()

    return _start_managed_animation(
        owner, animation, key=key, on_finished=callback
    )


def _animate_rise(widget: QWidget, duration: int, distance: int) -> None:
    """Ease the widget's root layout up from ``distance`` extra top margin."""
    layout = widget.layout()
    if layout is None or distance <= 0:
        return
    margins = layout.contentsMargins()
    animation = QVariantAnimation(widget)
    animation.setDuration(int(duration))
    animation.setStartValue(float(distance))
    animation.setEndValue(0.0)
    animation.setEasingCurve(easing("enter"))

    def _apply(value: Any) -> None:
        try:
            layout.setContentsMargins(
                margins.left(),
                margins.top() + int(round(float(value))),
                margins.right(),
                margins.bottom(),
            )
        except RuntimeError:
            pass

    animation.valueChanged.connect(_apply)
    _apply(float(distance))
    widget._kali_rise_animation = animation
    animation.start()


def fade_in(
    widget: QWidget,
    duration: int = DURATIONS["toast"],
    *,
    rise: int = 0,
) -> QPropertyAnimation | None:
    """Fade ``widget`` in from transparent, then drop the opacity effect.

    When ``rise`` is positive the widget's root layout also eases up from that
    many extra pixels of top margin, giving page switches a soft forward lift.
    The effect and animation are parented to the widget and guarded with
    shiboken validity checks, so destroyed/closing widgets cannot be touched
    by a late animation-finished callback.
    """
    if widget is None or not is_widget_alive(widget):
        return None
    stop_animation(widget)
    if rise > 0:
        _animate_rise(widget, duration, rise)
    try:
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        widget._kali_fade_effect = effect
    except (RuntimeError, AttributeError):
        return None
    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(int(duration))
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(easing("enter"))
    widget._kali_fade_animation = animation
    widget_ref = weakref.ref(widget)

    def _clear(*_args) -> None:
        target = widget_ref()
        if target is None or not is_widget_alive(target):
            return
        try:
            if target.graphicsEffect() is effect:
                target.setGraphicsEffect(None)
            if getattr(target, "_kali_fade_animation", None) is animation:
                target._kali_fade_animation = None
            target._kali_fade_effect = None
        except (RuntimeError, AttributeError):
            pass

    animation.finished.connect(_clear)
    animation.destroyed.connect(_clear)
    try:
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
    except RuntimeError:
        return None
    return animation


def fade_window(widget: QWidget, duration: int = DURATIONS["quick"]) -> QPropertyAnimation | None:
    """Fade a top-level window (command palette, quick open) in via window opacity."""
    if widget is None or not is_widget_alive(widget):
        return None
    stop_animation(widget)
    try:
        animation = QPropertyAnimation(widget, b"windowOpacity", widget)
        animation.setDuration(int(duration))
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(easing("enter"))
        widget._kali_fade_animation = animation
        widget_ref = weakref.ref(widget)

        def _clear(*_args) -> None:
            target = widget_ref()
            if target is not None and is_widget_alive(target):
                try:
                    if getattr(target, "_kali_fade_animation", None) is animation:
                        target._kali_fade_animation = None
                except (RuntimeError, AttributeError):
                    pass

        animation.finished.connect(_clear)
        animation.destroyed.connect(_clear)
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        _schedule_dialog_rise(widget, int(duration))
        return animation
    except (AttributeError, TypeError, RuntimeError):
        return None


def _schedule_dialog_rise(widget: QWidget, duration: int) -> None:
    """Give a top-level dialog a short depth-rise overlay after it shows."""
    try:
        if not widget.isWindow() or not widget.isVisible():
            return
        QTimer.singleShot(0, widget, lambda: _start_dialog_rise(widget, duration))
    except RuntimeError:
        pass


def _start_dialog_rise(widget: QWidget, duration: int) -> None:
    if not is_widget_alive(widget) or not widget.isVisible():
        return
    try:
        if widget.width() < 200 or widget.height() < 120:
            return
        from aura.ui.theme.tokens import active_tokens
        from aura.ui.widgets.dialog_motion import DialogRise

        rise = DialogRise(
            widget,
            duration=max(180, min(260, duration + 80)),
            tokens=active_tokens(),
        )
        widget._dialog_rise = rise
        rise.start()
    except Exception:
        pass


class _HoverLiftFilter(QObject):
    """Lift a tool button's icon on hover and dip it on press.

    The filter animates the button's icon size, giving the 3D glass buttons a
    tactile lift without touching layout geometry. Honours reduced motion.
    """

    def __init__(self, button: QWidget, base: int = 18, lift: int = 3) -> None:
        super().__init__(button)
        self._button = button
        self._base = int(base)
        self._lift = int(lift)
        self._anim = QVariantAnimation(button)
        self._anim.setDuration(DURATIONS["pulse"])
        self._anim.setEasingCurve(easing("enter"))
        self._anim.valueChanged.connect(self._apply)
        self._current = float(self._base)

    def _apply(self, value: Any) -> None:
        size = max(8, int(round(float(value))))
        self._current = float(value)
        try:
            self._button.setIconSize(QSize(size, size))
        except RuntimeError:
            pass

    def _animate(self, target: float) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._current)
        self._anim.setEndValue(target)
        self._anim.start()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        if kind == QEvent.Type.Enter:
            self._animate(self._base + self._lift)
        elif kind == QEvent.Type.Leave:
            self._animate(self._base)
        elif kind == QEvent.Type.MouseButtonPress:
            self._animate(self._base - 1)
        elif kind == QEvent.Type.MouseButtonRelease:
            self._animate(self._base + self._lift if obj.underMouse() else self._base)
        return False


def attach_hover_lift(button: QWidget, base: int = 18, lift: int = 3) -> _HoverLiftFilter | None:
    """Install the 3D icon lift on a button; safe to call on any tool button."""
    if button is None or not motion_allowed():
        return None
    filt = _HoverLiftFilter(button, base=base, lift=lift)
    button.installEventFilter(filt)
    try:
        button._hover_lift = filt  # keep the filter alive with its button
        button.setIconSize(QSize(base, base))
    except (AttributeError, RuntimeError):
        pass
    return filt


def stagger_fade(widgets: list[QWidget], step: int = 45, duration: int = 220) -> None:
    """Fade a row of widgets in for a cascading entrance.

    Animations are started synchronously against validated widgets. Delayed
    timers previously outlived rapidly replaced views and could address a
    partially destroyed Qt object; keeping ownership immediate avoids that.
    """
    if not widgets or not motion_allowed():
        return
    for widget in widgets:
        if widget is None or not is_widget_alive(widget):
            continue
        try:
            if not widget.isVisible():
                continue
        except RuntimeError:
            continue
        fade_in(widget, duration)
