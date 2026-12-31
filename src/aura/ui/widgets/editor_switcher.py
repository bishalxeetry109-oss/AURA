"""Ctrl+Tab recent-editor switcher — VS Code-style glass popup.

Lists every open editor across the visible groups in most-recently-used order.
The user holds Ctrl and presses Tab to move the highlight; releasing Ctrl (or
pressing Enter) opens the highlighted editor. It is a lightweight, non-modal
overlay: the MainWindow owns the instance and keeps working while it is shown.
"""
from __future__ import annotations

from aura.ui.motion import fade_window, motion_allowed
from aura.ui.qt import (
    QBrush,
    QColor,
    QDialog,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QListWidget,
    QListWidgetItem,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QRadialGradient,
    QSize,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import accent_color as _accent_color
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.command_palette import _GlassSurface, _PaletteRow
from aura.ui.widgets.living_chrome import ChromePointerLight, attach_pointer_light


class EditorSwitcher(QDialog):
    """Glass popup listing open editors with Ctrl+Tab / arrow navigation."""

    chosen = Signal(object)

    def __init__(
        self,
        entries: list[dict],
        active_index: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("editorSwitcher")
        self.setWindowTitle("Open Editors")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._entries = list(entries)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(0)

        self.surface = _GlassSurface()
        self.surface.setObjectName("switcherSurface")
        shadow = QGraphicsDropShadowEffect(self.surface)
        shadow.setBlurRadius(36)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(0, 0, 0, 150))
        self.surface.setGraphicsEffect(shadow)
        outer.addWidget(self.surface)

        layout = QVBoxLayout(self.surface)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QWidget(self.surface)
        header.setObjectName("switcherHeader")
        header_lay = QHBoxLayout(header)
        header_lay.setContentsMargins(12, 8, 12, 4)
        header_lay.setSpacing(8)
        title = QLabel("Open Editors", header)
        title.setObjectName("switcherTitle")
        header_lay.addWidget(title)
        header_lay.addStretch(1)
        hint = QLabel("Release Ctrl to open", header)
        hint.setObjectName("paletteHint")
        header_lay.addWidget(hint)
        layout.addWidget(header)

        self.list = QListWidget(self.surface)
        self.list.setObjectName("paletteList")
        self.list.setAlternatingRowColors(False)
        self.list.setIconSize(QSize(16, 16))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setMinimumHeight(60)
        self.list.setMaximumHeight(320)
        self.list.itemClicked.connect(self._on_item_clicked)
        self.list.currentRowChanged.connect(self._sync_row_states)
        for entry in self._entries:
            item = QListWidgetItem()
            item.setToolTip(entry.get("tooltip") or entry.get("label") or "")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setSizeHint(QSize(0, 30))
            row = _PaletteRow(
                str(entry.get("label") or ""),
                str(entry.get("detail") or ""),
                icon_name="file",
                file_path=str(entry.get("path") or ""),
                shortcut=str(entry.get("group") or ""),
            )
            self.list.addItem(item)
            self.list.setItemWidget(item, row)
        layout.addWidget(self.list, 1)

        self.pointer_light = attach_pointer_light(self.surface, active_tokens())
        self.pointer_light.raise_()

        if self._entries:
            self._select(max(0, min(len(self._entries) - 1, active_index)))

    # -- navigation ----------------------------------------------------
    def _select(self, index: int) -> None:
        count = self.list.count()
        if count == 0:
            return
        self.list.setCurrentRow(max(0, min(count - 1, index)))
        self._update_height()

    def _sync_row_states(self, *_args) -> None:
        current = self.list.currentRow()
        for row in range(self.list.count()):
            item = self.list.item(row)
            widget = self.list.itemWidget(item) if item is not None else None
            if isinstance(widget, _PaletteRow):
                widget.set_selected(row == current)

    def step(self, delta: int) -> None:
        """Move the highlight (wraps around)."""
        count = self.list.count()
        if count == 0:
            return
        row = self.list.currentRow()
        self._select((row + delta) % count)

    def current_entry(self) -> dict | None:
        item = self.list.currentItem()
        if item is None:
            return None
        data = item.data(Qt.ItemDataRole.UserRole)
        return data if isinstance(data, dict) else None

    def _update_height(self) -> None:
        rows = max(1, min(self.list.count(), 9))
        self.list.setFixedHeight(min(320, rows * 30 + 12))
        self.adjustSize()

    # -- selection -----------------------------------------------------
    def _commit(self) -> None:
        entry = self.current_entry()
        if entry is not None:
            self.chosen.emit(entry)
        self.accept()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        row = self.list.row(item)
        if row >= 0:
            self._select(row)
            self._commit()

    # -- events --------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        key = event.key()
        if key in (Qt.Key.Key_Tab, Qt.Key.Key_Down, Qt.Key.Key_PageDown):
            self.step(1)
            event.accept()
            return
        if key in (Qt.Key.Key_Backtab, Qt.Key.Key_Up, Qt.Key.Key_PageUp):
            self.step(-1)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._commit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Control:
            self._commit()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._position_near_editor()
        light = getattr(self, "pointer_light", None)
        if isinstance(light, ChromePointerLight):
            light.set_tokens(active_tokens())
            light.follow_host()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        parent = self.parentWidget()
        config_service = getattr(getattr(parent, "state", None), "config_service", None)
        if motion_allowed(config_service):
            fade_window(self, 120)
            if hasattr(self.surface, "run_sweep"):
                self.surface.run_sweep()

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        surface = self.surface.geometry()
        if surface.width() <= 0 or self.height() <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        accent = QColor(_accent_color())
        light = QColor("#ffffff")
        sx, sy = float(surface.left()), float(surface.bottom())
        sw = float(surface.width())
        bottom_y = float(self.height()) - 4.0
        top_y = sy - 2.0

        halo = QRadialGradient(QPointF(sx + sw * 0.5, bottom_y - 4.0), sw * 0.56)
        halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 58))
        halo.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 20))
        halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(QPointF(sx + sw * 0.5, bottom_y - 4.0), sw * 0.56, 34.0)

        deck = QPainterPath()
        deck.moveTo(sx + 16.0, top_y)
        deck.lineTo(sx + sw - 16.0, top_y)
        deck.lineTo(sx + sw + 12.0, bottom_y)
        deck.lineTo(sx - 12.0, bottom_y)
        deck.closeSubpath()
        deck_fill = QLinearGradient(QPointF(0.0, top_y), QPointF(0.0, bottom_y))
        deck_fill.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 46))
        deck_fill.setColorAt(0.55, QColor(accent.red(), accent.green(), accent.blue(), 20))
        deck_fill.setColorAt(1.0, QColor(light.red(), light.green(), light.blue(), 0))
        painter.setBrush(QBrush(deck_fill))
        painter.setPen(QPen(QColor(light.red(), light.green(), light.blue(), 54), 1.0))
        painter.drawPath(deck)

        lip = QLinearGradient(QPointF(sx - 10.0, bottom_y), QPointF(sx + sw + 10.0, bottom_y))
        lip.setColorAt(0.0, QColor(light.red(), light.green(), light.blue(), 0))
        lip.setColorAt(0.5, QColor(light.red(), light.green(), light.blue(), 86))
        lip.setColorAt(1.0, QColor(light.red(), light.green(), light.blue(), 0))
        painter.setPen(QPen(QBrush(lip), 1.0))
        painter.drawLine(QPointF(sx - 10.0, bottom_y), QPointF(sx + sw + 10.0, bottom_y))
        painter.end()

    def _position_near_editor(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        rows = max(1, min(len(self._entries), 9))
        height = 30 * rows + 72
        width = 460
        self.resize(width + 36, height + 36)
        top_left = parent.mapToGlobal(parent.rect().topLeft())
        x = top_left.x() + max(12, (parent.width() - width) // 2)
        y = top_left.y() + 64
        self.move(x, y)
