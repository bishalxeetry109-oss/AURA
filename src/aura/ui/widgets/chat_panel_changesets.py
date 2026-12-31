"""ChatPanel change-set mixin: change-set cards, scope views, status and rejection."""
from __future__ import annotations

from aura.ui.motion import single_shot
from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, Qt, QVBoxLayout
from aura.ui.widgets.chat_panel_ui import _esc


class ChatPanelChangeSetMixin:
    def _change_set_scope_text(self, change_set) -> str:
        plan_id = next(
            (
                str(getattr(item, "plan_id", "") or "")
                for item in getattr(change_set, "included_files", []) or []
                if getattr(item, "plan_id", "")
            ),
            "",
        )
        if not plan_id:
            return "Scope: no accepted implementation plan association"
        plan = self._coding_plan_service().get(plan_id)
        if plan is None:
            return "Scope: associated plan is no longer available"
        files = ", ".join(item.file_path for item in change_set.included_files)
        steps = sorted(
            {
                step_id
                for item in change_set.included_files
                for step_id in (getattr(item, "step_ids", []) or [])
            }
        )
        lines = [
            f"Accepted plan revision: {plan.revision} | Plan status: "
            f"{plan.user_decision.value} | Step(s): {', '.join(steps) or 'none'}",
            f"Authorized in-scope files: {', '.join(plan.files_expected_changed) or 'none'}",
            f"Proposal files: {files or 'none'}",
            f"Scope validation: {plan.scope_status or 'valid'}",
        ]
        if plan.scope_warnings:
            lines.append("Warnings: " + "; ".join(plan.scope_warnings))
        if plan.scope_errors:
            lines.append("Out-of-scope / discrepancies: " + "; ".join(plan.scope_errors))
        return "\n".join(lines)

    def _show_plan_scope(self, plan_id: str) -> None:
        if not hasattr(self, "state"):
            return
        plan = self._coding_plan_service().get(plan_id)
        if plan is None:
            return
        from aura.ui.qt import QMessageBox

        text = (
            f"Accepted plan: {plan.plan_id} revision {plan.revision}\n"
            f"Decision: {plan.user_decision.value} by {plan.decision_actor or 'none'}\n"
            f"Scope validation: {plan.scope_status or 'pending'}\n"
            "In-scope files: "
            + (", ".join(plan.files_expected_changed) or "none")
            + "\nSteps:\n"
            + "\n".join(
                f"  {step.step_id} [{step.status.value}] {step.description}"
                for step in plan.steps
            )
        )
        if plan.scope_warnings:
            text += "\nWarnings: " + "; ".join(plan.scope_warnings)
        QMessageBox.information(self, "Accepted Plan Scope", text)

    def _show_plan_scope_discrepancy(self, plan_id: str) -> None:
        if not hasattr(self, "state"):
            return
        plan = self._coding_plan_service().get(plan_id)
        if plan is None:
            return
        from aura.ui.qt import QMessageBox

        text = (
            f"Scope outcome: {plan.scope_status or 'valid'}\n"
            + (
                "Discrepancies:\n" + "\n".join(f"• {e}" for e in plan.scope_errors)
                if plan.scope_errors
                else "No scope discrepancies recorded."
            )
        )
        if plan.scope_warnings:
            text += "\nWarnings:\n" + "\n".join(f"• {w}" for w in plan.scope_warnings)
        QMessageBox.information(self, "Plan Scope Discrepancy", text)

    def _request_plan_revision_by_id(self, plan_id: str) -> bool:
        plan = self._coding_plan_service().get(plan_id)
        if plan is None:
            return False
        return self._request_plan_revision_from_chat(plan)

    def _add_change_set_card(self, change_set) -> QFrame:
        if not hasattr(self, "_change_set_cards"):
            self._change_set_cards = {}
            self._change_set_status_labels = {}
        self._dismiss_empty_state()
        card = QFrame(self.chat_body)
        card.setObjectName("changeSetCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        title = QLabel(
            f"<b>Change set proposal</b> · {len(change_set.included_files)} file(s)"
        )
        title.setWordWrap(True)
        layout.addWidget(title)
        summary = QLabel(change_set.summary)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        names = QLabel(
            "\n".join(
                f"• {item.file_path} — {item.summary}"
                for item in change_set.included_files
            )
        )
        names.setWordWrap(True)
        names.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(names)
        scope_label = QLabel(self._change_set_scope_text(change_set))
        scope_label.setObjectName("changeSetScopeLabel")
        scope_label.setWordWrap(True)
        scope_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(scope_label)
        status = QLabel("")
        status.setObjectName("changeSetChatStatus")
        status.setWordWrap(True)
        status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(status)
        buttons = QHBoxLayout()
        open_btn = QPushButton("Open Review")
        open_btn.setObjectName("openChangeSetReviewButton")
        open_btn.clicked.connect(
            lambda _=False, cs=change_set: self.change_set_review_requested.emit(cs)
        )
        reject_btn = QPushButton("Reject")
        reject_btn.setObjectName("rejectChangeSetFromChatButton")
        reject_btn.clicked.connect(
            lambda _=False, cs=change_set: self._reject_change_set_from_chat(cs)
        )
        buttons.addWidget(open_btn)
        buttons.addWidget(reject_btn)
        plan_id = next(
            (
                item.plan_id
                for item in change_set.included_files
                if getattr(item, "plan_id", "")
            ),
            "",
        )
        if plan_id:
            view_scope_btn = QPushButton("View Scope")
            view_scope_btn.setObjectName("viewChangeSetScopeButton")
            view_scope_btn.clicked.connect(
                lambda _=False, pid=plan_id: self._show_plan_scope(pid)
            )
            view_disc_btn = QPushButton("View Discrepancy")
            view_disc_btn.setObjectName("viewScopeDiscrepancyButton")
            view_disc_btn.clicked.connect(
                lambda _=False, pid=plan_id: self._show_plan_scope_discrepancy(pid)
            )
            revise_scope_btn = QPushButton("Request Plan Revision")
            revise_scope_btn.setObjectName("requestScopePlanRevisionButton")
            revise_scope_btn.clicked.connect(
                lambda _=False, pid=plan_id: self._request_plan_revision_by_id(pid)
            )
            buttons.addWidget(view_scope_btn)
            buttons.addWidget(view_disc_btn)
            buttons.addWidget(revise_scope_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._change_set_cards[change_set.change_set_id] = card
        self._change_set_status_labels[change_set.change_set_id] = status
        self.refresh_change_set_status(change_set.change_set_id)
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return card

    def refresh_change_set_status(self, change_set_id: str) -> None:
        labels = getattr(self, "_change_set_status_labels", {})
        label = labels.get(change_set_id)
        if label is None:
            return
        service = self._change_set_service()
        change_set = service.get(change_set_id) if service is not None else None
        if change_set is None:
            label.setText("Validation: unavailable")
            return
        self._sync_coding_task_from_change_set(change_set)
        warning = ""
        if service is not None and change_set.state.value in {
            "ready_for_review",
            "reviewed",
            "approved",
        }:
            try:
                ok, reason = service.validate_current(change_set_id)
                if not ok:
                    warning = f" | Warning: {reason}"
            except Exception as exc:
                warning = f" | Warning: {exc}"
        label.setText(
            f"Validation: {'valid' if not warning else 'attention required'} | "
            f"State: {change_set.state.value} | Approval: {change_set.approval_status} | "
            f"Application: {change_set.application_status} | "
            f"Verification: {change_set.verification_status} | "
            f"Rollback: {change_set.rollback_status}{warning}"
        )

    def _reject_change_set_from_chat(self, change_set) -> None:
        service = self._change_set_service()
        if service is None:
            return
        try:
            service.reject(
                change_set.change_set_id,
                actor="user",
                reason="rejected from chat proposal card",
            )
        except Exception as exc:
            self._append_html(
                f"<pre>[change proposal] Reject failed: {_esc(str(exc))}</pre>"
            )
            return
        self.refresh_change_set_status(change_set.change_set_id)
        self._set_status("Change set rejected")
