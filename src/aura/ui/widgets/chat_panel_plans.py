"""ChatPanel plan mixin: coding plan cards, retry, accept/reject and revision."""
from __future__ import annotations

from pathlib import Path

from aura.core.kilo_change_proposals import (
    ProposalProvenanceError,
    ProposalResponseProvenance,
    validate_proposal_provenance,
)
from aura.integrations.kilo_acp import (
    PlanUpdate,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
)
from aura.ui.motion import single_shot
from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, Qt, QVBoxLayout, Slot
from aura.ui.widgets.chat_panel_ui import _esc


class ChatPanelPlanMixin:
    def _report_plan_failure(self, label: str, message: str) -> None:
        self._append_html(f"<pre>[implementation plan] {_esc(message)}</pre>")
        self._set_status(f"Plan {label.lower()}")
        self.activity.emit("warn", f"Plan {label.lower()}", message[:160])

    def _offer_plan_retry(self, error: str) -> None:
        """Show a bounded retry card after a rejected plan (one retry only)."""
        if self._plan_retry_attempted or self._cancel_requested:
            self._plan_retry_available = False
            self._plan_retry_prompt = ""
            return
        from aura.core.agent_instructions import plan_request_instruction

        original = str(
            getattr(self, "_last_prompt", "")
            or getattr(self, "_kilo_task_title", "")
            or ""
        )
        self._plan_retry_prompt = (
            plan_request_instruction()
            + "\n\nYour previous plan was rejected: "
            + error[:1200]
            + "\nFix that problem and return the plan again. Use only workspace-relative "
            "file paths that you read with a tool in this turn.\nOriginal request:\n"
            + original[:2000]
        )
        self._plan_retry_available = True
        card = QFrame(self.chat_body)
        card.setObjectName("planRetryFailureCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        title = QLabel("Implementation plan · rejected")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(title)
        detail = QLabel(error[:600])
        detail.setWordWrap(True)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(detail)
        retry_btn = QPushButton("Retry plan once")
        retry_btn.setObjectName("retryPlanButton")
        retry_btn.clicked.connect(self._request_plan_retry)
        layout.addWidget(retry_btn)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._plan_failure_cards.append(card)
        single_shot(self, 0, self._scroll_chat_to_bottom)

    @Slot()
    def _request_plan_retry(self) -> bool:
        if self._plan_retry_attempted or not self._plan_retry_available:
            return False
        if self._cancel_requested or self._kilo_shutting_down:
            return False
        worker = self._kilo_worker
        if worker is not None and getattr(worker, "isRunning", lambda: False)():
            return False
        status = self._kilo_discovery_status
        if status is None or not getattr(status, "available", False):
            self._set_status("Kilo unavailable for plan retry")
            return False
        prompt = self._plan_retry_prompt
        if not prompt:
            return False
        self._plan_retry_attempted = True
        self._plan_retry_available = False
        self._plan_retry_prompt = ""
        self._set_status("Retrying plan format...")
        self._append_html(
            "<pre>[implementation plan] Retrying once in the same Kilo session...</pre>"
        )
        self._start_kilo_task(
            prompt,
            status,
            display_title="Retry plan format",
            proposal_retry=True,
        )
        return True

    def _plan_card_text(self, plan) -> str:
        lines = [
            f"Implementation plan: {plan.title}",
            f"Revision: {plan.revision} | Validation: {plan.validation_status.value} "
            f"| Decision: {plan.user_decision.value}",
            f"Workspace: {plan.workspace_root}",
        ]
        if plan.user_request_summary:
            lines.append(f"Request: {plan.user_request_summary}")
        if plan.objective:
            lines.append(f"Objective: {plan.objective}")
        if plan.files_expected_changed:
            lines.append("Expected files: " + ", ".join(plan.files_expected_changed))
        if plan.validation_errors:
            lines.append("Validation notes: " + "; ".join(plan.validation_errors))
        if plan.scope_status:
            lines.append(f"Scope validation: {plan.scope_status}")
        if plan.scope_warnings:
            lines.append("Scope warnings: " + "; ".join(plan.scope_warnings))
        if plan.scope_errors:
            lines.append("Scope discrepancies: " + "; ".join(plan.scope_errors))
        for step in plan.steps:
            deps = f" [depends on: {', '.join(step.dependencies)}]" if step.dependencies else ""
            evidence = f" [evidence: {', '.join(step.evidence)}]" if step.evidence else ""
            lines.append(
                f"{step.order}. {step.step_id} [{step.status.value}]: "
                f"{step.description}{deps}{evidence}"
            )
            if step.rationale:
                lines.append(f"   Rationale: {step.rationale}")
            if step.expected_files:
                lines.append(f"   Files: {', '.join(step.expected_files)}")
        if plan.expected_outcome:
            lines.append(f"Expected outcome: {plan.expected_outcome}")
        if plan.unverified_assumptions:
            lines.append("Unverified assumptions: " + "; ".join(plan.unverified_assumptions))
        return "\n".join(lines)

    def _add_plan_card(self, plan) -> QFrame:
        if not hasattr(self, "_plan_cards"):
            self._plan_cards = {}
            self._plan_status_labels = {}
        if plan.plan_id in self._plan_cards:
            self._refresh_plan_card(plan)
            return self._plan_cards[plan.plan_id]
        self._dismiss_empty_state()
        card = QFrame(self.chat_body)
        card.setObjectName("implementationPlanCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)
        title = QLabel(f"Implementation plan · {plan.title}")
        title.setWordWrap(True)
        layout.addWidget(title)
        details = QLabel(self._plan_card_text(plan))
        details.setWordWrap(True)
        details.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(details)
        buttons = QHBoxLayout()
        view_btn = QPushButton("View Plan")
        view_btn.setObjectName("viewImplementationPlanButton")
        view_btn.clicked.connect(lambda _=False, p=plan: self._view_plan(p))
        accept_btn = QPushButton("Accept Plan")
        accept_btn.setObjectName("acceptImplementationPlanButton")
        accept_btn.clicked.connect(lambda _=False, p=plan: self._accept_plan_from_chat(p))
        reject_btn = QPushButton("Reject Plan")
        reject_btn.setObjectName("rejectImplementationPlanButton")
        reject_btn.clicked.connect(lambda _=False, p=plan: self._reject_plan_from_chat(p))
        revise_btn = QPushButton("Request Plan Revision")
        revise_btn.setObjectName("reviseImplementationPlanButton")
        revise_btn.clicked.connect(lambda _=False, p=plan: self._request_plan_revision_from_chat(p))
        scope_btn = QPushButton("View Scope")
        scope_btn.setObjectName("viewImplementationPlanScopeButton")
        scope_btn.clicked.connect(
            lambda _=False, pid=plan.plan_id: self._show_plan_scope(pid)
        )
        generate_btn = QPushButton("Generate Proposal")
        generate_btn.setObjectName("generateImplementationPlanProposalButton")
        generate_btn.setToolTip("Ask the model for a reviewable change proposal for this plan")
        generate_btn.clicked.connect(
            lambda _=False, p=plan: self._generate_proposal_for_plan(p)
        )
        for button in (
            view_btn,
            scope_btn,
            accept_btn,
            reject_btn,
            revise_btn,
            generate_btn,
        ):
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._plan_cards[plan.plan_id] = card
        self._plan_status_labels[plan.plan_id] = details
        return card

    def _refresh_plan_card(self, plan) -> None:
        details = getattr(self, "_plan_status_labels", {}).get(plan.plan_id)
        if details is not None:
            details.setText(self._plan_card_text(plan))

    def _view_plan(self, plan) -> None:
        from aura.ui.qt import QMessageBox

        QMessageBox.information(self, "Implementation Plan", self._plan_card_text(plan))

    def _accept_plan_from_chat(self, plan) -> bool:
        try:
            accepted = self._coding_plan_service().accept_plan(
                plan.plan_id,
                actor="user",
                revision=plan.revision,
                workspace_root=self.state.workspace.root,
            )
        except Exception as exc:
            self._report_plan_failure("Rejected", str(exc))
            return False
        task = self._coding_task_service().sync_from_plan(accepted)
        if task is not None:
            self._update_coding_task_label(task.state.value)
        self._refresh_plan_card(accepted)
        self._set_status("Implementation plan accepted; proposal generation is a separate step")
        return True

    def _generate_proposal_for_plan(self, plan) -> bool:
        """Ask the current read-only agent for a proposal tied to an accepted plan."""
        if self.is_running():
            self._set_status("A turn is already running")
            return False
        try:
            plan_service = self._coding_plan_service()
            current = plan_service.get(plan.plan_id) or plan
            task = self._coding_task_service().get(current.task_id)
            if task is None or not plan_service.proposal_allowed(current, task=task):
                self._report_plan_failure(
                    "Plan not accepted",
                    "Accept the current implementation plan before generating a proposal.",
                )
                return False
        except Exception as exc:
            self._report_plan_failure("Proposal unavailable", str(exc))
            return False
        status = getattr(self, "_kilo_discovery_status", None)
        if status is None or not getattr(status, "available", False):
            self._report_proposal_failure(
                "Proposal unavailable",
                "Kilo is not available to generate a proposal.",
                retry=False,
            )
            return False
        from aura.core.agent_instructions import proposal_request_instruction

        display = "Generate a reviewable change proposal for the accepted implementation plan."
        prompt = proposal_request_instruction(
            current, task_id=str(getattr(self, "_kilo_task_id", "") or "")
        ) + "\n\n" + display
        self._set_mode_label("Code")
        self._set_proposal_lifecycle("generating", status_text="Generating change proposal...")
        self.input.clear()
        self._start_kilo_task(
            prompt,
            status,
            display_title=display,
            proposal_retry=True,
        )
        return True

    def _reject_plan_from_chat(self, plan) -> bool:
        try:
            rejected = self._coding_plan_service().reject_plan(
                plan.plan_id,
                actor="user",
                revision=plan.revision,
                reason="rejected by user",
            )
        except Exception as exc:
            self._report_plan_failure("Rejected", str(exc))
            return False
        task = self._coding_task_service().sync_from_plan(rejected)
        if task is not None:
            self._update_coding_task_label(task.state.value)
        self._refresh_plan_card(rejected)
        self._set_status("Implementation plan rejected")
        return True

    def _request_plan_revision_from_chat(self, plan) -> bool:
        try:
            revised = self._coding_plan_service().request_revision(
                plan.plan_id,
                actor="user",
                revision=plan.revision,
                note="revision requested by user",
            )
        except Exception as exc:
            self._report_plan_failure("Revision rejected", str(exc))
            return False
        task = self._coding_task_service().sync_from_plan(revised)
        if task is not None:
            self._update_coding_task_label(task.state.value)
        self._refresh_plan_card(revised)
        self._set_status("Plan revision requested")
        return True

    def _handle_kilo_plan(
        self,
        response_text: str,
        session_id: str = "",
        *,
        provenance: ProposalResponseProvenance | None = None,
    ):
        from aura.core.coding_plans import PlanError, PlanFormatError
        from aura.core.coding_tasks import CodingTaskState

        self._plan_retry_available = False
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        task = self._coding_task_service().get(task_id) if task_id else None
        if task is None:
            return None
        if provenance is not None:
            try:
                validate_proposal_provenance(
                    provenance,
                    expected_session_id=self._kilo_session_id or session_id,
                    expected_task_id=task_id,
                    expected_workspace=self._kilo_task_cwd
                    or str(self.state.workspace.root or ""),
                    response_text=response_text,
                )
            except ProposalProvenanceError as exc:
                self._report_plan_failure("Response rejected", str(exc))
                return None
        root = str(self.state.workspace.root or "")
        try:
            task_root = str(Path(task.workspace_root).resolve())
            current_root = str(Path(root).resolve()) if root else ""
        except OSError:
            task_root, current_root = task.workspace_root, root
        if not current_root or task_root != current_root:
            self._report_plan_failure(
                "Workspace mismatch", "Workspace changed; plan was not created."
            )
            return None
        plan_service = self._coding_plan_service()
        existing = plan_service.current_for_task(task_id)
        if (
            existing is not None
            and existing.validation_status.value == "valid"
            and existing.user_decision.value == "pending"
        ):
            self._report_plan_failure(
                "Duplicate plan",
                "An active implementation plan already awaits user review.",
            )
            return None
        task_service = self._coding_task_service()
        try:
            state = task.state
            if state is CodingTaskState.INSPECTING:
                task = task_service.transition(task_id, CodingTaskState.PLANNING)
                state = task.state
            if state is CodingTaskState.PLANNING:
                task = task_service.transition(task_id, CodingTaskState.PLAN_GENERATING)
            elif state is CodingTaskState.PLAN_REVISION_REQUESTED:
                task = task_service.transition(task_id, CodingTaskState.PLAN_GENERATING)
            task = task_service.transition(task_id, CodingTaskState.PLAN_VALIDATING)
            self._update_coding_task_label(task.state.value)
        except Exception:
            pass
        inspected_files = list(getattr(self, "_kilo_files_inspected", []) or [])
        if not inspected_files and "kali_implementation_plan" in response_text:
            error = (
                "Implementation plan rejected: no workspace file was read with a "
                "read-only tool in this turn."
            )
            self._fail_coding_task(error)
            self._report_plan_failure("Inspection required", error)
            self._offer_plan_retry(error)
            return None
        try:
            if (
                existing is not None
                and existing.user_decision.value == "revision_requested"
            ):
                plan = plan_service.parse_plan_revision_response(
                    existing.plan_id,
                    response_text,
                    task=task,
                    inspected_files=inspected_files,
                    max_files=getattr(self._change_set_service(), "max_files", 64),
                )
            else:
                plan = plan_service.parse_plan_response(
                    response_text,
                    task=task,
                    inspected_files=inspected_files,
                    max_files=getattr(self._change_set_service(), "max_files", 64),
                )
        except PlanFormatError as exc:
            self._fail_coding_task(str(exc))
            self._report_plan_failure("Format rejected", f"Validation failed: {exc}")
            self._offer_plan_retry(str(exc))
            return None
        except PlanError as exc:
            self._fail_coding_task(str(exc))
            self._report_plan_failure("Validation rejected", f"Validation failed: {exc}")
            self._offer_plan_retry(str(exc))
            return None
        if plan is None:
            return None
        try:
            task = task_service.link_plan(
                task_id,
                plan.plan_id,
                plan.revision,
                workspace_root=task_root,
            )
            self._update_coding_task_label(task.state.value)
        except Exception:
            pass
        self._add_plan_card(plan)
        self._set_status("Implementation plan ready for your review")
        self.activity.emit("info", "Plan ready", plan.title[:160])
        return plan

    def _advance_coding_task_from_event(self, event) -> None:
        from aura.core.coding_tasks import CodingTaskState

        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return
        try:
            service = self._coding_task_service()
            task = service.get(task_id)
            if task is None:
                return
            if task.state is CodingTaskState.INSPECTING and isinstance(
                event,
                (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure, PlanUpdate),
            ):
                task = service.transition(task.task_id, CodingTaskState.PLANNING)
                self._update_coding_task_label(task.state.value)
        except Exception:
            pass
