"""Visual theme swatches for Settings → General.

Each swatch is a miniature of the theme: its ground colour, side bar strip,
text lines, an accent dot and the theme's aurora ribbon. Clicking a swatch
emits the theme key; the hidden combo box in Settings stays the data source.
"""
from __future__ import annotations

from aura.ui.motion import motion_allowed
from aura.ui.qt import (
    QColor,
    QEasingCurve,
    QFont,
    QGridLayout,
    QHBoxLayout,
    QLayout,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRadialGradient,
    QRectF,
    QSize,
    Qt,
    QVariantAnimation,
    QWidget,
    Signal,
)
from aura.ui.theme.palettes import ACCENT_PRESETS, DARK, LIGHT, PALETTES
from aura.ui.widgets.art_assets import room_art_for

_SWATCHES: tuple[tuple[str, str], ...] = (
    ("dark", "Dark"),
    ("light", "Light"),
    ("cursor", "Cursor"),
    ("cyber", "Cyber"),
    ("aurora", "Aurora"),
    ("kali", "KALI"),
    ("nord", "Nord"),
    ("solar", "Solar"),
    ("sakura", "Sakura"),
    ("obsidian", "Obsidian"),
    ("system", "System"),
)
_DEFAULT_AURORA = ("#4d6bff", "#8b5cf6", "#22d3ee")


def _tokens_for(key: str) -> dict:
    if key == "system":
        return DARK
    return PALETTES.get(key, DARK)


class ThemeSwatch(QWidget):
    """One clickable theme preview tile."""

    picked = Signal(str)
    navigate = Signal(int)
    hovered = Signal(str)

    def __init__(self, key: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = key
        self._label = label
        self._tokens: dict = _tokens_for(key)
        self._selected = False
        self._hover = 0.0
        self._columns = 1
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self.setFixedSize(86, 66)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{label} theme")
        self.setToolTip(f"Use the {label} theme")

    def key(self) -> str:
        return self._key

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if selected != self._selected:
            self._selected = selected
            self.update()

    def is_selected(self) -> bool:
        return self._selected

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        if not motion_allowed():
            self._hover = float(target)
            self.update()
            return
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        self.hovered.emit(self._key)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        self.hovered.emit("")
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.hovered.emit(self._key)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        self.hovered.emit("")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.picked.emit(self._key)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def set_columns(self, columns: int) -> None:
        """Grid width, so Up/Down move by one row."""
        self._columns = max(1, int(columns))

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.picked.emit(self._key)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.navigate.emit(-1 if event.key() == Qt.Key.Key_Left else 1)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = self._columns if event.key() == Qt.Key.Key_Down else -self._columns
            self.navigate.emit(step)
            event.accept()
            return
        super().keyPressEvent(event)

    def _draw_preview(self, painter: QPainter, inner: QRectF, tokens: dict, theme_key: str = "") -> None:
        bg = QColor(str(tokens.get("bg") or "#121316"))
        sidebar = QColor(str(tokens.get("sidebar") or "#15161a"))
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        text = QColor(str(tokens.get("text") or "#e8e9ee"))
        aurora = tokens.get("aurora") or _DEFAULT_AURORA
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(inner, 5.0, 5.0)

        # Generated room thumbnail: each theme previews its own 3D plate.
        plate = room_art_for(theme_key or self._key)
        if not plate.isNull():
            painter.save()
            clip = QPainterPath()
            clip.addRoundedRect(inner, 5.0, 5.0)
            painter.setClipPath(clip)
            plate_ratio = plate.width() / max(1.0, plate.height())
            inner_ratio = inner.width() / max(1.0, inner.height())
            if plate_ratio > inner_ratio:
                draw_h = inner.height()
                draw_w = draw_h * plate_ratio
            else:
                draw_w = inner.width()
                draw_h = draw_w / plate_ratio
            target = QRectF(
                inner.center().x() - draw_w / 2.0,
                inner.center().y() - draw_h / 2.0,
                draw_w,
                draw_h,
            )
            painter.setOpacity(0.68)
            painter.drawPixmap(target, plate, QRectF(plate.rect()))
            painter.restore()
        strip_w = inner.width() * 0.26
        painter.setBrush(sidebar)
        painter.drawRoundedRect(QRectF(inner.left() + 1.0, inner.top() + 1.0, strip_w, inner.height() - 2.0), 3.0, 3.0)
        painter.setBrush(accent)
        painter.drawEllipse(QPointF(inner.left() + 1.0 + strip_w / 2.0, inner.top() + inner.height() * 0.3), 2.6, 2.6)
        line_left = inner.left() + strip_w + 5.0
        line_width = inner.width() - strip_w - 10.0
        bright = QColor(text)
        bright.setAlphaF(0.78)
        painter.setBrush(bright)
        painter.drawRoundedRect(QRectF(line_left, inner.top() + 5.0, line_width * 0.72, 3.0), 1.5, 1.5)
        dim = QColor(text)
        dim.setAlphaF(0.34)
        painter.setBrush(dim)
        painter.drawRoundedRect(QRectF(line_left, inner.top() + 11.0, line_width * 0.48, 3.0), 1.5, 1.5)
        ribbon = QLinearGradient(line_left, 0.0, line_left + line_width, 0.0)
        ribbon.setColorAt(0.0, QColor(str(aurora[0])))
        ribbon.setColorAt(0.5, QColor(str(aurora[1])))
        ribbon.setColorAt(1.0, QColor(str(aurora[2])))
        painter.setBrush(ribbon)
        painter.drawRoundedRect(QRectF(line_left, inner.bottom() - 7.0, line_width, 3.0), 1.5, 1.5)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = self._tokens
        hover = max(0.0, min(1.0, self._hover))
        if self.hasFocus():
            hover = max(hover, 0.7)
        lift = 0.0 if self._selected else 1.6 * hover
        painter.translate(0.0, -lift)
        rect = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        radius = 11.0
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(str(tokens.get("bg") or "#121316")))
        painter.drawRoundedRect(rect, radius, radius)

        inner = rect.adjusted(7.0, 7.0, -7.0, -21.0)
        if self._key == "system":
            painter.save()
            painter.setClipRect(QRectF(inner.left(), inner.top(), inner.width() * 0.5, inner.height()))
            self._draw_preview(painter, inner, LIGHT, "light")
            painter.restore()
            painter.save()
            painter.setClipRect(
                QRectF(inner.left() + inner.width() * 0.5, inner.top(), inner.width() * 0.5, inner.height())
            )
            self._draw_preview(painter, inner, DARK, "dark")
            painter.restore()
        else:
            self._draw_preview(painter, inner, tokens, self._key)

        muted = QColor(str(tokens.get("text_muted") or "#989aa3"))
        label_color = QColor(str(tokens.get("text") or "#e8e9ee")) if self._selected else muted
        font = QFont("Plus Jakarta Sans")
        font.setPixelSize(11)
        font.setWeight(QFont.Weight.DemiBold if self._selected else QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(label_color)
        painter.drawText(
            QRectF(rect.left(), rect.bottom() - 17.0, rect.width(), 15.0),
            int(Qt.AlignmentFlag.AlignCenter),
            self._label,
        )

        if self._selected:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(accent, 2.0))
            painter.drawRoundedRect(rect, radius, radius)
            glow = QColor(accent)
            glow.setAlphaF(0.35)
            painter.setPen(QPen(glow, 1.0))
            painter.drawRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), radius + 1.0, radius + 1.0)
        else:
            if hover > 0.01:
                halo = QColor(accent)
                halo.setAlphaF(0.26 * hover)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(halo, 1.3))
                painter.drawRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), radius + 1.0, radius + 1.0)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, int(26 + 44 * hover)), 1.0 + 0.4 * hover))
            painter.drawRoundedRect(rect, radius, radius)
        painter.end()


class AccentSwatch(QWidget):
    """Colour chip for one accent preset (``default`` follows the theme)."""

    picked = Signal(str)
    navigate = Signal(int)
    hovered = Signal(str)

    def __init__(self, key: str, hex_value: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._key = key
        self._hex = hex_value
        self._label = label
        self._selected = False
        self._hover = 0.0
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self.setFixedSize(32, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"{label} accent colour")
        self.setToolTip(f"{label} accent" if hex_value else "Default accent (follows the theme)")

    def key(self) -> str:
        return self._key

    def is_selected(self) -> bool:
        return self._selected

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if selected != self._selected:
            self._selected = selected
            self.update()

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        if not motion_allowed():
            self._hover = float(target)
            self.update()
            return
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(1.0)
        self.hovered.emit(self._key)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._animate_hover(0.0)
        self.hovered.emit("")
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.hovered.emit(self._key)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        self.hovered.emit("")

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.picked.emit(self._key)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.picked.emit(self._key)
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            self.navigate.emit(-1 if event.key() == Qt.Key.Key_Left else 1)
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hover = max(0.0, min(1.0, self._hover))
        if self.hasFocus():
            hover = max(hover, 0.7)
        lift = 0.0 if self._selected else 1.2 * hover
        painter.translate(0.0, -lift)
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        radius = min(self.width(), self.height()) / 2.0 - 5.0 + 0.5 * hover
        if self._hex:
            base = QColor(self._hex)
            grad = QRadialGradient(QPointF(center.x() - radius * 0.35, center.y() - radius * 0.4), radius * 1.9)
            grad.setColorAt(0.0, base.lighter(135))
            grad.setColorAt(1.0, base.darker(120))
            painter.setBrush(grad)
        else:
            grad = QLinearGradient(center.x() - radius, center.y() - radius, center.x() + radius, center.y() + radius)
            grad.setColorAt(0.0, QColor(_DEFAULT_AURORA[0]))
            grad.setColorAt(0.5, QColor(_DEFAULT_AURORA[1]))
            grad.setColorAt(1.0, QColor(_DEFAULT_AURORA[2]))
            painter.setBrush(grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(center, radius, radius)

        rim = QColor(255, 255, 255, 90)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(rim, 1.0))
        painter.drawEllipse(center, radius, radius)

        if self._selected or hover > 0.01:
            ring = QColor(self._hex or _DEFAULT_AURORA[0])
            ring.setAlphaF(0.95 if self._selected else 0.55 * hover)
            painter.setPen(QPen(ring, 2.0 if self._selected else 1.4))
            painter.drawEllipse(center, radius + 3.0, radius + 3.0)
        painter.end()


class AccentPicker(QWidget):
    """Row of accent colour chips behaving like a single-select control."""

    currentChanged = Signal(str)
    hovered = Signal(str)

    def __init__(self, current: str = "default", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("accentPicker")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._current = "default"
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self._swatches: dict[str, AccentSwatch] = {}
        for key, (hex_value, label) in ACCENT_PRESETS.items():
            swatch = AccentSwatch(key, hex_value, label, self)
            swatch.picked.connect(self._on_picked)
            swatch.navigate.connect(self._on_navigate)
            swatch.hovered.connect(self.hovered.emit)
            row.addWidget(swatch)
            self._swatches[key] = swatch
        row.addStretch(1)
        self.set_current(current)

    def _on_picked(self, key: str) -> None:
        if key == self._current:
            return
        self.set_current(key)
        self.currentChanged.emit(key)

    def _on_navigate(self, step: int) -> None:
        keys = list(self._swatches)
        index = keys.index(self._current) if self._current in keys else 0
        target = keys[max(0, min(len(keys) - 1, index + int(step)))]
        if target == self._current:
            return
        self.set_current(target)
        self.currentChanged.emit(target)
        swatch = self._swatches.get(target)
        if swatch is not None:
            swatch.setFocus()

    def set_current(self, key: str) -> None:
        key = str(key or "default")
        matched = key
        if matched not in self._swatches:
            for name, (hex_value, _label) in ACCENT_PRESETS.items():
                if hex_value and hex_value.lower() == matched.lower():
                    matched = name
                    break
        if matched not in self._swatches:
            matched = "default"
        self._current = matched
        for name, swatch in self._swatches.items():
            swatch.set_selected(name == matched)

    def current(self) -> str:
        return self._current

    def hex_for(self, key: str) -> str:
        preset = ACCENT_PRESETS.get(str(key))
        return preset[0] if preset else ""

    def swatch(self, key: str) -> AccentSwatch | None:
        return self._swatches.get(key)


class ThemePicker(QWidget):
    """Row of theme swatches that behaves like a single-select control."""

    currentChanged = Signal(str)
    hovered = Signal(str)

    def __init__(self, current: str = "dark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("themePicker")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._current = "dark"
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(8)
        self._grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self._we = 86
        self._columns = len(_SWATCHES)
        self._width_columns = self._columns
        self._swatches: dict[str, ThemeSwatch] = {}
        for key, label in _SWATCHES:
            swatch = ThemeSwatch(key, label, self)
            swatch.picked.connect(self._on_picked)
            swatch.navigate.connect(self._on_navigate)
            swatch.hovered.connect(self.hovered.emit)
            self._swatches[key] = swatch
        self._relayout(self._columns)
        self.set_current(current)

    def _relayout(self, columns: int) -> None:
        total = len(self._swatches)
        width_columns = max(1, min(total, int(columns)))
        rows = -(-total // width_columns)
        # Never leave a lone swatch on the last row: once the grid has to wrap,
        # spread the tiles evenly over the same number of rows instead.
        if rows > 1:
            width_columns = min(width_columns, -(-total // rows))
        columns = width_columns
        self._columns = columns
        self._width_columns = max(1, min(total, int(columns)))
        for swatch in self._swatches.values():
            swatch.set_columns(columns)
            self._grid.removeWidget(swatch)
        for index, swatch in enumerate(self._swatches.values()):
            self._grid.addWidget(swatch, index // columns, index % columns)
        self.updateGeometry()

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        # Allow the form layout to shrink the picker so it can reflow columns.
        return QSize(self._we, self._we)

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        columns = (self.width() + 8) // (self._we + 8)
        columns = max(1, min(len(self._swatches), columns))
        if columns != getattr(self, "_width_columns", self._columns):
            self._relayout(columns)

    def _on_picked(self, key: str) -> None:
        if key == self._current:
            return
        self.set_current(key)
        self.currentChanged.emit(key)

    def _on_navigate(self, step: int) -> None:
        keys = list(self._swatches)
        index = keys.index(self._current) if self._current in keys else 0
        target = keys[max(0, min(len(keys) - 1, index + int(step)))]
        if target == self._current:
            return
        self.set_current(target)
        self.currentChanged.emit(target)
        swatch = self._swatches.get(target)
        if swatch is not None:
            swatch.setFocus()

    def set_current(self, key: str) -> None:
        key = str(key or "dark")
        if key not in self._swatches:
            key = "dark"
        self._current = key
        for name, swatch in self._swatches.items():
            swatch.set_selected(name == key)

    def current(self) -> str:
        return self._current

    def swatch(self, key: str) -> ThemeSwatch | None:
        return self._swatches.get(key)
