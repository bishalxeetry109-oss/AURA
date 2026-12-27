"""ChatPanel recovery mixin: startup recovery cards and classification views."""
from __future__ import annotations

from aura.ui.qt import QFrame, QLabel, QPushButton, QSize, Qt, QToolButton, QVBoxLayout, QWidget
from aura.ui.theme.chat_qss import CHAT_COLUMN_MAX
from aura.ui.widgets.file_icons import ui_icon


class ChatPanelRecoveryMixin:
    def show_coding_recovery(self) -> None:
        """Render durable startup-recovery classifications without auto-resuming."""
        if not hasattr(self, "state"):
            return
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return
        try:
            records = service.last_records
        except Exception:
            return
        for record in records:
            if getattr(record, "task_id", "") == "" and record.classification.value not in {
                "corrupt_record",
                "recovery_failed",
            }:
                continue
            self._add_recovery_card(record)

    def _ensure_recovery_group(self) -> QFrame:
        """Collapsed container that keeps startup recovery out of the feed."""
        group = getattr(self, "_recovery_group", None)
        if group is not None:
            return group
        group = QFrame(self.chat_body)
        group.setObjectName("recoveryGroup")
        outer = QVBoxLayout(group)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        header = QToolButton(group)
        header.setObjectName("recoveryGroupHeader")
        header.setCheckable(True)
        header.setChecked(False)
        header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        header.setCursor(Qt.CursorShape.PointingHandCursor)
        header.setAccessibleName("Toggle session recovery details")
        self._set_recovery_chevron(header, False)
        header.toggled.connect(self._toggle_recovery_group)
        outer.addWidget(header)
        body = QWidget(group)
        body.setObjectName("recoveryGroupBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(8, 0, 0, 0)
        body_layout.setSpacing(8)
        body.setVisible(False)
        outer.addWidget(body)
        self._recovery_group = group
        self._recovery_group_header = header
        self._recovery_group_body = body
        self._recovery_group_body_layout = body_layout
        self._recovery_group_count = 0
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, group)
        return group

    def _set_recovery_chevron(self, header: QToolButton, expanded: bool) -> None:
        color = str(self._tokens.get("text_muted") or "#989aa3")
        icon = ui_icon("chevron_down" if expanded else "chevron_right", color, size=12)
        if not icon.isNull():
            header.setIcon(icon)
            header.setIconSize(QSize(12, 12))

    def _toggle_recovery_group(self, checked: bool) -> None:
        body = getattr(self, "_recovery_group_body", None)
        header = getattr(self, "_recovery_group_header", None)
        if body is not None:
            body.setVisible(checked)
        if header is not None:
            self._set_recovery_chevron(header, checked)

    def _update_recovery_group_header(self) -> None:
        header = getattr(self, "_recovery_group_header", None)
        if header is None:
            return
        count = int(getattr(self, "_recovery_group_count", 0))
        items = "item" if count == 1 else "items"
        header.setText(f"Session recovery · {count} {items}")

    def _add_recovery_card(self, record) -> QFrame:
        if not hasattr(self, "_recovery_cards"):
            self._recovery_cards = {}
        if record.task_id:
            key = record.task_id + ":" + record.classification.value
        else:
            key = "system:" + record.title + ":" + record.classification.value
        if key in self._recovery_cards:
            return self._recovery_cards[key]
        card = QFrame(self.chat_body)
        card.setObjectName("codingRecoveryCard")
        card.setMaximumWidth(CHAT_COLUMN_MAX)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        title = QLabel(f"Coding recovery · {record.title}")
        title.setObjectName("codingRecoveryTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        details = QLabel(self._recovery_card_text(record))
        details.setObjectName("codingRecoveryDetails")
        details.setWordWrap(True)
        details.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(details)
        from aura.ui.widgets.flow_layout import FlowLayout

        buttons = FlowLayout(spacing=6)
        view = QPushButton("View Recovery Details")
        view.setObjectName("viewCodingRecoveryButton")
        view.clicked.connect(
            lambda _=False, rid=record.task_id: self._show_recovery_details(rid)
        )
        buttons.addWidget(view)
        if record.task_id and record.classification.value in {
            "stale_workspace",
            "resumable",
            "waiting_for_user",
        }:
            revalidate = QPushButton("Revalidate Workspace")
            revalidate.setObjectName("revalidateRecoveryWorkspaceButton")
            revalidate.clicked.connect(
                lambda _=False, rid=record.task_id: self._revalidate_recovery_workspace(rid)
            )
            buttons.addWidget(revalidate)
        if record.plan_id:
            revalidate_plan = QPushButton("Revalidate Plan and Scope")
            revalidate_plan.setObjectName("revalidateRecoveryPlanButton")
            revalidate_plan.clicked.connect(
                lambda _=False, rid=record.task_id: self._revalidate_recovery_plan(rid)
            )
            buttons.addWidget(revalidate_plan)
        if record.resumable:
            resume = QPushButton("Resume Analysis")
            resume.setObjectName("resumeCodingAnalysisButton")
            resume.clicked.connect(
                lambda _=False, rid=record.task_id: self._resume_coding_analysis(rid)
            )
            buttons.addWidget(resume)
        if record.classification.value in {"stale_plan", "stale_evidence", "corrupt_record"}:
            revoke = QPushButton("Regenerate Plan")
            revoke.setObjectName("regenerateRecoveryPlanButton")
            revoke.clicked.connect(
                lambda _=False, rid=record.task_id: self._regenerate_recovery_plan(rid)
            )
            buttons.addWidget(revoke)
        if record.change_set_id:
            if getattr(record, "change_set_recovery", None):
                recovered = record.change_set_recovery
                inspect = QPushButton("View Recovered ChangeSet")
                inspect.setObjectName("viewRecoveredChangeSetButton")
                inspect.clicked.connect(
                    lambda _=False, cid=record.change_set_id: self._show_change_set_recovery_details(cid)
                )
                buttons.addWidget(inspect)
                recovered_classification = str(
                    recovered.get("recovery_classification") or ""
                )
                if recovered_classification in {
                    "needs_user_review",
                    "needs_regeneration",
                    "stale_source",
                    "stale_plan",
                    "stale_workspace",
                    "session_invalidated",
                }:
                    fresh = QPushButton("Request Fresh Proposal")
                    fresh.setObjectName("requestFreshProposalButton")
                    fresh.clicked.connect(
                        lambda _=False, cid=record.change_set_id: self._request_fresh_proposal(cid)
                    )
                    buttons.addWidget(fresh)
                if recovered.get("transaction_id"):
                    open_tx = QPushButton("Open Transaction Recovery")
                    open_tx.setObjectName("openRecoveryTransactionButton")
                    open_tx.clicked.connect(
                        lambda _=False, rid=record.task_id: self._show_recovery_details(rid)
                    )
                    buttons.addWidget(open_tx)
            else:
                open_review = QPushButton("Open Proposal Review")
                open_review.setObjectName("openRecoveryProposalReviewButton")
                open_review.clicked.connect(
                    lambda _=False, cid=record.change_set_id: self._open_recovery_proposal(cid)
                )
                buttons.addWidget(open_review)
            if record.classification.value in {
                "transaction_incomplete",
                "manual_recovery_required",
            } and not (
                getattr(record, "change_set_recovery", None)
                and record.change_set_recovery.get("transaction_id")
            ):
                open_tx = QPushButton("Open Transaction Recovery")
                open_tx.setObjectName("openRecoveryTransactionButton")
                open_tx.clicked.connect(
                    lambda _=False, rid=record.task_id: self._show_recovery_details(rid)
                )
                buttons.addWidget(open_tx)
        if record.task_id:
            registration = self._registry_record_for_task(record.task_id)
            if registration is not None:
                view_session = QPushButton("View Session Details")
                view_session.setObjectName("viewAcpSessionDetailsButton")
                view_session.clicked.connect(
                    lambda _=False, rid=record.task_id: self._show_session_details(rid)
                )
                buttons.addWidget(view_session)
                view_events = QPushButton("View Event History")
                view_events.setObjectName("viewAcpEventHistoryButton")
                view_events.clicked.connect(
                    lambda _=False, rid=record.task_id: self._show_session_event_history(rid)
                )
                buttons.addWidget(view_events)
                if registration.valid and registration.state.value in {
                    "starting",
                    "initializing",
                    "ready",
                    "prompt_running",
                    "waiting_for_permission",
                    "cancelling",
                }:
                    terminate = QPushButton("Terminate Session")
                    terminate.setObjectName("terminateAcpSessionButton")
                    terminate.clicked.connect(
                        lambda _=False, rid=record.task_id: self._terminate_registered_session(rid)
                    )
                    buttons.addWidget(terminate)
            abandon = QPushButton("Mark Task Abandoned")
            abandon.setObjectName("abandonRecoveryTaskButton")
            abandon.clicked.connect(
                lambda _=False, rid=record.task_id: self._abandon_recovery_task(rid)
            )
            buttons.addWidget(abandon)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self._ensure_recovery_group()
        self._recovery_group_body_layout.addWidget(card)
        self._recovery_group_count = int(getattr(self, "_recovery_group_count", 0)) + 1
        self._update_recovery_group_header()
        self._recovery_cards[key] = card
        return card

    def _recovery_card_text(self, record) -> str:
        registration = self._registry_record_for_task(record.task_id)
        lines = [
            f"Task: {record.title} ({record.task_id or 'unidentified'})",
            f"Workspace: {record.workspace_root or 'unavailable'}",
            f"Last durable state: {record.last_state or 'unknown'}",
            f"Last successful operation: {record.last_operation or 'unknown'}",
            f"Recovery classification: {record.classification.value}",
            f"Plan: {record.plan_id or 'none'} revision {record.plan_revision or 0}",
            f"Proposal/ChangeSet: {record.change_set_id or 'none'} ({record.proposal_status or 'none'})",
            f"Required user action: {record.required_action or 'review details'}",
        ]
        recovered = getattr(record, "change_set_recovery", None) or {}
        if recovered:
            lines.extend(
                [
                    "Recovered ChangeSet metadata: "
                    f"{recovered.get('recovery_classification') or 'unclassified'}",
                    "ChangeSet historical state: "
                    f"{recovered.get('historical_state') or recovered.get('state') or 'unknown'} | "
                    f"Approval: {recovered.get('approval_status') or 'unknown'} | "
                    f"Historical approval: {recovered.get('historical_approval_status') or 'none'}",
                    "ChangeSet application: "
                    f"{recovered.get('application_status') or 'unknown'} | "
                    f"Verification: {recovered.get('verification_status') or 'unknown'} | "
                    f"Transaction: {recovered.get('transaction_id') or 'none'}",
                    "Fresh approval required after restart: "
                    f"{'yes' if recovered.get('requires_reapproval') else 'no'}",
                    f"Recovery details: {getattr(record, 'details', '') or 'metadata only'}",
                ]
            )
        if registration is not None:
            lines.extend(
                [
                    f"ACP session status: {registration.state.value} | "
                    f"Valid: {registration.valid} | Confirmed: {registration.runtime_confirmed}",
                    f"ACP session ID: {registration.acp_session_id or 'not assigned'} | "
                    f"Execution generation: {registration.execution_generation}",
                    f"Last confirmed ACP event: {registration.last_event or 'none'}",
                ]
            )
            if registration.invalidation_reason:
                lines.append(
                    "Session invalidation: " + registration.invalidation_reason
                )
        else:
            lines.append("ACP session status: no live session registered")
        lines.append(
            "Continuation eligibility: "
            + ("eligible after explicit validation" if record.resumable else "not eligible")
        )
        if record.steps:
            lines.append(
                "Steps: "
                + ", ".join(
                    f"{step.get('step_id')}[{step.get('status')}]"
                    for step in record.steps
                )
            )
        if record.warnings:
            lines.append("Warnings: " + "; ".join(record.warnings))
        return "\n".join(lines)

    def _recovery_record(self, task_id: str):
        service = getattr(self.state, "coding_recovery_service", None)
        if service is None:
            return None
        for record in getattr(service, "last_records", []) or []:
            if record.task_id == str(task_id or ""):
                return record
        return None
