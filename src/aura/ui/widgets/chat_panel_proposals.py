"""ChatPanel proposal mixin: proposal validation, review cards and retry."""
from __future__ import annotations

from pathlib import Path

from aura.core.change_proposals import ProposalError
from aura.core.kilo_change_proposals import (
    ChangeProposalContractError,
    ChangeProposalFormatError,
    ProposalProvenanceError,
    ProposalResponseProvenance,
    create_change_set_from_response,
    response_digest,
    validate_proposal_provenance,
)
from aura.ui.motion import single_shot
from aura.ui.qt import QFrame, QLabel, QPushButton, Qt, QVBoxLayout, Slot
from aura.ui.widgets.chat_panel_ui import _esc


class ChatPanelProposalMixin:
    def _proposal_retry_prompt_for(self, error: str) -> str:
        original = str(
            getattr(self, "_last_prompt", "")
            or getattr(self, "_kilo_task_title", "")
            or ""
        )
        return (
            "Your previous response could not be accepted as a KALI change proposal: "
            f"{error}\n"
            "Re-emit the proposal for the same request as exactly one fenced code block "
            "tagged kali-change-proposal. Do not modify files or call write/shell tools. "
            "Original request:\n"
            + original[:2000]
        )

    def _report_proposal_failure(
        self,
        state_label: str,
        message: str,
        *,
        retry: bool = False,
    ):
        self._append_html(f"<pre>[change proposal] {_esc(message)}</pre>")
        self._last_change_set_error = message
        self._set_status(f"Proposal {state_label.lower()}")
        self.activity.emit("warn", f"Proposal {state_label.lower()}", message[:160])
        allow_retry = bool(
            retry and not self._proposal_retry_attempted and not self._cancel_requested
        )
        if retry:
            self._proposal_retry_available = allow_retry
            if allow_retry:
                self._proposal_retry_prompt = self._proposal_retry_prompt_for(message)
        else:
            self._proposal_retry_available = False
            self._proposal_retry_prompt = ""
        self._add_proposal_failure_card(
            state_label, message, retry_available=allow_retry
        )
        return None

    def _add_proposal_failure_card(
        self,
        state_label: str,
        message: str,
        *,
        retry_available: bool,
    ) -> QFrame:
        if not hasattr(self, "_proposal_failure_cards"):
            self._proposal_failure_cards = []
        card = QFrame(self.chat_body)
        card.setObjectName("changeSetProposalFailureCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
        title = QLabel(f"Change proposal · {state_label}")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(title)
        detail = QLabel(message)
        detail.setWordWrap(True)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(detail)
        if retry_available:
            retry_btn = QPushButton("Retry once")
            retry_btn.setObjectName("retryChangeSetProposalButton")
            retry_btn.clicked.connect(self._request_proposal_retry)
            layout.addWidget(retry_btn)
            self._proposal_retry_button = retry_btn
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._proposal_failure_cards.append(card)
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return card

    @Slot()
    def _request_proposal_retry(self) -> bool:
        if self._proposal_retry_attempted or not self._proposal_retry_available:
            return False
        if self._cancel_requested or self._kilo_shutting_down:
            return False
        worker = self._kilo_worker
        if worker is not None and getattr(worker, "isRunning", lambda: False)():
            return False
        status = self._kilo_discovery_status
        if status is None or not getattr(status, "available", False):
            self._set_status("Kilo unavailable for proposal retry")
            return False
        prompt = self._proposal_retry_prompt
        if not prompt:
            return False
        self._proposal_retry_attempted = True
        self._proposal_retry_available = False
        self._proposal_retry_prompt = ""
        retry_btn = getattr(self, "_proposal_retry_button", None)
        if retry_btn is not None:
            retry_btn.setEnabled(False)
        self._set_proposal_lifecycle("retrying", status_text="Retrying proposal format...")
        self._append_html(
            "<pre>[change proposal] Retrying once in the same Kilo session..."
            "</pre>"
        )
        self._start_kilo_task(
            prompt,
            status,
            display_title="Retry proposal format",
            proposal_retry=True,
        )
        return True

    def _handle_kilo_change_proposal(
        self,
        response_text: str,
        session_id: str = "",
        *,
        provenance: ProposalResponseProvenance | None = None,
    ):
        """Validate an explicit structured proposal and create a reviewable change set."""
        looking_like_proposal = "kali_change_proposal" in (response_text or "")
        self._proposal_retry_available = False
        self._proposal_retry_prompt = ""
        if looking_like_proposal:
            self._set_proposal_lifecycle(
                "validating", status_text="Validating proposal..."
            )
        if provenance is not None:
            try:
                validate_proposal_provenance(
                    provenance,
                    expected_session_id=self._kilo_session_id or session_id,
                    expected_task_id=self._kilo_task_id,
                    expected_workspace=self._kilo_task_cwd
                    or str(self.state.workspace.root or ""),
                    response_text=response_text,
                )
            except ProposalProvenanceError as exc:
                self._set_proposal_lifecycle("response_rejected")
                if looking_like_proposal:
                    return self._report_proposal_failure(
                        "Response rejected", str(exc), retry=False
                    )
                return None
        task_root = str(getattr(self, "_kilo_task_cwd", "") or "")
        current_root = self.state.workspace.root
        service = self._change_set_service()
        if service is None:
            if looking_like_proposal:
                return self._report_proposal_failure(
                    "Proposal service unavailable",
                    "Change set service is unavailable; no proposal was created.",
                    retry=False,
                )
            return None
        if not task_root or current_root is None:
            if looking_like_proposal:
                return self._report_proposal_failure(
                    "Workspace mismatch",
                    "No active workspace identity is available; no proposal was created.",
                    retry=False,
                )
            return None
        try:
            task_root_resolved = str(Path(task_root).resolve())
            current_root_resolved = str(Path(current_root).resolve())
        except OSError:
            task_root_resolved = task_root
            current_root_resolved = str(current_root)
        if task_root_resolved != current_root_resolved:
            if looking_like_proposal:
                return self._report_proposal_failure(
                    "Workspace mismatch",
                    "Workspace changed during generation; proposal was not created "
                    "for the active workspace.",
                    retry=False,
                )
            return None
        if getattr(service, "closed", False):
            return self._report_proposal_failure(
                "Proposal could not be created",
                "Proposal could not be created: change set service is closed.",
                retry=False,
            )
        task_service = self._coding_task_service()
        existing_task = task_service.get(str(getattr(self, "_kilo_task_id", "") or ""))
        plan_service = self._coding_plan_service()
        current_plan = plan_service.current_for_task(
            str(getattr(self, "_kilo_task_id", "") or "")
        )
        existing_change_set = None
        if existing_task is not None and existing_task.change_set_id:
            existing_change_set = service.get(existing_task.change_set_id)
        if (
            existing_change_set is not None
            and (current_plan is None or not existing_task.plan_id)
        ):
            self._sync_coding_task_from_change_set(existing_change_set)
            self._set_proposal_lifecycle("duplicate_rejected")
            return self._report_proposal_failure(
                "Proposal could not be created",
                "Proposal could not be created: a change set already exists "
                "for this coding task; duplicate proposal completion was ignored.",
                retry=False,
            )
        if current_plan is not None:
            if existing_task is None or not plan_service.proposal_allowed(
                current_plan, task=existing_task
            ):
                return self._report_proposal_failure(
                    "Plan not accepted",
                    "Proposal could not be created: the current implementation plan "
                    "must be accepted by the user before proposal generation.",
                    retry=False,
                )
            try:
                from aura.core.coding_plans import validate_proposal_scope
                from aura.core.kilo_change_proposals import parse_proposal_response

                parsed = parse_proposal_response(response_text, task_root_resolved)
                if parsed is not None:
                    scope = validate_proposal_scope(
                        current_plan,
                        task=existing_task,
                        proposal=parsed,
                        inspected_files=list(
                            getattr(self, "_kilo_files_inspected", []) or []
                        )
                        or list(current_plan.files_to_inspect),
                    )
                    self._last_scope_validation = scope
                    self._last_scope_plan = current_plan
                    current_plan.scope_status = scope.outcome.value
                    current_plan.scope_warnings = list(scope.warnings)
                    current_plan.scope_errors = list(scope.errors)
                    self._refresh_plan_card(current_plan)
                    if not scope.allowed:
                        detail = "; ".join(scope.errors) or scope.outcome.value
                        return self._report_proposal_failure(
                            "Outside plan scope"
                            if scope.outcome.value == "out_of_scope"
                            else "Scope validation failed",
                            f"Proposal rejected by scope validation "
                            f"({scope.outcome.value}): {detail}",
                            retry=False,
                        )
                    proposed_steps = {
                        step_id
                        for item in parsed.files
                        for step_id in (getattr(item, "step_ids", []) or [])
                    }
                    proposed_paths = {item.path for item in parsed.files}
                    linked_ids = list(
                        getattr(existing_task, "change_set_ids", []) or []
                    ) or ([existing_task.change_set_id] if existing_task.change_set_id else [])
                    for linked_id in linked_ids:
                        linked = service.get(linked_id)
                        if linked is None:
                            continue
                        linked_steps = {
                            step_id
                            for entry in linked.files
                            for step_id in (getattr(entry, "step_ids", []) or [])
                        }
                        linked_paths = {
                            entry.file_path
                            for entry in linked.files
                            if getattr(entry, "included", True)
                        }
                        if proposed_steps & linked_steps:
                            self._set_proposal_lifecycle("duplicate_rejected")
                            return self._report_proposal_failure(
                                "Proposal could not be created",
                                "Proposal rejected: plan step(s) "
                                + ", ".join(sorted(proposed_steps & linked_steps))
                                + " already have a linked change set.",
                                retry=False,
                            )
                        if proposed_paths & linked_paths:
                            self._set_proposal_lifecycle("duplicate_rejected")
                            return self._report_proposal_failure(
                                "Proposal could not be created",
                                "Proposal rejected: target path(s) "
                                + ", ".join(sorted(proposed_paths & linked_paths))
                                + " are already locked by another change set.",
                                retry=False,
                            )
            except ProposalError:
                pass
            except Exception as exc:
                return self._report_proposal_failure(
                    "Scope validation unavailable",
                    f"Proposal could not be created: scope validation failed: {exc}",
                    retry=False,
                )
        self._ensure_coding_task_validating(task_root_resolved)
        try:
            change_set = create_change_set_from_response(
                response_text,
                service,
                task_root_resolved,
                task_id=getattr(self, "_kilo_task_id", "") or session_id,
            )
        except ChangeProposalFormatError as exc:
            self._last_invalid_proposal_digest = response_digest(response_text)
            self._set_proposal_lifecycle("format_rejected")
            return self._report_proposal_failure(
                "Format rejected",
                f"Validation failed: {exc}",
                retry=True,
            )
        except ChangeProposalContractError as exc:
            message = str(exc)
            stale = "stale" in message.lower()
            self._set_proposal_lifecycle("invalidated" if stale else "rejected")
            return self._report_proposal_failure(
                "Stale proposal" if stale else "Proposal rejected",
                f"Validation failed: {message}",
                retry=False,
            )
        except Exception as exc:
            self._set_proposal_lifecycle("service_unavailable")
            return self._report_proposal_failure(
                "Proposal service unavailable",
                f"Proposal could not be created: {exc}",
                retry=False,
            )
        if change_set is None:
            self._set_proposal_lifecycle("idle")
            return None
        try:
            task = task_service.get(str(getattr(self, "_kilo_task_id", "") or ""))
            if task is not None:
                if task.change_set_id and task.change_set_id != change_set.change_set_id:
                    task_service.link_additional_change_set(
                        task.task_id,
                        change_set.change_set_id,
                        workspace_root=task_root_resolved,
                        change_set_workspace=getattr(change_set, "workspace_root", None),
                    )
                else:
                    task_service.link_change_set(
                        task.task_id,
                        change_set.change_set_id,
                        workspace_root=task_root_resolved,
                        change_set_workspace=getattr(change_set, "workspace_root", None),
                    )
        except Exception:
            pass
        self._sync_coding_task_from_change_set(change_set)
        self._last_change_set_id = change_set.change_set_id
        self._last_change_set_error = ""
        self._proposal_lifecycle_state = "ready_for_review"
        self._proposal_retry_available = False
        self._add_change_set_card(change_set)
        self._set_status("Proposal received; review available")
        self.change_set_proposal_ready.emit(change_set)
        return change_set
