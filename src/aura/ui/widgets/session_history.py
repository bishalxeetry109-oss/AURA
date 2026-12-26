"""Full-page session history view, mirroring the web IDE's history screen.

Provides search, Active/Pinned/Archived filter chips, and per-session
actions (open, rename, pin, archive, fork, delete) plus JSON export and
import of the whole session archive.
"""
from __future__ import annotations

import json
import random
import time

from aura.ui.qt import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.page_header import PageHeader
from aura.ui.widgets.premium_pages import (
    FLAGS_ROLE,
    META_ROLE,
    TITLE_ROLE,
    EmptyStage,
    SessionCardDelegate,
    StatPill,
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


class SessionHistoryPage(QWidget):
    """Workspace page listing saved agent sessions with management actions."""

    open_session = Signal(str)
    new_session_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("historyPage")
        self._storage = None
        self._workspace_root = ""
        self._records: list = []
        self._filter = "all"
        self._active_id = ""
        self._build_ui()

    # -- UI ---------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        self.page_header = PageHeader(
            "Saved Chat Sessions",
            "Local workspace agent history.",
            icon="history",
        )
        layout.addWidget(self.page_header)

        self.export_button = QPushButton("Export JSON")
        self.export_button.setObjectName("historyToolButton")
        self.export_button.clicked.connect(self._export_json)
        self.page_header.add_action(self.export_button)

        self.import_button = QPushButton("Import JSON")
        self.import_button.setObjectName("historyToolButton")
        self.import_button.clicked.connect(self._import_json)
        self.page_header.add_action(self.import_button)

        self.new_button = QPushButton("New Session")
        self.new_button.setProperty("primary", True)
        self.new_button.clicked.connect(self.new_session_requested.emit)
        self.page_header.add_action(self.new_button)

        self.subtitle = self.page_header.subtitle_label

        self.stats_row = QHBoxLayout()
        self.stats_row.setSpacing(10)
        self.active_pill = StatPill("Active", "0")
        self.pinned_pill = StatPill("Pinned", "0")
        self.archived_pill = StatPill("Archived", "0")
        for pill in (self.active_pill, self.pinned_pill, self.archived_pill):
            self.stats_row.addWidget(pill)
        self.stats_row.addStretch(1)
        layout.addLayout(self.stats_row)

        filter_row = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search sessions by title or message...")
        self.search_edit.setObjectName("historySearch")
        self.search_edit.setMinimumWidth(240)
        self.search_edit.textChanged.connect(self._apply_filter)
        filter_row.addWidget(self.search_edit, 1)
        filter_row.addStretch(1)

        self._filter_buttons: dict[str, QToolButton] = {}
        for key, label in (("all", "Active"), ("pinned", "Pinned"), ("archived", "Archived")):
            btn = QToolButton()
            btn.setObjectName("historyFilterButton")
            btn.setText(label)
            btn.setCheckable(True)
            btn.setChecked(key == "all")
            btn.clicked.connect(lambda _checked=False, k=key: self._set_filter(k))
            self._filter_buttons[key] = btn
            filter_row.addWidget(btn)
        layout.addLayout(filter_row)

        self.list = QListWidget()
        self.list.setObjectName("historyList")
        self.list.setItemDelegate(SessionCardDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(2)
        self.list.itemActivated.connect(self._on_item_activated)
        self.list.itemClicked.connect(self._on_item_activated)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        layout.addWidget(self.list, 1)

        self.empty_state = EmptyStage(
            "history",
            "No sessions yet",
            "Start a conversation with the agent and it will be saved here.",
            parent=self,
        )
        self.empty_new_button = QPushButton("Start a new session")
        self.empty_new_button.setProperty("primary", True)
        self.empty_new_button.clicked.connect(self.new_session_requested.emit)
        self.empty_state.add_action(self.empty_new_button)
        self.empty_label = self.empty_state.title
        layout.addWidget(self.empty_state, 1)
        self._apply_filter()

    def apply_tokens(self, tokens: dict | None = None, animated: bool | None = None) -> None:
        """Re-tint the animated hero, stat pills and empty stage for a theme."""
        self.page_header.apply_tokens(tokens, animated)
        for pill in (self.active_pill, self.pinned_pill, self.archived_pill):
            pill.set_tokens(tokens)
        self.empty_state.set_tokens(tokens)
        if animated is not None:
            self.empty_state.set_animated(animated)

    # -- data -------------------------------------------------------------
    def refresh(self, storage, workspace_root: str, active_session_id: str = "") -> None:
        self._storage = storage
        self._workspace_root = workspace_root
        self._active_id = active_session_id or self._active_id
        self._reload()

    def _reload(self) -> None:
        self._records = []
        if self._storage is not None and self._workspace_root:
            try:
                self._records = self._storage.list_sessions(self._workspace_root)
            except Exception:
                self._records = []
        self._apply_filter()

    def _set_filter(self, key: str) -> None:
        self._filter = key
        for name, btn in self._filter_buttons.items():
            btn.setChecked(name == key)
        self._apply_filter()

    def _apply_filter(self) -> None:
        query = self.search_edit.text().strip().lower()
        self.list.clear()
        visible: list = []
        for record in self._records:
            if self._filter == "pinned" and not record.pinned:
                continue
            if self._filter == "archived" and not record.archived:
                continue
            if self._filter == "all" and record.archived:
                continue
            if query:
                haystack = " ".join(
                    [record.title or "", str(record.mode or "")]
                    + [str(m.get("content", "")) for m in (record.messages or [])]
                ).lower()
                if query not in haystack:
                    continue
            visible.append(record)

        visible.sort(key=lambda r: (not r.pinned, -r.updated_at))
        for record in visible[:80]:
            title = record.title or "Untitled session"
            count = len(record.messages or [])
            meta = f"{record.mode or 'agent'} · {count} msg(s) · {_relative_time(record.updated_at)}"
            flags = []
            if record.pinned:
                flags.append("Pinned")
            if record.id == self._active_id:
                flags.append("Active")
            if flags:
                meta += " · " + " · ".join(flags)
            item = QListWidgetItem(f"{title}\n{meta}")
            item.setData(0x0100, record.id)  # Qt.ItemDataRole.UserRole
            item.setData(TITLE_ROLE, title)
            item.setData(META_ROLE, meta)
            item.setData(FLAGS_ROLE, flags)
            item.setToolTip(record.id)
            self.list.addItem(item)
        self.list.setVisible(bool(visible))
        self.empty_state.setVisible(not visible)
        if not visible:
            if not self._records:
                self.empty_state.set_content(
                    "No sessions yet",
                    "Start a conversation with the agent and it will be saved here.",
                )
            else:
                self.empty_state.set_content(
                    "No matching sessions",
                    "Try a different search or filter to find a saved conversation.",
                )
        total = len(self._records)
        active = sum(1 for record in self._records if not record.archived)
        pinned = sum(1 for record in self._records if record.pinned)
        archived = sum(1 for record in self._records if record.archived)
        self.active_pill.set_value(active)
        self.pinned_pill.set_value(pinned)
        self.archived_pill.set_value(archived)
        self.subtitle.setText(f"Local workspace agent history ({total} total).")

    def _selected_record(self):
        item = self.list.currentItem()
        if item is None:
            return None
        session_id = str(item.data(0x0100) or "")
        for record in self._records:
            if record.id == session_id:
                return record
        return None

    # -- actions ------------------------------------------------------------
    def _on_item_activated(self, item: QListWidgetItem) -> None:
        session_id = str(item.data(0x0100) or "")
        if session_id:
            self.open_session.emit(session_id)

    def _show_context_menu(self, pos) -> None:
        record = self._selected_record()
        if record is None:
            return
        menu = QMenu(self)
        menu.addAction("Open", lambda: self.open_session.emit(record.id))
        menu.addAction("Rename...", lambda: self._rename(record))
        menu.addAction(
            "Unpin" if record.pinned else "Pin",
            lambda: self._set_pinned(record, not record.pinned),
        )
        menu.addAction(
            "Restore" if record.archived else "Archive",
            lambda: self._set_archived(record, not record.archived),
        )
        menu.addAction("Fork", lambda: self._fork(record))
        menu.addSeparator()
        menu.addAction("Delete", lambda: self._delete(record))
        menu.exec(self.list.mapToGlobal(pos))

    def _mutated(self) -> None:
        self._reload()

    def _rename(self, record) -> None:
        if self._storage is None:
            return
        name, ok = QInputDialog.getText(self, "Rename Session", "Session title:", text=record.title)
        if ok and name.strip():
            self._storage.rename_session(record.id, name.strip())
            self._mutated()

    def _set_pinned(self, record, pinned: bool) -> None:
        if self._storage is None:
            return
        self._storage.set_session_pinned(record.id, pinned)
        self._mutated()

    def _set_archived(self, record, archived: bool) -> None:
        if self._storage is None:
            return
        self._storage.set_session_archived(record.id, archived)
        self._mutated()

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
        self._mutated()

    def _delete(self, record) -> None:
        if self._storage is None:
            return
        confirm = QInputDialog.getText(
            self,
            "Delete Session",
            f"Type DELETE to remove '{record.title or record.id}':",
        )
        if confirm[0].strip().upper() == "DELETE" and confirm[1]:
            self._storage.delete_session(record.id)
            self._mutated()

    def _export_json(self) -> None:
        if not self._records:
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
            record = type(self._records[0])(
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
        self._mutated()
