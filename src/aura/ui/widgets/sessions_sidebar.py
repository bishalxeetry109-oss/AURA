"""Devin-style sessions sidebar for the agent workspace page.

Lists recent agent sessions for the open workspace with a prominent
New Session button, mirroring the web IDE's sessions panel.
"""
from __future__ import annotations

import json
import random
import time

from aura.storage.db import SessionRecord
from aura.ui.qt import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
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


class SessionsSidebar(QWidget):
    """Recent sessions list with a New Session action."""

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
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setSpacing(4)
        header_label = QLabel("Sessions")
        header_label.setObjectName("sessionsHeader")
        header.addWidget(header_label)
        header.addStretch(1)

        self.export_button = QToolButton()
        self.export_button.setObjectName("sessionsToolButton")
        self.export_button.setText("⤓")
        self.export_button.setToolTip("Export sessions as JSON")
        self.export_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.export_button.clicked.connect(self._export_json)
        header.addWidget(self.export_button)

        self.import_button = QToolButton()
        self.import_button.setObjectName("sessionsToolButton")
        self.import_button.setText("⤒")
        self.import_button.setToolTip("Import sessions from JSON")
        self.import_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.import_button.clicked.connect(self._import_json)
        header.addWidget(self.import_button)
        layout.addLayout(header)

        self.new_button = QPushButton("＋  New session")
        self.new_button.setObjectName("sessionsNewButton")
        self.new_button.clicked.connect(self.new_session_requested.emit)
        layout.addWidget(self.new_button)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("sessionsSearch")
        self.search_edit.setPlaceholderText("Search sessions…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self.search_edit)

        recent_label = QLabel("Recent")
        recent_label.setObjectName("sessionsRecentLabel")
        layout.addWidget(recent_label)

        self.list = QListWidget()
        self.list.setObjectName("sessionsList")
        self.list.itemActivated.connect(self._on_item_activated)
        self.list.itemClicked.connect(self._on_item_activated)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.list, 1)

        self.empty_label = QLabel("No sessions yet.")
        self.empty_label.setObjectName("sessionsEmptyLabel")
        layout.addWidget(self.empty_label)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 0, 0, 0)
        footer.setSpacing(4)
        self.footer_label = QLabel("")
        self.footer_label.setObjectName("sessionsEmptyLabel")
        footer.addWidget(self.footer_label, 1)
        self.clear_button = QToolButton()
        self.clear_button.setObjectName("sessionsToolButton")
        self.clear_button.setText("🗑")
        self.clear_button.setToolTip("Delete all sessions for this workspace")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.clicked.connect(self._clear_all)
        footer.addWidget(self.clear_button)
        layout.addLayout(footer)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        session_id = str(item.data(0x0100) or "")  # Qt.ItemDataRole.UserRole
        if session_id:
            self._active_id = session_id
            self.session_selected.emit(session_id)

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(bool(needle) and needle not in item.text().lower())

    def set_active(self, session_id: str) -> None:
        self._active_id = session_id
        for row in range(self.list.count()):
            item = self.list.item(row)
            selected = str(item.data(0x0100) or "") == session_id
            item.setSelected(selected)
            font = item.font()
            font.setBold(selected)
            item.setFont(font)

    def refresh(self, storage, workspace_root: str) -> None:
        """Reload the recent-session list for the given workspace root."""
        self.list.clear()
        records = []
        if storage is not None and workspace_root:
            try:
                records = storage.list_sessions(workspace_root)
            except Exception:
                records = []
        self._storage = storage
        self._workspace_root = workspace_root
        self._records = [r for r in records if not r.archived]
        self.empty_label.setVisible(not self._records)
        self.list.setVisible(bool(self._records))
        total = len(self._records)
        self.footer_label.setText(
            f"{total} session{'s' if total != 1 else ''} · stored locally" if total else ""
        )
        self.clear_button.setEnabled(total > 0)
        for record in self._records[:40]:
            title = record.title or "Untitled session"
            count = len(record.messages or [])
            when = _relative_time(record.updated_at)
            meta = f"{when} · {count} messages"
            flags = []
            if record.pinned:
                flags.append("Pinned")
            if record.id == self._active_id:
                flags.append("Active")
            if flags:
                meta += " · " + " · ".join(flags)
            item = QListWidgetItem(f"{title}\n{meta}")
            item.setToolTip(record.id)
            item.setData(0x0100, record.id)
            self.list.addItem(item)
        if self._active_id:
            self.set_active(self._active_id)

    # -- export / import / clear-all (D6/G10) -----------------------------
    def _export_json(self) -> None:
        if not getattr(self, "_records", []):
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Sessions", "kali-sessions.json", "JSON (*.json)"
        )
        if not path:
            return
        payload = []
        for record in self._records:
            payload.append(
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
            )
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
        if self._storage is None or not getattr(self, "_records", []):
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

    def _record_for(self, session_id: str):
        if self._storage is None or not self._workspace_root:
            return None
        try:
            return self._storage.load_session(session_id)
        except Exception:
            return None

    def _show_context_menu(self, pos) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        session_id = str(item.data(0x0100) or "")
        record = self._record_for(session_id)
        if record is None or self._storage is None:
            return
        menu = QMenu(self)
        menu.addAction("Open", lambda: self.session_selected.emit(record.id))
        menu.addAction("Rename...", lambda: self._rename(record))
        menu.addAction(
            "Unpin" if record.pinned else "Pin",
            lambda: self._set_pinned(record, not record.pinned),
        )
        menu.addAction("Fork", lambda: self._fork(record))
        menu.addAction("Delete", lambda: self._delete(record))
        menu.exec(self.list.mapToGlobal(pos))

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
        self._storage.delete_session(record.id)
        if self._active_id == record.id:
            self._active_id = ""
        self.sessions_changed.emit()
