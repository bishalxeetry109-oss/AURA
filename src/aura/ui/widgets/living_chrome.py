"""Living Chrome — animated light and beacons for the KALI shell frame.

Luminous Depth gave the workbench a room to sit in. This layer keeps the
outermost chrome alive:

* ``ChromeSweep`` is a click-through overlay across the title strip that
  carries a rare diagonal specular pass and a slow travelling hairline
  highlight, anchored by a soft aura around the brand mark.
* ``StatusBeacon`` is the agent activity orb in the status dock: a slow
  breathing core when idle, a fast orbiting comet while the agent works and
  a steady warning pulse when it reports an error.

Both honour reduced motion: the sweep paints one static frame, the beacon
holds its current state still.
"""
from __future__ import annotations

import math

from aura.ui.motion import decorative_update
from aura.ui.qt import (
    QBrush,
    QColor,
    QCursor,
    QEasingCurve,
    QElapsedTimer,
    QEvent,
    QLinearGradient,
    QPainter,
    QPen,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.materials import DEFAULT_MATERIAL, motion_material_for
from aura.ui.widgets.foreground_atmosphere import shaft_sprite

_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")

SWEEP_PERIOD = 11.0  # seconds for one full pass of the top light
SWEEP_SHARE = 0.36  # fraction of the period the specular band is on screen
HAIRLINE_PERIOD = 7.5  # seconds for the travelling accent highlight
BEACON_STATES = ("idle", "working", "error")


def _aurora(tokens: dict | None) -> tuple[str, str, str]:
    colors = (tokens or {}).get("aurora")
    if isinstance(colors, (list, tuple)) and len(colors) >= 3:
        return (str(colors[0]), str(colors[1]), str(colors[2]))
    return _DEFAULT_AURORA


def _is_light(tokens: dict | None) -> bool:
    bg = str((tokens or {}).get("bg") or "#121316")
    color = QColor(bg)
    return color.isValid() and color.lightness() > 128


def paint_chrome_sweep(
    painter: QPainter,
    rect: QRect,
    phase: float,
    tokens: dict | None = None,
    *,
    still: bool = False,
    material: dict | None = None,
) -> bool:
    """Paint one frame of the living top chrome into ``rect``.

    Returns True when anything was painted. ``still`` freezes the light at
    its rest state (no sweep, no travelling highlight) for reduced motion.
    ``material`` supplies the theme's motion/specular rhythm.
    """
    width = float(rect.width())
    height = float(rect.height())
    if width <= 0 or height <= 0:
        return False
    tokens = tokens or {}
    mat = material or DEFAULT_MATERIAL
    sweep_period = max(1.0, float(mat.get("sweep_period", SWEEP_PERIOD)))
    sweep_share = max(0.05, min(0.95, float(mat.get("sweep_share", SWEEP_SHARE))))
    hairline_period = max(1.0, float(mat.get("hairline_period", HAIRLINE_PERIOD)))
    specular = max(0.1, float(mat.get("specular", 1.0)))
    motion_scale = max(0.1, float(mat.get("motion_scale", 1.0)))
    light = _is_light(tokens)
    aurora = _aurora(tokens)
    accent = str(tokens.get("accent") or aurora[0])

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Brand aura: accent emitted light behind the menu-bar logo.
    aura_radius = max(30.0, height * 1.25)
    breath_phase = 0.0 if still else phase * motion_scale
    breath = 0.5 + 0.5 * math.sin(breath_phase * 1.2)
    aura = QRadialGradient(QPointF(rect.left() + 20.0, rect.top() + height * 0.5), aura_radius)
    core = QColor(aurora[1])
    core.setAlphaF((0.08 if light else 0.13) + (0.04 if light else 0.07) * breath)
    edge = QColor(accent)
    edge.setAlphaF(0.0)
    aura.setColorAt(0.0, core)
    aura.setColorAt(1.0, edge)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(aura)
    painter.drawEllipse(
        QPointF(rect.left() + 20.0, rect.top() + height * 0.5), aura_radius, aura_radius
    )

    band = max(width * 0.15, 120.0)
    skew = height * 0.55
    if not still:
        progress = (phase % sweep_period) / sweep_period
        if progress < sweep_share:
            t = progress / sweep_share
            x = -band + t * (width + band * 2.0)
            fade = max(0.0, math.sin(t * math.pi))
            peak = int((56 if light else 44) * specular)
            gradient = QLinearGradient(x - band, 0.0, x + band, 0.0)
            gradient.setColorAt(0.0, QColor(255, 255, 255, 0))
            gradient.setColorAt(0.5, QColor(255, 255, 255, min(255, int(peak * fade))))
            gradient.setColorAt(1.0, QColor(255, 255, 255, 0))
            polygon = QPolygonF(
                [
                    QPointF(rect.left() + x - band - skew, rect.top()),
                    QPointF(rect.left() + x + band - skew, rect.top()),
                    QPointF(rect.left() + x + band + skew, rect.bottom()),
                    QPointF(rect.left() + x - band + skew, rect.bottom()),
                ]
            )
            painter.save()
            painter.setClipRect(QRectF(rect))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(gradient)
            painter.drawPolygon(polygon)
            painter.restore()

    # Bottom hairline: the light source's edge on the strip.
    y = float(rect.top()) + height - 1.0
    base = QColor(aurora[0])
    base.setAlphaF(min(1.0, (0.10 if light else 0.22) * specular))
    painter.setPen(Qt.PenStyle.SolidLine)
    painter.setPen(base)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))

    if not still:
        travel = (phase % hairline_period) / hairline_period
        segment = max(110.0, width * 0.11)
        cx = -segment + travel * (width + segment * 2.0)
        glow = QLinearGradient(rect.left() + cx - segment, 0.0, rect.left() + cx + segment, 0.0)
        tail = QColor(accent)
        tail.setAlphaF(0.0)
        glow.setColorAt(0.0, tail)
        mid = QColor(accent_soft_color(tokens, accent))
        mid.setAlphaF(min(1.0, 0.85 * specular))
        glow.setColorAt(0.5, mid)
        glow.setColorAt(0.72, QColor(255, 255, 255, min(255, int(150 * specular))))
        glow.setColorAt(1.0, tail)
        painter.save()
        painter.setClipRect(QRectF(rect.left(), y - 1.0, width, 3.0))
        painter.setPen(QPen(QBrush(glow), 1.6))
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
        painter.restore()

    painter.restore()
    return True


def accent_soft_color(tokens: dict | None, accent: str) -> str:
    return str((tokens or {}).get("accent_soft") or accent)


def paint_pointer_glow(
    painter: QPainter,
    rect: QRect,
    pointer_x: float,
    tokens: dict | None = None,
    *,
    intensity: float = 1.0,
) -> bool:
    """Paint the shared pointer-tracked light for chrome surfaces.

    This is the same light source the command capsule uses: a soft accent
    bloom pooled under the cursor x plus a narrow top-edge glint. It is kept
    weak enough that header text stays crisp.
    """
    strength = max(0.0, min(1.0, float(intensity)))
    width = float(rect.width())
    height = float(rect.height())
    if strength <= 0.01 or width <= 0.0 or height <= 0.0:
        return False
    tokens = tokens or {}
    light = _is_light(tokens)
    aurora = _aurora(tokens)
    accent = QColor(str(tokens.get("accent") or aurora[0]))
    if not accent.isValid():
        accent = QColor(aurora[0])
    glow_color = QColor(aurora[1])
    if not glow_color.isValid():
        glow_color = accent

    px = float(rect.left()) + max(-24.0, min(width + 24.0, float(pointer_x)))
    cy = float(rect.top()) + height * 0.5
    radius = max(72.0, min(width * 0.42, height * 4.8))
    peak = (0.065 if light else 0.145) * strength

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)

    pool = QRadialGradient(QPointF(px, cy), radius)
    core = QColor(accent)
    core.setAlphaF(min(1.0, peak))
    mid = QColor(glow_color)
    mid.setAlphaF(min(1.0, peak * 0.42))
    edge = QColor(accent)
    edge.setAlphaF(0.0)
    pool.setColorAt(0.0, core)
    pool.setColorAt(0.46, mid)
    pool.setColorAt(1.0, edge)
    painter.setBrush(pool)
    painter.drawEllipse(QPointF(px, cy), radius, radius)

    glint = max(64.0, width * 0.16)
    line_y = float(rect.top()) + 0.8
    glint_grad = QLinearGradient(px - glint, 0.0, px + glint, 0.0)
    clear = QColor(accent)
    clear.setAlphaF(0.0)
    hot = QColor(255, 255, 255)
    hot.setAlphaF(min(1.0, (0.30 if light else 0.48) * strength))
    glint_grad.setColorAt(0.0, clear)
    glint_grad.setColorAt(0.5, hot)
    glint_grad.setColorAt(1.0, clear)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QBrush(glint_grad), 1.4))
    painter.drawLine(QPointF(rect.left(), line_y), QPointF(rect.right(), line_y))

    # A tiny specular dot above the header text makes the light read as a
    # source rather than a generic gradient.
    dot_r = max(1.2, min(2.4, height * 0.055))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, int(150 * strength)))
    painter.drawEllipse(QPointF(px, line_y + dot_r), dot_r, dot_r)
    painter.restore()
    return True


def paint_beacon(
    painter: QPainter,
    size: int,
    phase: float,
    state: str = "idle",
    tokens: dict | None = None,
    material: dict | None = None,
) -> bool:
    """Paint one frame of the animated status beacon."""
    side = float(size)
    if side <= 0:
        return False
    tokens = tokens or {}
    motion_scale = max(0.1, float((material or DEFAULT_MATERIAL).get("motion_scale", 1.0)))
    phase = float(phase) * motion_scale
    light = _is_light(tokens)
    aurora = _aurora(tokens)
    state = state if state in BEACON_STATES else "idle"
    if state == "working":
        color = QColor(aurora[2])
    elif state == "error":
        color = QColor(str(tokens.get("error") or "#df556b"))
    else:
        color = QColor(str(tokens.get("accent") or aurora[0]))
    if not color.isValid():
        color = QColor(aurora[0])

    cx = cy = side / 2.0
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    glow_alpha = 0.30 if state == "working" else 0.22
    if state == "idle":
        glow_alpha += 0.08 * math.sin(phase * 1.5)
    elif state == "error":
        glow_alpha += 0.10 * (0.5 + 0.5 * math.sin(phase * 4.0))
    radius = side * 0.5
    halos = QRadialGradient(QPointF(cx, cy), radius)
    halo = QColor(color)
    halo.setAlphaF(max(0.0, min(0.7, glow_alpha)))
    clear = QColor(color)
    clear.setAlphaF(0.0)
    halos.setColorAt(0.0, halo)
    halos.setColorAt(1.0, clear)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(halos)
    painter.drawEllipse(QPointF(cx, cy), radius, radius)

    ring_rect = QRectF(side * 0.16, side * 0.16, side * 0.68, side * 0.68)
    pen_color = QColor(color)
    pen_color.setAlphaF(0.45 if light else 0.55)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if state == "working":
        pen = QPen(pen_color, max(1.0, side * 0.075))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        span = int(110 * 16)
        start = int((-(phase * 320.0) % 360.0) * 16)
        painter.drawArc(ring_rect, start, span)
        start_2 = int((-(phase * 320.0 + 180.0) % 360.0) * 16)
        painter.drawArc(ring_rect, start_2, int(span * 0.7))
    elif state == "error":
        painter.setPen(QPen(pen_color, max(1.0, side * 0.07)))
        painter.drawEllipse(ring_rect.adjusted(1.0, 1.0, -1.0, -1.0))
    else:
        ripple = (phase * 0.55) % 1.0
        ripple_radius = side * (0.30 + 0.20 * ripple)
        ripple_color = QColor(color)
        ripple_color.setAlphaF(0.40 * (1.0 - ripple))
        painter.setPen(QPen(ripple_color, max(1.0, side * 0.06)))
        painter.drawEllipse(QPointF(cx, cy), ripple_radius, ripple_radius)

    dot_radius = side * (0.19 if state == "working" else 0.17)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(cx, cy), dot_radius, dot_radius)
    highlight = QColor(255, 255, 255, 150 if light else 190)
    painter.setBrush(highlight)
    painter.drawEllipse(
        QPointF(cx - dot_radius * 0.30, cy - dot_radius * 0.34),
        dot_radius * 0.34,
        dot_radius * 0.34,
    )
    painter.restore()
    return True


class ChromeSweep(QWidget):
    """Click-through overlay that paints the living light over the title strip."""

    def __init__(
        self,
        host: QWidget,
        tokens: dict | None = None,
        band: int = 32,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent or host)
        self._host = host
        self._band = int(band)
        self._tokens = dict(tokens or {})
        self._material = motion_material_for("dark")
        self._animated = True
        self._phase = 0.0
        self._pointer_x = 0.0
        self._pointer_alpha = 0.0
        self._pointer_target: float | None = None
        self.setObjectName("chromeSweep")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self.follow_host()

    def follow_host(self) -> None:
        """Match the host's width so the sweep spans the whole top light."""
        try:
            self.setGeometry(0, 0, int(self._host.width()), self._band)
        except RuntimeError:
            pass

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_theme(self, theme: str | None) -> None:
        """Adopt a theme's material pack (sweep rhythm, specular strength)."""
        self._material = motion_material_for(theme)
        self.update()

    def material(self) -> dict[str, float]:
        return dict(self._material)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        self._clock.restart()
        self._phase = 0.0
        if not self._animated:
            self._pointer_x = 0.0
            self._pointer_alpha = 0.0
            self._pointer_target = None
        if self._animated:
            if self.isVisible():
                self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def is_animating(self) -> bool:
        return bool(self._timer.isActive())

    def set_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.follow_host()
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def pointer_state(self) -> tuple[float, float]:
        return float(self._pointer_x), float(self._pointer_alpha)

    def _tick_pointer(self) -> None:
        if not self._animated:
            return
        local = self.mapFromGlobal(QCursor.pos())
        reach = 44.0
        if -reach <= local.y() <= self.height() + reach and -reach <= local.x() <= self.width() + reach:
            self._pointer_target = max(-20.0, min(self.width() + 20.0, float(local.x())))
        else:
            self._pointer_target = None
        target_alpha = 1.0 if self._pointer_target is not None else 0.0
        if self._pointer_target is not None:
            self._pointer_x += (self._pointer_target - self._pointer_x) * 0.34
        self._pointer_alpha += (target_alpha - self._pointer_alpha) * 0.30

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        self._tick_pointer()
        if decorative_update(self):
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        paint_chrome_sweep(
            painter,
            self.rect(),
            self._phase,
            self._tokens,
            still=not self._animated,
            material=self._material,
        )
        if self._animated and self._pointer_alpha > 0.01:
            paint_pointer_glow(
                painter,
                self.rect(),
                self._pointer_x,
                self._tokens,
                intensity=self._pointer_alpha,
            )
        painter.end()


def paint_dock_edge_glint(
    painter: QPainter,
    width: float,
    height: float,
    side: str,
    band: float,
    accent: QColor,
    fade: float,
) -> bool:
    """Soft shaft-sprite bloom on the dock's inner edge at mid-open.

    Reuses the foreground shaft sprite so the dock edge and the near-camera
    light shafts share one light grammar. Rotates the elliptical sprite along
    a side edge; flat on top / bottom edges.
    """
    if width <= 0.0 or height <= 0.0 or fade <= 0.01:
        return False
    sprite = shaft_sprite(accent.name())
    if side in {"left", "right"}:
        edge_x = 0.0 if side == "left" else width
        length = max(180.0, height * 0.50)
        thickness = max(band * 1.6, 64.0)
        angle = 90.0
        cx, cy = edge_x, height * 0.5
        alpha = 0.34
    else:
        edge_y = 0.0 if side == "top" else height
        length = max(180.0, width * 0.40)
        thickness = max(band * 1.4, 56.0)
        angle = 0.0
        cx, cy = width * 0.5, edge_y
        alpha = 0.32
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    painter.translate(QPointF(cx, cy))
    if angle:
        painter.rotate(angle)
    painter.scale(1.0, max(0.02, thickness / length))
    painter.setOpacity(min(1.0, alpha * fade))
    half = length / 2.0
    painter.drawPixmap(
        QRectF(-half, -half, length, length),
        sprite,
        QRectF(sprite.rect()),
    )
    painter.restore()
    return True


class DockRevealWash(QWidget):
    """Brief accent wash along a dock's inner edge while it opens.

    The dock's width tween supplies the slide; this overlay supplies the
    lighting event. It rides the moving inner edge, peaks around mid-open and
    fades to nothing, then removes itself. It is click-through and purely
    presentational.
    """

    def __init__(
        self,
        host: QWidget,
        side: str = "left",
        tokens: dict | None = None,
        duration: int = 280,
        *,
        theme: str | None = None,
        depth_scale: float = 1.0,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._side = side if side in {"left", "right", "top", "bottom"} else "left"
        self._tokens = dict(tokens or {})
        self._theme = str(theme or "dark")
        self._depth_scale = max(0.2, min(2.0, float(depth_scale)))
        material = motion_material_for(self._theme)
        self._glint_strength = max(
            0.35,
            min(
                1.6,
                float(material.get("specular", 1.0))
                * float(material.get("motion_scale", 1.0))
                * (0.55 + 0.45 * self._depth_scale),
            ),
        )
        self._progress = 0.0
        self.setObjectName("dockRevealWash")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        host.installEventFilter(self)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(max(80, int(duration)))
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_progress)
        self._anim.finished.connect(self._finish)
        self.follow_host()

    def follow_host(self) -> None:
        try:
            self.setGeometry(self._host.rect())
            self.raise_()
        except RuntimeError:
            pass

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self._host and event.type() == QEvent.Type.Resize:
            self.follow_host()
        return super().eventFilter(obj, event)

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    def progress(self) -> float:
        return float(self._progress)

    def glint_strength(self) -> float:
        """Edge-glint multiplier from the theme's specular × motion pack."""
        return float(self._glint_strength)

    def start(self) -> None:
        self.follow_host()
        self.show()
        self.raise_()
        self._anim.start()

    def _on_progress(self, value) -> None:
        self.set_progress(float(value))

    def _finish(self) -> None:
        self.hide()
        self.deleteLater()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        t = self._progress
        if t >= 0.999 or self.width() <= 0 or self.height() <= 0:
            return
        fade = math.sin(math.pi * max(0.0, min(1.0, t)))
        if fade <= 0.01:
            return
        tokens = self._tokens or {}
        aurora = _aurora(tokens)
        accent = QColor(str(tokens.get("accent") or aurora[0]))
        if not accent.isValid():
            accent = QColor(aurora[0])
        light = _is_light(tokens)
        w, h = float(self.width()), float(self.height())
        band = max(42.0, min(110.0, (w if self._side in {"left", "right"} else h) * 0.24))
        peak = (0.10 if light else 0.19) * fade

        if self._side in {"left", "right"}:
            if self._side == "left":
                start_x, end_x = 0.0, band
                edge_x = 0.0
            else:
                start_x, end_x = w, w - band
                edge_x = w
            grad = QLinearGradient(start_x, 0.0, end_x, 0.0)
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(255 * peak)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            strip = QRectF(min(start_x, end_x), 0.0, band, h)
            line_a, line_b = QPointF(edge_x, 0.0), QPointF(edge_x, h)
        else:
            if self._side == "top":
                start_y, end_y = 0.0, band
                edge_y = 0.0
            else:
                start_y, end_y = h, h - band
                edge_y = h
            grad = QLinearGradient(0.0, start_y, 0.0, end_y)
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(255 * peak)))
            grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            strip = QRectF(0.0, min(start_y, end_y), w, band)
            line_a, line_b = QPointF(0.0, edge_y), QPointF(w, edge_y)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(strip)
        edge = QColor(accent)
        edge.setAlphaF(min(1.0, 0.72 * fade))
        painter.setPen(QPen(edge, 1.8))
        painter.drawLine(line_a, line_b)
        glint = QColor(255, 255, 255)
        glint.setAlphaF(min(1.0, 0.42 * fade))
        painter.setPen(QPen(glint, 1.0))
        painter.drawLine(line_a, line_b)
        paint_dock_edge_glint(painter, w, h, self._side, band, accent, fade * self._glint_strength)
        painter.end()


class ChromePointerLight(QWidget):
    """Pointer-tracked accent light for dock and panel headers.

    The overlay is click-through and rides the main window's ambient clock:
    ``tick_pointer`` eases toward the cursor x while the cursor is near the
    host and fades out when it leaves. It paints the same light source as the
    title strip and command capsule so all raised chrome agrees.
    """

    def __init__(
        self, host: QWidget, tokens: dict | None = None, *, auto_tick: bool = False
    ) -> None:
        super().__init__(host)
        self._host = host
        self._tokens = dict(tokens or {})
        self._animated = True
        self._pointer_x = 0.0
        self._pointer_alpha = 0.0
        self._pointer_target: float | None = None
        self.setObjectName("chromePointerLight")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        host.installEventFilter(self)
        self._timer: QTimer | None = None
        if auto_tick:
            self._timer = QTimer(self)
            self._timer.setInterval(50)
            self._timer.timeout.connect(self.tick_pointer)
        self.follow_host()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._timer is not None and self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._timer is not None:
            self._timer.stop()
        super().hideEvent(event)

    def is_auto_ticking(self) -> bool:
        return self._timer is not None and self._timer.isActive()

    def follow_host(self) -> None:
        try:
            self.setGeometry(self._host.rect())
            self.raise_()
        except RuntimeError:
            pass

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self._host and event.type() == QEvent.Type.Resize:
            self.follow_host()
        return super().eventFilter(obj, event)

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            self._pointer_x = 0.0
            self._pointer_alpha = 0.0
            self._pointer_target = None
            if self._timer is not None:
                self._timer.stop()
        elif self._timer is not None and self.isVisible():
            self._timer.start()
        self.update()

    def pointer_state(self) -> tuple[float, float]:
        return float(self._pointer_x), float(self._pointer_alpha)

    def tick_pointer(self, global_pos=None) -> None:
        if not self._animated or not self._host.isVisible():
            return
        pos = global_pos if global_pos is not None else QCursor.pos()
        local = self._host.mapFromGlobal(pos)
        reach = 30.0
        if -reach <= local.y() <= self._host.height() + reach and -reach <= local.x() <= self._host.width() + reach:
            self._pointer_target = max(-16.0, min(float(self._host.width()) + 16.0, float(local.x())))
        else:
            self._pointer_target = None
        target_alpha = 1.0 if self._pointer_target is not None else 0.0
        moved = False
        if self._pointer_target is not None:
            next_x = self._pointer_x + (self._pointer_target - self._pointer_x) * 0.32
            moved = abs(next_x - self._pointer_x) > 0.05
            self._pointer_x = next_x
        next_alpha = self._pointer_alpha + (target_alpha - self._pointer_alpha) * 0.28
        if abs(next_alpha - self._pointer_alpha) > 0.004:
            moved = True
        self._pointer_alpha = next_alpha
        if moved:
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._animated or self._pointer_alpha <= 0.01:
            return
        painter = QPainter(self)
        paint_pointer_glow(
            painter,
            self.rect(),
            self._pointer_x,
            self._tokens,
            intensity=self._pointer_alpha,
        )
        painter.end()


def _motion_config_for(host: QWidget):
    """Walk up from a dialog to find the app's config service, if any."""
    widget = host
    for _ in range(4):
        config = getattr(getattr(widget, "state", None), "config_service", None)
        if config is not None:
            return config
        widget = widget.parentWidget() if hasattr(widget, "parentWidget") else None
        if widget is None:
            break
    return None


def attach_pointer_light(host: QWidget, tokens: dict | None = None) -> ChromePointerLight:
    """Install a self-driving pointer light on a dialog or page header."""
    if tokens is None:
        from aura.ui.theme.tokens import active_tokens

        tokens = active_tokens()
    from aura.ui.motion import motion_allowed

    light = ChromePointerLight(host, tokens, auto_tick=True)
    light.set_animated(motion_allowed(_motion_config_for(host)))
    light.show()
    return light


class StatusBeacon(QWidget):
    """Animated agent activity orb for the status dock."""

    def __init__(
        self,
        state: str = "idle",
        tokens: dict | None = None,
        size: int = 18,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("statusBeacon")
        self.setFixedSize(int(size), int(size))
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._tokens = dict(tokens or {})
        self._material = motion_material_for("dark")
        self._animated = True
        self._phase = 0.0
        self._state = state if state in BEACON_STATES else "idle"
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        self._state = state if state in BEACON_STATES else "idle"
        self._clock.restart()
        self._phase = 0.0
        self.update()

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def set_theme(self, theme: str | None) -> None:
        """Adopt a theme's material pack (orbit speed)."""
        self._material = motion_material_for(theme)
        self.update()

    def material(self) -> dict[str, float]:
        return dict(self._material)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated:
            if self.isVisible():
                self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def is_animating(self) -> bool:
        return bool(self._timer.isActive())

    def set_phase(self, value: float) -> None:
        self._phase = float(value)
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        paint_beacon(
            painter,
            self.width(),
            self._phase if self._animated else 0.0,
            self._state,
            self._tokens,
            self._material,
        )
        painter.end()


def paint_split_reveal(
    painter: QPainter,
    rect: QRect,
    pane: QRect,
    progress: float,
    tokens: dict | None = None,
) -> bool:
    """Paint a newly opened editor pane materialising from its split edge.

    The pane starts under a curtain of its own background, a specular band
    sweeps across it once and a rim light on the split boundary fades out as
    the pane settles. ``progress`` runs 0 -> 1 over the reveal.
    """
    p = max(0.0, min(1.0, float(progress)))
    if p >= 1.0:
        return False
    if rect.width() <= 0 or rect.height() <= 0:
        return False
    pane_r = QRectF(pane)
    if pane_r.width() < 4.0 or pane_r.height() < 4.0:
        return False
    tokens = tokens or {}
    bg = QColor(str(tokens.get("editor_bg") or tokens.get("bg") or "#121316"))
    accent = QColor(str(tokens.get("accent") or "#6c94f5"))
    if not accent.isValid():
        accent = QColor("#6c94f5")
    cool = QColor(_aurora(tokens)[2])
    if not cool.isValid():
        cool = QColor(accent)
    fade = 1.0 - p

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setClipRect(QRectF(rect))

    curtain = QColor(bg)
    curtain.setAlphaF(min(1.0, 0.90 * (fade**1.1)))
    painter.fillRect(pane_r, curtain)

    band = max(54.0, pane_r.width() * 0.32)
    x = pane_r.left() - band + p * (pane_r.width() + band * 2.0)
    sweep = QLinearGradient(x - band, 0.0, x + band, 0.0)
    clear = QColor(255, 255, 255)
    clear.setAlphaF(0.0)
    mid = QColor(cool)
    mid.setAlphaF(0.06 + 0.16 * fade)
    sweep.setColorAt(0.0, clear)
    sweep.setColorAt(0.5, mid)
    sweep.setColorAt(1.0, clear)
    painter.save()
    painter.setClipRect(pane_r)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(sweep)
    painter.drawRect(pane_r)
    painter.restore()

    rim = QColor(accent)
    rim.setAlphaF(0.12 + 0.55 * fade)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(rim, 1.4))
    painter.drawRect(pane_r.adjusted(0.7, 0.7, -0.7, -0.7))

    glow = QColor(accent)
    glow.setAlphaF(0.22 * fade)
    end = QColor(accent)
    end.setAlphaF(0.0)
    if pane_r.left() > QRectF(rect).left() + 4.0:
        lead = QLinearGradient(pane_r.left(), 0.0, pane_r.left() + 22.0, 0.0)
        lead.setColorAt(0.0, glow)
        lead.setColorAt(1.0, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(lead)
        painter.drawRect(QRectF(pane_r.left(), pane_r.top(), 22.0, pane_r.height()))
    if pane_r.top() > QRectF(rect).top() + 4.0:
        lead = QLinearGradient(0.0, pane_r.top(), 0.0, pane_r.top() + 22.0)
        lead.setColorAt(0.0, glow)
        lead.setColorAt(1.0, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(lead)
        painter.drawRect(QRectF(pane_r.left(), pane_r.top(), pane_r.width(), 22.0))

    painter.restore()
    return True


def paint_split_settle(
    painter: QPainter,
    rect: QRect,
    pane: QRect,
    progress: float,
    tokens: dict | None = None,
    survivor: QRect | None = None,
) -> bool:
    """Paint a collapsed editor pane settling out of the workbench.

    ``survivor`` is the pane that takes the freed space; it gets one fading
    accent rim flash so the layout change reads as a handoff.
    """
    p = max(0.0, min(1.0, float(progress)))
    if p >= 1.0 or rect.width() <= 0 or rect.height() <= 0:
        return False
    pane_r = QRectF(pane)
    if pane_r.width() < 4.0 or pane_r.height() < 4.0:
        return False
    tokens = tokens or {}
    bg = QColor(str(tokens.get("editor_bg") or tokens.get("bg") or "#121316"))
    accent = QColor(str(tokens.get("accent") or "#6c94f5"))
    if not accent.isValid():
        accent = QColor("#6c94f5")
    fade = 1.0 - p

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setClipRect(QRectF(rect))

    if survivor is not None and survivor.width() >= 4 and survivor.height() >= 4:
        survivor_r = QRectF(survivor).adjusted(0.7, 0.7, -0.7, -0.7)
        flash = QColor(accent)
        flash.setAlphaF(0.08 + 0.34 * fade)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(flash, 1.2))
        painter.drawRect(survivor_r)

    ghost = QColor(bg)
    ghost.setAlphaF(min(1.0, 0.55 * fade))
    painter.fillRect(pane_r, ghost)

    rim = QColor(accent)
    rim.setAlphaF(0.10 + 0.60 * fade)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(rim, 1.4))
    painter.drawRect(pane_r.adjusted(0.7, 0.7, -0.7, -0.7))

    glow = QColor(accent)
    glow.setAlphaF(0.26 * fade)
    end = QColor(accent)
    end.setAlphaF(0.0)
    if pane_r.left() > QRectF(rect).left() + 4.0:
        lead = QLinearGradient(pane_r.left(), 0.0, pane_r.left() + 22.0, 0.0)
        lead.setColorAt(0.0, glow)
        lead.setColorAt(1.0, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(lead)
        painter.drawRect(QRectF(pane_r.left(), pane_r.top(), 22.0, pane_r.height()))
    if pane_r.top() > QRectF(rect).top() + 4.0:
        lead = QLinearGradient(0.0, pane_r.top(), 0.0, pane_r.top() + 22.0)
        lead.setColorAt(0.0, glow)
        lead.setColorAt(1.0, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(lead)
        painter.drawRect(QRectF(pane_r.left(), pane_r.top(), pane_r.width(), 22.0))

    painter.restore()
    return True


class SplitReveal(QWidget):
    """Click-through overlay that plays the split-pane reveal transition."""

    def __init__(
        self,
        host: QWidget,
        tokens: dict | None = None,
        duration: int = 260,
    ) -> None:
        super().__init__(host)
        self._tokens = dict(tokens or {})
        self._pane = QRect()
        self._survivor = QRect()
        self._progress = 1.0
        self._playing = False
        self._closing = False
        self._duration = int(duration)
        self.setObjectName("splitReveal")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(self._duration)
        try:
            from aura.ui.motion import easing

            self._anim.setEasingCurve(easing("enter"))
        except Exception:
            pass
        self._anim.valueChanged.connect(self._on_value)
        self._anim.finished.connect(self._on_finished)
        self.hide()

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def progress(self) -> float:
        return self._progress

    def is_playing(self) -> bool:
        return self._playing

    def play(self, pane: QRect) -> None:
        self._start(pane, closing=False)

    def play_close(self, pane: QRect, survivor: QRect | None = None) -> None:
        """Settle-out for a pane that just collapsed.

        ``survivor`` is the pane taking the freed space; it flashes its rim
        once so the handoff reads as a spatial move.
        """
        self._start(pane, closing=True, survivor=survivor)

    def _start(self, pane: QRect, *, closing: bool, survivor: QRect | None = None) -> None:
        if pane.width() < 4 or pane.height() < 4:
            return
        host = self.parentWidget()
        if host is None:
            return
        self._pane = QRect(pane)
        self._survivor = QRect(survivor) if survivor is not None else QRect()
        self._closing = bool(closing)
        self._progress = 0.0
        self._playing = True
        self.setGeometry(host.rect())
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.start()

    def stop(self) -> None:
        self._anim.stop()
        self._playing = False
        self._progress = 1.0
        self.hide()

    def _on_value(self, value) -> None:
        self._progress = float(value)
        self.update()

    def _on_finished(self) -> None:
        self._playing = False
        self._progress = 1.0
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        if self._playing:
            if self._closing:
                paint_split_settle(
                    painter,
                    self.rect(),
                    self._pane,
                    self._progress,
                    self._tokens,
                    self._survivor,
                )
            else:
                paint_split_reveal(painter, self.rect(), self._pane, self._progress, self._tokens)
        painter.end()


class StatusAuroraLine(QWidget):
    """Hairline aurora light that travels along the top edge of the status bar."""

    def __init__(self, tokens: dict | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedHeight(2)
        self._tokens = dict(tokens or {})
        self._animated = True
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._pulse_started = -1.0
        self._pulse_ms = 720.0
        if parent is not None:
            parent.installEventFilter(self)
            self.setGeometry(0, 0, parent.width(), 2)
            self.raise_()

    def set_tokens(self, tokens: dict | None) -> None:
        self._tokens = dict(tokens or {})
        self.update()

    def pulse(self) -> None:
        """Fire one bright left-to-right sweep along the shelf."""
        self._pulse_started = self._clock.elapsed() / 1000.0
        if self._animated and self.isVisible():
            self._timer.start()
        self.update()

    def is_pulsing(self) -> bool:
        return self._pulse_progress() is not None

    def pulse_progress(self) -> float:
        return self._pulse_progress() or 0.0

    def _pulse_progress(self) -> float | None:
        if self._pulse_started < 0.0:
            return None
        elapsed = self._clock.elapsed() / 1000.0 - self._pulse_started
        duration = self._pulse_ms / 1000.0
        if elapsed >= duration:
            self._pulse_started = -1.0
            return None
        return max(0.0, elapsed / duration)

    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if self._animated and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._animated:
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._timer.stop()

    def eventFilter(self, watched, event):  # noqa: N802 (Qt API)
        if watched is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(0, 0, watched.width(), 2)
            self.raise_()
        return super().eventFilter(watched, event)

    def _tick(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        if decorative_update(self):
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        w = float(self.width())
        if w <= 1.0:
            painter.end()
            return
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        aurora = _aurora(self._tokens)
        light = _is_light(self._tokens)
        base = QLinearGradient(QPointF(0.0, 0.0), QPointF(w, 0.0))
        for stop, index, alpha in ((0.0, 0, 0.16), (0.34, 1, 0.42), (0.7, 2, 0.34), (1.0, 1, 0.14)):
            color = QColor(aurora[index])
            color.setAlphaF(alpha * (0.85 if light else 1.0))
            base.setColorAt(stop, color)
        painter.fillRect(QRectF(0.0, 0.0, w, 1.4), base)

        glow = QLinearGradient(QPointF(0.0, 0.0), QPointF(0.0, 7.0))
        gc = QColor(aurora[1])
        gc.setAlphaF(0.20 if not light else 0.10)
        glow.setColorAt(0.0, gc)
        glow.setColorAt(1.0, QColor(gc.red(), gc.green(), gc.blue(), 0))
        painter.fillRect(QRectF(0.0, 0.0, w, 7.0), glow)

        if not self._animated:
            painter.end()
            return
        travel = (self._phase * 0.14) % 1.0
        center = travel * w
        span = max(70.0, w * 0.14)
        left = max(0.0, center - span)
        right = min(w, center + span)
        if right > left:
            streak = QLinearGradient(QPointF(left, 0.0), QPointF(right, 0.0))
            edge = QColor(255, 255, 255, 0)
            core = QColor(255, 255, 255, min(255, 200 if not light else 170))
            streak.setColorAt(0.0, edge)
            streak.setColorAt(0.5, core)
            streak.setColorAt(1.0, edge)
            painter.fillRect(QRectF(left, 0.0, right - left, 1.6), streak)

        pulse = self._pulse_progress()
        if pulse is not None:
            eased = pulse * pulse * (3.0 - 2.0 * pulse)
            head = (-0.12 + 1.24 * eased) * w
            half = max(70.0, w * 0.22)
            p_left = max(0.0, head - half)
            p_right = min(w, head + half)
            if p_right > p_left:
                wash = QLinearGradient(QPointF(p_left, 0.0), QPointF(p_right, 0.0))
                peak = int(60 + 150 * (1.0 - eased))
                edge_core = QColor(255, 255, 255, 0)
                core = QColor(255, 255, 255, peak)
                wash.setColorAt(0.0, edge_core)
                wash.setColorAt(0.5, core)
                wash.setColorAt(1.0, edge_core)
                painter.fillRect(QRectF(p_left, 0.0, p_right - p_left, 1.8), wash)

                s_left = max(0.0, head - half * 0.42)
                s_right = min(w, head + half * 0.42)
                if s_right > s_left:
                    spark = QLinearGradient(QPointF(s_left, 0.0), QPointF(s_right, 0.0))
                    tint = QColor(aurora[0])
                    tint.setAlphaF(0.30 * (1.0 - eased))
                    spark.setColorAt(0.0, QColor(255, 255, 255, 0))
                    spark.setColorAt(0.5, tint)
                    spark.setColorAt(1.0, QColor(255, 255, 255, 0))
                    painter.fillRect(QRectF(s_left, 1.0, s_right - s_left, 5.0), spark)
        painter.end()
