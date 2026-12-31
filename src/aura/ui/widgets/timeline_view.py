"""VS Code-style Timeline view for the active file."""
from __future__ import annotations

from datetime import datetime

from aura.ui.qt import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSize,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.diff_view import DiffView
from aura.ui.widgets.living_chrome import attach_pointer_light
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

_TimelineItemDelegate = CompactRowDelegate


def _format_when(timestamp: float) -> str:
    if not timestamp:
        return ""
    try:
        moment = datetime.fromtimestamp(timestamp)
    except (OSError, OverflowError, ValueError):
        return ""
    return moment.strftime("%b %d, %H:%M")


class TimelineView(QWidget):
    """Collapsible list of local saves and git commits for the active file."""

    entry_activated = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("timelineSection")
        self._collapsed = False
        self._events: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        header_row = QWidget(self)
        header_row.setObjectName("timelineHeaderRow")
        h = QHBoxLayout(header_row)
        h.setContentsMargins(6, 1, 8, 1)
        h.setSpacing(2)
        self.header_button = QToolButton(header_row)
        self.header_button.setObjectName("timelineHeader")
        self.header_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_button.setToolTip("Toggle Timeline")
        self.header_button.clicked.connect(self._toggle_collapsed)
        h.addWidget(self.header_button)
        h.addStretch(1)
        self.count_label = QLabel("", header_row)
        self.count_label.setObjectName("timelineCount")
        h.addWidget(self.count_label)
        lay.addWidget(header_row)

        self.list = QListWidget(self)
        self.list.setObjectName("timelineList")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setIconSize(QSize(14, 14))
        self.list.setMouseTracking(True)
        self.list.setItemDelegate(_TimelineItemDelegate(self.list))
        self.list.itemClicked.connect(self._on_item_clicked)
        self.list.itemActivated.connect(self._on_item_clicked)
        lay.addWidget(self.list)
        self.setVisible(False)

    def _toggle_collapsed(self) -> None:
        collapsed = not self._collapsed
        if collapsed:
            from aura.ui.widgets.section_motion import play_collapse_ghost

            play_collapse_ghost(self.parentWidget() or self.window(), self.list)
        self._collapsed = collapsed
        self.list.setVisible(not self._collapsed)
        self._refresh_header()

    def _refresh_header(self) -> None:
        chevron = "\u25b8" if self._collapsed else "\u25be"
        self.header_button.setText(f"{chevron}  TIMELINE")
        self.count_label.setText(str(len(self._events)) if self._events else "")

    def set_events(self, events: list[dict]) -> None:
        """Populate from event dicts (newest first)."""
        ordered = sorted(
            (dict(event) for event in events),
            key=lambda event: float(event.get("timestamp") or 0.0),
            reverse=True,
        )
        self._events = ordered
        self.list.clear()
        for event in ordered:
            kind = str(event.get("kind") or "local")
            title = str(event.get("title") or "")
            when = _format_when(float(event.get("timestamp") or 0.0))
            glyph = "\u25c6" if kind == "git" else "\u25cf"
            suffix = f"   {when}" if when else ""
            item = QListWidgetItem(f"{glyph}  {title}{suffix}")
            detail = str(event.get("detail") or "")
            item.setToolTip(f"{title}\n{detail}" if detail else title)
            item.setData(Qt.ItemDataRole.UserRole, event)
            self.list.addItem(item)
        self.setVisible(bool(self._events))
        self._refresh_header()

    def events(self) -> list[dict]:
        return list(self._events)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        event = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(event, dict):
            self.entry_activated.emit(event)


class VersionDiffDialog(QDialog):
    """Diff between a historical version and today's file, with restore."""

    def __init__(
        self,
        parent: QWidget | None,
        *,
        path: str,
        title: str,
        old_label: str,
        old_text: str,
        new_label: str,
        new_text: str,
        can_restore: bool = True,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Timeline — {path}")
        self.setObjectName("timelineDiffDialog")
        self.resize(920, 640)
        self.restore_requested = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        header_card = QFrame(self)
        header_card.setObjectName("timelineDiffHeader")
        header_lay = QVBoxLayout(header_card)
        header_lay.setContentsMargins(14, 10, 14, 10)
        header_lay.setSpacing(3)
        heading = QLabel(title, header_card)
        heading.setObjectName("timelineDiffTitle")
        heading.setWordWrap(True)
        header_lay.addWidget(heading)

        labels = QLabel(f"\u25c0 {old_label}      \u25b6 {new_label}", header_card)
        labels.setObjectName("timelineDiffLabels")
        header_lay.addWidget(labels)
        layout.addWidget(header_card)
        self._header_light = attach_pointer_light(header_card)

        diff = DiffView(self)
        diff.setObjectName("timelineDiffView")
        diff.setMaximumHeight(16777215)
        diff.set_diff(old_text, new_text)
        layout.addWidget(diff, 1)

        buttons = QDialogButtonBox(self)
        if can_restore:
            restore = buttons.addButton(
                "Restore This Version", QDialogButtonBox.ButtonRole.AcceptRole
            )
            restore.setProperty("primary", True)
            restore.clicked.connect(self._restore)
        close = buttons.addButton(QDialogButtonBox.StandardButton.Close)
        close.clicked.connect(self.reject)
        layout.addWidget(buttons)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _restore(self) -> None:
        self.restore_requested = True
        self.accept()
