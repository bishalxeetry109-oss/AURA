"""Painted 3D shelf for the session history dialog.

The dialog relies on QTableWidget's model, item and selection contract, so the
upgrade overrides painting instead of replacing the table: every row is drawn
as a raised glass slab from the shared material system underneath the native
item text. Hover lifts the row and fires one sheen sweep; a populate pulse
sends a single accent light band across the shelf.
"""
from __future__ import annotations

from typing import Any

from aura.ui.qt import (
    QAbstractItemView,
    QEasingCurve,
    QFont,
    QFontMetrics,
    QHeaderView,
    QModelIndex,
    QPainter,
    QRectF,
    QSize,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    Qt,
    QTableWidget,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.sidebar_3d import paint_glass_slab, qcolor, with_alpha

ROW_HEIGHT = 58


class HistoryShelfDelegate(QStyledItemDelegate):
    """Draws cell text over the painted slabs with the shared type scale."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(int(option.rect.width()), ROW_HEIGHT)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        tokens = active_tokens()
        text_color = qcolor(tokens.get("text"), "#e8e9ee")
        muted = qcolor(tokens.get("text_muted"), "#989aa3")
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        column = index.column()
        value = str(index.data(Qt.ItemDataRole.DisplayRole) or "")

        font = QFont("Plus Jakarta Sans")
        if column == 0:
            font.setPixelSize(13)
            font.setWeight(QFont.Weight.DemiBold)
        else:
            font.setPixelSize(12)
            font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)

        rect = QRectF(option.rect).adjusted(16.0, 0.0, -16.0, 0.0)
        metrics = QFontMetrics(font)
        elided = metrics.elidedText(value, Qt.TextElideMode.ElideRight, int(rect.width()))
        if column == 0:
            painter.setPen(text_color)
        else:
            painter.setPen(with_alpha(text_color if selected else muted, 0.95 if hovered else 0.86))
        painter.drawText(
            rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            elided,
        )
        painter.restore()


class HistoryShelfView(QTableWidget):
    """A QTableWidget whose rows read as raised glass slabs."""

    def __init__(self, rows: int = 0, columns: int = 4, parent: QWidget | None = None) -> None:
        super().__init__(rows, columns, parent)
        self.setObjectName("historyShelf")
        self.setShowGrid(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.viewport().setMouseTracking(True)
        self.setItemDelegate(HistoryShelfDelegate(self))
        self._animated = True
        self._hover_row = -1
        self._hover = 0.0
        self._sheen: float | None = None
        self._pulse: float | None = None
        self._flash_row = -1
        self._flash: float | None = None

        self._hover_anim = QVariantAnimation(self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hover_anim.valueChanged.connect(self._on_hover_value)

        self._sheen_anim = QVariantAnimation(self)
        self._sheen_anim.setDuration(420)
        self._sheen_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._sheen_anim.setStartValue(0.0)
        self._sheen_anim.setEndValue(1.0)
        self._sheen_anim.valueChanged.connect(self._on_sheen_value)
        self._sheen_anim.finished.connect(self._clear_sheen)

        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setDuration(520)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.valueChanged.connect(self._on_pulse_value)
        self._pulse_anim.finished.connect(self._clear_pulse)

        self._flash_anim = QVariantAnimation(self)
        self._flash_anim.setDuration(460)
        self._flash_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._flash_anim.setStartValue(0.0)
        self._flash_anim.setEndValue(1.0)
        self._flash_anim.valueChanged.connect(self._on_flash_value)
        self._flash_anim.finished.connect(self._clear_flash)

    # -- motion -------------------------------------------------------------
    def set_animated(self, on: bool) -> None:
        self._animated = bool(on)
        if not self._animated:
            for anim in (self._hover_anim, self._sheen_anim, self._pulse_anim, self._flash_anim):
                anim.stop()
            self._hover = 0.0
            self._sheen = None
            self._pulse = None
            self._flash_row = -1
            self._flash = None
        self.viewport().update()

    def is_animated(self) -> bool:
        return self._animated

    def pulse(self) -> None:
        """Send one accent light sweep across the shelf after a reload."""
        if not self._animated or self.rowCount() <= 0:
            self._pulse = None
            return
        self._pulse_anim.stop()
        self._pulse_anim.start()
        self.viewport().update()

    def _on_hover_value(self, value: Any) -> None:
        self._hover = float(value)
        self.viewport().update()

    def _on_sheen_value(self, value: Any) -> None:
        self._sheen = float(value)
        self.viewport().update()

    def _clear_sheen(self) -> None:
        if self._hover <= 0.01:
            self._sheen = None
        self.viewport().update()

    def _on_pulse_value(self, value: Any) -> None:
        self._pulse = float(value)
        self.viewport().update()

    def _clear_pulse(self) -> None:
        self._pulse = None
        self.viewport().update()

    def flashed_row(self) -> int:
        return self._flash_row

    def flash_row(self, row: int) -> None:
        """Lift and flash one row, e.g. after it was pinned to the top."""
        self._flash_anim.stop()
        if row < 0 or row >= self.rowCount():
            self._flash_row = -1
            self._flash = None
            self.viewport().update()
            return
        self._flash_row = row
        if self._animated:
            self._flash = 0.0
            self._flash_anim.start()
        else:
            self._flash = None
        self.viewport().update()

    def _on_flash_value(self, value: Any) -> None:
        self._flash = float(value)
        self.viewport().update()

    def _clear_flash(self) -> None:
        self._flash_row = -1
        self._flash = None
        self.viewport().update()

    # -- hover --------------------------------------------------------------
    def hovered_row(self) -> int:
        return self._hover_row

    def set_hover_row(self, row: int) -> None:
        """Set the hovered row and fire the lift + one sheen sweep."""
        if row == self._hover_row:
            return
        self._hover_anim.stop()
        if row < 0 or row >= self.rowCount():
            self._hover_row = -1
            self._hover = 0.0
            self._sheen = None
            self._sheen_anim.stop()
            self.viewport().update()
            return
        self._hover_row = row
        if self._animated:
            self._hover = 0.0
            self._hover_anim.setStartValue(0.0)
            self._hover_anim.setEndValue(1.0)
            self._hover_anim.start()
            self._sheen = 0.0
            self._sheen_anim.stop()
            self._sheen_anim.start()
        else:
            self._hover = 1.0
        self.viewport().update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        row = self.rowAt(int(event.position().y())) if hasattr(event, "position") else -1
        self.set_hover_row(row)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self.set_hover_row(-1)
        super().leaveEvent(event)

    # -- painting -----------------------------------------------------------
    def _row_selected(self, row: int) -> bool:
        model = self.selectionModel()
        if model is None:
            return False
        return model.isRowSelected(row, QModelIndex())

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        tokens = active_tokens()
        viewport = self.viewport().rect()
        for row in range(self.rowCount()):
            rect = self.visualRect(self.model().index(row, 0))
            if rect.isNull() or not viewport.intersects(rect):
                continue
            hovered = row == self._hover_row
            selected = self._row_selected(row)
            lift = 0.0
            sheen: float | None = None
            if hovered:
                lift = min(1.0, 0.22 + 0.78 * self._hover)
                sheen = self._sheen
            elif selected:
                lift = 0.26
            if self._pulse is not None and not hovered:
                sheen = self._pulse
            if row == self._flash_row and self._flash is not None:
                lift = max(lift, 0.85 * (1.0 - self._flash))
                sheen = self._flash
            body = QRectF(rect.left() + 1.0, rect.top(), max(0.0, viewport.width() - 2.0), rect.height())
            paint_glass_slab(
                painter,
                body,
                tokens,
                radius=14.0,
                lift=lift,
                active=selected,
                sheen=sheen,
            )
        painter.end()
        super().paintEvent(event)
