"""Volumetric stage — drifting extruded glass panes for the ambient room.

Adds a mid-ground depth layer between the aurora lights and the workbench
chrome: translucent glass slabs floating at different depths, each with a
visible extruded edge, a lit rim and a slow specular pass. Panes drift and
turn on independent clocks and shift with pointer parallax in proportion to
their depth, so the canvas reads as a physical room rather than a flat wash.

Everything is pure painting — no widget, no timer. ``paint_ambient`` calls it
from the live layer with the same phase / parallax / intensity values the rest
of the stage uses, keeping reduced-motion and zen-mode behaviour consistent.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from aura.ui.qt import (
    QBrush,
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPointF,
    QPolygonF,
    QRadialGradient,
    QRect,
    QRectF,
    Qt,
)
from aura.ui.theme.materials import material_for, volumetric_for
from aura.ui.widgets.art_assets import theme_is_light

_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")
_GLOW_CACHE: dict[str, QPixmap] = {}


def _depth_focus(depth: float) -> float:
    """How sharply a pane sits in the focal plane: 0.0 far .. 1.0 near.

    The room uses aerial perspective instead of a real blur: the furthest
    panes lose contrast, get a soft bokeh halo and wash toward the room haze,
    while the nearest panes keep their crisp rim and sheen.
    """
    return max(0.0, min(1.0, (float(depth) - 0.30) / 0.70))


def _pane_glow(hex_color: str, size: int = 96) -> QPixmap:
    """Soft radial glow sprite cached per accent colour."""
    sprite = _GLOW_CACHE.get(hex_color)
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
    _GLOW_CACHE[hex_color] = sprite
    return sprite


@dataclass(frozen=True)
class GlassPane:
    """One floating pane: anchor, depth, size, rest pose and motion clock."""

    fx: float
    fy: float
    depth: float
    width: float
    height: float
    yaw: float
    pitch: float
    spin: float
    accent: int
    phase: float


# Anchors sit near the frame edges so panes read as room architecture behind
# the chrome and never compete with the workbench content.
_PANES: tuple[GlassPane, ...] = (
    GlassPane(0.070, 0.300, 1.00, 0.112, 0.150, -0.62, 0.24, 0.095, 0, 0.0),
    GlassPane(0.925, 0.360, 0.86, 0.094, 0.128, 0.54, -0.18, -0.080, 1, 1.4),
    GlassPane(0.155, 0.810, 0.72, 0.082, 0.108, -0.40, 0.30, 0.070, 2, 2.6),
    GlassPane(0.865, 0.790, 0.66, 0.074, 0.098, 0.46, -0.26, -0.060, 0, 3.9),
    GlassPane(0.500, 0.115, 0.58, 0.068, 0.088, 0.18, 0.34, 0.050, 1, 5.0),
    GlassPane(0.030, 0.610, 0.52, 0.060, 0.080, -0.25, 0.18, 0.040, 2, 0.8),
    GlassPane(0.965, 0.630, 0.46, 0.054, 0.072, 0.30, -0.14, -0.040, 1, 4.4),
)

# Fractions of the canvas diagonal, used for light research as well as camera.
_DEPTH_WEIGHT = 0.62

def _theme_is_light(theme: str) -> bool:
    return theme_is_light(theme)


def _project(
    u: float,
    v: float,
    z: float,
    yaw: float,
    pitch: float,
    focal: float,
) -> QPointF:
    """Rotate a point around Y then X and apply a soft perspective divide."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    x = u * cy + z * sy
    z1 = -u * sy + z * cy
    cp, sp = math.cos(pitch), math.sin(pitch)
    y = v * cp - z1 * sp
    z2 = v * sp + z1 * cp
    denom = focal + z2
    scale = focal / denom if denom > 1.0 else 1.0
    return QPointF(x * scale, y * scale)


def _pane_geometry(
    pane: GlassPane,
    center: QPointF,
    size: tuple[float, float],
    yaw: float,
    pitch: float,
    focal: float,
) -> tuple[QPolygonF, QPolygonF]:
    """Return the projected front and back quads for one pane."""
    hw, hh = size[0] / 2.0, size[1] / 2.0
    thickness = max(4.0, min(hw, hh) * 0.52)
    corners = ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh))
    front = QPolygonF()
    back = QPolygonF()
    for u, v in corners:
        pf = _project(u, v, 0.0, yaw, pitch, focal)
        pb = _project(u, v, thickness, yaw, pitch, focal)
        front.append(QPointF(center.x() + pf.x(), center.y() + pf.y()))
        back.append(QPointF(center.x() + pb.x(), center.y() + pb.y()))
    return front, back


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
        int(a.alpha() + (b.alpha() - a.alpha()) * t),
    )


def _with_alpha(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(max(0.0, min(1.0, float(alpha))))
    return out


def _paint_pane(
    painter: QPainter,
    pane: GlassPane,
    rect: QRect,
    theme: str,
    seconds: float,
    parallax: tuple[float, float],
    aurora: tuple[str, ...],
    quiet: float,
    specular_scale: float,
    dof: float = 1.0,
) -> None:
    w, h = float(rect.width()), float(rect.height())
    span = max(60.0, min(w, h))
    px = max(-1.0, min(1.0, float(parallax[0])))
    py = max(-1.0, min(1.0, float(parallax[1])))
    light = _theme_is_light(theme)
    accent = QColor(aurora[pane.accent % len(aurora)] if aurora else _DEFAULT_AURORA[pane.accent % 3])
    focus = _depth_focus(pane.depth)
    blur = (1.0 - focus) * max(0.0, min(1.5, float(dof)))
    soft = min(1.0, blur)

    bob = math.sin(seconds * 0.20 + pane.phase) * span * 0.012
    cx = rect.left() + pane.fx * w + px * w * 0.022 * pane.depth + math.sin(seconds * 0.12 + pane.phase) * span * 0.008
    cy = rect.top() + pane.fy * h + py * h * 0.016 * pane.depth + bob

    yaw = pane.yaw + math.sin(seconds * 0.11 + pane.phase) * 0.30
    pitch = pane.pitch + math.cos(seconds * 0.09 + pane.phase) * 0.09
    focus_scale = 0.92 + 0.34 * pane.depth
    size = (pane.width * span * focus_scale, pane.height * span * focus_scale)
    focal = span * 1.9
    front, back = _pane_geometry(pane, QPointF(cx, cy), size, yaw, pitch, focal)

    base_alpha = (0.88 if light else 1.18) * quiet * (1.0 - 0.24 * soft)
    glow_radius = max(size) * 1.5
    sprite = _pane_glow(accent.name())
    painter.save()
    painter.setOpacity(min(1.0, 0.14 * base_alpha * specular_scale))
    painter.drawPixmap(
        QRectF(cx - glow_radius, cy - glow_radius, glow_radius * 2.0, glow_radius * 2.0),
        sprite,
        QRectF(sprite.rect()),
    )
    painter.restore()
    if blur > 0.02:
        # Out-of-focus panes scatter into a wider bokeh halo.
        halo_radius = max(size) * 2.5
        painter.save()
        painter.setOpacity(min(1.0, 0.20 * blur * base_alpha))
        painter.drawPixmap(
            QRectF(cx - halo_radius, cy - halo_radius, halo_radius * 2.0, halo_radius * 2.0),
            sprite,
            QRectF(sprite.rect()),
        )
        painter.restore()

    # Extruded side faces: dimmer, slightly desaturated accents.
    side_tint = QColor(accent)
    side_tint = _mix(side_tint, QColor("#ffffff") if light else QColor("#070a18"), 0.24 if light else 0.30)
    side_alpha = (0.20 if light else 0.13) * base_alpha * max(0.55, specular_scale) * (1.0 - 0.35 * soft)
    for index in range(4):
        quad = QPolygonF(
            [front[index], front[(index + 1) % 4], back[(index + 1) % 4], back[index]]
        )
        painter.setBrush(_with_alpha(side_tint, side_alpha))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(quad)

    front_path = QPainterPath()
    front_path.addPolygon(front)
    front_path.closeSubpath()

    # Glass face: top-lit gradient that fades toward the base.
    face_soft = 1.0 - 0.22 * soft
    top_color = _with_alpha(accent, (0.24 if light else 0.14) * base_alpha * face_soft)
    bottom_color = _with_alpha(accent, (0.065 if light else 0.028) * base_alpha * face_soft)
    face_grad = QLinearGradient(front.boundingRect().topLeft(), front.boundingRect().bottomRight())
    face_grad.setColorAt(0.0, top_color)
    face_grad.setColorAt(0.52, _with_alpha(accent, (0.13 if light else 0.075) * base_alpha * face_soft))
    face_grad.setColorAt(1.0, bottom_color)
    painter.setBrush(QBrush(face_grad))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawPath(front_path)
    if blur > 0.02:
        # Aerial haze: far glass washes toward the room air.
        haze = _mix(accent, QColor("#ffffff") if light else QColor("#0b1020"), 0.68)
        painter.setBrush(_with_alpha(haze, (0.14 if light else 0.16) * blur * base_alpha))
        painter.drawPath(front_path)

    # Travelling specular band clipped to the pane face.
    sweep = (seconds * 0.085 + pane.phase * 0.17) % 1.0
    bounds = front.boundingRect()
    band_w = max(10.0, bounds.width() * 0.34)
    x = bounds.left() - band_w + (bounds.width() + band_w * 2.0) * sweep
    band = QPainterPath()
    band.moveTo(x, bounds.top() - 4.0)
    band.lineTo(x + band_w, bounds.top() - 4.0)
    band.lineTo(x + band_w - bounds.height() * 0.42, bounds.bottom() + 4.0)
    band.lineTo(x - bounds.height() * 0.42, bounds.bottom() + 4.0)
    band.closeSubpath()
    sheen_grad = QLinearGradient(QPointF(x, 0.0), QPointF(x + band_w, 0.0))
    sheen_core = QColor(
        255,
        255,
        255,
        int(72 * base_alpha * max(0.4, min(1.4, specular_scale)) * (1.0 - 0.40 * soft)),
    )
    sheen_edge = QColor(255, 255, 255, 0)
    sheen_grad.setColorAt(0.0, sheen_edge)
    sheen_grad.setColorAt(0.5, sheen_core)
    sheen_grad.setColorAt(1.0, sheen_edge)
    painter.save()
    painter.setClipPath(front_path)
    painter.fillPath(band, QBrush(sheen_grad))
    painter.restore()

    # Rim: bright top lip + quiet full outline.
    rim_alpha = (0.30 if light else 0.30) * base_alpha * (1.0 - 0.28 * soft)
    rim_color = _mix(accent, QColor("#0b132b") if light else QColor("#ffffff"), 0.38 if light else 0.55)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(_with_alpha(rim_color, rim_alpha), 1.0 + 0.9 * soft))
    painter.drawPath(front_path)
    lip = QLinearGradient(front[0], front[1])
    lip.setColorAt(0.0, _with_alpha(rim_color, rim_alpha * 0.35))
    lip_hi = _mix(accent, QColor("#0b132b") if light else QColor("#ffffff"), 0.55)
    lip.setColorAt(0.5, _with_alpha(lip_hi, rim_alpha * (1.35 - 0.55 * soft)))
    lip.setColorAt(1.0, _with_alpha(rim_color, rim_alpha * 0.35))
    painter.setPen(QPen(QBrush(lip), 1.15 + 0.45 * soft))
    painter.drawLine(front[0], front[1])


def paint_volumetric_stage(
    painter: QPainter,
    rect: QRect,
    theme: str,
    seconds: float,
    *,
    parallax: tuple[float, float] = (0.0, 0.0),
    intensity: float = 1.0,
    aurora: tuple[str, ...] | None = None,
    enabled: bool = True,
) -> bool:
    """Paint the floating glass pane field; returns True when drawn.

    ``seconds`` drives the slow drift and rotation; ``parallax`` is a
    normalised (-1..1) pointer offset that shifts panes in proportion to their
    depth; ``intensity`` scales the whole layer for quiet focus modes.
    """
    if not enabled or rect.isEmpty() or rect.width() < 180 or rect.height() < 140:
        return False
    quiet = max(0.0, min(1.4, float(intensity)))
    if quiet <= 0.01:
        return False
    colors = tuple(aurora) if aurora else _DEFAULT_AURORA
    material = material_for(theme)
    volume = volumetric_for(theme)
    specular_scale = max(0.45, float(material.specular) / 0.88)
    pane_alpha = max(0.2, float(volume.get("pane_alpha", 1.0)))
    pane_speed = max(0.1, float(volume.get("pane_speed", 1.0)))
    pane_count = max(0, min(len(_PANES), int(round(float(volume.get("pane_count", len(_PANES)))))))
    local_seconds = float(seconds) * pane_speed
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setClipRect(rect)
    for pane in sorted(_PANES, key=lambda item: (item.depth, item.phase))[:pane_count]:
        _paint_pane(
            painter,
            pane,
            rect,
            theme,
            local_seconds,
            parallax,
            colors,
            quiet * pane_alpha,
            specular_scale,
        )
    painter.restore()
    return True
