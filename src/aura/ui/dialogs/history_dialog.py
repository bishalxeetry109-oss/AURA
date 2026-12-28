"""Session history for the open project, backed by the real database.

Ports the web IDE's sessions manager: sessions can be pinned, archived,
renamed, forked, and exported/imported as JSON, on top of the original
open/delete actions.
"""
from __future__ import annotations

import json
import time
import uuid

from aura.storage.db import SessionRecord, Storage
from aura.ui.qt import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QEvent,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from aura.ui.widgets.depth_empty import DepthEmptyState
from aura.ui.widgets.history_shelf import HistoryShelfView
from aura.ui.widgets.page_header import PageHeader
from aura.ui.widgets.premium_pages import StatPill

EXPORT_FORMAT_VERSION = 1


def session_title(record: SessionRecord) -> str:
    if record.title.strip():
        return record.title.strip()
    for message in record.messages:
        if message.get("role") == "user":
            text = " ".join(str(message.get("content", "")).split())
            if text:
                return text[:90]
    return "Untitled session"


class HistoryDialog(QDialog):
    """Lists stored sessions. Open loads one; the toolbar manages them."""

    def __init__(
        self,
        storage: Storage,
        workspace_root: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("historyDialog")
        self._storage = storage
        self._root = workspace_root
        self._records: list[SessionRecord] = []
        self._flash_id = ""
        self.chosen_id = ""
        self.setWindowTitle("Session History")
        self.resize(860, 580)
        self._build_ui()
        self._reload()
        from aura.ui.widgets.living_chrome import attach_pointer_light

        self.pointer_light = attach_pointer_light(self)
        self.pointer_light.raise_()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.theme.tokens import active_tokens

            self.pointer_light.set_tokens(active_tokens())
            self.pointer_light.follow_host()
            self.pointer_light.raise_()
        except Exception:
            pass
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            self.table.set_animated(motion_allowed(config_service))
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        banner = PageHeader(
            "Session History",
            "Resume or manage saved conversations for the active workspace.",
            icon="history",
            compact=True,
        )
        layout.addWidget(banner)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 16)
        body_layout.setSpacing(10)

        filter_row = QHBoxLayout()
        filter_row.setSpacing(8)
        self.filter = QLineEdit()
        self.filter.setObjectName("searchBar")
        self.filter.setClearButtonEnabled(True)
        self.filter.setPlaceholderText("⌕  Filter by task text or mode…")
        self.filter.textChanged.connect(self._fill)
        filter_row.addWidget(self.filter, 1)
        self.show_archived = QCheckBox("Show archived")
        self.show_archived.setToolTip("Include archived sessions in the list")
        self.show_archived.toggled.connect(lambda _checked: self._reload())
        filter_row.addWidget(self.show_archived)
        body_layout.addLayout(filter_row)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self.shown_pill = StatPill("Shown", "0")
        self.pinned_pill = StatPill("Pinned", "0")
        self.archived_pill = StatPill("Archived", "0")
        for pill in (self.shown_pill, self.pinned_pill, self.archived_pill):
            stats_row.addWidget(pill)
        stats_row.addStretch(1)
        body_layout.addLayout(stats_row)

        self.table = HistoryShelfView(0, 4)
        self.table.setHorizontalHeaderLabels(["Task", "Mode", "Messages", "Updated"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self._open())
        self.table.itemSelectionChanged.connect(self._update_button_labels)
        body_layout.addWidget(self.table, 1)
        self.empty_state = DepthEmptyState(
            "history",
            "No saved sessions",
            "",
            parent=self.table.viewport(),
            emblem_size=52,
        )
        self.table.viewport().installEventFilter(self)
        self._sync_empty_state()

        self.note = QLabel("")
        self.note.setObjectName("contextNote")
        body_layout.addWidget(self.note)

        manage_row = QHBoxLayout()
        manage_row.setSpacing(8)
        self.pin_btn = QPushButton("Pin")
        self.pin_btn.setToolTip("Keep this session at the top of the list")
        self.pin_btn.clicked.connect(self._toggle_pin)
        self.archive_btn = QPushButton("Archive")
        self.archive_btn.setToolTip("Hide this session from the default list")
        self.archive_btn.clicked.connect(self._toggle_archive)
        self.rename_btn = QPushButton("Rename")
        self.rename_btn.clicked.connect(self._rename)
        self.fork_btn = QPushButton("Fork")
        self.fork_btn.setToolTip("Copy this session into a new one")
        self.fork_btn.clicked.connect(self._fork)
        self.export_btn = QPushButton("Export…")
        self.export_btn.setToolTip("Save this session as a JSON file")
        self.export_btn.clicked.connect(self._export)
        self.import_btn = QPushButton("Import…")
        self.import_btn.setToolTip("Load a session from a JSON export")
        self.import_btn.clicked.connect(self._import)
        for button in (
            self.pin_btn,
            self.archive_btn,
            self.rename_btn,
            self.fork_btn,
            self.export_btn,
            self.import_btn,
        ):
            button.setProperty("secondary", True)
            manage_row.addWidget(button)
        manage_row.addStretch()
        body_layout.addLayout(manage_row)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.open_btn = QPushButton("Open session")
        self.open_btn.setProperty("primary", True)
        self.open_btn.clicked.connect(self._open)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.setProperty("danger", True)
        self.delete_btn.clicked.connect(self._delete)
        close_btn = QPushButton("Close")
        close_btn.setProperty("secondary", True)
        close_btn.clicked.connect(self.reject)
        row.addWidget(self.open_btn)
        row.addWidget(self.delete_btn)
        row.addStretch()
        row.addWidget(close_btn)
        body_layout.addLayout(row)
        layout.addWidget(body, 1)

    def _reload(self) -> None:
        if not self._root:
            self._records = []
        else:
            # Hide drafts that have no user or assistant turn yet, and hide
            # archived sessions unless the user opted in.
            self._records = [
                record
                for record in self._storage.list_sessions(self._root)
                if any(m.get("role") in ("user", "assistant") for m in record.messages)
                and (self.show_archived.isChecked() or not record.archived)
            ]
        self._fill()

    def _fill(self) -> None:
        needle = self.filter.text().strip().lower()
        rows = [
            r for r in self._records
            if not needle
            or needle in session_title(r).lower()
            or needle in r.mode.lower()
        ]
        rows.sort(key=lambda r: (not r.pinned, -r.updated_at))
        self.table.setRowCount(len(rows))
        for index, record in enumerate(rows):
            stamp = (
                time.strftime("%Y-%m-%d %H:%M", time.localtime(record.updated_at))
                if record.updated_at
                else "—"
            )
            task = session_title(record)
            if record.pinned:
                task = f"◆ {task}"
            if record.archived:
                task = f"{task} (archived)"
            values = (
                task,
                record.mode,
                str(sum(1 for m in record.messages if m.get("role") != "system")),
                stamp,
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setData(256, record.id)  # Qt.UserRole
                self.table.setItem(index, column, item)
        self._update_button_labels()
        self._update_stats(rows)
        self.table.pulse()
        flash_id = self._flash_id
        self._flash_id = ""
        if flash_id:
            for row in range(self.table.rowCount()):
                item = self.table.item(row, 0)
                if item is not None and item.data(256) == flash_id:
                    self.table.flash_row(row)
                    self.table.scrollToItem(
                        item, QAbstractItemView.ScrollHint.EnsureVisible
                    )
                    break
        self.note.setText(
            "" if rows else ("No saved sessions for this project."
                             if self._root else "Open a project to see its sessions.")
        )
        self.open_btn.setEnabled(bool(rows))
        self.delete_btn.setEnabled(bool(rows))
        self._sync_manage_buttons()
        self._sync_empty_state()

    def _update_stats(self, rows: list[SessionRecord]) -> None:
        self.shown_pill.set_value(len(rows))
        self.pinned_pill.set_value(sum(1 for record in rows if record.pinned))
        self.archived_pill.set_value(sum(1 for record in rows if record.archived))

    def _sync_empty_state(self) -> None:
        if self.table.rowCount() > 0:
            self.empty_state.hide()
            return
        self._position_empty_state()
        self.empty_state.show()
        self.empty_state.raise_()

    def _position_empty_state(self) -> None:
        viewport = self.table.viewport()
        width = max(180, min(320, viewport.width() - 24))
        height = min(150, max(110, viewport.height() - 16))
        x = (viewport.width() - width) // 2
        y = max(4, (viewport.height() - height) // 2 - 6)
        self.empty_state.setGeometry(x, y, width, height)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is self.table.viewport() and event.type() == QEvent.Type.Resize:
            self._position_empty_state()
        return super().eventFilter(obj, event)

    def _update_button_labels(self) -> None:
        record = self._selected()
        self.pin_btn.setText("Unpin" if record is not None and record.pinned else "Pin")
        self.archive_btn.setText(
            "Unarchive" if record is not None and record.archived else "Archive"
        )
        self._sync_manage_buttons()

    def _sync_manage_buttons(self) -> None:
        enabled = bool(self._selected())
        for button in (self.pin_btn, self.archive_btn, self.rename_btn, self.fork_btn,
                       self.export_btn):
            button.setEnabled(enabled)

    def _selected(self) -> SessionRecord | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        session_id = item.data(256) if item is not None else None
        return next((r for r in self._records if r.id == session_id), None)

    def _open(self) -> None:
        record = self._selected()
        if record is None:
            return
        self.chosen_id = record.id
        self.accept()

    def _toggle_pin(self) -> None:
        record = self._selected()
        if record is None:
            return
        self._storage.set_session_pinned(record.id, not record.pinned)
        self._flash_id = record.id
        self._reload()

    def _toggle_archive(self) -> None:
        record = self._selected()
        if record is None:
            return
        self._storage.set_session_archived(record.id, not record.archived)
        self._reload()

    def _rename(self) -> None:
        record = self._selected()
        if record is None:
            return
        current = session_title(record)
        new_title, ok = QInputDialog.getText(
            self, "Rename session", "Session title:", text=current
        )
        if not ok:
            return
        self._storage.rename_session(record.id, new_title.strip())
        self._reload()

    def _fork(self) -> None:
        record = self._selected()
        if record is None:
            return
        fork = SessionRecord(
            id=uuid.uuid4().hex[:12],
            workspace_root=self._root,
            mode=record.mode,
            messages=json.loads(json.dumps(record.messages)),
            title=f"Fork of {session_title(record)}",
        )
        self._storage.save_session(fork)
        self._reload()

    def _export(self) -> None:
        record = self._selected()
        if record is None:
            return
        default_name = f"kali-session-{record.id[:8]}.json"
        path, _selected = QFileDialog.getSaveFileName(
            self, "Export session", default_name, "JSON (*.json)"
        )
        if not path:
            return
        payload = {
            "format": "kali-session",
            "version": EXPORT_FORMAT_VERSION,
            "exported_at": time.time(),
            "session": {
                "id": record.id,
                "workspace_root": record.workspace_root,
                "mode": record.mode,
                "title": session_title(record),
                "updated_at": record.updated_at,
                "messages": record.messages,
            },
        }
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
            return
        self.note.setText(f"Exported to {path}")

    def _import(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self, "Import session", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "Import failed", f"Could not read the file:\n{exc}")
            return
        session = payload.get("session") if isinstance(payload, dict) else None
        messages = session.get("messages") if isinstance(session, dict) else None
        if not isinstance(messages, list) or not messages:
            QMessageBox.warning(
                self, "Import failed", "The file does not contain a KALI session export."
            )
            return
        record = SessionRecord(
            id=uuid.uuid4().hex[:12],
            workspace_root=self._root,
            mode=str(session.get("mode") or "code"),
            messages=messages,
            title=str(session.get("title") or "Imported session"),
        )
        self._storage.save_session(record)
        self._reload()

    def _delete(self) -> None:
        record = self._selected()
        if record is None:
            return
        answer = QMessageBox.question(
            self,
            "Delete session",
            f"Delete this saved session?\n\n{session_title(record)}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._storage.delete_session(record.id)
        self._reload()
