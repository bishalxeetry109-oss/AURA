"""Agent change review panel."""
from __future__ import annotations

from pathlib import Path

from aura.core.change_tracker import AgentChangeTracker
from aura.core.native_change_integrity import NativeChangeRecord, rollback_record
from aura.storage.db import AgentChangeRecord, Storage
from aura.ui.qt import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSize,
    QSplitter,
    Qt,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.diff_view import DiffView, Hunk, apply_hunks, diff_hunks, diff_lines
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.primitives import SectionHeader
from aura.ui.widgets.sidebar_3d import CompactRowDelegate

_CHANGE_ICONS = {
    "pending": ("activity", "text_muted"),
    "accepted": ("check", "success"),
    "rejected": ("close", "error"),
    "conflicted": ("alert", "warning"),
}

_NATIVE_STATUS_LABELS = {
    "pending": "Awaiting approval",
    "verified": "Verified",
    "mismatch": "Mismatch",
    "missing": "Missing",
    "unchanged": "Not applied",
    "conflict": "Conflict",
    "unverified": "Unverified",
    "rejected": "Rejected",
    "rolled_back": "Rolled back",
}

_NATIVE_STATUS_ICONS = {
    "pending": ("activity", "text_muted"),
    "verified": ("check", "success"),
    "mismatch": ("alert", "warning"),
    "missing": ("alert", "warning"),
    "unchanged": ("alert", "warning"),
    "conflict": ("alert", "error"),
    "unverified": ("activity", "text_muted"),
    "rejected": ("close", "error"),
    "rolled_back": ("check", "success"),
}

_ROLLBACK_READY = {"verified", "mismatch", "unchanged", "missing"}


class ChangesPanel(QWidget):
    file_open_requested = Signal(str)
    changes_changed = Signal()

    def __init__(
        self,
        storage: Storage,
        project_root: str = "",
        parent: QWidget | None = None,
        native_records_provider=None,
    ) -> None:
        super().__init__(parent)
        self.storage = storage
        self.project_root = project_root
        self.tracker = AgentChangeTracker(storage)
        self._native_records_provider = native_records_provider
        self._records: list[AgentChangeRecord] = []
        self._native_records: list[NativeChangeRecord] = []
        self._selected_native: NativeChangeRecord | None = None
        self._tokens = DEFAULT_TOKENS
        self._current_hunks: list[Hunk] = []
        self._hunk_decisions: dict[int, bool] = {}
        self._build_ui()
        self.apply_theme(self._tokens)
        self.refresh()

    def set_project_root(self, project_root: str) -> None:
        self.project_root = project_root
        self.refresh()

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.diff.apply_theme(tokens)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header_bar = QWidget()
        header_bar.setObjectName("panelToolbar")
        header_layout = QHBoxLayout(header_bar)
        header_layout.setContentsMargins(10, 6, 10, 6)
        header_layout.setSpacing(8)
        header_layout.addWidget(SectionHeader("Agent Changes"))
        self.task_combo = QComboBox()
        self.task_combo.setMinimumWidth(180)
        self.task_combo.currentIndexChanged.connect(self._refresh_task_changes)
        header_layout.addWidget(self.task_combo, 1)
        self.accept_all_btn = QPushButton("Accept All")
        self.accept_all_btn.setObjectName("compactButton")
        self.accept_all_btn.setProperty("primary", True)
        self.reject_all_btn = QPushButton("Reject All")
        self.reject_all_btn.setObjectName("compactButton")
        self.reject_all_btn.setProperty("danger", True)
        self.accept_all_btn.clicked.connect(self.accept_all)
        self.reject_all_btn.clicked.connect(self.reject_all)
        header_layout.addWidget(self.accept_all_btn)
        header_layout.addWidget(self.reject_all_btn)
        layout.addWidget(header_bar)

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(10, 8, 10, 10)
        body_layout.setSpacing(10)

        splitter = QSplitter(Qt.Orientation.Vertical)
        self.change_list = QListWidget()
        self.change_list.setMouseTracking(True)
        self.change_list.setItemDelegate(CompactRowDelegate(self.change_list))
        self.change_list.setIconSize(QSize(14, 14))
        self.change_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.change_list.currentItemChanged.connect(self._on_selection_changed)
        splitter.addWidget(self.change_list)

        native_box = QWidget()
        native_layout = QVBoxLayout(native_box)
        native_layout.setContentsMargins(0, 8, 0, 0)
        native_layout.setSpacing(6)
        native_header = QHBoxLayout()
        native_header.setSpacing(6)
        native_label = QLabel("Native Kilo changes")
        native_label.setObjectName("mutedLabel")
        native_header.addWidget(native_label)
        self.native_mode_filter = QComboBox()
        self.native_mode_filter.addItem("All modes", "all")
        self.native_mode_filter.addItem("Interactive review", "interactive")
        self.native_mode_filter.addItem("Auto-allowed", "auto")
        self.native_mode_filter.currentIndexChanged.connect(self._refresh_native_changes)
        native_header.addWidget(self.native_mode_filter, 1)
        self.native_status_filter = QComboBox()
        for label, value in (
            ("All statuses", "all"),
            ("Awaiting", "pending"),
            ("Verified", "verified"),
            ("Problems", "problems"),
            ("Rolled back", "rolled_back"),
        ):
            self.native_status_filter.addItem(label, value)
        self.native_status_filter.currentIndexChanged.connect(self._refresh_native_changes)
        native_header.addWidget(self.native_status_filter, 1)
        self.native_session_filter = QComboBox()
        self.native_session_filter.addItem("All sessions", "")
        self.native_session_filter.currentIndexChanged.connect(self._refresh_native_changes)
        native_header.addWidget(self.native_session_filter, 1)
        native_layout.addLayout(native_header)
        self.native_list = QListWidget()
        self.native_list.setMouseTracking(True)
        self.native_list.setItemDelegate(CompactRowDelegate(self.native_list))
        self.native_list.setIconSize(QSize(14, 14))
        self.native_list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.native_list.currentItemChanged.connect(self._on_native_selection_changed)
        native_layout.addWidget(self.native_list, 1)
        splitter.addWidget(native_box)

        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(0, 8, 0, 0)
        bottom_layout.setSpacing(8)
        self.summary = QLabel("")
        self.summary.setObjectName("mutedLabel")
        self.summary.setWordWrap(True)
        bottom_layout.addWidget(self.summary)
        self.diff = DiffView()
        self.diff.setMaximumHeight(16777215)
        self.diff.setVisible(True)
        bottom_layout.addWidget(self.diff, 1)

        self.hunk_review = QWidget()
        hunk_layout = QVBoxLayout(self.hunk_review)
        hunk_layout.setContentsMargins(0, 6, 0, 0)
        hunk_layout.setSpacing(4)
        self.hunk_review.setVisible(False)
        bottom_layout.addWidget(self.hunk_review)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.open_btn = QPushButton("Open")
        self.open_btn.setObjectName("compactButton")
        self.open_btn.setProperty("secondary", True)
        self.accept_btn = QPushButton("Accept")
        self.accept_btn.setObjectName("compactButton")
        self.accept_btn.setProperty("primary", True)
        self.reject_btn = QPushButton("Reject")
        self.reject_btn.setObjectName("compactButton")
        self.reject_btn.setProperty("danger", True)
        self.open_btn.clicked.connect(self.open_selected)
        self.accept_btn.clicked.connect(self.accept_selected)
        self.rollback_btn = QPushButton("Roll Back")
        self.rollback_btn.setObjectName("compactButton")
        self.rollback_btn.setProperty("danger", True)
        self.rollback_btn.setEnabled(False)
        self.reject_btn.clicked.connect(self.reject_selected)
        self.rollback_btn.clicked.connect(self.rollback_selected_native)
        actions.addWidget(self.open_btn)
        actions.addStretch(1)
        actions.addWidget(self.accept_btn)
        actions.addWidget(self.reject_btn)
        actions.addWidget(self.rollback_btn)
        bottom_layout.addLayout(actions)
        splitter.addWidget(bottom)
        splitter.setSizes([140, 110, 300])
        body_layout.addWidget(splitter, 1)
        layout.addWidget(body, 1)

    def refresh(self) -> None:
        self._refresh_native_changes()
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        tasks = self.storage.list_tasks()
        if not tasks:
            self.task_combo.addItem("No agent tasks", "")
        else:
            for task in tasks:
                self.task_combo.addItem(
                    f"{task.title[:48] or task.id} · {task.state}",
                    task.id,
                )
        self.task_combo.blockSignals(False)
        self._refresh_task_changes()

    def _refresh_task_changes(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        self._records = self.tracker.list_changes(task_id=task_id) if task_id else []
        self.change_list.clear()
        for record in self._records:
            icon_name, color_key = _CHANGE_ICONS.get(record.status, ("info", "text_muted"))
            icon_color = str(self._tokens.get(color_key) or DEFAULT_TOKENS.get(color_key) or "#96989f")
            item = QListWidgetItem(f"{record.change_type}  {record.file_path}")
            status_icon = ui_icon(icon_name, icon_color, size=14)
            if not status_icon.isNull():
                item.setIcon(status_icon)
            item.setData(Qt.ItemDataRole.UserRole, record)
            self.change_list.addItem(item)
        if self.change_list.count():
            self.change_list.setCurrentRow(0)
        else:
            self.summary.setText("No changed files detected for this task.")
            self.diff.clear()
        self.accept_all_btn.setEnabled(bool(task_id))
        self.reject_all_btn.setEnabled(bool(task_id))

    def _selected_record(self) -> AgentChangeRecord | None:
        item = self.change_list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _native_records_for_workspace(self) -> list[NativeChangeRecord]:
        provider = self._native_records_provider
        if not callable(provider):
            return []
        try:
            records = list(provider() or [])
        except Exception:
            return []
        root = str(Path(self.project_root).resolve()) if self.project_root else ""
        rows = [
            record
            for record in records
            if not root or str(Path(record.workspace_root).resolve()) == root
        ]
        rows.sort(key=lambda item: item.approved_at or item.completed_at, reverse=True)
        return rows

    def _native_status_key(self, record: NativeChangeRecord) -> str:
        status = record.verification_status
        if status == "pending" and not record.approved_at:
            return "awaiting_approval"
        return status

    @staticmethod
    def _native_status_label(status_key: str, auto: bool) -> str:
        if status_key == "awaiting_approval":
            return "Auto-allowed" if auto else "Awaiting approval"
        if status_key == "pending":
            return "Awaiting verification"
        return _NATIVE_STATUS_LABELS.get(status_key, status_key)

    def _refresh_native_changes(self) -> None:
        records = self._native_records_for_workspace()
        self._native_records = records
        self._refresh_native_session_filter(records)
        mode_filter = str(self.native_mode_filter.currentData() or "all")
        status_filter = str(self.native_status_filter.currentData() or "all")
        session_filter = str(self.native_session_filter.currentData() or "")
        visible: list[NativeChangeRecord] = []
        for record in records:
            if mode_filter == "interactive" and record.auto_allowed:
                continue
            if mode_filter == "auto" and not record.auto_allowed:
                continue
            status_key = self._native_status_key(record)
            if status_filter == "problems" and status_key in {"verified", "rolled_back"}:
                continue
            elif status_filter not in {"all", "problems"} and status_key != status_filter:
                continue
            if session_filter and record.session_id != session_filter:
                continue
            visible.append(record)
        self.native_list.blockSignals(True)
        self.native_list.clear()
        for record in visible:
            status_key = self._native_status_key(record)
            icon_name, color_key = _NATIVE_STATUS_ICONS.get(
                status_key, ("info", "text_muted")
            )
            color = str(
                self._tokens.get(color_key) or DEFAULT_TOKENS.get(color_key) or "#96989f"
            )
            label = self._native_status_label(status_key, record.auto_allowed)
            mode = "auto" if record.auto_allowed else "review"
            item = QListWidgetItem(f"{label} · {record.operation} {record.path} · {mode}")
            icon = ui_icon(icon_name, color, size=14)
            if not icon.isNull():
                item.setIcon(icon)
            item.setData(Qt.ItemDataRole.UserRole, record)
            self.native_list.addItem(item)
        self.native_list.blockSignals(False)
        if self.native_list.count() and self._selected_native is not None:
            pass
        self.rollback_btn.setEnabled(False)
        if self._selected_native is not None:
            self._selected_native = None

    def _refresh_native_session_filter(self, records: list[NativeChangeRecord]) -> None:
        sessions = sorted({record.session_id for record in records if record.session_id})
        current = self.native_session_filter.currentData()
        self.native_session_filter.blockSignals(True)
        self.native_session_filter.clear()
        self.native_session_filter.addItem("All sessions", "")
        for session in sessions:
            self.native_session_filter.addItem(session[:24], session)
        index = self.native_session_filter.findData(current)
        self.native_session_filter.setCurrentIndex(max(0, index))
        self.native_session_filter.blockSignals(False)

    def _on_native_selection_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        record = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        if not isinstance(record, NativeChangeRecord):
            self._selected_native = None
            self.rollback_btn.setEnabled(False)
            return
        self._selected_native = record
        self.change_list.setCurrentItem(None)
        status_key = self._native_status_key(record)
        additions = deletions = 0
        for kind, _text in diff_lines(record.original_content or "", record.proposed_content or ""):
            if kind == "add":
                additions += 1
            elif kind == "del":
                deletions += 1
        mode = "auto-allowed" if record.auto_allowed else "interactive review"
        details = [
            f"{record.path} · {record.operation} · +{additions}/-{deletions} · {mode}",
            f"Status: {self._native_status_label(status_key, record.auto_allowed)}"
            + (f" — {record.verification_detail}" if record.verification_detail else ""),
            f"Session: {record.session_id or '—'} · Tool call: {record.tool_call_id or '—'}",
            "Backup: "
            + (f"checkpoint {record.backup_checkpoint_id}" if record.backup_checkpoint_id else "none"),
            "Approved: "
            + self._format_stamp(record.approved_at)
            + " · Completed: "
            + self._format_stamp(record.completed_at),
        ]
        if not record.original_content and not record.proposed_content:
            details.append("Diff: content not retained for restored records (use the backup checkpoint)")
        self.summary.setText("\n".join(details))
        if record.original_content or record.proposed_content:
            self.diff.set_diff(record.original_content, record.proposed_content)
        else:
            self.diff.clear()
        self._clear_hunk_review()
        self._current_hunks = []
        self._hunk_decisions = {}
        can_rollback = (
            status_key in _ROLLBACK_READY
            and record.rollback_status != "rolled_back"
        )
        self.rollback_btn.setEnabled(bool(can_rollback))

    @staticmethod
    def _format_stamp(value: float) -> str:
        if not value:
            return "—"
        import time as _time

        return _time.strftime("%Y-%m-%d %H:%M:%S", _time.localtime(value))

    def rollback_selected_native(self) -> None:
        record = self._selected_native
        if record is None:
            return
        status_key = self._native_status_key(record)
        additions = deletions = 0
        for kind, _text in diff_lines(record.original_content or "", record.proposed_content or ""):
            if kind == "add":
                additions += 1
            elif kind == "del":
                deletions += 1
        answer = QMessageBox.question(
            self,
            "Roll Back Native Kilo Change",
            f"Restore {record.path} to its content before this change?\n\n"
            f"Operation: {record.operation} (+{additions}/-{deletions})\n"
            f"Current status: {self._native_status_label(status_key, record.auto_allowed)}\n\n"
            "If the file was modified independently, the rollback is refused.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        ok, detail = rollback_record(record)
        if not ok:
            QMessageBox.warning(self, "Cannot Roll Back", detail)
            return
        record.rollback_status = detail or "rolled_back"
        record.verification_status = "rolled_back"
        self.refresh()
        self.changes_changed.emit()

    def _on_selection_changed(self, current: QListWidgetItem | None, _previous: QListWidgetItem | None) -> None:
        record = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        if record is not None:
            self._selected_native = None
            self.rollback_btn.setEnabled(False)
        self._current_hunks = []
        self._hunk_decisions = {}
        self._clear_hunk_review()
        if not isinstance(record, AgentChangeRecord):
            self.summary.setText("")
            self.diff.clear()
            return
        old = record.original_content or ""
        new = record.new_content or ""
        if record.change_type == "deleted":
            new = ""
        elif record.change_type == "created":
            old = ""
        additions = deletions = 0
        for kind, _text in diff_lines(old, new):
            if kind == "add":
                additions += 1
            elif kind == "del":
                deletions += 1
        self.summary.setText(
            f"{record.file_path} · {record.change_type} · "
            f"{additions} additions · {deletions} deletions · {record.status}"
        )
        self.diff.set_diff(old, new)
        self._build_hunk_review(old, new)

    def _clear_hunk_review(self) -> None:
        while self.hunk_review.layout().count():
            child = self.hunk_review.layout().takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.deleteLater()

    def _build_hunk_review(self, old: str, new: str) -> None:
        self._clear_hunk_review()
        layout = self.hunk_review.layout()
        hunks = diff_hunks(old, new)
        real_hunks = [h for h in hunks if h.lines]
        self._current_hunks = real_hunks
        if len(real_hunks) <= 1:
            self.hunk_review.setVisible(False)
            return
        self.hunk_review.setVisible(True)
        for idx, hunk in enumerate(real_hunks):
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            label = QLabel(f"Hunk {idx + 1}: {hunk.header}")
            label.setObjectName("mutedLabel")
            accept_btn = QPushButton("Accept")
            accept_btn.setObjectName("compactButton")
            accept_btn.setProperty("primary", True)
            reject_btn = QPushButton("Reject")
            reject_btn.setObjectName("compactButton")
            reject_btn.setProperty("danger", True)
            accept_btn.clicked.connect(lambda checked, i=idx: self._set_hunk_decision(i, True))
            reject_btn.clicked.connect(lambda checked, i=idx: self._set_hunk_decision(i, False))
            row_layout.addWidget(label, 1)
            row_layout.addWidget(accept_btn)
            row_layout.addWidget(reject_btn)
            layout.addWidget(row)
        apply_btn = QPushButton("Apply Accepted Hunks")
        apply_btn.setObjectName("compactButton")
        apply_btn.setProperty("primary", True)
        apply_btn.clicked.connect(self.apply_accepted_hunks)
        layout.addWidget(apply_btn)

    def _set_hunk_decision(self, idx: int, accept: bool) -> None:
        self._hunk_decisions[idx] = accept

    def apply_accepted_hunks(self) -> None:
        record = self._selected_record()
        if record is None or not self.project_root:
            return
        accepted = {i for i, v in self._hunk_decisions.items() if v}
        old = record.original_content or ""
        if record.change_type == "created":
            old = ""
        reconstructed = apply_hunks(old, self._current_hunks, accepted)
        ok, error = self.tracker.apply_hunks(record, reconstructed, Path(self.project_root))
        if not ok:
            QMessageBox.warning(self, "Cannot Apply Hunks", error)
            return
        self.refresh()
        self.changes_changed.emit()

    def open_selected(self) -> None:
        record = self._selected_record()
        if record is not None:
            self.file_open_requested.emit(str(Path(self.project_root) / record.file_path))

    def accept_selected(self) -> None:
        record = self._selected_record()
        if record is not None and self.tracker.accept(record):
            self._current_hunks = []
            self._hunk_decisions = {}
            self.refresh()
            self.changes_changed.emit()

    def reject_selected(self) -> None:
        record = self._selected_record()
        if record is None or not self.project_root:
            return
        ok, error = self.tracker.reject(record, Path(self.project_root))
        if not ok:
            QMessageBox.warning(self, "Cannot Reject Change", error)
        self._current_hunks = []
        self._hunk_decisions = {}
        self.refresh()
        self.changes_changed.emit()

    def accept_all(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        if task_id:
            self.tracker.accept_task(task_id)
            self.refresh()
            self.changes_changed.emit()

    def reject_all(self) -> None:
        task_id = str(self.task_combo.currentData() or "")
        if not task_id or not self.project_root:
            return
        rejected, conflicts = self.tracker.reject_task(task_id, Path(self.project_root))
        if conflicts:
            QMessageBox.warning(
                self,
                "Conflicting Changes",
                f"{rejected} change(s) rejected.\n\n" + "\n".join(conflicts[:20]),
            )
        self.refresh()
        self.changes_changed.emit()
