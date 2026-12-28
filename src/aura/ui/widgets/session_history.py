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
    QApplication,
    QEvent,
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
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.page_header import PageHeader
from aura.ui.widgets.premium_pages import (
    FLAGS_ROLE,
    META_ROLE,
    SELECTABLE_ROLE,
    SELECTED_ROLE,
    TITLE_ROLE,
    DepthButton,
    EmptyStage,
    HistoryShelf,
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
        self._selecting = False
        self._selected_ids: set[str] = set()
        self._visible_ids: list[str] = []
        self._syncing_items = False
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

        self.select_button = QPushButton("Select")
        self.select_button.setObjectName("historyToolButton")
        self.select_button.setToolTip("Select multiple chats for bulk actions")
        self.select_button.setAccessibleName("Select multiple chats")
        self.select_button.clicked.connect(self.toggle_selection_mode)
        self.page_header.add_action(self.select_button)

        self.export_button = QPushButton("Export JSON")
        self.export_button.setObjectName("historyToolButton")
        self.export_button.clicked.connect(self._export_json)
        self.page_header.add_action(self.export_button)

        self.import_button = QPushButton("Import JSON")
        self.import_button.setObjectName("historyToolButton")
        self.import_button.clicked.connect(self._import_json)
        self.page_header.add_action(self.import_button)

        self.new_button = DepthButton("New Session", variant="primary")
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

        self.select_bar = QWidget()
        select_row = QHBoxLayout(self.select_bar)
        select_row.setContentsMargins(0, 0, 0, 0)
        select_row.setSpacing(6)
        self.select_all_button = QPushButton("Select all")
        self.select_all_button.setObjectName("historyToolButton")
        self.select_all_button.setToolTip("Select every chat in the current view")
        self.select_all_button.setAccessibleName("Select or deselect all visible chats")
        self.select_all_button.clicked.connect(self.toggle_select_all)
        select_row.addWidget(self.select_all_button)
        self.selection_label = QLabel("0 chats selected")
        select_row.addWidget(self.selection_label, 1)
        self.bulk_actions_button = QPushButton("Actions ▾")
        self.bulk_actions_button.setObjectName("historyToolButton")
        self.bulk_actions_button.setToolTip("Bulk actions for the selected chats")
        self.bulk_actions_button.setAccessibleName("Bulk actions for selected chats")
        self.bulk_actions_button.clicked.connect(self._show_bulk_actions_menu)
        select_row.addWidget(self.bulk_actions_button)
        self.select_bar.setVisible(False)
        layout.addWidget(self.select_bar)

        self.list = QListWidget()
        self.list.setObjectName("historyList")
        self.list.setItemDelegate(SessionCardDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setUniformItemSizes(True)
        self.list.setSpacing(2)
        self.list.itemActivated.connect(self._on_item_activated)
        self.list.itemClicked.connect(self._on_item_activated)
        self.list.itemChanged.connect(self._on_item_changed)
        self.list.installEventFilter(self)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._show_context_menu)
        self.list_shelf = HistoryShelf(self)
        shelf_layout = QVBoxLayout(self.list_shelf)
        shelf_layout.setContentsMargins(8, 10, 8, 8)
        shelf_layout.setSpacing(0)
        shelf_layout.addWidget(self.list)
        layout.addWidget(self.list_shelf, 1)

        self.empty_state = EmptyStage(
            "history",
            "No sessions yet",
            "Start a conversation with the agent and it will be saved here.",
            parent=self,
        )
        self.empty_new_button = DepthButton("Start a new session", variant="primary")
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
        self.list_shelf.set_tokens(tokens)
        if animated is not None:
            self.empty_state.set_animated(animated)
        for button in (self.new_button, self.empty_new_button):
            button.set_tokens(tokens)
            if animated is not None:
                button.set_animated(animated)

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
        visible = visible[:80]
        self._visible_ids = [r.id for r in visible]
        self._selected_ids &= set(self._visible_ids)
        self._syncing_items = True
        for record in visible:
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
            item.setData(SELECTABLE_ROLE, self._selecting)
            item.setData(SELECTED_ROLE, record.id in self._selected_ids)
            item.setToolTip(record.id)
            if self._selecting:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked
                    if record.id in self._selected_ids
                    else Qt.CheckState.Unchecked
                )
            self.list.addItem(item)
        self._syncing_items = False
        self._refresh_selection_bar()
        self.list.setVisible(bool(visible))
        self.list_shelf.setVisible(bool(visible))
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

    # -- multi-select -------------------------------------------------------
    def is_selecting(self) -> bool:
        return self._selecting

    def toggle_selection_mode(self) -> None:
        self.set_selection_mode(not self._selecting)

    def set_selection_mode(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self._selecting = enabled
        if not enabled:
            self._selected_ids.clear()
        self.select_button.setText("Done" if enabled else "Select")
        self.select_button.setToolTip(
            "Exit selection mode" if enabled else "Select multiple chats for bulk actions"
        )
        self._apply_filter()

    def _on_item_changed(self, item: QListWidgetItem) -> None:
        if self._syncing_items or not self._selecting:
            return
        session_id = str(item.data(0x0100) or "")
        if not session_id:
            return
        checked = item.checkState() == Qt.CheckState.Checked
        if checked:
            self._selected_ids.add(session_id)
        else:
            self._selected_ids.discard(session_id)
        self.list.blockSignals(True)
        item.setData(SELECTED_ROLE, checked)
        self.list.blockSignals(False)
        self.list.viewport().update()
        self._refresh_selection_bar()

    def selected_records(self) -> list:
        if not self._selected_ids:
            return []
        return [r for r in self._records if r.id in self._selected_ids]

    def select_all_visible(self) -> int:
        if not self._selecting:
            self.set_selection_mode(True)
        self._selected_ids = set(self._visible_ids)
        self._sync_item_checks()
        self._refresh_selection_bar()
        return len(self._selected_ids)

    def clear_selection(self) -> None:
        self._selected_ids.clear()
        self._sync_item_checks()
        self._refresh_selection_bar()

    def toggle_select_all(self) -> None:
        if self._selected_ids and set(self._visible_ids) <= self._selected_ids:
            self.clear_selection()
        else:
            self.select_all_visible()

    def _sync_item_checks(self) -> None:
        self._syncing_items = True
        for row in range(self.list.count()):
            item = self.list.item(row)
            session_id = str(item.data(0x0100) or "")
            checked = session_id in self._selected_ids
            item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
            item.setData(SELECTED_ROLE, checked)
        self._syncing_items = False
        self.list.viewport().update()

    def _refresh_selection_bar(self) -> None:
        bar = getattr(self, "select_bar", None)
        if bar is None:
            return
        bar.setVisible(self._selecting)
        if not self._selecting:
            return
        visible = set(self._visible_ids)
        selected = self._selected_ids & visible
        all_selected = bool(visible) and visible <= self._selected_ids
        self.select_all_button.setText("Deselect all" if all_selected else "Select all")
        self.select_all_button.setEnabled(bool(visible))
        noun = "chat" if len(selected) == 1 else "chats"
        self.selection_label.setText(f"{len(selected)} {noun} selected")
        self.bulk_actions_button.setEnabled(bool(selected))

    def _show_bulk_actions_menu(self) -> None:
        records = self.selected_records()
        if not records:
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

    def selected_transcripts_text(self) -> str:
        chunks = []
        for record in self.selected_records():
            lines = [f"# {record.title or 'Untitled chat'}"]
            for message in record.messages or []:
                role = str(message.get("role", "message")).capitalize()
                lines.append(f"{role}: {message.get('content', '')}")
            chunks.append("\n".join(lines))
        return "\n\n".join(chunks)

    def _copy_selected(self) -> None:
        text = self.selected_transcripts_text()
        if not text:
            return
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        count = len(self.selected_records())
        self._flash_subtitle(f"Copied {count} transcript{'s' if count != 1 else ''}")

    def _flash_subtitle(self, message: str) -> None:
        timer = getattr(self, "_subtitle_feedback_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._restore_subtitle_feedback)
            self._subtitle_feedback_timer = timer
        if not timer.isActive():
            self._subtitle_feedback_text = self.subtitle.text()
        self.subtitle.setText(message)
        timer.start(1800)

    def _restore_subtitle_feedback(self) -> None:
        text = getattr(self, "_subtitle_feedback_text", "")
        if text:
            self.subtitle.setText(text)

    def _invert_selection(self) -> None:
        visible_ids = set(self._visible_ids)
        self._selected_ids = visible_ids - self._selected_ids
        self._sync_item_checks()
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
        self._flash_subtitle(f"Exported {count} chat{'s' if count != 1 else ''}")

    def _fork_selected(self) -> None:
        if self._storage is None:
            return
        created = 0
        for record in self.selected_records():
            try:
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
                created += 1
            except Exception:
                continue
        self.set_selection_mode(False)
        if created:
            self._mutated()

    def _archive_selected(self) -> None:
        if self._storage is None:
            return
        restore = self._filter == "archived"
        for record in self.selected_records():
            try:
                self._storage.set_session_archived(record.id, not restore)
            except Exception:
                continue
            if not restore and self._active_id == record.id:
                self._active_id = ""
        self.set_selection_mode(False)
        self._mutated()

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
        self._mutated()

    def eventFilter(self, obj, event) -> bool:
        if obj is getattr(self, "list", None) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            mods = event.modifiers()
            if self._selecting:
                if key == Qt.Key.Key_A and mods == Qt.KeyboardModifier.ControlModifier:
                    self.select_all_visible()
                    return True
                if key == Qt.Key.Key_Escape:
                    self.set_selection_mode(False)
                    return True
                if key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                    item = self.list.currentItem()
                    if item is not None:
                        self._on_item_activated(item)
                    return True
        return super().eventFilter(obj, event)

    # -- actions ------------------------------------------------------------
    def _on_item_activated(self, item: QListWidgetItem) -> None:
        session_id = str(item.data(0x0100) or "")
        if self._selecting:
            if session_id:
                checked = item.checkState() == Qt.CheckState.Checked
                item.setCheckState(
                    Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked
                )
            return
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
        selected = record.id in self._selected_ids
        menu.addAction(
            "Unselect chat" if selected else "Select chat",
            lambda: self._set_record_selected(record.id, not selected),
        )
        menu.addAction("Select all chats", self.select_all_visible)
        menu.addSeparator()
        menu.addAction("Delete", lambda: self._delete(record))
        menu.exec(self.list.mapToGlobal(pos))

    def _set_record_selected(self, session_id: str, checked: bool) -> None:
        if not self._selecting:
            self.set_selection_mode(True)
        for row in range(self.list.count()):
            item = self.list.item(row)
            if str(item.data(0x0100) or "") != session_id:
                continue
            item.setCheckState(
                Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            )
            break
        if checked:
            self._selected_ids.add(session_id)
        else:
            self._selected_ids.discard(session_id)
        self._refresh_selection_bar()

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
