"""The About KALI dialog: the logo's home surface.

A frameless glass card carrying the animated prism-K emblem, the product
name with its version chip, the tagline and the one-line description. It
follows the active theme tokens and closes on Escape, the Close button or a
click outside its bounds.
"""
from __future__ import annotations

from typing import Any

from aura import __version__
from aura.branding import APP_DESCRIPTION, APP_DISPLAY_NAME, APP_TAGLINE
from aura.ui.qt import (
    QBrush,
    QColor,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPointF,
    QPushButton,
    QRectF,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.brand_mark import CrystalMark


class AboutDialog(QDialog):
    """Frameless brand card shown from Help → About."""

    def __init__(self, parent: QWidget | None = None, tokens: dict[str, Any] | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kaliAbout")
        self.setWindowTitle(f"About {APP_DISPLAY_NAME}")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedSize(560, 316)
        self._tokens = dict(tokens or active_tokens())
        self._drag_offset = None

        text = str(self._tokens.get("text") or "#e8e9ee")
        muted = str(self._tokens.get("text_muted") or "#989aa3")
        accent = str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8b5cf6")

        root = QHBoxLayout(self)
        root.setContentsMargins(30, 28, 26, 24)
        root.setSpacing(22)

        self.mark = CrystalMark(self._tokens, size=112, parent=self)
        self.mark.setObjectName("aboutMark")
        root.addWidget(self.mark, 0, Qt.AlignmentFlag.AlignTop)

        column = QVBoxLayout()
        column.setSpacing(6)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title_label = QLabel(APP_DISPLAY_NAME, self)
        self.title_label.setObjectName("aboutTitle")
        self.title_label.setStyleSheet(
            f"color: {text}; font-size: 19pt; font-weight: 700; background: transparent; border: none;"
        )
        title_row.addWidget(self.title_label)
        self.version_label = QLabel(f"v{__version__}", self)
        self.version_label.setObjectName("aboutVersion")
        self.version_label.setStyleSheet(
            f"color: {muted}; font-size: 8.5pt; font-weight: 600;"
            f" padding: 2px 8px; border: 1px solid {accent}; border-radius: 8px; background: transparent;"
        )
        title_row.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignVCenter)
        title_row.addStretch(1)
        column.addLayout(title_row)

        self.tagline_label = QLabel(APP_TAGLINE, self)
        self.tagline_label.setObjectName("aboutTagline")
        self.tagline_label.setStyleSheet(
            f"color: {accent}; font-size: 10.5pt; font-weight: 600; background: transparent; border: none;"
        )
        column.addWidget(self.tagline_label)

        self.description_label = QLabel(
            f"{APP_DESCRIPTION}\nEditor, agent, terminal, git, multi-model.", self
        )
        self.description_label.setObjectName("aboutDescription")
        self.description_label.setWordWrap(True)
        self.description_label.setStyleSheet(
            f"color: {muted}; font-size: 9.5pt; background: transparent; border: none;"
        )
        column.addWidget(self.description_label)
        column.addStretch(1)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        self.close_button = QPushButton("Close", self)
        self.close_button.setObjectName("aboutClose")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setStyleSheet(
            f"QPushButton {{ color: {text}; background: transparent; border: 1px solid {accent};"
            f" border-radius: 8px; padding: 5px 18px; font-size: 9pt; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {accent}; color: #ffffff; }}"
        )
        self.close_button.setDefault(True)
        self.close_button.clicked.connect(self.accept)
        close_row.addWidget(self.close_button)
        column.addLayout(close_row)
        root.addLayout(column, 1)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.close_button.setFocus()
        host = self.parentWidget()
        if host is not None:
            center = host.mapToGlobal(host.rect().center())
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = 20.0
        path = QPainterPath()
        path.addRoundedRect(card, radius, radius)
        light = QColor(str(self._tokens.get("bg") or "#121316")).lightness() > 128
        bg = QLinearGradient(card.topLeft(), card.bottomRight())
        if light:
            bg.setColorAt(0.0, QColor(255, 255, 255, 248))
            bg.setColorAt(1.0, QColor(236, 241, 252, 244))
        else:
            bg.setColorAt(0.0, QColor(40, 36, 80, 248))
            bg.setColorAt(0.55, QColor(22, 22, 46, 246))
            bg.setColorAt(1.0, QColor(14, 14, 30, 246))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bg))
        painter.drawPath(path)

        accent = QColor(str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8b5cf6"))
        rim = QLinearGradient(card.topLeft(), card.bottomRight())
        top = QColor(255, 255, 255, 150 if light else 120)
        mid = QColor(accent)
        mid.setAlpha(60 if light else 90)
        rim.setColorAt(0.0, top)
        rim.setColorAt(0.5, mid)
        rim.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 150 if light else 120))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(rim), 1.3))
        painter.drawPath(path)

        lip = QLinearGradient(card.left(), 0.0, card.right(), 0.0)
        lip.setColorAt(0.0, QColor(255, 255, 255, 0))
        lip.setColorAt(0.35, QColor(255, 255, 255, 150 if light else 96))
        lip.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(QPen(QBrush(lip), 1.2))
        lip_y = card.top() + 2.0
        painter.drawLine(QPointF(card.left() + radius, lip_y), QPointF(card.right() - radius, lip_y))
        painter.end()
