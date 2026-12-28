"""Foreground atmosphere — out-of-focus light drifting in front of the chrome.

The ambient room (aurora, lattice, glass panes) lives *behind* the workbench.
This is its counterpart in front of it: a handful of large, defocused bokeh
motes and a few twinkling glints that drift slowly and shift strongly with the
pointer. Because they sit nearest the camera they parallax faster than any
other layer, which makes the flat shell read as a stack of real depths.

The layer is pure decoration: click-through, very low contrast, and it obeys
the same rules as the rest of the stage — one light source, slow ambient
motion, a static frame under reduced motion, and a dimmer pack for light
themes.
"""
from __future__ import annotations

import math
from typing import Any

from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QPainter,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.materials import foreground_for
from aura.ui.widgets.art_assets import theme_is_light

_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")

# Zen mode leaves the room lit but lets the near-camera glints recede.
_ZEN_DIM = 0.30

# fx, fy (fraction of the canvas), radius (fraction of the long side), depth
# factor (parallax multiplier), drift speed, phase offset, accent index, alpha.
_MOTES: tuple[tuple[float, float, float, float, float, float, int, float], ...] = (
    (0.055, 0.220, 0.085, 2.20, 0.070, 0.0, 0, 0.140),
    (0.945, 0.300, 0.075, 2.00, -0.060, 1.7, 1, 0.125),
    (0.880, 0.830, 0.095, 2.40, 0.050, 3.0, 2, 0.115),
    (0.100, 0.790, 0.080, 2.10, -0.080, 4.3, 1, 0.110),
    (0.520, 0.055, 0.060, 1.80, 0.060, 5.4, 2, 0.095),
    (0.420, 0.945, 0.070, 2.30, -0.050, 2.4, 0, 0.100),
    (0.220, 0.500, 0.045, 1.60, 0.090, 0.9, 2, 0.080),
)

# fx, fy, radius (px), depth, drift speed, phase, accent index, alpha.
_GLINTS: tuple[tuple[float, float, float, float, float, float, int, float], ...] = (
    (0.150, 0.110, 2.8, 2.60, 0.120, 0.4, 0, 0.85),
    (0.860, 0.160, 2.4, 2.40, 0.100, 1.9, 2, 0.80),
    (0.760, 0.880, 3.0, 2.70, 0.090, 3.4, 1, 0.74),
    (0.300, 0.900, 2.2, 2.30, 0.110, 4.8, 2, 0.68),
    (0.640, 0.420, 1.9, 2.50, 0.140, 2.8, 0, 0.60),
)

# Foreground light shafts: fx, fy, length (fraction of the long side),
# thickness (fraction), rest angle (degrees), drift speed, phase, accent
# index, alpha. The shaft leans with the pointer so the light source feels
# attached to the camera.
_SHAFTS: tuple[tuple[float, float, float, float, float, float, float, int, float], ...] = (
    (0.280, 0.100, 0.620, 0.055, -28.0, 0.045, 0.0, 0, 0.060),
    (0.760, 0.140, 0.560, 0.048, 24.0, 0.038, 2.2, 2, 0.055),
    (0.520, 0.880, 0.700, 0.060, -12.0, 0.050, 4.0, 1, 0.050),
)

_SPRITES: dict[str, QPixmap] = {}


def _is_light_tokens(tokens: dict[str, Any] | None) -> bool:
    bg = str((tokens or {}).get("bg") or "#121316")
    color = QColor(bg)
    return color.isValid() and color.lightness() > 128


def _aurora(tokens: dict[str, Any] | None) -> tuple[str, str, str]:
    colors = (tokens or {}).get("aurora")
    if isinstance(colors, (list, tuple)) and len(colors) >= 3:
        return (str(colors[0]), str(colors[1]), str(colors[2]))
    return _DEFAULT_AURORA


def _bokeh_sprite(hex_color: str, size: int = 128) -> QPixmap:
    """Soft photographic bokeh disc: bright core, faint ring, zero edge."""
    sprite = _SPRITES.get(hex_color)
    if sprite is not None:
        return sprite
    sprite = QPixmap(size, size)
    sprite.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    color = QColor(hex_color)
    if not color.isValid():
        color = QColor(_DEFAULT_AURORA[0])
    radius = size / 2.0
    grad = QRadialGradient(QPointF(radius, radius), radius)
    for stop, alpha in ((0.0, 0.92), (0.34, 0.56), (0.70, 0.22), (0.86, 0.16), (1.0, 0.0)):
        tone = QColor(color)
        tone.setAlphaF(alpha)
        grad.setColorAt(stop, tone)
    painter.fillRect(0, 0, size, size, grad)
    painter.end()
    _SPRITES[hex_color] = sprite
    return sprite


def shaft_sprite(hex_color: str, size: int = 192) -> QPixmap:
    """Feathered elliptical light band used for the foreground shafts."""
    key = f"shaft:{hex_color}"
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    sprite = QPixmap(size, size)
    sprite.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    color = QColor(hex_color)
    if not color.isValid():
        color = QColor(_DEFAULT_AURORA[0])
    radius = size / 2.0
    grad = QRadialGradient(QPointF(radius, radius), radius)
    for stop, alpha in ((0.0, 0.85), (0.42, 0.46), (0.74, 0.16), (1.0, 0.0)):
        tone = QColor(color)
        tone.setAlphaF(alpha)
        grad.setColorAt(stop, tone)
    painter.fillRect(0, 0, size, size, grad)
    painter.end()
    _SPRITES[key] = sprite
    return sprite


def clear_foreground_cache() -> None:
    _SPRITES.clear()


def paint_foreground_atmosphere(
    painter: QPainter,
    rect: QRect,
    theme: str,
    seconds: float,
    tokens: dict[str, Any] | None = None,
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
    working: bool = False,
    strength: float = 1.0,
    energy: float = 1.0,
) -> bool:
    """Paint one frame of the near-camera bokeh; returns True when drawn.

    ``seconds`` drives the slow drift, ``parallax`` is the normalised (-1..1)
    pointer offset and ``intensity`` scales the whole layer (depth level, zen
    mode, reduced motion). ``working`` brightens and speeds up the glints
    while the agent is generating. ``strength`` is a 0..1 blend used when
    cross-fading two theme packs. ``energy`` is the Depth Level multiplier and
    speeds up the glint cadence on higher settings.
    """
    w, h = float(rect.width()), float(rect.height())
    if w < 100.0 or h < 64.0:
        return False
    quiet = max(0.0, min(1.6, float(intensity) * max(0.0, float(strength))))
    if quiet <= 0.01:
        return False
    light = _is_light_tokens(tokens)
    theme_name = str(theme or "").lower()
    light = light or theme_is_light(theme_name)
    aurora = _aurora(tokens)
    pack = foreground_for(theme_name)
    parallax_scale = max(0.2, float(pack.get("parallax", 1.0)))
    mote_alpha = max(0.1, float(pack.get("mote_alpha", 1.0)))
    glint_rate = max(0.1, float(pack.get("glint_rate", 1.0)))
    shaft_alpha = max(0.1, float(pack.get("shaft_alpha", 1.0)))
    shaft_angle = max(0.2, float(pack.get("shaft_angle", 1.0)))
    energy_scale = max(0.5, min(1.5, float(energy)))
    glint_rate *= 0.62 + 0.38 * energy_scale
    if working:
        glint_rate *= 1.6
    glint_boost = (1.25 if working else 1.0) * (0.82 + 0.18 * energy_scale)
    px = max(-1.4, min(1.4, float(parallax[0]) * parallax_scale))
    py = max(-1.4, min(1.4, float(parallax[1]) * parallax_scale))
    span = max(w, h)
    tone_scale = 0.52 if light else 1.0
    seconds = float(seconds)

    painter.save()
    painter.setClipRect(rect)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.setPen(Qt.PenStyle.NoPen)

    for fx, fy, radius_frac, depth, speed, phase, color_index, alpha in _MOTES:
        drift_x = math.sin(seconds * speed + phase) * 0.032
        drift_y = math.cos(seconds * speed * 0.78 + phase) * 0.028
        cx = (fx + drift_x) * w + px * w * 0.028 * depth
        cy = (fy + drift_y) * h + py * h * 0.022 * depth
        radius = span * radius_frac * (0.90 + 0.10 * math.sin(seconds * 0.13 + phase))
        breathe = 0.78 + 0.22 * math.sin(seconds * 0.37 + phase)
        sprite = _bokeh_sprite(aurora[color_index % len(aurora)])
        painter.setOpacity(min(1.0, alpha * breathe * quiet * tone_scale * mote_alpha))
        painter.drawPixmap(
            QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0),
            sprite,
            QRectF(sprite.rect()),
        )

    for fx, fy, length_frac, thick_frac, angle_deg, speed, phase, color_index, alpha in _SHAFTS:
        cx = fx * w + px * w * 0.020
        cy = (fy + math.sin(seconds * speed + phase) * 0.03) * h + py * h * 0.016
        angle = (angle_deg + px * 9.0 + math.sin(seconds * speed * 1.3 + phase) * 3.5) * shaft_angle
        length = span * length_frac
        thickness = span * thick_frac
        sprite = shaft_sprite(aurora[color_index % len(aurora)])
        breathe = 0.72 + 0.28 * math.sin(seconds * 0.07 + phase)
        painter.save()
        painter.translate(QPointF(cx, cy))
        painter.rotate(angle)
        painter.scale(1.0, max(0.02, thickness / max(1.0, length)))
        painter.setOpacity(min(1.0, alpha * breathe * quiet * tone_scale * shaft_alpha))
        half = length / 2.0
        painter.drawPixmap(
            QRectF(-half, -half, length, length),
            sprite,
            QRectF(sprite.rect()),
        )
        painter.restore()

    for fx, fy, dot_radius, depth, speed, phase, color_index, alpha in _GLINTS:
        rate = speed * glint_rate
        drift_x = math.sin(seconds * rate + phase) * 0.05
        drift_y = math.cos(seconds * rate * 0.7 + phase) * 0.045
        cx = (fx + drift_x) * w + px * w * 0.040 * depth
        cy = (fy + drift_y) * h + py * h * 0.032 * depth
        twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(seconds * 1.15 * glint_rate + phase * 2.1))
        halo = dot_radius * 3.2
        glow = QRadialGradient(QPointF(cx, cy), halo)
        aura = QColor(aurora[color_index % len(aurora)])
        aura.setAlphaF(min(1.0, 0.42 * twinkle * quiet * tone_scale * glint_boost))
        glow.setColorAt(0.0, aura)
        aura_edge = QColor(aurora[color_index % len(aurora)])
        aura_edge.setAlphaF(0.0)
        glow.setColorAt(1.0, aura_edge)
        painter.setOpacity(1.0)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(cx, cy), halo, halo)
        core = QColor(255, 255, 255)
        core.setAlphaF(min(1.0, alpha * twinkle * quiet * (0.85 if light else 1.0) * glint_boost))
        painter.setBrush(core)
        painter.drawEllipse(QPointF(cx, cy), dot_radius * 0.9, dot_radius * 0.9)

    painter.restore()
    return True


class ForegroundAtmosphere(QWidget):
    """Click-through overlay that paints the near-camera bokeh over the shell.

    Rides the main window's ambient clock (``set_phase``) — no timer of its
    own. Tokens, theme and the reduced-motion flag flow from the same
    ``_apply_theme`` call that feeds the rest of the depth stage.
    """

    def __init__(self, host: QWidget, tokens: dict[str, Any] | None = None) -> None:
        super().__init__(host)
        self._host = host
        self._tokens = dict(tokens or {})
        self._theme = "dark"
        self._phase = 0.0
        self._parallax = (0.0, 0.0)
        self._intensity = 1.0
        self._animated = True
        self._enabled = True
        self._working = False
        self._energy = 1.0
        self._zen = False
        self._blend = 1.0
        self._prev_tokens: dict[str, Any] | None = None
        self._prev_theme = ""
        self.setObjectName("foregroundAtmosphere")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._fade_anim = QVariantAnimation(self)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade_anim.valueChanged.connect(self._on_fade_value)
        self.follow_host()
        self.raise_()

    def follow_host(self) -> None:
        try:
            self.setGeometry(self._host.rect())
        except RuntimeError:
            pass

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_theme(self, theme: str | None) -> None:
        self._theme = str(theme or "dark")
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._phase = 0.0
            self._parallax = (0.0, 0.0)
            self._fade_anim.stop()
            self._blend = 1.0
            self._prev_tokens = None
            self._prev_theme = ""
        self.update()

    def crossfade_from(
        self,
        previous_tokens: dict[str, Any] | None,
        previous_theme: str | None,
        duration: int = 320,
    ) -> None:
        """Cross-fade the old theme's pack into the current one."""
        self._fade_anim.stop()
        if not self._animated or previous_tokens is None:
            self._blend = 1.0
            self._prev_tokens = None
            self._prev_theme = ""
            self.update()
            return
        self._prev_tokens = dict(previous_tokens or {})
        self._prev_theme = str(previous_theme or "dark")
        self._blend = 0.0
        self._fade_anim.setDuration(max(60, int(duration)))
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
        self.update()

    def _on_fade_value(self, value: Any) -> None:
        self._blend = max(0.0, min(1.0, float(value)))
        if self._blend >= 0.999:
            self._prev_tokens = None
            self._prev_theme = ""
        self.update()

    def blend(self) -> float:
        return float(self._blend)

    def set_enabled(self, on: bool) -> None:
        self._enabled = bool(on)
        self.setVisible(self._enabled)
        self.update()

    def set_zen(self, on: bool) -> None:
        """Quiet the near-camera layer while the room stays lit."""
        current = bool(on)
        if current == self._zen:
            return
        self._zen = current
        self.update()

    def is_zen(self) -> bool:
        return bool(self._zen)

    def set_working(self, on: bool) -> None:
        """Brighten and speed up the glints while the agent is generating."""
        current = bool(on)
        if current == self._working:
            return
        self._working = current
        self.update()

    def is_working(self) -> bool:
        return bool(self._working)

    def set_depth_scale(self, scale: float) -> None:
        """Depth Level multiplier; also accelerates the glint cadence."""
        self._energy = max(0.2, min(2.0, float(scale)))
        self.update()

    def depth_scale(self) -> float:
        return float(self._energy)

    def set_phase(
        self,
        phase: float,
        parallax: tuple[float, float] = (0.0, 0.0),
        intensity: float = 1.0,
    ) -> None:
        self._phase = float(phase) if self._animated else 0.0
        self._parallax = (float(parallax[0]), float(parallax[1])) if self._animated else (0.0, 0.0)
        self._intensity = float(intensity)
        self.update()

    def phase(self) -> float:
        return float(self._phase)

    def parallax(self) -> tuple[float, float]:
        return tuple(self._parallax)  # type: ignore[return-value]

    def is_animated(self) -> bool:
        return bool(self._animated)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._enabled or self.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        zen_scale = _ZEN_DIM if self._zen else 1.0
        if self._prev_tokens is not None and self._blend < 0.999:
            paint_foreground_atmosphere(
                painter,
                self.rect(),
                self._prev_theme,
                self._phase,
                self._prev_tokens,
                self._parallax,
                self._intensity,
                self._working,
                (1.0 - self._blend) * zen_scale,
                self._energy,
            )
            paint_foreground_atmosphere(
                painter,
                self.rect(),
                self._theme,
                self._phase,
                self._tokens,
                self._parallax,
                self._intensity,
                self._working,
                self._blend * zen_scale,
                self._energy,
            )
        else:
            paint_foreground_atmosphere(
                painter,
                self.rect(),
                self._theme,
                self._phase,
                self._tokens,
                self._parallax,
                self._intensity,
                self._working,
                zen_scale,
                self._energy,
            )
        painter.end()
