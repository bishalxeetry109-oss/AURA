"""ChatPanel coordination mixin: workspace arbitration, locks and status views."""
from __future__ import annotations

from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, Qt, QVBoxLayout


class ChatPanelCoordinationMixin:
    def _coordination_service(self):
        return getattr(self.state, "coordination_service", None)

    def show_coordination_overview(self) -> None:
        """Display a bounded workspace arbitration and recovery view."""
        if not hasattr(self, "state"):
            return
        service = self._coordination_service()
        if service is None:
            return
        try:
            snapshot = service.snapshot()
        except Exception:
            return
        if not hasattr(self, "_coordination_card"):
            self._dismiss_empty_state()
            card = QFrame(self.chat_body)
            card.setObjectName("workspaceCoordinationCard")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(10, 8, 10, 8)
            layout.setSpacing(4)
            title = QLabel("Workspace coordination")
            title.setWordWrap(True)
            layout.addWidget(title)
            details = QLabel("")
            details.setObjectName("workspaceCoordinationDetails")
            details.setWordWrap(True)
            details.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(details)
            buttons = QHBoxLayout()
            task_btn = QPushButton("View Task Details")
            task_btn.setObjectName("viewCoordinationTasksButton")
            task_btn.clicked.connect(lambda _=False: self._show_coordination_tasks())
            session_btn = QPushButton("View Session Details")
            session_btn.setObjectName("viewCoordinationSessionsButton")
            session_btn.clicked.connect(lambda _=False: self._show_coordination_sessions())
            lock_btn = QPushButton("View Lock Details")
            lock_btn.setObjectName("viewCoordinationLocksButton")
            lock_btn.clicked.connect(lambda _=False: self._show_coordination_locks())
            cancel_q = QPushButton("Cancel Queued Task")
            cancel_q.setObjectName("cancelQueuedCoordinationTaskButton")
            cancel_q.clicked.connect(
                lambda _=False: self._cancel_queued_coordination_item()
            )
            cancel_a = QPushButton("Cancel Active Task")
            cancel_a.setObjectName("cancelActiveCoordinationTaskButton")
            cancel_a.clicked.connect(
                lambda _=False: self._cancel_active_coordination_item()
            )
            retry_btn = QPushButton("Retry Arbitration")
            retry_btn.setObjectName("retryCoordinationArbitrationButton")
            retry_btn.clicked.connect(
                lambda _=False: self._retry_coordination_arbitration()
            )
            recovery_btn = QPushButton("Open Recovery Details")
            recovery_btn.setObjectName("openCoordinationRecoveryButton")
            recovery_btn.clicked.connect(lambda _=False: self.show_coding_recovery())
            for button in (
                task_btn,
                session_btn,
                lock_btn,
                cancel_q,
                cancel_a,
                retry_btn,
                recovery_btn,
            ):
                buttons.addWidget(button)
            buttons.addStretch(1)
            layout.addLayout(buttons)
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
            self._coordination_card = card
            self._coordination_details = details
        if getattr(self, "_coordination_details", None) is not None:
            self._coordination_details.setText(self._coordination_text(snapshot))

    def _coordination_text(self, snapshot: dict) -> str:
        active_tasks = snapshot.get("active_tasks", []) or []
        leases = snapshot.get("workspace_leases", []) or []
        queue = snapshot.get("queue", []) or []
        locks = snapshot.get("file_locks", {}) or {}
        sessions = snapshot.get("sessions", []) or []
        issues = snapshot.get("issues", []) or []
        warnings = snapshot.get("resource_warnings", []) or []
        lines = [
            "Active workspaces: "
            + (
                ", ".join(
                    str(item.get("workspace_root", "")) for item in leases
                )
                or "none"
            ),
            f"Active coding tasks: {len(active_tasks)} | Active ACP sessions: "
            f"{sum(1 for item in sessions if item.get('valid'))}",
            f"Queued tasks: {len(queue)} | Locked paths: {len(locks)}",
        ]
        for task in active_tasks[:10]:
            lines.append(
                f"Task {task.get('task_id')} · {task.get('state')} · "
                f"workspace {task.get('cwd')}"
            )
        for item in leases[:10]:
            lines.append(
                f"Lease {item.get('task_id')} · {item.get('operation')} · "
                f"{item.get('workspace_root')} · {item.get('state')}"
            )
        for session in sessions[:10]:
            lines.append(
                f"Session {session.get('registration_id')} · "
                f"{session.get('state')} · task {session.get('task_id')} · "
                f"generation {session.get('execution_generation')}"
            )
        for path, owners in list(locks.items())[:10]:
            lines.append(f"Lock {path} · owned by {', '.join(owners)}")
        for request in queue[:10]:
            lines.append(
                f"Queued {request.get('task_id')} · {request.get('state')} · "
                f"waiting: {request.get('reason')}"
            )
        for issue in issues[:10]:
            lines.append(
                f"Recovery {issue.get('classification')} · {issue.get('category')} · "
                f"{issue.get('task_id') or 'workspace'} · {issue.get('reason')}"
            )
        for warning in warnings[:5]:
            lines.append(f"Resource warning: {warning}")
        if not issues and not warnings:
            lines.append("Coordination health: healthy")
        return "\n".join(lines)

    def _show_coordination_tasks(self) -> None:
        service = self._coordination_service()
        if service is None:
            return
        from aura.ui.qt import QMessageBox

        snapshot = service.snapshot()
        text = "\n".join(
            f"{task.get('task_id')} · {task.get('state')} · workspace {task.get('cwd')}"
            for task in snapshot.get("active_tasks", [])
        ) or "No active coordination tasks."
        QMessageBox.information(self, "Coordination Tasks", text)

    def _show_coordination_sessions(self) -> None:
        service = self._coordination_service()
        if service is None:
            return
        from aura.ui.qt import QMessageBox

        snapshot = service.snapshot()
        text = "\n".join(
            f"{item.get('registration_id')} · {item.get('state')} · "
            f"task {item.get('task_id')} · valid {item.get('valid')} · "
            f"generation {item.get('execution_generation')}"
            for item in snapshot.get("sessions", [])
        ) or "No ACP sessions."
        QMessageBox.information(self, "Coordination Sessions", text)

    def _show_coordination_locks(self) -> None:
        service = self._coordination_service()
        if service is None:
            return
        from aura.ui.qt import QMessageBox

        snapshot = service.snapshot()
        text = "\n".join(
            f"{path} · owned by {', '.join(owners)}"
            for path, owners in (snapshot.get("file_locks") or {}).items()
        ) or "No file locks."
        QMessageBox.information(self, "Coordination Locks", text)

    def _cancel_queued_coordination_item(self, task_id: str = "") -> bool:
        service = self._coordination_service()
        if service is None:
            return False
        target = str(task_id or "")
        if not target:
            queue = service.snapshot().get("queue", [])
            if queue:
                target = str(queue[0].get("task_id") or "")
        if not target:
            return False
        changed = service.cancel_queued_task(target, actor="user")
        self.show_coordination_overview()
        return changed

    def _cancel_active_coordination_item(self, task_id: str = "") -> bool:
        service = self._coordination_service()
        if service is None:
            return False
        target = str(task_id or "")
        if not target:
            tasks = service.snapshot().get("active_tasks", [])
            if tasks:
                target = str(tasks[0].get("task_id") or "")
        if not target:
            return False
        changed = service.cancel_active_task(target, actor="user")
        self.show_coordination_overview()
        return changed

    def _retry_coordination_arbitration(self, task_id: str = "") -> list:
        service = self._coordination_service()
        if service is None:
            return []
        results = service.retry_arbitration(task_id)
        self.show_coordination_overview()
        return results
