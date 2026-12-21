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
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QKeySequence,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPoint,
    QPushButton,
    QShortcut,
    QtCore,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.file_icons import ui_icon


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
        self.setProperty("active", "true" if record.id == active_id else "false")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 6, 3)
        layout.setSpacing(4)

        self.accent = QFrame()
        self.accent.setObjectName("sessionAccent")
        self.accent.setFixedWidth(3)
        layout.addWidget(self.accent)

        content = QVBoxLayout()
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(1)

        title = QLabel(record.title or "Untitled session")
        title.setObjectName("sessionTitle")
        title.setWordWrap(True)
        title.setMaximumHeight(26)
        content.addWidget(title)

        meta = f"{record.mode or 'agent'} · {len(record.messages or [])} msg" 
        if len(record.messages or []) != 1:
            meta += "s"
        meta += f" · {_relative_time(record.updated_at)}"
        detail = QLabel(meta)
        detail.setObjectName("sessionMeta")
        detail.setWordWrap(True)
        content.addWidget(detail)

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
        more_icon = ui_icon("more", "#8b8e96", size=14)
        if not more_icon.isNull():
            self.more_button.setIcon(more_icon)
            self.more_button.setIconSize(QtCore.QSize(14, 14))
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

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QtCore.QEvent.Type.Enter:
            self.setProperty("hovered", "true")
            self._polish()
            self.pin_button.setVisible(True)
            self.more_button.setVisible(True)
        elif etype == QtCore.QEvent.Type.Leave:
            self.setProperty("hovered", "false")
            self._polish()
            self.pin_button.setVisible(False)
            self.more_button.setVisible(False)
        elif etype == QtCore.QEvent.Type.MouseButtonRelease:
            if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
                self.selected.emit(self.record.id)
        return super().eventFilter(obj, event)

    def _polish(self) -> None:
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def set_active(self, active_id: str) -> None:
        self.setProperty("active", "true" if self.record.id == active_id else "false")
        self._polish()


class SessionsSidebar(QWidget):
    """Recent sessions grouped by activity, with search and management."""

    session_selected = Signal(str)
    new_session_requested = Signal()
    sessions_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sessionsSidebar")
        self._active_id = ""
        self._storage = None
        self._workspace_root = ""
        self._records: list = []
        self._rows: dict[str, SessionRow] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 6, 4)
        layout.setSpacing(5)

        header = QHBoxLayout()
        header.setSpacing(4)
        header_label = QLabel("Chats")
        header_label.setObjectName("sessionsHeader")
        header.addWidget(header_label)
        header.addStretch(1)
        self.count_label = QLabel("0")
        self.count_label.setObjectName("sessionsCount")
        self.count_label.setToolTip("Saved chats for this workspace")
        header.addWidget(self.count_label)
        layout.addLayout(header)

        self.new_button = QPushButton("+  New chat")
        self.new_button.setObjectName("sessionsNewButton")
        self.new_button.setToolTip("New chat (Ctrl+N)")
        self.new_button.clicked.connect(self.new_session_requested.emit)
        layout.addWidget(self.new_button)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("sessionsSearch")
        self.search_edit.setPlaceholderText("Search chats…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._rebuild)
        layout.addWidget(self.search_edit)

        self.search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self.search_shortcut.activated.connect(self._focus_search)
        self.new_shortcut = QShortcut(QKeySequence("Ctrl+N"), self)
        self.new_shortcut.activated.connect(self.new_session_requested.emit)

        self.scroll = QWidget()
        self.scroll.setObjectName("sessionsScroll")
        self.scroll_layout = QVBoxLayout(self.scroll)
        self.scroll_layout.setContentsMargins(0, 0, 0, 0)
        self.scroll_layout.setSpacing(4)
        self.scroll_layout.addStretch(1)

        self.container = QWidget()
        self.container_layout = QVBoxLayout(self.container)
        self.container_layout.setContentsMargins(0, 0, 0, 0)
        self.container_layout.setSpacing(4)
        self.scroll_layout.insertWidget(0, self.container, 1)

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

        layout.addWidget(self.scroll, 1)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 0, 0)
        footer.setSpacing(2)
        self.footer_label = QLabel("")
        self.footer_label.setObjectName("sessionsFooterLabel")
        footer.addWidget(self.footer_label, 1)
        self.version_label = QLabel("KALI v1.0.0")
        self.version_label.setObjectName("sessionsVersion")
        footer.addWidget(self.version_label)
        self.export_button = QToolButton()
        self.export_button.setObjectName("sessionsToolButton")
        export_icon = ui_icon("download", "#8b8e96", size=14)
        if not export_icon.isNull():
            self.export_button.setIcon(export_icon)
            self.export_button.setIconSize(QtCore.QSize(14, 14))
        self.export_button.setToolTip("Export sessions as JSON")
        self.export_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self._export_json)
        footer.addWidget(self.export_button)
        self.import_button = QToolButton()
        self.import_button.setObjectName("sessionsToolButton")
        import_icon = ui_icon("upload", "#8b8e96", size=14)
        if not import_icon.isNull():
            self.import_button.setIcon(import_icon)
            self.import_button.setIconSize(QtCore.QSize(14, 14))
        self.import_button.setToolTip("Import sessions from JSON")
        self.import_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.import_button.clicked.connect(self._import_json)
        footer.addWidget(self.import_button)
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("sessionsToolButton")
        clear_icon = ui_icon("trash", "#8b8e96", size=14)
        if not clear_icon.isNull():
            self.clear_button.setIcon(clear_icon)
            self.clear_button.setIconSize(QtCore.QSize(14, 14))
        self.clear_button.setToolTip("Delete all sessions for this workspace")
        self.clear_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self._clear_all)
        footer.addWidget(self.clear_button)
        layout.addLayout(footer)

    def _focus_search(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _rebuild(self, *_args) -> None:
        self._clear_layout(self.container_layout)
        self._rows.clear()

        records = [r for r in self._records if not r.archived]
        needle = self.search_edit.text().strip().lower()
        if needle:
            records = [
                r
                for r in records
                if needle in (r.title or "").lower()
                or needle in str(r.mode or "").lower()
                or any(needle in str(m.get("content", "")) for m in (r.messages or []))
            ]
        records.sort(key=lambda r: (not r.pinned, -r.updated_at))

        if not records:
            self.container.setVisible(False)
            self.empty_label.setVisible(True)
            if needle:
                self.empty_label.setText("No matching chats.")
            else:
                self.empty_label.setText("No sessions yet.")
            self.empty_action.setVisible(not needle)
            self.count_label.setText("0")
            self.footer_label.setText("0 sessions · stored locally")
            self.clear_button.setEnabled(False)
            return

        self.container.setVisible(True)
        self.empty_label.setVisible(False)
        self.empty_action.setVisible(False)
        self.count_label.setText(str(len(records)))

        groups: dict[str, list] = {}
        if needle:
            groups["Results"] = records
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
            section = QWidget()
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(0, 2, 0, 0)
            section_layout.setSpacing(1)
            heading = QLabel(name.upper())
            heading.setObjectName("sessionsSectionLabel")
            section_layout.addWidget(heading)
            for record in groups[name]:
                row = SessionRow(record, self._active_id)
                row.selected.connect(self._on_row_selected)
                row.menu_requested.connect(self._show_row_menu)
                self._rows[record.id] = row
                section_layout.addWidget(row)
            self.container_layout.addWidget(section)

        self.footer_label.setText(
            f"{len(records)} session{'s' if len(records) != 1 else ''} · stored locally"
        )
        self.clear_button.setEnabled(bool(records))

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
            menu.addAction("Archive", lambda: self._archive(record))
            menu.addAction("Delete", lambda: self._delete(record))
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
        self._records = [r for r in records if not r.archived]
        if self._active_id and self._active_id not in {r.id for r in self._records}:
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

    def _archive(self, record) -> None:
        if self._storage is None:
            return
        self._storage.set_session_archived(record.id, True)
        if self._active_id == record.id:
            self._active_id = ""
        self.sessions_changed.emit()

    def _fork(self, record) -> None:
        if self._storage is None:
            return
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