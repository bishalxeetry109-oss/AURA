"""Ambient canvas painter — soft radial glows + faint dot grid + live aurora.

Painted on the main window behind the chrome so transparent surfaces (the
agent dock, empty state) show depth instead of a flat fill. The static
gradient layer is cached per (size, theme, dpr) in a QPixmap, so resizing only
costs one bitmap blit. When a ``phase`` (seconds) is supplied, a lightweight
live layer of orbiting aurora glows, drifting bokeh motes and a sweeping light
beam is composited on top from cached glow sprites.
"""

from __future__ import annotations

import math
from typing import Any

from aura.ui.qt import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QRadialGradient,
    QRect,
    QRectF,
    Qt,
)
from aura.ui.theme.chat_qss import ambient_spec
from aura.ui.theme.materials import material_for
from aura.ui.widgets.volumetric_stage import paint_volumetric_stage

_CACHE: dict[tuple[int, int, str, int], QPixmap] = {}
_CACHE_LIMIT = 6
_SPRITES: dict[tuple[str, str], QPixmap] = {}

# fx, fy, radius (fraction of the long side), rise per second, phase offset,
# aurora colour index. Deterministic so the drift is repeatable across frames.
_MOTES: tuple[tuple[float, float, float, float, float, int], ...] = (
    (0.12, 0.72, 0.020, 0.0085, 0.0, 0),
    (0.23, 0.34, 0.014, 0.0060, 1.7, 1),
    (0.38, 0.82, 0.011, 0.0100, 3.1, 2),
    (0.61, 0.18, 0.016, 0.0070, 4.4, 1),
    (0.74, 0.63, 0.013, 0.0090, 0.9, 0),
    (0.88, 0.42, 0.018, 0.0055, 2.6, 2),
    (0.52, 0.52, 0.010, 0.0115, 5.2, 0),
)
_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")

# Aurora ribbons: colour index, vertical anchor, wave amplitude, drift per second,
# band thickness and peak opacity (all fractions of the canvas height).
_RIBBONS: tuple[tuple[int, float, float, float, float, float], ...] = (
    (0, 0.26, 0.034, 0.11, 0.11, 0.105),
    (1, 0.46, 0.026, -0.08, 0.09, 0.080),
    (2, 0.67, 0.030, 0.06, 0.10, 0.062),
)




def clear_ambient_cache() -> None:
    _CACHE.clear()
    _SPRITES.clear()


def _grid_tile(color: QColor, logical: int = 24) -> QPixmap:
    tile = QPixmap(logical, logical)
    tile.fill(Qt.GlobalColor.transparent)
    painter = QPainter(tile)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(color, 1.6))
    painter.drawPoint(QPointF(logical / 2, logical / 2))
    painter.end()
    return tile


def _build_pixmap(width: int, height: int, theme: str, dpr: float) -> QPixmap:
    spec: dict[str, Any] = ambient_spec(theme)
    pm = QPixmap(max(1, int(width * dpr)), max(1, int(height * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(spec["canvas"]))

    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    w, h = float(width), float(height)
    max_side = max(w, h)
    for fx, fy, radius_frac, hex_color, alpha in spec["glows"]:
        grad = QRadialGradient(QPointF(fx * w, fy * h), max_side * radius_frac)
        color = QColor(hex_color)
        color.setAlphaF(alpha)
        grad.setColorAt(0.0, color)
        mid = QColor(hex_color)
        mid.setAlphaF(alpha * 0.35)
        grad.setColorAt(0.55, mid)
        end = QColor(hex_color)
        end.setAlphaF(0.0)
        grad.setColorAt(1.0, end)
        painter.fillRect(QRect(0, 0, width, height), grad)

    # Aurora light shafts: feathered elliptical bands with no hard edges.
    for fx, fy, length_frac, thick_frac, angle, hex_color, alpha in spec.get("beams", ()):
        painter.save()
        painter.translate(QPointF(fx * w, fy * h))
        painter.rotate(float(angle))
        band_len = max(1.0, max(w, h) * float(length_frac))
        band_thick = max(1.0, max(w, h) * float(thick_frac))
        painter.scale(1.0, max(0.02, band_thick / band_len))
        radius = band_len / 2.0
        beam = QRadialGradient(QPointF(0.0, 0.0), radius)
        core = QColor(hex_color)
        core.setAlphaF(float(alpha))
        halo = QColor(hex_color)
        halo.setAlphaF(float(alpha) * 0.40)
        edge = QColor(hex_color)
        edge.setAlphaF(0.0)
        beam.setColorAt(0.0, core)
        beam.setColorAt(0.42, halo)
        beam.setColorAt(1.0, edge)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(beam))
        painter.drawEllipse(QPointF(0.0, 0.0), radius, radius)
        painter.restore()

    grid_hex, grid_alpha = spec["grid"]
    grid_color = QColor(grid_hex)
    grid_color.setAlphaF(grid_alpha)
    painter.fillRect(QRect(0, 0, width, height), QBrush(_grid_tile(grid_color)))

    vignette = float(spec.get("vignette", 0.0) or 0.0)
    if vignette > 0:
        vg = QRadialGradient(QPointF(w * 0.5, h * 0.45), max_side * 0.78)
        vg.setColorAt(0.55, QColor(0, 0, 0, 0))
        vg.setColorAt(1.0, QColor(0, 0, 0, int(255 * vignette)))
        painter.fillRect(QRect(0, 0, width, height), vg)
    painter.end()
    return pm


def ambient_pixmap(width: int, height: int, theme: str, dpr: float = 1.0) -> QPixmap:
    if width <= 0 or height <= 0:
        return QPixmap()
    key = (width, height, theme, int(round(dpr * 100)))
    pixmap = _CACHE.get(key)
    if pixmap is None:
        pixmap = _build_pixmap(width, height, theme, dpr)
        if len(_CACHE) >= _CACHE_LIMIT:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = pixmap
    return pixmap


def _glow_sprite(hex_color: str, size: int = 192) -> QPixmap:
    """Soft radial glow sprite, cached per colour (blitted and scaled per frame)."""
    key = ("glow", hex_color)
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    sprite = QPixmap(size, size)
    sprite.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    grad = QRadialGradient(QPointF(size / 2.0, size / 2.0), size / 2.0)
    color = QColor(hex_color)
    center = QColor(color)
    center.setAlphaF(1.0)
    mid = QColor(color)
    mid.setAlphaF(0.38)
    edge = QColor(color)
    edge.setAlphaF(0.0)
    grad.setColorAt(0.0, center)
    grad.setColorAt(0.5, mid)
    grad.setColorAt(1.0, edge)
    painter.fillRect(0, 0, size, size, grad)
    painter.end()
    _SPRITES[key] = sprite
    return sprite


def _beam_sprite(hex_color: str, length: int = 256, thickness: int = 96) -> QPixmap:
    """Soft linear light band used for the sweeping aurora beam."""
    key = ("beam", hex_color)
    sprite = _SPRITES.get(key)
    if sprite is not None:
        return sprite
    sprite = QPixmap(length, thickness)
    sprite.fill(Qt.GlobalColor.transparent)
    painter = QPainter(sprite)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.translate(length / 2.0, thickness / 2.0)
    painter.scale(1.0, max(0.02, float(thickness) / float(length)))
    radius = float(length) / 2.0
    grad = QRadialGradient(QPointF(0.0, 0.0), radius)
    edge = QColor(hex_color)
    edge.setAlphaF(0.0)
    mid = QColor(hex_color)
    mid.setAlphaF(0.55)
    core = QColor(hex_color)
    core.setAlphaF(1.0)
    grad.setColorAt(0.0, core)
    grad.setColorAt(0.45, mid)
    grad.setColorAt(1.0, edge)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawEllipse(QPointF(0.0, 0.0), radius, radius)
    painter.end()
    _SPRITES[key] = sprite
    return sprite


def _paint_depth_lattice(
    painter: QPainter,
    rect: QRect,
    theme: str,
    seconds: float,
    aurora: tuple[str, ...],
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
) -> None:
    """Perspective floor grid that recedes to a drifting horizon.

    The lattice is deliberately low-contrast: it reads as a lit room behind the
    glass chrome, never as a competing UI surface. Horizontal lines accelerate
    toward the viewer while the vanishing point breathes sideways and follows
    the pointer slightly, giving the canvas a fixed 3D camera without moving
    the workbench itself.
    """
    w, h = float(rect.width()), float(rect.height())
    if w < 240.0 or h < 180.0:
        return
    light = theme == "light"
    px = max(-1.0, min(1.0, float(parallax[0])))
    py = max(-1.0, min(1.0, float(parallax[1])))
    horizon = h * 0.64 + py * h * 0.012
    vp_x = rect.left() + w * 0.5 + math.sin(seconds * 0.085) * w * 0.032 + px * w * 0.022
    vp_y = rect.top() + horizon - h * 0.14
    material = material_for(theme)
    base = QColor(material.lattice_color)
    quiet = max(0.1, min(1.2, float(intensity)))
    columns = max(5, int(round(material.lattice_columns * (0.80 + 0.20 * quiet))))
    rows = max(6, int(round(material.lattice_rows * (0.70 + 0.30 * quiet))))
    density = material.lattice_opacity * quiet
    floor_h = max(1.0, rect.top() + h - (rect.top() + horizon))

    painter.save()
    painter.setOpacity(1.0)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Soft horizon bloom: the glow every perspective line dissolves into.
    accent = QColor(aurora[0] if aurora else _DEFAULT_AURORA[0])
    horizon_grad = QLinearGradient(
        QPointF(0.0, rect.top() + horizon - h * 0.08),
        QPointF(0.0, rect.top() + horizon + h * 0.11),
    )
    bloom = QColor(accent)
    spec_scale = max(0.45, float(material.specular) / 0.88)
    bloom.setAlphaF(min(1.0, (0.022 if light else 0.055) * spec_scale))
    clear = QColor(accent)
    clear.setAlphaF(0.0)
    horizon_grad.setColorAt(0.0, clear)
    horizon_grad.setColorAt(0.55, bloom)
    horizon_grad.setColorAt(1.0, clear)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(horizon_grad))
    painter.drawRect(QRectF(rect.left(), rect.top() + horizon - h * 0.08, w, h * 0.19))

    # Radial floor beams: clipped below the horizon, fading toward the vanishing
    # point so they do not draw a hard fan across the sky.
    painter.save()
    painter.setClipRect(QRectF(rect.left(), rect.top() + horizon, w, floor_h))
    for index in range(-columns, columns + 1):
        fx = 0.5 + (index / columns) * 0.86
        bottom_x = rect.left() + w * fx
        side = 1.0 - abs(index) / (columns + 1.0)
        alpha = (0.030 + 0.050 * side) * (0.7 if light else 1.0) * density
        line = QColor(base)
        line.setAlphaF(alpha)
        clear = QColor(base)
        clear.setAlphaF(0.0)
        pen_grad = QLinearGradient(QPointF(vp_x, vp_y), QPointF(bottom_x, rect.top() + h))
        pen_grad.setColorAt(0.0, clear)
        pen_grad.setColorAt(0.35, line)
        pen_grad.setColorAt(1.0, line)
        painter.setPen(QPen(QBrush(pen_grad), 0.9))
        painter.drawLine(QPointF(vp_x, vp_y), QPointF(bottom_x, rect.top() + h))
    painter.restore()

    # Transverse floor lines: slow travel toward the viewer.
    phase = (seconds * 0.075) % 1.0
    for row in range(rows):
        depth = (row / rows + phase / rows) % 1.0
        y = rect.top() + horizon + floor_h * (depth ** 2.15)
        fade_in = min(1.0, depth / 0.22)
        alpha = (0.016 + 0.092 * depth) * fade_in * (0.68 if light else 1.0) * density
        line = QColor(base)
        line.setAlphaF(alpha)
        clear = QColor(base)
        clear.setAlphaF(0.0)
        pen_grad = QLinearGradient(QPointF(rect.left(), y), QPointF(rect.left() + w, y))
        pen_grad.setColorAt(0.0, clear)
        pen_grad.setColorAt(0.22, line)
        pen_grad.setColorAt(0.78, line)
        pen_grad.setColorAt(1.0, clear)
        painter.setPen(QPen(QBrush(pen_grad), 0.8 + 0.5 * depth))
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.left() + w, y))
    painter.restore()


def _paint_live_aurora(
    painter: QPainter,
    rect: QRect,
    theme: str,
    seconds: float,
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
) -> None:
    """Animated overlay: orbiting glows, drifting bokeh motes and a sweep beam."""
    spec: dict[str, Any] = ambient_spec(theme)
    w, h = float(rect.width()), float(rect.height())
    max_side = max(w, h)
    if max_side <= 0:
        return
    quiet = max(0.1, min(1.2, float(intensity)))
    px = max(-1.0, min(1.0, float(parallax[0])))
    py = max(-1.0, min(1.0, float(parallax[1])))
    aurora = tuple(spec.get("aurora", _DEFAULT_AURORA))
    painter.save()
    painter.setClipRect(rect)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    for index, glow in enumerate(spec.get("glows", ())[:3]):
        fx, fy, radius_frac, hex_color, alpha = glow[:5]
        theta = 0.24 * seconds + index * 2.094
        cx = (fx + 0.05 * math.sin(theta)) * w + px * w * 0.014
        cy = (fy + 0.045 * math.cos(theta)) * h + py * h * 0.010
        radius = max_side * max(float(radius_frac), 0.28) * 0.78
        breathe = 0.78 + 0.22 * math.sin(theta * 1.6 + index)
        sprite = _glow_sprite(hex_color)
        painter.setOpacity(min(1.0, float(alpha) * 1.65 * breathe * quiet))
        painter.drawPixmap(
            QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0),
            sprite,
            QRectF(sprite.rect()),
        )

    for fx, fy, radius_frac, rise, offset, color_index in _MOTES:
        x = (fx + 0.025 * math.sin(0.17 * seconds + offset)) * w + px * w * 0.008
        y = ((fy - rise * seconds) % 1.0) * h + py * h * 0.006
        radius = max(6.0, max_side * radius_frac * (0.75 + 0.25 * math.sin(0.5 * seconds + offset)))
        twinkle = 0.55 + 0.45 * math.sin(0.9 * seconds + offset)
        sprite = _glow_sprite(aurora[color_index % len(aurora)])
        painter.setOpacity(0.34 * twinkle * quiet)
        painter.drawPixmap(
            QRectF(x - radius, y - radius, radius * 2.0, radius * 2.0),
            sprite,
            QRectF(sprite.rect()),
        )

    _paint_depth_lattice(painter, rect, theme, seconds, aurora, (px, py), quiet)

    paint_volumetric_stage(
        painter,
        rect,
        theme,
        seconds,
        parallax=(px, py),
        intensity=quiet,
        aurora=aurora,
    )

    beams = spec.get("beams", ())
    if beams:
        fx, fy, length_frac, thick_frac, angle, hex_color, alpha = beams[0]
        length = max_side * float(length_frac)
        thickness = max_side * float(thick_frac)
        sprite = _beam_sprite(hex_color)
        painter.save()
        painter.translate(fx * w, fy * h)
        painter.rotate(float(angle) + 7.0 * math.sin(0.22 * seconds))
        painter.setOpacity(
            min(1.0, float(alpha) * 1.15 * (0.7 + 0.3 * math.sin(0.31 * seconds + 1.1)) * quiet)
        )
        painter.drawPixmap(
            QRectF(-length / 2.0, -thickness / 2.0, length, thickness),
            sprite,
            QRectF(sprite.rect()),
        )
        painter.restore()

    # Soft aurora curtains: sine ribbons filled with a vertical fade.
    for index, (color_index, y_frac, amp_frac, speed, thick_frac, alpha) in enumerate(_RIBBONS):
        color = QColor(aurora[color_index % len(aurora)])
        base_y = y_frac * h
        amp = amp_frac * h
        thickness = thick_frac * h
        shift = speed * seconds + index * 1.7
        pulse = 0.72 + 0.28 * math.sin(0.33 * seconds + index * 1.3)
        steps = 20
        path = QPainterPath()
        for step in range(steps + 1):
            fx = step / steps
            wave = math.sin(fx * 5.2 + shift) * amp + math.sin(fx * 2.1 - shift * 0.6) * amp * 0.35
            y = base_y + wave - thickness * 0.5
            if step == 0:
                path.moveTo(fx * w, y)
            else:
                path.lineTo(fx * w, y)
        for step in range(steps, -1, -1):
            fx = step / steps
            wave = math.sin(fx * 4.4 + shift + 0.9) * amp * 0.9 + math.sin(fx * 1.7 - shift * 0.5) * amp * 0.3
            path.lineTo(fx * w, base_y + wave + thickness * 0.5)
        path.closeSubpath()
        fill = QLinearGradient(QPointF(0.0, base_y - amp - thickness), QPointF(0.0, base_y + amp + thickness))
        color.setAlphaF(min(1.0, float(alpha) * pulse * quiet))
        fill.setColorAt(0.0, color)
        faded = QColor(color)
        faded.setAlphaF(0.0)
        fill.setColorAt(1.0, faded)
        painter.setOpacity(1.0)
        painter.fillPath(path, QBrush(fill))

    # Occasional shooting star: a short bright meteor every ~9 seconds.
    meteor_span = 1.1
    offset = seconds % 9.0
    if offset < meteor_span:
        t = offset / meteor_span
        start_x, start_y = 0.78 * w, 0.02 * h
        end_x, end_y = 0.42 * w, 0.30 * h
        x = start_x + (end_x - start_x) * t
        y = start_y + (end_y - start_y) * t
        dx, dy = end_x - start_x, end_y - start_y
        span = math.hypot(dx, dy) or 1.0
        ux, uy = dx / span, dy / span
        tail = 0.16 * max_side
        fade = max(0.0, math.sin(math.pi * t))
        trail = QLinearGradient(QPointF(x, y), QPointF(x - ux * tail, y - uy * tail))
        head = QColor(255, 255, 255)
        head.setAlphaF(0.8 * fade)
        end = QColor(255, 255, 255)
        end.setAlphaF(0.0)
        trail.setColorAt(0.0, head)
        trail.setColorAt(1.0, end)
        painter.setOpacity(1.0)
        painter.setPen(QPen(QBrush(trail), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(x, y), QPointF(x - ux * tail, y - uy * tail))
    painter.restore()


def paint_header_glow(painter: QPainter, rect: QRect, theme: str, *, enabled: bool = True) -> bool:
    """Soft accent spotlight at the top edge behind the command center."""
    if not enabled or rect.isEmpty():
        return False
    spec = ambient_spec(theme)
    aurora = spec.get("aurora") or ("#6c94f5",)
    hex_color = str(aurora[0])
    w = rect.width()
    radius = max(260.0, w * 0.22)
    grad = QRadialGradient(QPointF(w * 0.5, 0.0), radius)
    center = QColor(hex_color)
    center.setAlphaF(0.08 if theme == "light" else 0.16)
    edge = QColor(hex_color)
    edge.setAlphaF(0.0)
    grad.setColorAt(0.0, center)
    grad.setColorAt(1.0, edge)
    painter.fillRect(QRect(rect.left(), rect.top(), w, 72), grad)
    return True


def paint_ambient_rim(painter: QPainter, rect: QRect, theme: str, *, enabled: bool = True) -> bool:
    """Draw a 1 px specular rim light around the frameless window."""
    if not enabled or rect.isEmpty():
        return False
    rim = ambient_spec(theme).get("rim")
    if not rim:
        return False
    hex_color, top_alpha, side_alpha = rim
    base = QColor(hex_color)
    w, h = rect.width(), rect.height()
    top = QLinearGradient(QPointF(rect.left(), rect.top()), QPointF(rect.right(), rect.top()))
    for stop, alpha in ((0.0, side_alpha), (0.28, top_alpha), (0.55, top_alpha * 0.55), (1.0, side_alpha * 0.5)):
        color = QColor(base)
        color.setAlphaF(alpha)
        top.setColorAt(stop, color)
    painter.fillRect(QRect(rect.left(), rect.top(), w, 1), top)
    side = QLinearGradient(QPointF(rect.left(), rect.top()), QPointF(rect.left(), rect.top() + h * 0.72))
    top_c = QColor(base)
    top_c.setAlphaF(side_alpha)
    clear = QColor(base)
    clear.setAlphaF(0.0)
    side.setColorAt(0.0, top_c)
    side.setColorAt(1.0, clear)
    painter.fillRect(QRect(rect.left(), rect.top(), 1, int(h * 0.72)), side)
    painter.fillRect(QRect(rect.right(), rect.top(), 1, int(h * 0.72)), side)
    return True


def paint_ambient(
    painter: QPainter,
    rect: QRect,
    theme: str,
    *,
    enabled: bool = True,
    phase: float | None = None,
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
) -> bool:
    """Paint the ambient canvas into ``rect``; returns False when disabled.

    ``phase`` (seconds, monotonic clock) turns on the live aurora layer; omit it
    for the cached static frame. ``parallax`` is a normalised -1..1 pointer
    offset that gently shifts the live lights and perspective floor.
    ``intensity`` scales the live layer for quiet focus modes.
    """
    if not enabled or rect.isEmpty():
        return False
    device = painter.device()
    dpr = float(device.devicePixelRatioF()) if device is not None else 1.0
    painter.drawPixmap(rect.topLeft(), ambient_pixmap(rect.width(), rect.height(), theme, dpr))
    if phase is not None:
        _paint_live_aurora(painter, rect, theme, float(phase), parallax, intensity)
    return True
