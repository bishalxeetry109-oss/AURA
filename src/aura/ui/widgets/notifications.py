"""VS Code-style notification toasts anchored above the status bar."""
from __future__ import annotations

from aura.ui.motion import animate_property, fade_in, fade_window, motion_allowed
from aura.ui.qt import (
    QColor,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    Qt,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.file_icons import ui_icon

_KIND_ICONS = {
    "info": ("info", "accent"),
    "success": ("check", "success"),
    "warning": ("alert", "warning"),
    "error": ("alert", "error"),
}


class NotificationToast(QFrame):
    """One transient notification card with icon, title, body and close."""

    closed = Signal(object)

    def __init__(
        self,
        title: str,
        body: str = "",
        *,
        kind: str = "info",
        timeout_ms: int = 5000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("notificationToast")
        self.setProperty("kind", kind)
        elev = QGraphicsDropShadowEffect(self)
        elev.setBlurRadius(28)
        elev.setOffset(0, 8)
        elev.setColor(QColor(0, 0, 0, 140))
        self.setGraphicsEffect(elev)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 6, 8)
        lay.setSpacing(8)

        icon_name, tone = _KIND_ICONS.get(kind, _KIND_ICONS["info"])
        color = str(active_tokens().get(tone) or "#989aa3")
        icon = QLabel(self)
        icon.setObjectName("toastIcon")
        icon.setFixedSize(16, 16)
        pixmap = ui_icon(icon_name, color, size=14).pixmap(14, 14)
        if not pixmap.isNull():
            icon.setPixmap(pixmap)
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("toastTitle")
        self.title_label.setWordWrap(True)
        col.addWidget(self.title_label)
        self.body_label = QLabel(body, self)
        self.body_label.setObjectName("toastBody")
        self.body_label.setWordWrap(True)
        self.body_label.setVisible(bool(body))
        col.addWidget(self.body_label)
        lay.addLayout(col, 1)

        self.close_button = QToolButton(self)
        self.close_button.setObjectName("toastClose")
        self.close_button.setText("\u2715")
        self.close_button.setToolTip("Dismiss notification")
        self.close_button.setAutoRaise(True)
        self.close_button.setFixedSize(18, 18)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.dismiss)
        lay.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        if timeout_ms > 0:
            self._timer.timeout.connect(self.dismiss)
            self._timer.start(timeout_ms)

    def dismiss(self) -> None:
        self._timer.stop()
        self.closed.emit(self)
        self.deleteLater()


class NotificationCenter(QDialog):
    """VS Code-style notification centre with per-item dismiss and Clear All."""

    dismissed = Signal(object)
    clear_requested = Signal()

    def __init__(self, entries: list[dict] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notificationCenter")
        self.setWindowTitle("Notifications")
        self.setModal(True)
        self.resize(420, 460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(10)

        header_bar = QFrame(self)
        header_bar.setObjectName("notificationCenterHeader")
        header = QHBoxLayout(header_bar)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        title = QLabel("Notifications", header_bar)
        title.setObjectName("notificationCenterTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel("", header_bar)
        self.count_label.setObjectName("notificationCenterCount")
        header.addWidget(self.count_label)
        outer.addWidget(header_bar)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("notificationCenterScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._host = QWidget(self._scroll)
        self._host.setObjectName("notificationCenterList")
        self._list_layout = QVBoxLayout(self._host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(6)
        self._list_layout.addStretch(1)
        self._scroll.setWidget(self._host)
        outer.addWidget(self._scroll, 1)

        footer_bar = QFrame(self)
        footer_bar.setObjectName("notificationCenterFooter")
        footer = QHBoxLayout(footer_bar)
        footer.setContentsMargins(0, 0, 0, 0)
        footer.setSpacing(8)
        self.empty_label = QLabel("No notifications", footer_bar)
        self.empty_label.setObjectName("notificationCenterEmpty")
        footer.addWidget(self.empty_label)
        footer.addStretch(1)
        self.clear_button = QPushButton("Clear All", footer_bar)
        self.clear_button.setObjectName("notificationCenterClear")
        self.clear_button.clicked.connect(self._on_clear)
        footer.addWidget(self.clear_button)
        outer.addWidget(footer_bar)

        self.set_entries(entries or [])

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        parent = self.parentWidget()
        config_service = getattr(getattr(parent, "state", None), "config_service", None)
        if motion_allowed(config_service):
            fade_window(self, 160)

    def set_entries(self, entries: list[dict]) -> None:
        self._entries = list(entries)
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        for entry in self._entries:
            self._list_layout.insertWidget(
                self._list_layout.count() - 1, self._build_row(entry)
            )
        count = len(self._entries)
        self.count_label.setText(f"{count} item{'s' if count != 1 else ''}" if count else "")
        self.empty_label.setVisible(count == 0)
        self.clear_button.setEnabled(count > 0)

    def _build_row(self, entry: dict) -> QWidget:
        card = QFrame(self._host)
        card.setObjectName("notificationCenterItem")
        kind = str(entry.get("kind") or "info")
        card.setProperty("kind", kind)
        lay = QHBoxLayout(card)
        lay.setContentsMargins(8, 6, 6, 6)
        lay.setSpacing(8)

        icon_name, tone = _KIND_ICONS.get(kind, _KIND_ICONS["info"])
        color = str(active_tokens().get(tone) or "#989aa3")
        icon = QLabel(card)
        icon.setObjectName("notificationCenterIcon")
        icon.setFixedSize(16, 16)
        pixmap = ui_icon(icon_name, color, size=14).pixmap(14, 14)
        if not pixmap.isNull():
            icon.setPixmap(pixmap)
        lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        title = QLabel(str(entry.get("title") or ""), card)
        title.setObjectName("notificationCenterItemTitle")
        title.setWordWrap(True)
        col.addWidget(title)
        body_text = str(entry.get("body") or "")
        if body_text:
            body = QLabel(body_text, card)
            body.setObjectName("notificationCenterItemBody")
            body.setWordWrap(True)
            col.addWidget(body)
        meta = " · ".join(part for part in (kind.capitalize(), str(entry.get("time") or "")) if part)
        stamp = QLabel(meta, card)
        stamp.setObjectName("notificationCenterItemTime")
        col.addWidget(stamp)
        lay.addLayout(col, 1)

        dismiss = QToolButton(card)
        dismiss.setObjectName("notificationCenterDismiss")
        dismiss.setText("\u2715")
        dismiss.setToolTip("Dismiss notification")
        dismiss.setAutoRaise(True)
        dismiss.setFixedSize(18, 18)
        dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss.clicked.connect(lambda _checked=False, e=entry: self._dismiss(e))
        lay.addWidget(dismiss, 0, Qt.AlignmentFlag.AlignTop)
        return card

    def _dismiss(self, entry: dict) -> None:
        self.dismissed.emit(entry)
        self.set_entries([e for e in self._entries if e is not entry])

    def _on_clear(self) -> None:
        self.clear_requested.emit()
        self.set_entries([])


class ToastStack(QWidget):
    """Bottom-right stack of up to four active toasts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toastStack")
        self._toasts: list[NotificationToast] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.hide()

    def push(
        self,
        title: str,
        body: str = "",
        kind: str = "info",
        timeout_ms: int = 5000,
    ) -> NotificationToast:
        while len(self._toasts) >= 4:
            oldest = self._toasts[0]
            self._toasts.remove(oldest)
            oldest.dismiss()
        was_hidden = not self.isVisible()
        toast = NotificationToast(title, body, kind=kind, timeout_ms=timeout_ms, parent=self)
        toast.closed.connect(self._remove)
        self.layout().addWidget(toast)
        self._toasts.append(toast)
        self.show()
        self.raise_()
        self.reposition()
        parent = self.parentWidget()
        config_service = getattr(getattr(parent, "state", None), "config_service", None)
        if motion_allowed(config_service):
            if was_hidden:
                fade_in(self, 180)
            target = max(toast.height(), 44)
            toast.setMaximumHeight(0)
            animation = animate_property(
                toast,
                toast,
                b"maximumHeight",
                0,
                target,
                190,
                key="_kali_growth_animation",
                on_finished=lambda: toast.setMaximumHeight(16777215),
            )
            if animation is None:
                toast.setMaximumHeight(16777215)
        return toast

    def _remove(self, toast: NotificationToast) -> None:
        if toast in self._toasts:
            self._toasts.remove(toast)
        if not self._toasts:
            self.hide()
        else:
            self.reposition()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None or not self._toasts:
            return
        width = 340
        heights: list[int] = []
        for toast in self._toasts:
            toast.setFixedWidth(width)
            height_for_toast = toast.heightForWidth(width)
            if height_for_toast <= 0:
                height_for_toast = toast.sizeHint().height()
            toast.setFixedHeight(max(height_for_toast, 44))
            heights.append(toast.height())
        height = sum(heights) + 8 * (len(self._toasts) - 1)
        self.resize(width, height)
        status_height = 0
        status_bar = getattr(parent, "statusBar", None)
        if callable(status_bar):
            bar = status_bar()
            if bar is not None and bar.isVisible():
                status_height = bar.height()
        margin = 16
        x = max(0, parent.width() - self.width() - margin)
        y = max(0, parent.height() - self.height() - status_height - margin)
        self.move(x, y)
