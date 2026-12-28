"""Session sidebar for the agent workspace.

A grouped, searchable list of local agent sessions with pinned items, relative
timestamps, hover actions and keyboard shortcuts.
"""
from __future__ import annotations

import json
import random
import time
from datetime import date, datetime

from aura.storage.db import SessionRecord
from aura.ui.qt import (
    QApplication,
    QBrush,
    QCheckBox,
    QColor,
    QEasingCurve,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QKeySequence,
    QLabel,
    QLinearGradient,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPainter,
    QPainterPath,
    QPen,
    QPoint,
    QPointF,
    QPolygonF,
    QPushButton,
    QRectF,
    QScrollArea,
    QShortcut,
    QtCore,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.theme.tokens import muted_color as _muted_color
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.sidebar_3d import (
    is_light_tokens,
    mix,
    paint_accent_bar,
    qcolor,
    rounded_path,
    with_alpha,
)


def _relative_time(timestamp: float) -> str:
    if timestamp <= 0:
        return ""
    diff = time.time() - timestamp
    if diff < 60:
        return "just now"
    minutes = int(diff // 60)
    if minutes < 60:
        return f"{minutes} min ago"
    hours = int(minutes // 60)
    if hours < 24:
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = int(hours // 24)
    if days < 30:
        return f"{days} day{'s' if days != 1 else ''} ago"
    months = int(days // 30)
    return f"{months} month{'s' if months != 1 else ''} ago"


def _day_bucket(timestamp: float) -> str:
    day = datetime.fromtimestamp(timestamp).date()
    delta = (date.today() - day).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    if delta <= 7:
        return "Previous 7 days"
    return "Earlier"


_BUCKET_ORDER = ("Today", "Yesterday", "Previous 7 days", "Earlier")


class SessionRow(QWidget):
    """One session entry in the sidebar."""

    selected = Signal(str)
    menu_requested = Signal(object)
    selection_toggled = Signal(str, bool)
    select_all_requested = Signal()
    range_select_requested = Signal(str)
    navigate_requested = Signal(str, int)
    extend_navigate_requested = Signal(str, int)

    def __init__(
        self,
        record: SessionRecord,
        active_id: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.record = record
        self.setObjectName("sessionRow")
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.setProperty("active", "true" if record.id == active_id else "false")
        self._active = record.id == active_id
        self._selectable = False
        self._checked = False
        self._hover = 0.0
        self._sheen: float | None = None
        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)
        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(420)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 4, 2)
        layout.setSpacing(3)

        self.accent = QFrame()
        self.accent.setObjectName("sessionAccent")
        self.accent.setFixedWidth(2)
        layout.addWidget(self.accent)

        self.check = QCheckBox()
        self.check.setObjectName("sessionSelectCheck")
        self.check.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.check.setToolTip("Select chat")
        self.check.setVisible(False)
        self.check.toggled.connect(self._on_check_toggled)
        layout.addWidget(self.check)

        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(1)

        title_text = record.title or "Untitled session"
        title = QLabel(title_text)
        title.setObjectName("sessionTitle")
        title.setWordWrap(False)
        title.setMaximumHeight(20)
        title.setToolTip(title_text)
        content.addWidget(title)

        meta = f"{record.mode or 'agent'} · {len(record.messages or [])} msg"
        if len(record.messages or []) != 1:
            meta += "s"
        meta += f" · {_relative_time(record.updated_at)}"
        if record.archived:
            meta += " · archived"
        detail = QLabel(meta)
        detail.setObjectName("sessionMeta")
        detail.setWordWrap(False)
        content.addWidget(detail)
        self.setAccessibleName(f"Session: {title_text}")
        self.setAccessibleDescription(meta)
        self.check.setAccessibleName(f"Select {title_text}")

        layout.addLayout(content, 1)

        self.pin_button = QToolButton()
        self.pin_button.setObjectName("sessionAction")
        self.pin_button.setText("Pin" if not record.pinned else "Pinned")
        self.pin_button.setToolTip("Pin session" if not record.pinned else "Unpin session")
        self.pin_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.pin_button.setVisible(False)
        self.pin_button.clicked.connect(lambda: self.menu_requested.emit(("toggle_pin", self.record.id)))

        self.more_button = QToolButton()
        self.more_button.setObjectName("sessionAction")
        more_icon = ui_icon("more", _muted_color(), size=12)
        if not more_icon.isNull():
            self.more_button.setIcon(more_icon)
            self.more_button.setIconSize(QtCore.QSize(12, 12))
        self.more_button.setToolTip("Session actions")
        self.more_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.more_button.setVisible(False)
        self.more_button.clicked.connect(lambda: self.menu_requested.emit(("menu", self.record.id)))

        actions = QVBoxLayout()
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(0)
        actions.addWidget(self.pin_button, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        actions.addWidget(self.more_button, 0, QtCore.Qt.AlignmentFlag.AlignRight)
        layout.addLayout(actions)

        self._install_events()

    def _install_events(self) -> None:
        self.installEventFilter(self)

    def _on_check_toggled(self, checked: bool) -> None:
        self._checked = bool(checked)
        self.update()
        self.selection_toggled.emit(self.record.id, bool(checked))

    def set_selectable(self, selectable: bool) -> None:
        self._selectable = bool(selectable)
        self.check.setVisible(self._selectable)
        self.update()

    def set_checked(self, checked: bool) -> None:
        checked = bool(checked)
        if self.check.isChecked() == checked:
            self._checked = checked
            return
        self.check.blockSignals(True)
        self.check.setChecked(checked)
        self.check.blockSignals(False)
        self._checked = checked
        self.update()

    def is_checked(self) -> bool:
        return self._checked

    def _toggle_selected(self) -> None:
        self.check.setChecked(not self.check.isChecked())

    def _on_hover_value(self, value) -> None:
        self._hover = float(value)
        self.update()

    def _on_sheen_value(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def _clear_sheen(self) -> None:
        self._sheen = None
        self.update()

    def _animate_hover(self, target: float) -> None:
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _pulse_sheen(self) -> None:
        self._sheen = 0.0
        self._sheen_anim.stop()
        self._sheen_anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        tokens = active_tokens()
        light = is_light_tokens(tokens)
        accent = qcolor(tokens.get("accent"), "#6c94f5")
        surface = qcolor(tokens.get("surface"), "#191a1f")
        border = qcolor(tokens.get("border"), "#26272d")
        white = QColor(255, 255, 255)
        black = QColor(0, 0, 0)
        hover = max(0.0, min(1.0, float(self._hover)))

        body = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = 9.0
        path = rounded_path(body, radius)

        if self._active:
            for i in (3, 2, 1):
                painter.fillPath(
                    rounded_path(body.adjusted(-i * 0.7, -i * 0.5, i * 0.7, i * 0.8), radius + i * 0.5),
                    with_alpha(accent, 0.09 / i),
                )
            gradient = QLinearGradient(body.topLeft(), body.topRight())
            if light:
                gradient.setColorAt(0.0, mix(accent, white, 0.80))
                gradient.setColorAt(1.0, mix(accent, white, 0.90))
            else:
                gradient.setColorAt(0.0, mix(accent, surface, 0.64))
                gradient.setColorAt(1.0, mix(accent, surface, 0.86))
            painter.fillPath(path, QBrush(gradient))
            painter.setPen(QPen(with_alpha(accent, 0.52 if not light else 0.42), 1.0))
        else:
            fill_alpha = 0.50 + 0.26 * hover
            gradient = QLinearGradient(body.topLeft(), body.bottomLeft())
            if light:
                gradient.setColorAt(0.0, with_alpha(white, 0.70 + 0.22 * hover))
                gradient.setColorAt(1.0, with_alpha(mix(white, surface, 0.16), fill_alpha))
            else:
                gradient.setColorAt(0.0, with_alpha(mix(surface, white, 0.07 + 0.10 * hover), fill_alpha))
                gradient.setColorAt(1.0, with_alpha(mix(surface, black, 0.14 - 0.07 * hover), fill_alpha))
            painter.fillPath(path, QBrush(gradient))
            painter.setPen(QPen(with_alpha(border, (0.26 + 0.40 * hover) if not light else 0.42), 1.0))
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        painter.drawPath(rounded_path(body.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5))

        if not self._active and (self._sheen is not None or hover > 0.01):
            painter.save()
            painter.setClipPath(path)
            lip_h = max(5.0, body.height() * 0.45)
            lip = QRectF(body.left() + 1.0, body.top() + 1.0, body.width() - 2.0, lip_h)
            lip_grad = QLinearGradient(lip.topLeft(), lip.bottomLeft())
            lip_grad.setColorAt(0.0, QColor(255, 255, 255, int((34 if not light else 80) + 26 * hover)))
            lip_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            painter.fillPath(rounded_path(lip, max(1.0, radius - 1.0)), QBrush(lip_grad))
            if self._sheen is not None:
                x = body.left() - body.width() + self._sheen * body.width() * 2.0
                band = QLinearGradient(QPointF(x, 0.0), QPointF(x + body.width() * 0.5, 0.0))
                band.setColorAt(0.0, QColor(255, 255, 255, 0))
                band.setColorAt(0.5, QColor(255, 255, 255, 30 if not light else 54))
                band.setColorAt(1.0, QColor(255, 255, 255, 0))
                band_path = QPainterPath()
                band_path.addPolygon(
                    QPolygonF(
                        [
                            QPointF(x, body.bottom()),
                            QPointF(x + body.width() * 0.24, body.bottom()),
                            QPointF(x + body.width() * 0.5 + body.height() * 0.3, body.top()),
                            QPointF(x + body.width() * 0.26, body.top()),
                        ]
                    )
                )
                painter.fillPath(band_path, QBrush(band))
            painter.restore()

        if self._selectable and self._checked:
            painter.fillPath(path, with_alpha(accent, 0.16 if light else 0.22))
            painter.setPen(QPen(with_alpha(accent, 0.75), 1.2))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded_path(body.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5))
        if self._active:
            paint_accent_bar(painter, body, accent, height_ratio=0.52)
        if self.hasFocus():
            painter.setPen(QPen(with_alpha(accent, 0.85), 1.0))
            painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
            painter.drawPath(rounded_path(body.adjusted(1.0, 1.0, -1.0, -1.0), radius - 1.0))

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if (
            event.key() == QtCore.Qt.Key.Key_A
            and event.modifiers() == QtCore.Qt.KeyboardModifier.ControlModifier
            and self._selectable
        ):
            self.select_all_requested.emit()
            event.accept()
            return
        if event.key() in (QtCore.Qt.Key.Key_Up, QtCore.Qt.Key.Key_Down):
            step = -1 if event.key() == QtCore.Qt.Key.Key_Up else 1
            shift = bool(event.modifiers() & QtCore.Qt.KeyboardModifier.ShiftModifier)
            if shift and self._selectable:
                self.extend_navigate_requested.emit(self.record.id, step)
            else:
                self.navigate_requested.emit(self.record.id, step)
            event.accept()
            return
        if event.key() in (QtCore.Qt.Key.Key_Home, QtCore.Qt.Key.Key_End):
            step = -9999 if event.key() == QtCore.Qt.Key.Key_Home else 9999
            self.navigate_requested.emit(self.record.id, step)
            event.accept()
            return
        if event.key() in (
            QtCore.Qt.Key.Key_Return,
            QtCore.Qt.Key.Key_Enter,
            QtCore.Qt.Key.Key_Space,
        ):
            if self._selectable:
                self._toggle_selected()
            else:
                self.selected.emit(self.record.id)
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QtCore.QEvent.Type.Enter:
            self.setProperty("hovered", "true")
            self._animate_hover(1.0)
            self._pulse_sheen()
            self._polish()
            self.pin_button.setVisible(True)
            self.more_button.setVisible(True)
        elif etype == QtCore.QEvent.Type.Leave:
            self.setProperty("hovered", "false")
            self._animate_hover(0.0)
            self._polish()
            self.pin_button.setVisible(False)
            self.more_button.setVisible(False)
        elif etype == QtCore.QEvent.Type.MouseButtonRelease:
            if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
                if self._selectable:
                    mods = getattr(event, "modifiers", lambda: QtCore.Qt.KeyboardModifier.NoModifier)()
                    if mods & QtCore.Qt.KeyboardModifier.ShiftModifier:
                        self.range_select_requested.emit(self.record.id)
                    else:
                        self._toggle_selected()
                else:
                    self.selected.emit(self.record.id)
        return super().eventFilter(obj, event)

    def _polish(self) -> None:
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def set_active(self, active_id: str) -> None:
        self._active = self.record.id == active_id
        self.setProperty("active", "true" if self._active else "false")
        self._polish()
        self.update()


class _GroupHeader(QWidget):
    """Clickable header row for a session date group."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sessionsGroupHeader")
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_Hover, True)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def _build_group_header(header: QWidget, title: str = "") -> tuple[QLabel, QLabel, QLabel]:
    row = QHBoxLayout(header)
    row.setContentsMargins(2, 2, 4, 2)
    row.setSpacing(4)
    chevron = QLabel("▾", header)
    chevron.setObjectName("sessionsGroupChevron")
    chevron.setFixedWidth(10)
    row.addWidget(chevron)
    label = QLabel(title, header)
    label.setObjectName("sessionsSectionLabel")
    row.addWidget(label)
    row.addStretch(1)
    count = QLabel("0", header)
    count.setObjectName("sessionsGroupCount")
    row.addWidget(count)
    return chevron, label, count


class SessionGroup(QWidget):
    """Collapsible date group with an eased height transition."""

    toggled = Signal(str, bool)
    selection_requested = Signal(str, bool)

    ANIMATION_MS = 190

    def __init__(self, name: str, collapsed: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.name = name
        self._collapsed = bool(collapsed)
        self._rows: list[SessionRow] = []
        self._syncing_selection = False
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(self.ANIMATION_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim_value)
        self._anim.finished.connect(self._on_anim_finished)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(2)

        self.header = _GroupHeader(self)
        self.header.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
        self.chevron, self.label, self.count_label = _build_group_header(self.header, name.upper())
        self.select_check = QCheckBox(self.header)
        self.select_check.setObjectName("sessionGroupCheck")
        self.select_check.setTristate(True)
        self.select_check.setToolTip(f"Select all chats in {name}")
        self.select_check.setAccessibleName(f"Select all chats in {name}")
        self.select_check.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.select_check.setVisible(False)
        self.select_check.clicked.connect(self._on_select_check_clicked)
        header_row = self.header.layout()
        if header_row is not None:
            header_row.insertWidget(header_row.count() - 1, self.select_check)
        self.header.clicked.connect(self.toggle)
        layout.addWidget(self.header)

        self.body = QWidget(self)
        self.body.setObjectName("sessionsGroupBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(4)
        layout.addWidget(self.body)

        if self._collapsed:
            self.body.setMaximumHeight(0)
            self.body.setVisible(False)
        self._refresh_header()

    def add_row(self, row: QWidget) -> None:
        self.body_layout.addWidget(row)
        if isinstance(row, SessionRow):
            self._rows.append(row)
        self.count_label.setText(str(self.body_layout.count()))

    def rows(self) -> list[SessionRow]:
        return list(self._rows)

    def _on_select_check_clicked(self, _checked: bool = False) -> None:
        if self._syncing_selection:
            return
        selected = sum(1 for row in self._rows if row.is_checked())
        self.selection_requested.emit(self.name, selected < len(self._rows))

    def set_selectable(self, selectable: bool) -> None:
        self.select_check.setVisible(bool(selectable))
        if not selectable:
            self.set_selection_state(0, len(self._rows))

    def set_selection_state(self, selected: int, total: int) -> None:
        self._syncing_selection = True
        if total and selected >= total:
            state = QtCore.Qt.CheckState.Checked
        elif selected > 0:
            state = QtCore.Qt.CheckState.PartiallyChecked
        else:
            state = QtCore.Qt.CheckState.Unchecked
        self.select_check.setCheckState(state)
        self._syncing_selection = False

    def _refresh_header(self) -> None:
        self.chevron.setText("▸" if self._collapsed else "▾")
        state = "Collapsed" if self._collapsed else "Expanded"
        self.header.setAccessibleName(f"{self.name} sessions")
        self.header.setAccessibleDescription(f"{state} — click to toggle")
        self.header.setToolTip(f"{'Show' if self._collapsed else 'Hide'} {self.name.lower()} chats")

    def is_collapsed(self) -> bool:
        return self._collapsed

    def toggle(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, *, animate: bool = True) -> None:
        collapsed = bool(collapsed)
        if collapsed == self._collapsed:
            return
        self._collapsed = collapsed
        self._refresh_header()
        self._anim.stop()
        target = 0 if collapsed else self.body.sizeHint().height()
        if not animate:
            self.body.setMaximumHeight(target)
            self.body.setVisible(not collapsed)
            self.toggled.emit(self.name, collapsed)
            return
        current = max(0, self.body.height()) if self.body.isVisible() else 0
        if not collapsed:
            self.body.setVisible(True)
            self.body.setMaximumHeight(0)
        self._anim.setStartValue(float(current))
        self._anim.setEndValue(float(target))
        self._anim.start()
        self.toggled.emit(self.name, collapsed)

    def _on_anim_value(self, value) -> None:
        self.body.setMaximumHeight(int(value))

    def _on_anim_finished(self) -> None:
        if self._collapsed:
            self.body.setMaximumHeight(0)
            self.body.setVisible(False)
        else:
            self.body.setMaximumHeight(16777215)


class _StickyGroupHeader(_GroupHeader):
    """Floating header pinned to the viewport top while its group is scrolled."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sessionsStickyHeader")
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.chevron, self.label, self.count_label = _build_group_header(self)
        self._group: SessionGroup | None = None

    def bind(self, group: SessionGroup) -> None:
        self._group = group
        self.label.setText(group.name.upper())
        self.count_label.setText(group.count_label.text())
        self.chevron.setText(group.chevron.text())


class SessionsMinimap(QWidget):
    """Slim overview rail for the session list: ticks, active chat, viewport thumb."""

    def __init__(self, sidebar: SessionsSidebar, scroll: QScrollArea, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._sidebar = sidebar
        self._scroll = scroll
        self._dragging = False
        self.setObjectName("sessionsMinimap")
        self.setFixedWidth(12)
        self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Session overview — click or drag to scroll")
        bar = self._bar()
        bar.valueChanged.connect(self.update)
        bar.rangeChanged.connect(self._on_range_changed)

    def _bar(self):
        return self._scroll.verticalScrollBar()

    def sync(self) -> None:
        self._on_range_changed()

    def _on_range_changed(self, *_args) -> None:
        try:
            from shiboken6 import isValid

            if not (isValid(self) and isValid(self._scroll) and isValid(self._sidebar)):
                return
            enabled = self._sidebar.is_minimap_enabled() if hasattr(self._sidebar, "is_minimap_enabled") else True
            self.setVisible(enabled and self._bar().maximum() > 0)
            self.update()
        except RuntimeError:
            return

    def _scroll_to_ratio(self, ratio: float) -> None:
        bar = self._bar()
        ratio = max(0.0, min(1.0, float(ratio)))
        bar.setValue(int(round(ratio * bar.maximum())))

    def _jump(self, y: float) -> None:
        self._scroll_to_ratio(y / max(1.0, float(self.height())))

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self._dragging = True
            self._jump(event.position().y())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._dragging:
            self._jump(event.position().y())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._dragging = False
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = active_tokens()
        accent = qcolor(tokens.get("accent"), "#6c94f5")
        muted = qcolor(tokens.get("text_faint"), "#82848e")
        track_color = with_alpha(qcolor(tokens.get("surface_alt"), "#1f2026"), 0.55)
        width = self.width()
        height = self.height()
        track = QRectF(width / 2.0 - 2.5, 3.0, 5.0, max(1.0, height - 6.0))
        painter.fillPath(rounded_path(track, 2.5), track_color)

        bar = self._bar()
        span = max(1, bar.maximum() + bar.pageStep())
        thumb_h = max(18.0, track.height() * (bar.pageStep() / span))
        travel = max(1, bar.maximum())
        thumb_top = track.top() + (track.height() - thumb_h) * (bar.value() / travel)
        thumb = QRectF(track.left() - 1.0, thumb_top, track.width() + 2.0, thumb_h)
        for i in range(3, 0, -1):
            painter.fillPath(
                rounded_path(thumb.adjusted(-i * 0.6, -i * 0.6, i * 0.6, i * 0.6), 3.0),
                with_alpha(accent, 0.10 / i),
            )
        thumb_grad = QLinearGradient(thumb.topLeft(), thumb.bottomLeft())
        thumb_grad.setColorAt(0.0, with_alpha(accent, 0.85))
        thumb_grad.setColorAt(1.0, with_alpha(accent, 0.45))
        painter.fillPath(rounded_path(thumb, 2.5), QBrush(thumb_grad))

        content = self._sidebar.scroll_content
        total = max(1, content.height())
        for group in self._sidebar._groups.values():
            group_top = group.mapTo(content, QPoint(0, 0)).y()
            y = track.top() + track.height() * (group_top / total)
            painter.fillRect(QRectF(width / 2.0 - 3.0, y, 6.0, 1.5), with_alpha(muted, 0.85))
            for row in group.body.findChildren(SessionRow):
                row_top = row.mapTo(content, QPoint(0, 0)).y()
                tick_y = track.top() + track.height() * (row_top / total)
                active = row._active
                painter.fillRect(
                    QRectF(width / 2.0 - 1.5, tick_y, 3.0, 1.6),
                    with_alpha(accent if active else muted, 0.9 if active else 0.35),
                )


class SessionsSidebar(QWidget):
    """Recent sessions grouped by activity, with search and management."""

    session_selected = Signal(str)
    new_session_requested = Signal()
    sessions_changed = Signal()
    state_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sessionsSidebar")
        self._minimap_enabled = True
        self._active_id = ""
        self._storage = None
        self._workspace_root = ""
        self._records: list = []
        self._rows: dict[str, SessionRow] = {}
        self._groups: dict[str, SessionGroup] = {}
        self._collapsed_groups: set[str] = set()
        self._selecting = False
        self._selected_ids: set[str] = set()
        self._selection_anchor = ""
        self._visible_records: list = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 7, 5)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(5)
        header_label = QLabel("Chats")
        header_label.setObjectName("sessionsHeader")
        header.addWidget(header_label)
        self.count_label = QLabel("0")
        self.count_label.setObjectName("sessionsCount")
        self.count_label.setToolTip("Saved chats for this workspace")
        header.addWidget(self.count_label)
        header.addStretch(1)
        self.select_button = QToolButton()
        self.select_button.setObjectName("sessionsFilterButton")
        self.select_button.setText("Select")
        self.select_button.setCheckable(True)
        self.select_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.select_button.setToolTip("Select multiple chats for bulk actions")
        self.select_button.setAccessibleName("Select multiple chats")
        self.select_button.clicked.connect(self._on_select_button_clicked)
        header.addWidget(self.select_button)
        self.collapse_button = QToolButton()
        self.collapse_button.setObjectName("sessionsCollapseButton")
        self.collapse_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.collapse_button.setToolTip("Collapse all groups")
        self.collapse_button.setAccessibleName("Collapse or expand all session groups")
        self.collapse_button.clicked.connect(self._toggle_all_groups)
        self.collapse_button.setVisible(False)
        header.addWidget(self.collapse_button)
        layout.addLayout(header)

        self.new_button = QPushButton("+  New chat")
        self.new_button.setObjectName("sessionsNewButton")
        self.new_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.new_button.setToolTip("New chat (Ctrl+N)")
        self.new_button.clicked.connect(self.new_session_requested.emit)
        layout.addWidget(self.new_button)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("sessionsSearch")
        self.search_edit.setPlaceholderText("Search chats…")
        self.search_edit.setClearButtonEnabled(True)
        search_icon = ui_icon("search", _muted_color(), size=12)
        if not search_icon.isNull():
            self.search_action = self.search_edit.addAction(
                search_icon, QLineEdit.ActionPosition.LeadingPosition
            )
        self.search_edit.textChanged.connect(self._rebuild)
        self.search_edit.installEventFilter(self)
        layout.addWidget(self.search_edit)

        self._filter = "all"
        self._filter_buttons: dict[str, QToolButton] = {}
        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(0, 0, 0, 0)
        filter_row.setSpacing(4)
        for key, label in (("all", "All"), ("pinned", "Pinned"), ("archived", "Archived")):
            btn = QToolButton()
            btn.setObjectName("sessionsFilterButton")
            btn.setText(label)
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, k=key: self._set_filter(k))
            self._filter_buttons[key] = btn
            filter_row.addWidget(btn)
        filter_row.addStretch(1)
        layout.addLayout(filter_row)

        self.select_bar = QWidget()
        self.select_bar.setObjectName("sessionsSelectBar")
        select_row = QHBoxLayout(self.select_bar)
        select_row.setContentsMargins(0, 0, 0, 0)
        select_row.setSpacing(4)
        self.select_all_button = QToolButton()
        self.select_all_button.setObjectName("sessionsFilterButton")
        self.select_all_button.setText("Select all")
        self.select_all_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.select_all_button.setToolTip("Select every chat in the current view (Ctrl+A)")
        self.select_all_button.setAccessibleName("Select or deselect all visible chats")
        self.select_all_button.clicked.connect(self.toggle_select_all)
        select_row.addWidget(self.select_all_button)
        self.selection_label = QLabel("0 selected")
        self.selection_label.setObjectName("sessionMeta")
        select_row.addWidget(self.selection_label, 1)
        self.bulk_actions_button = QToolButton()
        self.bulk_actions_button.setObjectName("sessionsFilterButton")
        self.bulk_actions_button.setText("Actions ▾")
        self.bulk_actions_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.bulk_actions_button.setToolTip("Bulk actions for the selected chats")
        self.bulk_actions_button.setAccessibleName("Bulk actions for selected chats")
        self.bulk_actions_button.clicked.connect(self._show_bulk_actions_menu)
        select_row.addWidget(self.bulk_actions_button)
        self.select_bar.setVisible(False)
        layout.addWidget(self.select_bar)

        self.cancel_selection_shortcut = QShortcut(QKeySequence(QtCore.Qt.Key.Key_Escape), self)
        self.cancel_selection_shortcut.setContext(
            QtCore.Qt.ShortcutContext.WidgetWithChildrenShortcut
        )
        self.cancel_selection_shortcut.activated.connect(self.cancel_selection)

        self.search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self.search_shortcut.activated.connect(self._focus_search)
        self.new_shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        self.new_shortcut.activated.connect(self.new_session_requested.emit)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("sessionsScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_content = QWidget()
        self.scroll_content.setObjectName("sessionsScrollContent")
        self.scroll_layout = QVBoxLayout(self.scroll_content)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_layout.setSpacing(4)
        self.scroll_layout.addStretch(1)
        self.scroll.setWidget(self.scroll_content)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.scroll)
        self.scroll.verticalScrollBar().valueChanged.connect(self._update_sticky_headers)
        self._sticky = _StickyGroupHeader(self.scroll.viewport())
        self._sticky.setVisible(False)
        self._sticky.clicked.connect(self._toggle_sticky_group)
        self._sticky_group: SessionGroup | None = None

        self.container = QWidget()
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setContentsMargins(0, 0, 0, 0)
        self.container_layout.setSpacing(4)
        self.scroll_layout.insertWidget(0, self.container, 1)

        self.empty_icon = QLabel()
        self.empty_icon.setObjectName("sessionsEmptyIcon")
        self.empty_icon.setFixedSize(44, 44)
        self.empty_icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        empty_icon = ui_icon("agent", active_tokens().get("accent_soft") or _muted_color(), size=20)
        if not empty_icon.isNull():
            self.empty_icon.setPixmap(empty_icon.pixmap(20, 20))
        else:
            self.empty_icon.setText("✦")
        self.empty_icon.setVisible(False)
        self.scroll_layout.addWidget(self.empty_icon, 0, QtCore.Qt.AlignmentFlag.AlignHCenter)

        self.empty_label = QLabel("No sessions yet.")
        self.empty_label.setObjectName("sessionsEmptyLabel")
        self.empty_label.setWordWrap(True)
        self.empty_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setVisible(False)
        self.scroll_layout.addWidget(self.empty_label)

        self.empty_action = QPushButton("Start a new chat")
        self.empty_action.setObjectName("sessionsEmptyAction")
        self.empty_action.setVisible(False)
        self.empty_action.clicked.connect(self.new_session_requested.emit)
        self.scroll_layout.addWidget(self.empty_action, 0, QtCore.Qt.AlignmentFlag.AlignHCenter)

        self.scroll_row = QHBoxLayout()
        self.scroll_row.setContentsMargins(0, 0, 0, 0)
        self.scroll_row.setSpacing(2)
        self.scroll_row.addWidget(self.scroll, 1)
        self.minimap = SessionsMinimap(self, self.scroll)
        self.minimap.setVisible(False)
        self.scroll_row.addWidget(self.minimap, 0)
        layout.addLayout(self.scroll_row, 1)

        footer = QVBoxLayout()
        footer.setContentsMargins(2, 0, 0, 0)
        footer.setSpacing(2)
        footer_top = QHBoxLayout()
        footer_top.setContentsMargins(0, 0, 0, 0)
        footer_top.setSpacing(4)
        self.footer_label = QLabel("")
        self.footer_label.setObjectName("sessionsFooterLabel")
        footer_top.addWidget(self.footer_label, 1)
        footer.addLayout(footer_top)
        footer_tools = QHBoxLayout()
        footer_tools.setContentsMargins(0, 0, 0, 0)
        footer_tools.setSpacing(2)
        self.version_label = QLabel("v1.0.0")
        self.version_label.setObjectName("sessionsVersion")
        footer_tools.addWidget(self.version_label)
        footer_tools.addStretch(1)
        self.export_button = QToolButton()
        self.export_button.setObjectName("sessionsToolButton")
        export_icon = ui_icon("download", _muted_color(), size=12)
        if not export_icon.isNull():
            self.export_button.setIcon(export_icon)
            self.export_button.setIconSize(QtCore.QSize(12, 12))
        self.export_button.setToolTip("Export sessions as JSON")
        self.export_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self._export_json)
        footer_tools.addWidget(self.export_button)
        self.import_button = QToolButton()
        self.import_button.setObjectName("sessionsToolButton")
        import_icon = ui_icon("upload", _muted_color(), size=12)
        if not import_icon.isNull():
            self.import_button.setIcon(import_icon)
            self.import_button.setIconSize(QtCore.QSize(12, 12))
        self.import_button.setToolTip("Import sessions from JSON")
        self.import_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.import_button.clicked.connect(self._import_json)
        footer_tools.addWidget(self.import_button)
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("sessionsToolButton")
        clear_icon = ui_icon("trash", _muted_color(), size=12)
        if not clear_icon.isNull():
            self.clear_button.setIcon(clear_icon)
            self.clear_button.setIconSize(QtCore.QSize(12, 12))
        self.clear_button.setToolTip("Delete all sessions for this workspace")
        self.clear_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self._clear_all)
        footer_tools.addWidget(self.clear_button)
        footer.addLayout(footer_tools)
        layout.addLayout(footer)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        search_edit = getattr(self, "search_edit", None)
        if (
            search_edit is not None
            and obj is search_edit
            and event.type() == event.Type.KeyPress
            and event.key() == QtCore.Qt.Key.Key_Escape
        ):
            if search_edit.text():
                search_edit.clear()
            scroll = getattr(self, "scroll", None)
            if scroll is not None:
                scroll.setFocus()
            return True
        return super().eventFilter(obj, event)

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _rebuild(self, *_args) -> None:
        self._clear_layout(self.container_layout)
        self._rows.clear()
        self._groups.clear()
        self._sticky_group = None
        if getattr(self, "_sticky", None) is not None:
            self._sticky.hide()

        active_records = [r for r in self._records if not r.archived]
        archived_records = [r for r in self._records if r.archived]
        needle = self.search_edit.text().strip().lower()
        if self._filter == "archived":
            records = list(archived_records)
        elif self._filter == "pinned":
            records = [r for r in active_records if r.pinned]
        else:
            records = list(active_records)
        if needle:
            records = [
                r
                for r in records
                if needle in (r.title or "").lower()
                or needle in str(r.mode or "").lower()
                or any(needle in str(m.get("content", "")) for m in (r.messages or []))
            ]
        self._refresh_filter_buttons(active_records, archived_records)
        records.sort(key=lambda r: (not r.pinned, -r.updated_at))
        self._visible_records = list(records)
        visible_ids = {r.id for r in records}
        self._selected_ids &= visible_ids

        if not records:
            self.container.setVisible(False)
            self.empty_icon.setVisible(True)
            self.empty_label.setVisible(True)
            if needle:
                self.empty_label.setText("No matching chats.")
            elif self._filter == "pinned":
                self.empty_label.setText("No pinned chats yet.")
            elif self._filter == "archived":
                self.empty_label.setText("No archived chats.")
            else:
                self.empty_label.setText("No sessions yet.")
            self.empty_action.setVisible(not needle and self._filter == "all")
            self.count_label.setText("0")
            self.footer_label.setText(
                f"{len(active_records)} session{'s' if len(active_records) != 1 else ''} · stored locally"
            )
            self.footer_label.setToolTip(self.footer_label.text())
            self.clear_button.setEnabled(bool(self._records))
            self._refresh_collapse_button()
            self._refresh_selection_bar()
            QtCore.QTimer.singleShot(0, self, self._update_sticky_headers)
            return

        self.container.setVisible(True)
        self.empty_icon.setVisible(False)
        self.empty_label.setVisible(False)
        self.empty_action.setVisible(False)
        self.count_label.setText(str(len(records)))

        groups: dict[str, list] = {}
        if needle:
            groups["Results"] = records
        elif self._filter == "archived":
            groups["Archived"] = records
        elif self._filter == "pinned":
            groups["Pinned"] = records
        else:
            pinned = [r for r in records if r.pinned]
            if pinned:
                groups["Pinned"] = pinned
            unpinned = [r for r in records if not r.pinned]
            buckets: dict[str, list] = {name: [] for name in _BUCKET_ORDER}
            for record in unpinned:
                buckets.setdefault(_day_bucket(record.updated_at), []).append(record)
            for name in _BUCKET_ORDER:
                if buckets.get(name):
                    groups[name] = buckets[name]

        for name in groups:
            group = SessionGroup(name, collapsed=name in self._collapsed_groups)
            group.toggled.connect(self._on_group_toggled)
            group.selection_requested.connect(self._on_group_selection_requested)
            group.set_selectable(self._selecting)
            for record in groups[name]:
                row = SessionRow(record, self._active_id)
                row.selected.connect(self._on_row_selected)
                row.menu_requested.connect(self._show_row_menu)
                row.selection_toggled.connect(self._on_row_selection_toggled)
                row.select_all_requested.connect(self.toggle_select_all)
                row.range_select_requested.connect(self._on_row_range_requested)
                row.navigate_requested.connect(self._focus_adjacent_row)
                row.extend_navigate_requested.connect(self._extend_selection_by_key)
                row.set_selectable(self._selecting)
                row.set_checked(record.id in self._selected_ids)
                self._rows[record.id] = row
                group.add_row(row)
            self._groups[name] = group
            self.container_layout.addWidget(group)

        self.footer_label.setText(
            f"{len(active_records)} session{'s' if len(active_records) != 1 else ''} · stored locally"
        )
        self.footer_label.setToolTip(self.footer_label.text())
        self.clear_button.setEnabled(bool(self._records))
        self._refresh_collapse_button()
        self._refresh_selection_bar()
        QtCore.QTimer.singleShot(0, self, self._update_sticky_headers)

    def _refresh_filter_buttons(self, active_records=None, archived_records=None) -> None:
        if active_records is None:
            active_records = [r for r in self._records if not r.archived]
        if archived_records is None:
            archived_records = [r for r in self._records if r.archived]
        counts = {
            "all": len(active_records),
            "pinned": sum(1 for r in active_records if r.pinned),
            "archived": len(archived_records),
        }
        labels = {"all": "All", "pinned": "Pinned", "archived": "Archived"}
        for key, btn in getattr(self, "_filter_buttons", {}).items():
            btn.setChecked(key == self._filter)
            count = counts.get(key, 0)
            btn.setText(f"{labels[key]} {count}" if count else labels[key])
            btn.setToolTip(f"{labels[key]} chats ({count})")

    def _set_filter(self, key: str) -> None:
        key = key if key in ("all", "pinned", "archived") else "all"
        if key == self._filter:
            self._rebuild()
            return
        self._filter = key
        self._rebuild()
        self.state_changed.emit()

    def set_filter(self, key: str) -> None:
        """Public entry point to switch the session view (all/pinned/archived)."""
        self._set_filter(key)

    def current_filter(self) -> str:
        return self._filter

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
                continue
            child = item.layout()
            if child is not None:
                self._clear_layout(child)

    def _on_group_toggled(self, name: str, collapsed: bool) -> None:
        if collapsed:
            self._collapsed_groups.add(name)
        else:
            self._collapsed_groups.discard(name)
        self._update_sticky_headers()
        self._refresh_collapse_button()
        self.state_changed.emit()

    def _all_groups_collapsed(self) -> bool:
        groups = [group for group in self._groups.values() if group.isVisible()]
        return bool(groups) and all(group.is_collapsed() for group in groups)

    def _refresh_collapse_button(self) -> None:
        has_groups = bool(self._groups)
        self.collapse_button.setVisible(has_groups)
        if not has_groups:
            return
        collapsed = self._all_groups_collapsed()
        self.collapse_button.setToolTip("Expand all groups" if collapsed else "Collapse all groups")
        icon = ui_icon("chevron_down" if collapsed else "chevron_up", _muted_color(), size=12)
        if not icon.isNull():
            self.collapse_button.setIcon(icon)
            self.collapse_button.setIconSize(QtCore.QSize(12, 12))
        else:
            self.collapse_button.setText("⊞" if collapsed else "⊟")

    def _toggle_all_groups(self) -> None:
        if not self._groups:
            return
        collapse = not self._all_groups_collapsed()
        for group in self._groups.values():
            group.set_collapsed(collapse)
        self._refresh_collapse_button()
        self._update_sticky_headers()

    def is_minimap_enabled(self) -> bool:
        return self._minimap_enabled

    def set_minimap_enabled(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._minimap_enabled:
            return
        self._minimap_enabled = enabled
        self.minimap.sync()
        self.state_changed.emit()

    def persisted_state(self) -> tuple[list[str], bool]:
        return sorted(self._collapsed_groups), bool(self._minimap_enabled)

    def apply_persisted_state(self, collapsed_groups, minimap_visible: bool = True) -> None:
        groups = {str(name) for name in (collapsed_groups or []) if str(name)}
        self._collapsed_groups = groups
        self._minimap_enabled = bool(minimap_visible)
        if self._records:
            self._rebuild()
        elif getattr(self, "minimap", None) is not None:
            self.minimap.sync()

    def _toggle_sticky_group(self) -> None:
        if self._sticky_group is not None:
            self._sticky_group.toggle()

    def _update_sticky_headers(self, *_args) -> None:
        try:
            from shiboken6 import isValid

            if not isValid(self):
                return
        except RuntimeError:
            return
        try:
            from shiboken6 import isValid

            minimap = getattr(self, "minimap", None)
            if minimap is not None and isValid(minimap):
                minimap.sync()
            sticky = getattr(self, "_sticky", None)
            if sticky is None or not isValid(sticky):
                return
            if not isValid(self.scroll):
                return
        except RuntimeError:
            return
        if not self._groups or not self.scroll.isVisible():
            sticky.hide()
            return
        viewport = self.scroll.viewport()
        active: SessionGroup | None = None
        for group in self._groups.values():
            if not group.isVisible():
                continue
            header_top = group.header.mapTo(viewport, QPoint(0, 0)).y()
            body_bottom = group.mapTo(viewport, QPoint(0, group.height())).y()
            if header_top < 0 and body_bottom > 0:
                active = group
                break
        if active is None:
            sticky.hide()
            return
        self._sticky_group = active
        sticky.bind(active)
        sticky.setGeometry(0, 0, viewport.width(), max(24, active.header.height()))
        sticky.raise_()
        sticky.show()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._update_sticky_headers()

    # -- multi-select ---------------------------------------------------

    def _on_select_button_clicked(self, checked: bool = False) -> None:
        self.set_selection_mode(bool(checked))

    def is_selecting(self) -> bool:
        return self._selecting

    def set_selection_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if not enabled:
            self._selected_ids.clear()
        if not enabled:
            self._selection_anchor = ""
        if self._selecting != enabled:
            self._selecting = enabled
            for session_id, row in self._rows.items():
                row.set_selectable(enabled)
                row.set_checked(enabled and session_id in self._selected_ids)
            for group in self._groups.values():
                group.set_selectable(enabled)
        self.select_button.blockSignals(True)
        self.select_button.setChecked(enabled)
        self.select_button.blockSignals(False)
        self.select_button.setText("Done" if enabled else "Select")
        self.select_button.setToolTip(
            "Exit selection mode (Esc)" if enabled else "Select multiple chats for bulk actions"
        )
        self._refresh_selection_bar()

    def toggle_selection_mode(self) -> None:
        self.set_selection_mode(not self._selecting)

    def cancel_selection(self) -> None:
        if self._selecting:
            self.set_selection_mode(False)

    def _on_row_selection_toggled(self, session_id: str, checked: bool) -> None:
        if checked:
            self._selected_ids.add(session_id)
        else:
            self._selected_ids.discard(session_id)
        self._selection_anchor = session_id
        self._refresh_selection_bar()

    def _on_row_range_requested(self, session_id: str) -> None:
        ordered = [r.id for r in self._visible_records]
        if session_id not in ordered:
            return
        if self._selection_anchor not in ordered:
            self._selection_anchor = session_id
            row = self._rows.get(session_id)
            if row is not None and not row.is_checked():
                row.set_checked(True)
                self._selected_ids.add(session_id)
            self._refresh_selection_bar()
            return
        start = ordered.index(self._selection_anchor)
        end = ordered.index(session_id)
        low, high = sorted((start, end))
        for sid in ordered[low : high + 1]:
            row = self._rows.get(sid)
            if row is not None:
                row.set_checked(True)
            self._selected_ids.add(sid)
        self._refresh_selection_bar()

    def _adjacent_row(self, session_id: str, step: int) -> SessionRow | None:
        ordered = [r.id for r in self._visible_records]
        if session_id not in ordered:
            return None
        index = max(0, min(len(ordered) - 1, ordered.index(session_id) + int(step)))
        return self._rows.get(ordered[index])

    def _focus_adjacent_row(self, session_id: str, step: int) -> None:
        target = self._adjacent_row(session_id, step)
        if target is None:
            return
        target.setFocus()
        self.scroll.ensureWidgetVisible(target)

    def _extend_selection_by_key(self, session_id: str, step: int) -> None:
        target = self._adjacent_row(session_id, step)
        if target is None:
            return
        target.setFocus()
        self.scroll.ensureWidgetVisible(target)
        if not self._selecting:
            return
        if self._selection_anchor not in {r.id for r in self._visible_records}:
            self._selection_anchor = session_id
        current = self._rows.get(session_id)
        if current is not None:
            current.set_checked(True)
        self._selected_ids.add(session_id)
        target.set_checked(True)
        self._selected_ids.add(target.record.id)
        self._refresh_selection_bar()

    def _on_group_selection_requested(self, group_name: str, select: bool) -> None:
        group = self._groups.get(group_name)
        if group is None:
            return
        for row in group.rows():
            row.set_checked(select)
            if select:
                self._selected_ids.add(row.record.id)
            else:
                self._selected_ids.discard(row.record.id)
        self._refresh_selection_bar()

    def select_all_visible(self) -> int:
        if not self._selecting:
            self.set_selection_mode(True)
        self._selected_ids = {r.id for r in self._visible_records}
        for session_id, row in self._rows.items():
            row.set_checked(session_id in self._selected_ids)
        self._refresh_selection_bar()
        return len(self._selected_ids)

    def clear_selection(self) -> None:
        self._selected_ids.clear()
        for row in self._rows.values():
            row.set_checked(False)
        self._refresh_selection_bar()

    def toggle_select_all(self) -> None:
        if not self._selecting:
            self.select_all_visible()
            return
        visible_ids = {r.id for r in self._visible_records}
        if visible_ids and visible_ids <= self._selected_ids:
            self.clear_selection()
        else:
            self.select_all_visible()

    def selected_records(self) -> list:
        if not self._selected_ids:
            return []
        return [r for r in self._visible_records if r.id in self._selected_ids]

    def _refresh_selection_bar(self) -> None:
        bar = getattr(self, "select_bar", None)
        if bar is None:
            return
        bar.setVisible(self._selecting)
        if not self._selecting:
            return
        visible_ids = {r.id for r in self._visible_records}
        selected_visible = self._selected_ids & visible_ids
        all_selected = bool(visible_ids) and visible_ids <= self._selected_ids
        self.select_all_button.setText("Deselect all" if all_selected else "Select all")
        self.select_all_button.setEnabled(bool(visible_ids))
        count = len(selected_visible)
        noun = "chat" if count == 1 else "chats"
        self.selection_label.setText(f"{count} {noun} selected")
        self.bulk_actions_button.setEnabled(count > 0)
        self._refresh_group_selection()

    def _refresh_group_selection(self) -> None:
        for group in self._groups.values():
            rows = group.rows()
            selected = sum(1 for row in rows if row.is_checked())
            group.set_selection_state(selected, len(rows))

    def _show_bulk_actions_menu(self) -> None:
        if not self._selected_ids:
            return
        menu = QMenu(self)
        menu.addAction("Invert selection", self._invert_selection)
        menu.addSeparator()
        menu.addAction("Copy transcripts", self._copy_selected)
        menu.addAction("Export selected…", self._export_selected)
        menu.addAction("Fork selected", self._fork_selected)
        menu.addSeparator()
        menu.addAction(
            "Restore selected" if self._filter == "archived" else "Archive selected",
            self._archive_selected,
        )
        menu.addSeparator()
        menu.addAction("Delete selected…", self._delete_selected)
        button = self.bulk_actions_button
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _copy_selected(self) -> None:
        records = self.selected_records()
        if not records:
            return
        chunks = []
        for record in records:
            lines = [f"# {record.title or 'Untitled chat'}"]
            for message in record.messages or []:
                role = str(message.get("role", "message")).capitalize()
                lines.append(f"{role}: {message.get('content', '')}")
            chunks.append("\n".join(lines))
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText("\n\n".join(chunks))
        count = len(records)
        self._flash_footer(f"Copied {count} transcript{'s' if count != 1 else ''}")

    def _flash_footer(self, message: str) -> None:
        timer = getattr(self, "_footer_feedback_timer", None)
        if timer is None:
            timer = QtCore.QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._restore_footer_feedback)
            self._footer_feedback_timer = timer
        if not timer.isActive():
            self._footer_feedback_text = self.footer_label.text()
        self.footer_label.setText(message)
        timer.start(1800)

    def _restore_footer_feedback(self) -> None:
        text = getattr(self, "_footer_feedback_text", "")
        if text:
            self.footer_label.setText(text)

    def _invert_selection(self) -> None:
        visible_ids = {r.id for r in self._visible_records}
        self._selected_ids = visible_ids - self._selected_ids
        for session_id, row in self._rows.items():
            row.set_checked(session_id in self._selected_ids)
        self._refresh_selection_bar()

    def _export_selected(self) -> None:
        records = self.selected_records()
        if not records:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Selected Chats", "kali-selected-sessions.json", "JSON (*.json)"
        )
        if not path:
            return
        payload = [
            {
                "id": record.id,
                "title": record.title,
                "mode": record.mode,
                "workspace_root": record.workspace_root,
                "updated_at": record.updated_at,
                "pinned": record.pinned,
                "archived": record.archived,
                "messages": record.messages,
            }
            for record in records
        ]
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        except OSError:
            return
        count = len(payload)
        self._flash_footer(f"Exported {count} chat{'s' if count != 1 else ''}")

    def _fork_selected(self) -> None:
        records = self.selected_records()
        if self._storage is None or not records:
            return
        created = 0
        for record in records:
            try:
                if self._fork_record(record) is not None:
                    created += 1
            except Exception:
                continue
        self.set_selection_mode(False)
        if created:
            self.sessions_changed.emit()

    def _set_row_selected(self, session_id: str, checked: bool) -> None:
        if not self._selecting:
            self.set_selection_mode(True)
        row = self._rows.get(session_id)
        if row is not None:
            row.set_checked(checked)
        if checked:
            self._selected_ids.add(session_id)
        else:
            self._selected_ids.discard(session_id)
        self._selection_anchor = session_id
        self._refresh_selection_bar()

    def _archive_selected(self) -> None:
        records = self.selected_records()
        if self._storage is None or not records:
            return
        restore = self._filter == "archived"
        for record in records:
            try:
                if restore:
                    self._storage.set_session_archived(record.id, False)
                else:
                    self._storage.set_session_archived(record.id, True)
            except Exception:
                continue
            if not restore and self._active_id == record.id:
                self._active_id = ""
        self.set_selection_mode(False)
        self.sessions_changed.emit()

    def _delete_selected(self) -> None:
        records = self.selected_records()
        if self._storage is None or not records:
            return
        count = len(records)
        answer = QMessageBox.question(
            self,
            "Delete Selected Chats",
            f"Delete {count} selected chat{'s' if count != 1 else ''}?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for record in records:
            try:
                self._storage.delete_session(record.id)
            except Exception:
                continue
            if self._active_id == record.id:
                self._active_id = ""
        self.set_selection_mode(False)
        self.sessions_changed.emit()

    def _on_row_selected(self, session_id: str) -> None:
        self._active_id = session_id
        for row in self._rows.values():
            row.set_active(session_id)
        self.session_selected.emit(session_id)

    def _show_row_menu(self, payload) -> None:
        action, session_id = payload
        record = self._record_for(session_id)
        if record is None or self._storage is None:
            return
        menu = QMenu(self)
        if action == "menu":
            menu.addAction("Open", lambda: self.session_selected.emit(record.id))
            menu.addAction("Rename...", lambda: self._rename(record))
            menu.addAction("Unpin" if record.pinned else "Pin", lambda: self._set_pinned(record, not record.pinned))
            menu.addAction("Fork", lambda: self._fork(record))
            menu.addSeparator()
            menu.addAction(
                "Restore" if record.archived else "Archive",
                lambda: self._set_archived(record, not record.archived),
            )
            menu.addAction("Delete", lambda: self._delete(record))
            menu.addSeparator()
            selected = record.id in self._selected_ids
            menu.addAction(
                "Unselect chat" if selected else "Select chat",
                lambda: self._set_row_selected(record.id, not selected),
            )
            menu.addAction("Select all chats", lambda: self.select_all_visible())
        else:
            self._set_pinned(record, not record.pinned)
        menu.exec(self.mapToGlobal(self._row_global_pos(session_id)))

    def _row_global_pos(self, session_id: str) -> QPoint:
        row = self._rows.get(session_id)
        if row is None:
            return self.rect().center()
        return row.mapToGlobal(row.rect().center())

    def _record_for(self, session_id: str):
        if self._storage is None or not self._workspace_root:
            return None
        try:
            return self._storage.load_session(session_id)
        except Exception:
            return None

    def set_active(self, session_id: str) -> None:
        self._active_id = session_id
        for row in self._rows.values():
            row.set_active(session_id)

    def refresh(self, storage, workspace_root: str) -> None:
        """Reload the session list for the given workspace root."""
        self._storage = storage
        self._workspace_root = workspace_root
        records = []
        if storage is not None and workspace_root:
            try:
                records = storage.list_sessions(workspace_root)
            except Exception:
                records = []
        self._records = list(records)
        active_ids = {r.id for r in self._records if not r.archived}
        if self._active_id and self._active_id not in active_ids:
            self._active_id = ""
        self._rebuild()

    def _rename(self, record) -> None:
        if self._storage is None:
            return
        name, ok = QInputDialog.getText(self, "Rename Session", "Session title:", text=record.title)
        if ok and name.strip():
            self._storage.rename_session(record.id, name.strip())
            self.sessions_changed.emit()

    def _set_pinned(self, record, pinned: bool) -> None:
        if self._storage is None:
            return
        self._storage.set_session_pinned(record.id, pinned)
        self.sessions_changed.emit()

    def _set_archived(self, record, archived: bool) -> None:
        if self._storage is None:
            return
        self._storage.set_session_archived(record.id, bool(archived))
        if archived and self._active_id == record.id:
            self._active_id = ""
        self.sessions_changed.emit()

    def _archive(self, record) -> None:
        self._set_archived(record, True)

    def _fork_record(self, record):
        if self._storage is None:
            return None
        forked = type(record)(
            id=f"sess-{int(time.time() * 1000)}-{random.randint(1000, 9999)}",
            workspace_root=record.workspace_root,
            mode=record.mode,
            messages=list(record.messages or []),
            updated_at=time.time(),
            title=f"{record.title or 'Session'} (Fork)",
            pinned=False,
            archived=False,
        )
        self._storage.save_session(forked)
        return forked

    def _fork(self, record) -> None:
        if self._fork_record(record) is not None:
            self.sessions_changed.emit()

    def _delete(self, record) -> None:
        if self._storage is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete Session",
            f"Delete '{record.title or 'Untitled session'}'?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._storage.delete_session(record.id)
        if self._active_id == record.id:
            self._active_id = ""
        self.sessions_changed.emit()

    def _export_json(self) -> None:
        if not self._records:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Sessions", "kali-sessions.json", "JSON (*.json)"
        )
        if not path:
            return
        payload = [
            {
                "id": record.id,
                "title": record.title,
                "mode": record.mode,
                "workspace_root": record.workspace_root,
                "updated_at": record.updated_at,
                "pinned": record.pinned,
                "archived": record.archived,
                "messages": record.messages,
            }
            for record in self._records
        ]
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        except OSError:
            pass

    def _import_json(self) -> None:
        if self._storage is None:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import Sessions", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                parsed = json.load(fh)
        except (OSError, ValueError):
            return
        if not isinstance(parsed, list):
            return
        valid = [
            entry
            for entry in parsed
            if isinstance(entry, dict) and isinstance(entry.get("id"), str) and isinstance(entry.get("messages"), list)
        ]
        for entry in valid:
            record_type = type(self._records[0]) if self._records else SessionRecord
            record = record_type(
                id=entry["id"],
                workspace_root=entry.get("workspace_root") or self._workspace_root,
                mode=entry.get("mode") or "agent",
                messages=entry.get("messages") or [],
                updated_at=entry.get("updated_at") or time.time(),
                title=entry.get("title") or "",
                pinned=bool(entry.get("pinned")),
                archived=bool(entry.get("archived")),
            )
            try:
                self._storage.save_session(record)
            except Exception:
                continue
        if valid:
            self.sessions_changed.emit()

    def _clear_all(self) -> None:
        if self._storage is None or not self._records:
            return
        answer = QMessageBox.question(
            self,
            "Delete All Sessions",
            f"Delete all {len(self._records)} sessions for this workspace?\nThis cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for record in self._records:
            try:
                self._storage.delete_session(record.id)
            except Exception:
                continue
        self._active_id = ""
        self.sessions_changed.emit()