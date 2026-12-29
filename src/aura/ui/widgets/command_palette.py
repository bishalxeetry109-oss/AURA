"""VS Code-style command palette and quick-open palette.

Both are frameless floating palettes anchored near the top-centre of the
parent window, with a rounded surface, shadow, icon rows, recent commands
and keyboard navigation that works from the input field.
"""
from __future__ import annotations

import math
import os
from html import escape as _html_escape
from pathlib import Path

from aura.ui.motion import animate_property, fade_window, motion_allowed
from aura.ui.qt import (
    QBrush,
    QColor,
    QDialog,
    QEasingCurve,
    QElapsedTimer,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QIcon,
    QKeySequence,
    QLabel,
    QLinearGradient,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRadialGradient,
    QRect,
    QRectF,
    QShortcut,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import accent_color as _accent_color
from aura.ui.theme.tokens import active_theme_name, active_tokens
from aura.ui.theme.tokens import muted_color as _muted_color
from aura.ui.widgets.art_assets import room_art_for
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight, attach_pointer_light
from aura.ui.widgets.sidebar_3d import paint_glass_slab, qcolor

_RECENT_COMMAND_LABELS: list[str] = []


def _fuzzy_score(query: str, text: str) -> int:
    """Simple fuzzy-match score. Higher is better."""
    if not query:
        return 1
    query = query.lower()
    text = text.lower()
    if query in text:
        return 100 + len(text) - len(query)
    qi = 0
    for ch in text:
        if qi < len(query) and ch == query[qi]:
            qi += 1
    return 50 if qi == len(query) else 0


class _MatchLabel(QLabel):
    """Label that tints fuzzy-matched characters while keeping its plain text."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plain = text
        self.setTextFormat(Qt.TextFormat.RichText)
        super().setText(_html_escape(text))

    def text(self) -> str:  # noqa: N802 (Qt API) — plain text for callers and tests
        return self._plain

    def set_match(self, query: str) -> None:
        marks: list[int] = []
        index = 0
        lowered = self._plain.lower()
        for ch in query.lower():
            found = lowered.find(ch, index)
            if found < 0:
                marks = []
                break
            marks.append(found)
            index = found + 1
        if not marks:
            super().setText(_html_escape(self._plain))
            return
        accent = _accent_color()
        marked = set(marks)
        parts: list[str] = []
        for i, ch in enumerate(self._plain):
            escaped = _html_escape(ch)
            if i in marked:
                parts.append(f'<span style="color:{accent};font-weight:600;">{escaped}</span>')
            else:
                parts.append(escaped)
        super().setText("".join(parts))


class _PaletteRow(QWidget):
    """Icon + label + muted detail row used by both palettes."""

    def __init__(
        self,
        label: str,
        detail: str = "",
        icon_name: str = "",
        file_path: str = "",
        shortcut: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._selected = False
        self._hover = 0.0
        self._sheen: float | None = None
        self.setObjectName("paletteRow")
        self._hover_anim: QVariantAnimation | None = None
        self._sheen_anim: QVariantAnimation | None = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 10, 4)
        lay.setSpacing(10)

        icon_label = QLabel(self)
        icon_label.setFixedSize(16, 16)
        icon = QIcon()
        if file_path:
            icon = file_icon(file_path, 16)
        elif icon_name:
            icon = ui_icon(icon_name, _muted_color(), size=16)
        if not icon.isNull():
            icon_label.setPixmap(icon.pixmap(16, 16))
        lay.addWidget(icon_label)

        self.label = _MatchLabel(label, self)
        self.label.setObjectName("paletteLabel")
        lay.addWidget(self.label, 1)

        self.detail_label: QLabel | None = None
        if detail:
            self.detail_label = QLabel(detail, self)
            self.detail_label.setObjectName("paletteDetail")
            lay.addWidget(self.detail_label)

        self.shortcut_label: QLabel | None = None
        if shortcut:
            self.shortcut_label = QLabel(shortcut, self)
            self.shortcut_label.setObjectName("paletteDetail")
            lay.addWidget(self.shortcut_label)

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if selected == self._selected:
            return
        self._selected = selected
        self.setProperty("selected", "true" if selected else "false")
        if selected:
            self.pulse_sheen()
        self.update()

    def is_selected(self) -> bool:
        return self._selected

    def _ensure_hover_anim(self) -> QVariantAnimation:
        anim = self._hover_anim
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(150)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.valueChanged.connect(self._on_hover_value)
            self._hover_anim = anim
        return anim

    def _ensure_sheen_anim(self) -> QVariantAnimation:
        anim = self._sheen_anim
        if anim is None:
            anim = QVariantAnimation(self)
            anim.setDuration(380)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.valueChanged.connect(self._on_sheen_value)
            anim.finished.connect(self._clear_sheen)
            self._sheen_anim = anim
        return anim

    def pulse_sheen(self) -> None:
        """One short specular pass across the row when it takes the light."""
        if not motion_allowed():
            return
        self._sheen = 0.0
        anim = self._ensure_sheen_anim()
        anim.stop()
        anim.start()

    def is_sheening(self) -> bool:
        return self._sheen is not None

    def _animate_hover(self, target: float) -> None:
        if self._hover_anim is not None:
            self._hover_anim.stop()
        if not motion_allowed():
            self._hover = target
            self.update()
            return
        anim = self._ensure_hover_anim()
        anim.setStartValue(self._hover)
        anim.setEndValue(target)
        anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        self.pulse_sheen()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not (self._selected or self._hover > 0.01 or self._sheen is not None):
            return
        painter = QPainter(self)
        tokens = active_tokens()
        paint_glass_slab(
            painter,
            QRectF(self.rect()),
            tokens,
            radius=10.0,
            lift=self._hover,
            active=self._selected,
            glow=0.4 if self._selected else 0.0,
            sheen=self._sheen,
        )
        if self._selected:
            accent = qcolor(tokens.get("accent"), "#6c94f5")
            painter.fillRect(QRectF(8.0, self.height() / 2.0 - 7.0, 2.0, 14.0), accent)


class _GlassSurface(QFrame):
    """Palette surface: QSS glass, generated aurora plate and an open sweep."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sweep = -1.0
        self._phase = 0.0
        self._clock = QElapsedTimer()
        self._clock.start()
        self._drift_timer = QTimer(self)
        self._drift_timer.setInterval(50)
        self._drift_timer.timeout.connect(self._tick_drift)
        self._sweep_anim = QVariantAnimation(self)
        self._sweep_anim.setDuration(440)
        self._sweep_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sweep_anim.valueChanged.connect(self._on_sweep_value)

    def _on_sweep_value(self, value) -> None:
        self._sweep = float(value)
        self.update()

    def run_sweep(self) -> None:
        self._sweep_anim.stop()
        self._sweep_anim.setStartValue(0.0)
        self._sweep_anim.setEndValue(1.0)
        self._sweep_anim.start()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        from aura.ui.motion import motion_allowed

        if motion_allowed():
            self._drift_timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().hideEvent(event)
        self._drift_timer.stop()

    def _tick_drift(self) -> None:
        self._phase = self._clock.elapsed() / 1000.0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 15.0, 15.0)
        painter.setClipPath(clip)

        plate = room_art_for(active_theme_name())
        if not plate.isNull():
            span_w = rect.width() * 1.12
            span_h = rect.height() * 1.12
            plate_ratio = plate.width() / max(1.0, plate.height())
            box_ratio = span_w / max(1.0, span_h)
            if plate_ratio > box_ratio:
                draw_h = span_h
                draw_w = draw_h * plate_ratio
            else:
                draw_w = span_w
                draw_h = draw_w / plate_ratio
            dx = rect.center().x() - draw_w / 2.0 + math.sin(self._phase * 0.14) * 12.0
            dy = rect.center().y() - draw_h / 2.0 + math.cos(self._phase * 0.11) * 6.0
            painter.setOpacity(0.24)
            painter.drawPixmap(QRectF(dx, dy, draw_w, draw_h), plate, QRectF(plate.rect()))
            painter.setOpacity(1.0)

        if not (0.0 <= self._sweep <= 1.0):
            painter.end()
            return
        band = max(60.0, float(self.width()) * 0.22)
        x = rect.left() - band + (rect.width() + band * 2.0) * self._sweep
        slant = 48.0
        path = QPainterPath()
        path.moveTo(x, rect.top())
        path.lineTo(x + band, rect.top())
        path.lineTo(x + band - slant, rect.bottom())
        path.lineTo(x - slant, rect.bottom())
        path.closeSubpath()
        sheen = QLinearGradient(QPointF(x, rect.top()), QPointF(x + band, rect.top()))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
        sheen.setColorAt(0.5, QColor(255, 255, 255, 22))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.fillPath(path, QBrush(sheen))
        painter.end()


def _material_scales() -> tuple[float, float]:
    """Shadow and specular multipliers from the active theme's material pack."""
    tokens = active_tokens()
    shadow = max(0.3, float(tokens.get("shadow_weight") or 0.40) / 0.40)
    specular = max(0.3, float(tokens.get("specular_weight") or 0.88) / 0.88)
    return shadow, specular


class _FloatingPalette(QDialog):
    """Shared frameless top-centre palette chrome."""

    def __init__(self, parent: QWidget | None, object_name: str, window_title: str) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setWindowTitle(window_title)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setMinimumSize(520, 280)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(30, 24, 30, 46)
        outer.setSpacing(0)

        self._depth_progress = 1.0
        self._depth_anim = QVariantAnimation(self)
        self._depth_anim.setDuration(360)
        self._depth_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._depth_anim.setStartValue(0.0)
        self._depth_anim.setEndValue(1.0)
        self._depth_anim.valueChanged.connect(self._on_depth_value)

        self.surface = _GlassSurface()
        self.surface.setObjectName("paletteSurface")
        shadow = QGraphicsDropShadowEffect(self.surface)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.surface.setGraphicsEffect(shadow)
        self._shadow = shadow
        outer.addWidget(self.surface)

        layout = QVBoxLayout(self.surface)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        input_row = QWidget()
        input_row.setObjectName("paletteInputRow")
        input_lay = QHBoxLayout(input_row)
        input_lay.setContentsMargins(12, 4, 12, 4)
        input_lay.setSpacing(6)
        self.prefix = QLabel(">")
        self.prefix.setObjectName("palettePrefix")
        input_lay.addWidget(self.prefix)
        self.input = QLineEdit()
        self.input.setObjectName("paletteInput")
        self.input.textChanged.connect(self._filter)
        self.input.returnPressed.connect(self._activate_current)
        self.input.installEventFilter(self)
        input_lay.addWidget(self.input, 1)
        layout.addWidget(input_row)
        input_divider = QFrame()
        input_divider.setObjectName("paletteDivider")
        input_divider.setFixedHeight(1)
        layout.addWidget(input_divider)

        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        self.list.setAlternatingRowColors(False)
        self.list.setIconSize(QSize(16, 16))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self._on_item_activated)
        self.list.currentRowChanged.connect(self._sync_row_states)
        layout.addWidget(self.list, 1)

        self.count_label = QLabel("")
        self.count_label.setObjectName("paletteHint")
        self.hint = QLabel("\u2191\u2193 Navigate   \u21b5 Select   Esc Close")
        self.hint.setObjectName("paletteHint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignRight)
        hint_divider = QFrame()
        hint_divider.setObjectName("paletteDivider")
        hint_divider.setFixedHeight(1)
        layout.addWidget(hint_divider)
        hint_wrap = QWidget()
        hint_lay = QHBoxLayout(hint_wrap)
        hint_lay.setContentsMargins(12, 4, 12, 6)
        hint_lay.addWidget(self.count_label)
        hint_lay.addStretch(1)
        hint_lay.addWidget(self.hint)
        layout.addWidget(hint_wrap)
        model = self.list.model()
        if model is not None:
            model.rowsInserted.connect(self._refresh_count)
            model.rowsRemoved.connect(self._refresh_count)

        self._close_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._close_shortcut.activated.connect(self.reject)

        self.pointer_light = attach_pointer_light(self.surface, active_tokens())
        self.pointer_light.raise_()

    # -- spatial stage ----------------------------------------------------
    def _on_depth_value(self, value) -> None:
        self._depth_progress = float(value)
        self.update()

    def _run_depth_stage(self) -> None:
        self._depth_anim.stop()
        self._depth_anim.setStartValue(0.0)
        self._depth_anim.setEndValue(1.0)
        self._depth_anim.start()

    def _play_close_dissolve(self) -> None:
        """Let the palette dissolve downward over the parent when it closes."""
        parent = self.parentWidget()
        if parent is None or not parent.isVisible() or not self.isVisible():
            return
        try:
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if not motion_allowed(config_service):
                return
            from aura.ui.theme.tokens import active_tokens
            from aura.ui.widgets.dialog_motion import OverlayDissolve

            pixmap = self.grab()
            if pixmap.isNull() or pixmap.width() < 80:
                return
            top_left = self.mapTo(parent, self.rect().topLeft())
            ghost = OverlayDissolve(parent, pixmap, top_left, active_tokens(), 180)
            self._close_dissolve = ghost
            ghost.start()
        except Exception:
            pass

    def done(self, result: int) -> None:
        self._play_close_dissolve()
        super().done(result)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        progress = max(0.0, min(1.0, float(self._depth_progress)))
        surface = self.surface.geometry()
        if surface.width() <= 0 or progress <= 0.0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        accent = QColor(_accent_color())
        light = QColor("#ffffff")
        _shadow_scale, specular_scale = _material_scales()
        h = float(self.height())
        sx, sy = float(surface.left()), float(surface.bottom())
        sw = float(surface.width())
        rise = (1.0 - progress) * 12.0
        alpha = 0.35 + 0.65 * progress
        glow_alpha = min(1.6, alpha * specular_scale)

        halo = QRadialGradient(QPointF(sx + sw * 0.5, h - 10.0), sw * 0.56)
        halo.setColorAt(
            0.0, QColor(accent.red(), accent.green(), accent.blue(), int(58 * glow_alpha))
        )
        halo.setColorAt(
            0.55, QColor(accent.red(), accent.green(), accent.blue(), int(20 * glow_alpha))
        )
        halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(sx + sw * 0.5, h - 8.0), sw * 0.56, 48.0)

        # Lit glass plinth below the palette: narrow at the panel, wider at
        # the viewer so the dialog reads as floating inside a 3D room.
        top_y = sy - 2.0 + rise * 0.4
        bottom_y = h - 3.0 + rise
        deck = QPainterPath()
        deck.moveTo(sx + 20.0, top_y)
        deck.lineTo(sx + sw - 20.0, top_y)
        deck.lineTo(sx + sw + 16.0, bottom_y)
        deck.lineTo(sx - 16.0, bottom_y)
        deck.closeSubpath()
        deck_fill = QLinearGradient(QPointF(0.0, top_y), QPointF(0.0, bottom_y))
        deck_fill.setColorAt(
            0.0, QColor(accent.red(), accent.green(), accent.blue(), int(46 * glow_alpha))
        )
        deck_fill.setColorAt(
            0.55, QColor(accent.red(), accent.green(), accent.blue(), int(20 * glow_alpha))
        )
        deck_fill.setColorAt(1.0, QColor(light.red(), light.green(), light.blue(), 0))
        painter.setBrush(QBrush(deck_fill))
        painter.setPen(
            QPen(
                QColor(light.red(), light.green(), light.blue(), int(54 * glow_alpha)),
                1.0,
            )
        )
        painter.drawPath(deck)

        # A single specular rail along the plinth's front lip.
        lip = QLinearGradient(QPointF(sx - 12.0, bottom_y), QPointF(sx + sw + 12.0, bottom_y))
        lip.setColorAt(0.0, QColor(light.red(), light.green(), light.blue(), 0))
        lip.setColorAt(
            0.5, QColor(light.red(), light.green(), light.blue(), int(86 * glow_alpha))
        )
        lip.setColorAt(1.0, QColor(light.red(), light.green(), light.blue(), 0))
        painter.setPen(QPen(QBrush(lip), 1.0))
        painter.drawLine(QPointF(sx - 12.0, bottom_y), QPointF(sx + sw + 12.0, bottom_y))

        # Two quiet converging rays at the outer edges.
        rays = QLinearGradient(QPointF(0.0, sy - 60.0), QPointF(0.0, h))
        rays.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        rays.setColorAt(
            1.0, QColor(accent.red(), accent.green(), accent.blue(), int(68 * glow_alpha))
        )
        painter.setPen(QPen(QBrush(rays), 1.0))
        painter.drawLine(QPointF(sx + 28.0, sy - 30.0), QPointF(sx - 16.0, bottom_y))
        painter.drawLine(QPointF(sx + sw - 28.0, sy - 30.0), QPointF(sx + sw + 16.0, bottom_y))
        painter.end()

    # -- positioning ------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._position_near_top()
        self._apply_material_shadow()
        self._filter()
        light = getattr(self, "pointer_light", None)
        if isinstance(light, ChromePointerLight):
            light.set_tokens(active_tokens())
            light.follow_host()
        self.input.setFocus()
        parent = self.parentWidget()
        config_service = getattr(getattr(parent, "state", None), "config_service", None)
        if motion_allowed(config_service):
            self._depth_progress = 0.0
            self._run_depth_stage()
            fade_window(self, 150)
            try:
                final = self.geometry()
                start = QRect(final.left(), final.top() + 10, final.width(), max(160, final.height() - 18))
                animate_property(
                    self,
                    self,
                    b"geometry",
                    start,
                    final,
                    170,
                    key="_appear_anim",
                )
            except Exception:
                pass
            if hasattr(self.surface, "run_sweep"):
                self.surface.run_sweep()

    def _sync_row_states(self, *_args) -> None:
        current = self.list.currentRow()
        for row in range(self.list.count()):
            item = self.list.item(row)
            widget = self.list.itemWidget(item) if item is not None else None
            if isinstance(widget, _PaletteRow):
                widget.set_selected(row == current)

    def _refresh_count(self, *_args) -> None:
        total = 0
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item is not None and item.flags() & Qt.ItemFlag.ItemIsSelectable:
                total += 1
        self.count_label.setText("" if total == 0 else ("1 result" if total == 1 else f"{total} results"))

    def _position_near_top(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        width = min(660, max(480, parent.width() - 120))
        height = min(460, max(300, parent.height() - 160))
        self.resize(width, height)
        top_left = parent.mapToGlobal(parent.rect().topLeft())
        x = top_left.x() + (parent.width() - width) // 2
        y = top_left.y() + 64
        self.move(x, y)

    def _apply_material_shadow(self) -> None:
        """Weight the palette's drop shadow by the active theme's material."""
        shadow = getattr(self, "_shadow", None)
        if shadow is None:
            return
        weight, _specular = _material_scales()
        shadow.setBlurRadius(36.0 * weight)
        shadow.setOffset(0.0, 10.0 * weight)
        shadow.setColor(QColor(0, 0, 0, min(255, int(150 * weight))))

    # -- keyboard navigation from the input ------------------------------
    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.input and event.type() == event.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and (
                event.modifiers() & Qt.KeyboardModifier.ControlModifier
            ):
                handler = getattr(self, "_activate_current_side", None)
                if callable(handler):
                    handler()
                    return True
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_PageDown, Qt.Key.Key_PageUp):
                count = self.list.count()
                if count:
                    row = self.list.currentRow()
                    step = -1 if key in (Qt.Key.Key_Up, Qt.Key.Key_PageUp) else 1
                    amplitude = 5 if key in (Qt.Key.Key_PageDown, Qt.Key.Key_PageUp) else 1
                    row = max(0, min(count - 1, row + step * amplitude))
                    while 0 <= row < count and not (self.list.item(row).flags() & Qt.ItemFlag.ItemIsSelectable):
                        row = max(0, min(count - 1, row + step))
                        if row in (0, count - 1):
                            break
                    self.list.setCurrentRow(row)
                return True
        return super().eventFilter(obj, event)

    def _add_row(
        self,
        label: str,
        detail: str = "",
        icon_name: str = "",
        file_path: str = "",
        data=None,
        shortcut: str = "",
    ) -> QListWidgetItem:
        item = QListWidgetItem()
        item.setToolTip(label)
        if data is not None:
            item.setData(Qt.ItemDataRole.UserRole, data)
        row = _PaletteRow(label, detail, icon_name=icon_name, file_path=file_path, shortcut=shortcut)
        item.setSizeHint(QSize(0, 28))
        self.list.addItem(item)
        self.list.setItemWidget(item, row)
        query = self.input.text().strip().lstrip(">@:")
        if query:
            row.label.set_match(query)
        return item

    def _add_header(self, text: str) -> None:
        item = QListWidgetItem(text)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        item.setSizeHint(QSize(0, 22))
        self.list.addItem(item)

    def _select_first_selectable(self) -> None:
        for row in range(self.list.count()):
            if self.list.item(row).flags() & Qt.ItemFlag.ItemIsSelectable:
                self.list.setCurrentRow(row)
                return


class CommandPalette(_FloatingPalette):
    """Modal fuzzy command palette (VS Code Ctrl+Shift+P)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, "commandPalette", "Command Palette")
        self._commands: list[tuple[str, str, callable, str]] = []  # (id, label, callback, icon)
        self.input.setPlaceholderText("Type a command or search\u2026")
        self.prefix.setText(">")
        self._recent_override: list[str] | None = None
        self._build_ui_done = True

    def set_recent_labels(self, labels: list[str]) -> None:
        """Seed the recently-used list (passed from persisted settings)."""
        self._recent_override = [str(label) for label in labels if str(label)][:8]

    def recent_labels(self) -> list[str]:
        return list(self._recent_list())

    def _recent_list(self) -> list[str]:
        return _RECENT_COMMAND_LABELS if self._recent_override is None else self._recent_override

    def add_command(self, id: str, label: str, callback, icon: str = "", shortcut: str = "") -> None:
        self._commands.append((id, label, callback, icon))
        if shortcut:
            self._command_shortcuts[id] = shortcut

    def set_symbol_provider(self, provider) -> None:
        """Register a callable (query) -> [(label, detail, callback)] for @ mode."""
        self._symbol_provider = provider

    _command_shortcuts: dict[str, str] = {}

    def _filter(self) -> None:
        raw = self.input.text().strip()
        if raw.startswith("@") and callable(getattr(self, "_symbol_provider", None)):
            self.prefix.setText("@")
            self.input.setPlaceholderText("Go to symbol in editor")
            self.list.clear()
            query = raw[1:].strip()
            try:
                symbols = self._symbol_provider(query) or []
            except Exception:
                symbols = []
            for label, detail, callback in symbols[:50]:
                self._add_row(label, detail, icon_name="code", data=("symbol", callback, label))
            if not self.list.count():
                self._add_header("No symbols found")
            self._select_first_selectable()
            return
        self.prefix.setText(">")
        self.input.setPlaceholderText("Type a command or search…")
        query = raw.lstrip(">").strip()
        self.list.clear()
        recent = [label for label in self._recent_list()]
        ordered = sorted(
            self._commands,
            key=lambda c: (recent.index(c[1]) if query == "" and c[1] in recent else len(recent), c[1].lower()),
        )
        if query == "":
            recent_labels = {c[1] for c in self._commands}
            shown_recent_labels = [label for label in recent if label in recent_labels]
            if shown_recent_labels:
                self._add_header("recently used")
                shown_recent = 0
                for _id, label, callback, icon in ordered:
                    if label in shown_recent_labels and shown_recent < 5:
                        self._add_row(
                            label,
                            "command",
                            icon_name=icon,
                            data=(_id, callback, label),
                            shortcut=self._command_shortcuts.get(_id, ""),
                        )
                        shown_recent += 1
                self._add_header("all commands")
                listed = 0
                for _id, label, callback, icon in self._commands:
                    if label in shown_recent_labels:
                        continue
                    if listed >= 60:
                        break
                    listed += 1
                    self._add_row(
                        label,
                        "command",
                        icon_name=icon,
                        data=(_id, callback, label),
                        shortcut=self._command_shortcuts.get(_id, ""),
                    )
            else:
                for _id, label, callback, icon in sorted(
                    self._commands, key=lambda c: c[1].lower()
                )[:60]:
                    self._add_row(
                        label,
                        "command",
                        icon_name=icon,
                        data=(_id, callback, label),
                        shortcut=self._command_shortcuts.get(_id, ""),
                    )
        else:
            scored = []
            for _id, label, callback, icon in self._commands:
                score = _fuzzy_score(query, label)
                if score:
                    scored.append((score, label, _id, callback, icon))
            scored.sort(key=lambda row: (-row[0], row[1].lower()))
            for _score, label, _id, callback, icon in scored[:40]:
                detail = label.split(":", 1)[0].strip() if ":" in label else "command"
                self._add_row(
                    label,
                    detail,
                    icon_name=icon,
                    data=(_id, callback, label),
                    shortcut=self._command_shortcuts.get(_id, ""),
                )
        self._select_first_selectable()

    def _activate_current(self) -> None:
        self._on_item_activated(self.list.currentItem())

    def _on_item_activated(self, item: QListWidgetItem | None) -> None:
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsSelectable):
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple) or len(data) < 3:
            return
        _id, callback, label = data[0], data[1], data[2]
        if data[0] != "symbol":
            try:
                recents = self._recent_list()
                if label in recents:
                    recents.remove(label)
                recents.insert(0, label)
                del recents[8:]
            except Exception:
                pass
        self.accept()
        if callback:
            callback()


class QuickOpenDialog(_FloatingPalette):
    """Quick-open a file by fuzzy name (VS Code Ctrl+P)."""

    file_selected = None  # type: ignore — set by caller via constructor callback
    file_selected_at = None  # optional (path, line) callback for file.py:42 queries
    file_side_selected = None  # optional (path, line) callback for Ctrl+Enter
    line_selected = None  # optional (line, column) callback for bare :42 queries
    active_file_provider = None  # optional label for the active editor

    def __init__(
        self,
        root: str,
        parent: QWidget | None = None,
        recent_files: list[str] | None = None,
        symbol_provider=None,
        workspace_symbol_provider=None,
        command_provider=None,
        active_file_provider=None,
    ) -> None:
        super().__init__(parent, "quickOpenDialog", "Quick Open")
        self.active_file_provider = active_file_provider
        self._root = root
        self._files: list[str] = []
        self._recent_files = [
            path for path in (recent_files or []) if path and Path(path).is_file()
        ]
        self._symbol_provider = symbol_provider
        self._workspace_symbol_provider = workspace_symbol_provider
        self._command_provider = command_provider
        self.input.setPlaceholderText("Search files by name")
        self.prefix.setText("\u2315")
        self.hint.setText(
            "\u2191\u2193 Navigate   \u21b5 Open   Ctrl+\u21b5 Open to the Side   Esc Close"
        )
        self._index_files()

    def _index_files(self) -> None:
        skip = {".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build"}
        self._files = []
        self._file_entries: list[tuple[str, str, str]] = []
        if not self._root or not Path(self._root).is_dir():
            return
        for dirpath, dirs, files in os.walk(self._root):
            dirs[:] = [d for d in dirs if d not in skip]
            for f in files:
                full = str(Path(dirpath) / f)
                self._files.append(full)
                self._file_entries.append((os.path.relpath(full, self._root), f, full))

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.input.setFocus()
        self.list.setCurrentRow(0)

    def _filter(self) -> None:
        raw = self.input.text().strip()
        if raw.startswith(":") and callable(getattr(self, "line_selected", None)):
            parts = raw[1:].split(":")
            if parts and parts[0].isdigit() and (len(parts) == 1 or parts[1].isdigit()):
                line = int(parts[0])
                column = int(parts[1]) if len(parts) > 1 and parts[1] else 1
                self.prefix.setText(":")
                self.input.setPlaceholderText("Go to line")
                self.list.clear()
                active = ""
                if callable(getattr(self, "active_file_provider", None)):
                    try:
                        active = str(self.active_file_provider() or "")
                    except Exception:
                        active = ""
                detail = active or "active editor"
                item = QListWidgetItem()
                item.setToolTip(f":{line}:{column}")
                item.setData(
                    Qt.ItemDataRole.UserRole,
                    ("symbol", lambda: self.line_selected(line, column)),
                )
                row = _PaletteRow(f"Go to Line {line}", detail, icon_name="search")
                item.setSizeHint(QSize(0, 28))
                self.list.addItem(item)
                self.list.setItemWidget(item, row)
                self._select_first_selectable()
                return
        if raw.startswith(">") and callable(getattr(self, "_command_provider", None)):
            self.prefix.setText(">")
            self.input.setPlaceholderText("Type a command")
            self.list.clear()
            try:
                commands = self._command_provider(raw[1:].strip()) or []
            except Exception:
                commands = []
            for label, detail, callback in commands[:80]:
                item = QListWidgetItem()
                item.setToolTip(str(label))
                item.setData(Qt.ItemDataRole.UserRole, ("symbol", callback))
                row = _PaletteRow(str(label), str(detail), icon_name="code")
                item.setSizeHint(QSize(0, 28))
                self.list.addItem(item)
                self.list.setItemWidget(item, row)
            if not self.list.count():
                self._add_header("No matching commands")
            self._select_first_selectable()
            return
        if raw.startswith("#") and callable(
            getattr(self, "_workspace_symbol_provider", None)
        ):
            self.prefix.setText("#")
            self.input.setPlaceholderText("Go to symbol in workspace")
            self.list.clear()
            try:
                symbols = self._workspace_symbol_provider(raw[1:].strip()) or []
            except Exception:
                symbols = []
            for label, detail, callback in symbols[:80]:
                item = QListWidgetItem()
                item.setToolTip(str(label))
                item.setData(Qt.ItemDataRole.UserRole, ("symbol", callback))
                row = _PaletteRow(str(label), str(detail), icon_name="code")
                item.setSizeHint(QSize(0, 28))
                self.list.addItem(item)
                self.list.setItemWidget(item, row)
            if not self.list.count():
                self._add_header("No symbols found")
            self._select_first_selectable()
            return
        if raw.startswith("@") and callable(getattr(self, "_symbol_provider", None)):
            self.prefix.setText("@")
            self.input.setPlaceholderText("Go to symbol in editor")
            self.list.clear()
            try:
                symbols = self._symbol_provider(raw[1:].strip()) or []
            except Exception:
                symbols = []
            for label, detail, callback in symbols[:80]:
                item = QListWidgetItem()
                item.setToolTip(str(label))
                item.setData(Qt.ItemDataRole.UserRole, ("symbol", callback))
                row = _PaletteRow(str(label), str(detail), icon_name="code")
                item.setSizeHint(QSize(0, 28))
                self.list.addItem(item)
                self.list.setItemWidget(item, row)
            if not self.list.count():
                self._add_header("No symbols found")
            self._select_first_selectable()
            return
        self.prefix.setText("\u2315")
        self.input.setPlaceholderText("Search files by name")
        query = raw
        line = 0
        if ":" in raw:
            head, _, tail = raw.rpartition(":")
            if head and tail.isdigit():
                query = head.strip()
                line = int(tail)
        self.list.clear()
        if query == "":
            if self._recent_files:
                self._add_header("recently opened")
                for path in self._recent_files[:5]:
                    if Path(path).is_file():
                        rel = os.path.relpath(path, self._root)
                        self._add_file_row(rel, path, line)
                self._add_header("files")
            listed = 0
            for rel, _name, path in sorted(self._file_entries):
                if path in self._recent_files:
                    continue
                if listed >= 80:
                    break
                listed += 1
                self._add_file_row(rel, path, line)
        else:
            scored = []
            for rel, name, path in self._file_entries:
                path_score = _fuzzy_score(query, rel)
                name_score = _fuzzy_score(query, name)
                score = max(path_score, name_score + 20 if name_score else 0)
                if score:
                    scored.append((score, rel, path))
            scored.sort(key=lambda row: (-row[0], row[1].lower()))
            for _score, rel, path in scored[:40]:
                self._add_file_row(rel, path, line)
        self._select_first_selectable()

    def _add_file_row(self, rel: str, path: str, line: int = 0) -> None:
        name = os.path.basename(rel)
        directory = os.path.dirname(rel)
        if line > 0:
            directory = f"{directory}  :{line}" if directory else f":{line}"
        item = QListWidgetItem()
        item.setToolTip(f"{path}:{line}" if line > 0 else path)
        item.setData(Qt.ItemDataRole.UserRole, (path, line) if line > 0 else path)
        row = _PaletteRow(name, directory, file_path=path)
        item.setSizeHint(QSize(0, 28))
        self.list.addItem(item)
        self.list.setItemWidget(item, row)

    def _activate_current(self) -> None:
        self._on_item_activated(self.list.currentItem())

    def _activate_current_side(self) -> None:
        """Ctrl+Enter: open the highlighted file in a split group."""
        item = self.list.currentItem()
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsSelectable):
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) == 2 and data[0] == "symbol":
            self._on_item_activated(item)
            return
        line = 0
        if isinstance(data, tuple) and len(data) == 2:
            path, line = data
        else:
            path = data
        if not isinstance(path, str) or not path:
            return
        self.accept()
        if callable(self.file_side_selected):
            self.file_side_selected(path, int(line or 0))
        elif callable(self.file_selected_at):
            self.file_selected_at(path, int(line or 0))
        elif callable(self.file_selected):
            self.file_selected(path)

    def _on_item_activated(self, item: QListWidgetItem | None) -> None:
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsSelectable):
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, tuple) and len(data) == 2 and data[0] == "symbol":
            callback = data[1]
            self.accept()
            if callable(callback):
                callback()
            return
        line = 0
        if isinstance(data, tuple) and len(data) == 2:
            path, line = data
        else:
            path = data
        if not isinstance(path, str) or not path:
            return
        self.accept()
        if line and callable(self.file_selected_at):
            self.file_selected_at(path, int(line))
        elif self.file_selected:
            self.file_selected(path)
