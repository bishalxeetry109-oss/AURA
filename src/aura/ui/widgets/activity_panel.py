"""Live execution timeline fed by real agent events.

Rows are created only when the agent reports something. There is no timer that
invents progress, and no percentage is shown because the runtime does not
report one.
"""
from __future__ import annotations

import time

from aura.ui.qt import (
    QColor,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPainter,
    QPushButton,
    QRectF,
    QScrollArea,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.primitives import SectionHeader
from aura.ui.widgets.sidebar_3d import paint_glass_slab

_STATE_ICONS = {
    "run": ("activity", "warning"),
    "done": ("check", "success"),
    "fail": ("close", "error"),
    "wait": ("history", "text_muted"),
    "info": ("info", "text_muted"),
}


def _state_icon(state: str, tokens: dict | None = None):
    name, key = _STATE_ICONS.get(state, ("info", "text_muted"))
    palette = tokens or {}
    color = str(palette.get(key) or DEFAULT_TOKENS.get(key) or "#96989f")
    return ui_icon(name, color, size=14)


class _ActivityRow(QFrame):
    """One timeline event painted as a raised glass slab."""

    def __init__(self, state: str = "run", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._hovered = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setMouseTracking(True)

    def set_state(self, state: str) -> None:
        self._state = state
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        rect = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -3.0)
        if rect.width() <= 8.0 or rect.height() <= 8.0:
            return
        tokens = active_tokens()
        _icon, tone = _STATE_ICONS.get(self._state, _STATE_ICONS["info"])
        accent = QColor(str(tokens.get(tone) or tokens.get("accent") or "#6c94f5"))
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        paint_glass_slab(
            painter,
            rect,
            tokens,
            radius=11.0,
            lift=0.7 if self._hovered else 0.0,
            active=False,
            sheen=0.38 if self._hovered else None,
            accent=accent,
        )
        if self._hovered:
            pillar = QColor(accent)
            pillar.setAlphaF(0.92)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(pillar)
            painter.drawRoundedRect(
                QRectF(rect.left() + 1.5, rect.top() + 8.0, 2.4, max(4.0, rect.height() - 16.0)),
                1.2,
                1.2,
            )
        painter.end()


class ActivityPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens: dict = {}
        self._started_at: float | None = None
        self._rows: list[tuple[QWidget, str]] = []
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Top bar ───────────────────────────────────────────────────
        toolbar = QWidget()
        toolbar.setObjectName("panelToolbar")
        top = QHBoxLayout(toolbar)
        top.setContentsMargins(10, 6, 10, 6)
        top.setSpacing(8)
        top.addWidget(SectionHeader("Execution Timeline"))
        clear_btn = QPushButton("Clear")
        clear_btn.setObjectName("compactButton")
        clear_btn.setProperty("secondary", True)
        clear_btn.clicked.connect(self.clear)
        top.addWidget(clear_btn)
        layout.addWidget(toolbar)

        # ── Empty state ───────────────────────────────────────────────
        self.empty_container = QWidget()
        empty_layout = QVBoxLayout(self.empty_container)
        empty_layout.setContentsMargins(14, 16, 14, 16)
        self.empty = DepthEmptyState(
            "activity",
            "No activity yet",
            "Start a task in the agent workspace to see live tool and status events.",
        )
        empty_layout.addWidget(self.empty)
        empty_layout.addStretch(1)
        layout.addWidget(self.empty_container, 1)

        # ── Scroll area ───────────────────────────────────────────────
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.container = QWidget()
        self.rows = QVBoxLayout(self.container)
        self.rows.setContentsMargins(10, 8, 10, 8)
        self.rows.setSpacing(6)
        self.rows.addStretch(1)
        self.scroll.setWidget(self.container)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.scroll)
        layout.addWidget(self.scroll, 1)
        self.scroll.setVisible(False)

    # -- events --------------------------------------------------------
    def start_task(self, title: str) -> None:
        self.clear()
        self._started_at = time.monotonic()
        self.add(title, "Task submitted", "run")

    def add(self, title: str, detail: str = "", state: str = "run") -> None:
        self.empty_container.setVisible(False)
        self.scroll.setVisible(True)
        elapsed = ""
        if self._started_at is not None:
            elapsed = f"{int(time.monotonic() - self._started_at)}s"
        row = self._make_row(title, detail, state, elapsed)
        self.rows.insertWidget(self.rows.count() - 1, row)
        self._rows.append((row, state))
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def mark_last(self, state: str, detail: str = "") -> None:
        if not self._rows:
            return
        row, _ = self._rows[-1]
        if hasattr(row, "set_state"):
            row.set_state(state)
        row.setProperty("state", state)
        row.style().unpolish(row)
        row.style().polish(row)
        label = row.findChild(QLabel, "activityDetail")
        if label is not None and detail:
            label.setText(detail)
            label.setVisible(True)
        glyph = row.findChild(QLabel, "activityGlyph")
        if glyph is not None:
            icon = _state_icon(state, self._tokens)
            if not icon.isNull():
                glyph.setPixmap(icon.pixmap(14, 14))
        self._rows[-1] = (row, state)

    def clear(self) -> None:
        while self.rows.count() > 1:
            item = self.rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rows.clear()
        self._started_at = None
        self.empty_container.setVisible(True)
        self.scroll.setVisible(False)

    # -- rendering -----------------------------------------------------
    def _make_row(self, title: str, detail: str, state: str, elapsed: str) -> QWidget:
        row = _ActivityRow(state)
        row.setObjectName("activityRow")
        row.setProperty("state", state)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(10)

        glyph = QLabel("")
        glyph.setObjectName("activityGlyph")
        glyph.setFixedSize(18, 18)
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon = _state_icon(state, self._tokens)
        if not icon.isNull():
            glyph.setPixmap(icon.pixmap(14, 14))
        layout.addWidget(glyph, 0, Qt.AlignmentFlag.AlignTop)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        name = QLabel(title)
        name.setObjectName("activityTitle")
        name.setWordWrap(True)
        text_col.addWidget(name)
        detail_label = QLabel(detail)
        detail_label.setObjectName("activityDetail")
        detail_label.setWordWrap(True)
        detail_label.setVisible(bool(detail))
        text_col.addWidget(detail_label)
        layout.addLayout(text_col, 1)

        if elapsed:
            stamp = QLabel(elapsed)
            stamp.setObjectName("activityTime")
            layout.addWidget(stamp, 0, Qt.AlignmentFlag.AlignTop)
        return row

    def _color_for(self, state: str) -> str:
        if state == "done":
            return self._tokens.get("success", "#27C978")
        if state == "fail":
            return self._tokens.get("error", "#F06464")
        if state == "wait":
            return self._tokens.get("warning", "#F4B544")
        if state == "run":
            return self._tokens.get("accent", "#3478F6")
        return self._tokens.get("text_muted", "#A3ADBD")

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        empty = getattr(self, "empty", None)
        if empty is not None and hasattr(empty, "set_tokens"):
            empty.set_tokens(tokens)
        for row, state in self._rows:
            glyph = row.findChild(QLabel, "activityGlyph")
            if glyph is not None:
                glyph.setStyleSheet(f"color:{self._color_for(state)}; font-size:10pt;")
