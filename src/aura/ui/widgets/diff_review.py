"""Hunk-level AI edit review dialog with inline and side-by-side comparison."""
from __future__ import annotations

import difflib
from collections.abc import Callable
from pathlib import Path

from aura.core.change_proposals import ChangeProposal, ProposalError
from aura.core.diff_review import DiffReviewSession
from aura.ui.qt import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    Qt,
    QVBoxLayout,
    QWidget,
)
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.diff_view import DiffView, SideBySideDiffView
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.living_chrome import attach_pointer_light
from aura.ui.widgets.sidebar_3d import CompactRowDelegate


def _unified(old: str, new: str, path: str = "") -> str:
    return "\n".join(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=f"{path or 'current'} (original)",
            tofile=f"{path or 'current'} (proposed)",
            lineterm="",
        )
    )


class DiffReviewDialog(QDialog):
    """Modal review for one proposed edit; returns the accepted text."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "Review AI edit",
        path: str = "",
        original: str = "",
        proposed: str = "",
        tokens: dict | None = None,
        target_label: str = "",
        read_only: bool = False,
        proposal: ChangeProposal | None = None,
        proposal_service=None,
        on_before_apply: Callable[[], tuple[bool, str]] | None = None,
        on_after_file_change: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(980, 720)
        self._tokens = tokens or {}
        self._read_only = bool(read_only)
        self._path = path
        self._proposal = proposal
        self._proposal_service = proposal_service
        self._on_before_apply = on_before_apply
        self._on_after_file_change = on_after_file_change
        self.session = DiffReviewSession(original=original, proposed=proposed, path=path)
        self._hunk_checks: dict[int, QCheckBox] = {}
        self._mode = "inline"
        self._build_ui(target_label)
        self._reset_hunk_widgets()
        self._refresh_preview()
        self._refresh_proposal_panel()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _build_ui(self, target_label: str) -> None:
        self.setObjectName("diffReviewDialog")
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        name = Path(self._path).name if self._path else "Untitled"
        header_card = QFrame(self)
        header_card.setObjectName("reviewHeaderCard")
        header_row = QHBoxLayout(header_card)
        header_row.setContentsMargins(14, 10, 14, 10)
        header_row.setSpacing(12)

        icon_label = QLabel(header_card)
        icon_label.setObjectName("reviewFileIcon")
        icon_label.setFixedSize(34, 34)
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if self._path:
            icon = file_icon(self._path, 24)
        else:
            icon = ui_icon("file", muted_color(), size=20)
        if not icon.isNull():
            icon_label.setPixmap(icon.pixmap(22, 22))
        header_row.addWidget(icon_label)

        copy_col = QVBoxLayout()
        copy_col.setContentsMargins(0, 0, 0, 0)
        copy_col.setSpacing(2)
        title = QLabel(name, header_card)
        title.setObjectName("reviewTitle")
        copy_col.addWidget(title)
        meta = QLabel(
            target_label
            or ("Controlled proposal" if self._proposal is not None else "Review proposed change"),
            header_card,
        )
        meta.setObjectName("reviewSubtitle")
        copy_col.addWidget(meta)
        header_row.addLayout(copy_col, 1)

        summary_chip = QLabel(self.session.summary().label(), header_card)
        summary_chip.setObjectName("reviewStatChip")
        header_row.addWidget(summary_chip)
        root.addWidget(header_card)
        self._header_light = attach_pointer_light(header_card)

        note = QLabel(
            (
                "Controlled proposal review. Review and approval never write files; "
                "Apply is a separate explicit action after approval."
                if self._proposal is not None
                else "Read-only agent proposal. Nothing can be applied from this preview."
            )
            if self._read_only
            else "Review every hunk. Nothing is written until you apply the accepted changes."
        )
        note.setObjectName("reviewNote")
        note.setWordWrap(True)
        root.addWidget(note)
        self.proposal_status_label = QLabel("")
        self.proposal_status_label.setObjectName("proposalStatusLabel")
        self.proposal_status_label.setWordWrap(True)
        self.proposal_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.proposal_status_label.hide()
        root.addWidget(self.proposal_status_label)

        mode_bar = QFrame(self)
        mode_bar.setObjectName("reviewModeBar")
        mode_row = QHBoxLayout(mode_bar)
        mode_row.setContentsMargins(4, 4, 10, 4)
        mode_row.setSpacing(4)
        self.inline_btn = QPushButton("Inline")
        self.inline_btn.setObjectName("reviewModeButton")
        self.inline_btn.setCheckable(True)
        self.inline_btn.setChecked(True)
        self.side_btn = QPushButton("Side by side")
        self.side_btn.setObjectName("reviewModeButton")
        self.side_btn.setCheckable(True)
        self.inline_btn.clicked.connect(lambda: self._set_mode("inline"))
        self.side_btn.clicked.connect(lambda: self._set_mode("side"))
        mode_row.addWidget(self.inline_btn)
        mode_row.addWidget(self.side_btn)
        mode_row.addStretch(1)
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("reviewSummary")
        mode_row.addWidget(self.summary_label)
        root.addWidget(mode_bar)

        self.diff_view = DiffView()
        bd = self.diff_view
        bd.setMinimumHeight(190)
        self.side_view = SideBySideDiffView()
        self.side_view.setMinimumHeight(190)
        self.side_view.set_files(f"{name} · original", f"{name} · proposed")
        self.side_view.hide()
        root.addWidget(bd, 2)
        root.addWidget(self.side_view, 2)

        hunk_area = QScrollArea()
        hunk_area.setWidgetResizable(True)
        hunk_area.setMinimumHeight(150)
        self.hunk_container = QWidget()
        self.hunk_layout = QVBoxLayout(self.hunk_container)
        self.hunk_layout.setContentsMargins(4, 4, 4, 4)
        self.hunk_layout.setSpacing(6)
        hunk_area.setWidget(self.hunk_container)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._hunk_shade = ScrollEdgeShade(hunk_area)
        root.addWidget(hunk_area, 1)

        action_bar = QFrame(self)
        action_bar.setObjectName("reviewActionBar")
        actions = QHBoxLayout(action_bar)
        actions.setContentsMargins(0, 8, 0, 0)
        actions.setSpacing(6)
        self.accept_all_btn = QPushButton("Accept all")
        self.reject_all_btn = QPushButton("Reject all")
        self.restore_btn = QPushButton("Restore original")
        self.cancel_btn = QPushButton("Cancel")
        self.apply_btn = QPushButton("Apply accepted changes")
        self.apply_btn.setProperty("primary", True)
        self.accept_all_btn.clicked.connect(self._accept_all)
        self.reject_all_btn.clicked.connect(self._reject_all)
        self.restore_btn.clicked.connect(self._restore_original)
        self.cancel_btn.clicked.connect(self.reject)
        self.apply_btn.clicked.connect(self._apply)
        actions.addWidget(self.accept_all_btn)
        actions.addWidget(self.reject_all_btn)
        actions.addWidget(self.restore_btn)
        actions.addStretch(1)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.apply_btn)
        self.review_proposal_btn = QPushButton("Review proposal")
        self.review_proposal_btn.setObjectName("reviewProposalButton")
        self.reject_proposal_btn = QPushButton("Reject proposal")
        self.reject_proposal_btn.setObjectName("rejectProposalButton")
        self.approve_proposal_btn = QPushButton("Approve proposal")
        self.approve_proposal_btn.setObjectName("approveProposalButton")
        self.approve_proposal_btn.setProperty("primary", True)
        self.apply_proposal_btn = QPushButton("Apply approved change")
        self.apply_proposal_btn.setObjectName("applyProposalButton")
        self.apply_proposal_btn.setProperty("primary", True)
        self.verify_proposal_btn = QPushButton("Verify applied change")
        self.verify_proposal_btn.setObjectName("verifyProposalButton")
        self.rollback_proposal_btn = QPushButton("Roll back change")
        self.rollback_proposal_btn.setObjectName("rollbackProposalButton")
        self.review_proposal_btn.clicked.connect(self._review_proposal)
        self.reject_proposal_btn.clicked.connect(self._reject_proposal)
        self.approve_proposal_btn.clicked.connect(self._approve_proposal)
        self.apply_proposal_btn.clicked.connect(self._apply_proposal)
        self.verify_proposal_btn.clicked.connect(self._verify_proposal)
        self.rollback_proposal_btn.clicked.connect(self._rollback_proposal)
        actions.addWidget(self.review_proposal_btn)
        actions.addWidget(self.reject_proposal_btn)
        actions.addWidget(self.approve_proposal_btn)
        actions.addWidget(self.apply_proposal_btn)
        actions.addWidget(self.verify_proposal_btn)
        actions.addWidget(self.rollback_proposal_btn)
        proposal_buttons = (
            self.review_proposal_btn,
            self.reject_proposal_btn,
            self.approve_proposal_btn,
            self.apply_proposal_btn,
            self.verify_proposal_btn,
            self.rollback_proposal_btn,
        )
        for button in proposal_buttons:
            button.setVisible(self._proposal is not None)
        if self._read_only:
            self.accept_all_btn.hide()
            self.reject_all_btn.hide()
            self.restore_btn.hide()
            self.apply_btn.hide()
            self.cancel_btn.setText("Close")
        root.addWidget(action_bar)

        if self._tokens:
            self._apply_theme(self._tokens)

    def _apply_theme(self, tokens: dict) -> None:
        self._tokens = dict(tokens)
        try:
            self.diff_view.apply_theme(tokens)
            self.side_view.set_tokens(tokens)
        except Exception:
            pass

    def _set_mode(self, mode: str) -> None:
        self._mode = mode
        self.inline_btn.setChecked(mode == "inline")
        self.side_btn.setChecked(mode == "side")
        self._refresh_preview()
        if mode == "inline":
            self.diff_view.show()
            self.side_view.hide()
        else:
            self.diff_view.hide()
            self.side_view.show()

    def _reset_hunk_widgets(self) -> None:
        while self.hunk_layout.count():
            item = self.hunk_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._hunk_checks.clear()
        reviewable = self.session.reviewable_hunks
        if not reviewable:
            label = QLabel("No hunk-level changes were detected.")
            self.hunk_layout.addWidget(label)
            self.hunk_layout.addStretch(1)
            return
        for index, hunk in reviewable:
            box = QFrame()
            box.setObjectName("reviewHunkCard")
            box.setFrameShape(QFrame.Shape.StyledPanel)
            layout = QVBoxLayout(box)
            layout.setContentsMargins(10, 8, 10, 8)
            layout.setSpacing(6)
            top = QHBoxLayout()
            check = QCheckBox(f"Hunk {index + 1} · {hunk.header or 'change'}")
            check.setChecked(index in self.session.accepted)
            check.toggled.connect(lambda checked, i=index: self._on_hunk_toggled(i, checked))
            self._hunk_checks[index] = check
            top.addWidget(check)
            top.addStretch(1)
            if not self._read_only:
                accept_btn = QPushButton("Accept")
                accept_btn.setObjectName("compactButton")
                reject_btn = QPushButton("Reject")
                reject_btn.setObjectName("compactButton")
                accept_btn.clicked.connect(lambda _=False, i=index: self._set_hunk(i, True))
                reject_btn.clicked.connect(lambda _=False, i=index: self._set_hunk(i, False))
                top.addWidget(accept_btn)
                top.addWidget(reject_btn)
            layout.addLayout(top)
            preview = QLabel()
            preview.setObjectName("reviewHunkPreview")
            preview.setTextFormat(Qt.TextFormat.PlainText)
            preview.setWordWrap(False)
            lines: list[str] = []
            for kind, text in hunk.lines:
                prefix = "+" if kind == "add" else "-" if kind == "del" else " "
                lines.append(f"{prefix} {text}")
            preview.setText("\n".join(lines[:40]))
            layout.addWidget(preview)
            self.hunk_layout.addWidget(box)
        self.hunk_layout.addStretch(1)

    def _refresh_preview(self) -> None:
        result = self.session.result_text()
        unified = _unified(self.session.original, result, self._path)
        try:
            self.diff_view.set_diff(self.session.original, result)
            self.side_view.set_diff_text(unified)
        except Exception:
            pass
        if self._mode == "inline":
            self.diff_view.show()
            self.side_view.hide()
        else:
            self.diff_view.hide()
            self.side_view.show()
        self.summary_label.setText(
            f"{self.session.summary().label()} · {len(self.session.accepted)}/"
            f"{len(self.session.reviewable_hunks)} hunks accepted"
        )
        self.apply_btn.setEnabled(bool(self.session.accepted) and self.session.has_changes())
        accept_btn = getattr(self, "accept_all_btn", None)
        if accept_btn is not None:
            accept_btn.setEnabled(not self.session.is_accepted_all())

    def _on_hunk_toggled(self, index: int, checked: bool) -> None:
        self.session.set_hunk(index, checked)
        self._refresh_preview()

    def _set_hunk(self, index: int, accepted: bool) -> None:
        self.session.set_hunk(index, accepted)
        check = self._hunk_checks.get(index)
        if check is not None:
            check.blockSignals(True)
            check.setChecked(accepted)
            check.blockSignals(False)
        self._refresh_preview()

    def _accept_all(self) -> None:
        self.session.accept_all()
        self._refresh_all_hunks()

    def _reject_all(self) -> None:
        self.session.reject_all()
        self._refresh_all_hunks()

    def _restore_original(self) -> None:
        self.session.restore_original()
        self._refresh_all_hunks()

    def _refresh_all_hunks(self) -> None:
        self._reset_hunk_widgets()
        self._refresh_preview()

    def _apply(self) -> None:
        self.accept()

    def _refresh_proposal_panel(self) -> None:
        if self._proposal is None:
            return
        proposal = self._proposal
        warning = ""
        pre_application_states = {"ready_for_review", "reviewed", "approved"}
        if self._proposal_service is not None:
            try:
                if proposal.state.value in pre_application_states:
                    ok, reason = self._proposal_service.validate_current(
                        proposal.proposal_id
                    )
                    if not ok:
                        warning = reason
                proposal = self._proposal_service.get(proposal.proposal_id) or proposal
                self._proposal = proposal
            except ProposalError as exc:
                warning = str(exc)
        backup_text = proposal.backup_id or "not created"
        application_text = proposal.application_status
        if proposal.application_id:
            application_text += f" ({proposal.application_id})"
        lines = [
            f"Proposal: {proposal.proposal_id}",
            f"File: {proposal.file_path}",
            f"Workspace: {proposal.workspace_id}",
            f"State: {proposal.state.value}",
            (
                "Review: "
                f"{proposal.review_status} | Approval: {proposal.approval_status} | "
                f"Application: {application_text}"
            ),
            (
                f"Verification: {proposal.verification_status} | "
                f"Rollback: {proposal.rollback_status} | "
                f"Project checks: {proposal.project_checks_status}"
            ),
            f"Backup: {backup_text}",
            f"Original SHA-256: {proposal.original_hash}",
            f"Proposed SHA-256: {proposal.proposed_hash}",
            f"Change: {proposal.summary}",
            f"Changed line ranges: {proposal.changed_ranges or 'none'}",
        ]
        if proposal.verification_details:
            lines.append(f"Verification detail: {proposal.verification_details}")
        if proposal.last_error:
            lines.append(f"Last error: {proposal.last_error}")
        if warning or proposal.invalidation_reason:
            lines.append(f"Warning: {warning or proposal.invalidation_reason}")
        self.proposal_status_label.setText("\n".join(lines))
        self.proposal_status_label.show()
        state = proposal.state.value
        self.review_proposal_btn.setEnabled(state == "ready_for_review")
        self.reject_proposal_btn.setEnabled(state in {"ready_for_review", "reviewed"})
        self.approve_proposal_btn.setEnabled(state == "reviewed")
        self.apply_proposal_btn.setEnabled(state == "approved")
        self.verify_proposal_btn.setEnabled(state == "applied")
        rollback_available = bool(
            proposal.application_id
            and state in {"applied", "verified", "failed"}
            and proposal.rollback_status != "rolled_back"
        )
        self.rollback_proposal_btn.setEnabled(rollback_available)

    def _append_proposal_message(self, message: str) -> None:
        current = self.proposal_status_label.text()
        self.proposal_status_label.setText(
            f"{current}\n{message}" if current else message
        )

    def _run_proposal_action(self, action: Callable[[], object], label: str) -> bool:
        if self._proposal is None or self._proposal_service is None:
            return False
        try:
            action()
        except ProposalError as exc:
            self._refresh_proposal_panel()
            self._append_proposal_message(f"{label} blocked: {exc}")
            return False
        self._refresh_proposal_panel()
        return True

    def _notify_file_changed(self, action: str) -> None:
        if self._proposal is None or self._on_after_file_change is None:
            return
        target = str(Path(self._proposal.workspace_root) / self._proposal.file_path)
        try:
            self._on_after_file_change(target, action)
        except Exception:
            pass

    def _review_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        if self._run_proposal_action(
            lambda: self._proposal_service.review(
                self._proposal.proposal_id,
                actor="user",
                workspace_root=self._proposal.workspace_root,
            ),
            "Review",
        ):
            self._append_proposal_message("Proposal reviewed; approval is still separate")

    def _approve_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        if self._run_proposal_action(
            lambda: self._proposal_service.approve(
                self._proposal.proposal_id,
                actor="user",
                workspace_root=self._proposal.workspace_root,
            ),
            "Approval",
        ):
            self._append_proposal_message(
                "Proposal approved; no file was written. Apply is a separate action"
            )

    def _reject_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        if self._run_proposal_action(
            lambda: self._proposal_service.reject(
                self._proposal.proposal_id, actor="user", reason="rejected in review dialog"
            ),
            "Reject",
        ):
            self._append_proposal_message("Proposal rejected; no file was written")

    def _apply_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        if self._on_before_apply is not None:
            try:
                ok, message = self._on_before_apply()
            except Exception as exc:
                ok, message = False, str(exc)
            if not ok:
                self._refresh_proposal_panel()
                self._append_proposal_message(
                    f"Apply blocked: {message or 'unsaved buffer resolution required'}"
                )
                return
        decision = None
        try:
            decision = self._proposal_service.request_application(
                self._proposal.proposal_id,
                workspace_root=self._proposal.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh_proposal_panel()
            self._append_proposal_message(f"Apply blocked: {exc}")
            return
        self._refresh_proposal_panel()
        if decision.allowed:
            self._notify_file_changed("apply")
            self._append_proposal_message(
                f"Applied: {decision.status} | backup: {decision.backup_id or 'none'} | "
                "verification has not run"
            )
        else:
            self._append_proposal_message(f"Apply blocked: {decision.reason}")

    def _verify_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        decision = None
        try:
            decision = self._proposal_service.verify_application(
                self._proposal.proposal_id,
                workspace_root=self._proposal.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh_proposal_panel()
            self._append_proposal_message(f"Verification blocked: {exc}")
            return
        self._refresh_proposal_panel()
        if decision.allowed:
            self._append_proposal_message(
                "Verification passed: content, containment, journal and backup checks are valid"
            )
        else:
            self._append_proposal_message(
                f"Verification {decision.status or 'failed'}: {decision.reason}"
            )

    def _rollback_proposal(self) -> None:
        if self._proposal is None or self._proposal_service is None:
            return
        decision = None
        try:
            decision = self._proposal_service.rollback_application(
                self._proposal.proposal_id,
                workspace_root=self._proposal.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh_proposal_panel()
            self._append_proposal_message(f"Rollback blocked: {exc}")
            return
        self._refresh_proposal_panel()
        if decision.allowed:
            self._notify_file_changed("rollback")
            self._append_proposal_message(
                "Rollback complete: verified backup restored the original file"
            )
        else:
            self._append_proposal_message(
                f"Rollback {decision.status or 'failed'}: {decision.reason}"
            )

    def result_text(self) -> str:
        return self.session.result_text()


def show_diff_review(
    parent: QWidget | None,
    *,
    title: str,
    path: str,
    original: str,
    proposed: str,
    tokens: dict | None = None,
    target_label: str = "",
) -> str | None:
    """Run the review dialog and return accepted text, or None when cancelled."""
    dialog = DiffReviewDialog(
        parent,
        title=title,
        path=path,
        original=original,
        proposed=proposed,
        tokens=tokens,
        target_label=target_label,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.result_text()


class ChangeSetReviewDialog(QDialog):
    """Review and drive a multi-file change set through the controlled pipeline."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title: str = "Review change set",
        change_set,
        change_set_service,
        tokens: dict | None = None,
        on_before_apply: Callable[[], tuple[bool, str]] | None = None,
        on_after_file_change: Callable[[str, str], None] | None = None,
        confirm_rollback: Callable[[], bool] | None = None,
        on_state_changed: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(1040, 780)
        self.setObjectName("changeSetReviewDialog")
        self._tokens = tokens or {}
        self._change_set = change_set
        self._service = change_set_service
        self._on_before_apply = on_before_apply
        self._on_after_file_change = on_after_file_change
        self._confirm_rollback = confirm_rollback
        self._on_state_changed = on_state_changed
        self.file_list: QListWidget | None = None
        self._build_ui()
        self._refresh()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        try:
            from aura.ui.motion import fade_window, motion_allowed

            parent = self.parentWidget()
            config_service = getattr(getattr(parent, "state", None), "config_service", None)
            if motion_allowed(config_service):
                fade_window(self, 150)
        except Exception:
            pass

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)

        self.header_label = QLabel("")
        self.header_label.setObjectName("reviewTitle")
        self.header_label.setWordWrap(True)
        root.addWidget(self.header_label)
        self.status_label = QLabel("")
        self.status_label.setObjectName("changeSetStatusLabel")
        self.status_label.setWordWrap(True)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.status_label)

        body = QHBoxLayout()
        body.setSpacing(10)
        left = QVBoxLayout()
        files_caption = QLabel("Files in change set")
        files_caption.setObjectName("reviewSectionCaption")
        left.addWidget(files_caption)
        self.file_list = QListWidget()
        self.file_list.setObjectName("reviewFileList")
        self.file_list.setMouseTracking(True)
        self.file_list.setItemDelegate(CompactRowDelegate(self.file_list))
        self.file_list.setMinimumWidth(290)
        self.file_list.currentRowChanged.connect(lambda _row: self._refresh_diff())
        left.addWidget(self.file_list, 1)
        body.addLayout(left, 1)

        right = QVBoxLayout()
        self.file_detail_label = QLabel("Select a file to inspect its diff.")
        self.file_detail_label.setObjectName("reviewSubtitle")
        self.file_detail_label.setWordWrap(True)
        self.file_detail_label.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.file_detail_label)
        self.diff_view = DiffView()
        self.diff_view.setMinimumHeight(240)
        right.addWidget(self.diff_view, 1)
        body.addLayout(right, 3)
        root.addLayout(body, 1)

        controls = QHBoxLayout()
        self.review_file_btn = QPushButton("Review current file")
        self.review_file_btn.setObjectName("reviewChangeSetFileButton")
        self.exclude_file_btn = QPushButton("Exclude file")
        self.exclude_file_btn.setObjectName("excludeChangeSetFileButton")
        self.include_file_btn = QPushButton("Include file")
        self.include_file_btn.setObjectName("includeChangeSetFileButton")
        self.review_all_btn = QPushButton("Review all files")
        self.review_all_btn.setObjectName("reviewChangeSetButton")
        self.reject_change_set_btn = QPushButton("Reject change set")
        self.reject_change_set_btn.setObjectName("rejectChangeSetButton")
        self.approve_change_set_btn = QPushButton("Approve change set")
        self.approve_change_set_btn.setObjectName("approveChangeSetButton")
        self.apply_change_set_btn = QPushButton("Apply change set")
        self.apply_change_set_btn.setObjectName("applyChangeSetButton")
        self.apply_change_set_btn.setProperty("primary", True)
        self.verify_change_set_btn = QPushButton("Verify change set")
        self.verify_change_set_btn.setObjectName("verifyChangeSetButton")
        self.rollback_change_set_btn = QPushButton("Roll back change set")
        self.rollback_change_set_btn.setObjectName("rollbackChangeSetButton")
        self.close_btn = QPushButton("Close")
        self.review_file_btn.clicked.connect(self._review_selected)
        self.exclude_file_btn.clicked.connect(self._exclude_selected)
        self.include_file_btn.clicked.connect(self._include_selected)
        self.review_all_btn.clicked.connect(self._review_all)
        self.reject_change_set_btn.clicked.connect(self._reject_change_set)
        self.approve_change_set_btn.clicked.connect(self._approve_change_set)
        self.apply_change_set_btn.clicked.connect(self._apply_change_set)
        self.verify_change_set_btn.clicked.connect(self._verify_change_set)
        self.rollback_change_set_btn.clicked.connect(self._rollback_change_set)
        self.close_btn.clicked.connect(self.reject)
        for button in (
            self.review_file_btn,
            self.exclude_file_btn,
            self.include_file_btn,
            self.review_all_btn,
            self.reject_change_set_btn,
            self.approve_change_set_btn,
        ):
            controls.addWidget(button)
        controls.addStretch(1)
        controls.addWidget(self.apply_change_set_btn)
        controls.addWidget(self.verify_change_set_btn)
        controls.addWidget(self.rollback_change_set_btn)
        controls.addWidget(self.close_btn)
        root.addLayout(controls)
        if self._tokens:
            self.diff_view.apply_theme(self._tokens)

    def _selected_file(self):
        if self.file_list is None:
            return None
        row = self.file_list.currentRow()
        if row < 0:
            return None
        item = self.file_list.item(row)
        if item is None:
            return None
        proposal_id = item.data(Qt.ItemDataRole.UserRole)
        return self._change_set.get_file(str(proposal_id or ""))

    def _refresh(self) -> None:
        if self._service is not None:
            try:
                current = self._service.get(self._change_set.change_set_id)
                if current is not None:
                    self._change_set = current
            except Exception:
                pass
        change_set = self._change_set
        included = change_set.included_files
        self.header_label.setText(
            f"<b>{change_set.change_set_id}</b> · {change_set.summary}"
        )
        state = change_set.state.value
        warning = ""
        if self._service is not None:
            try:
                if state in {"ready_for_review", "reviewed", "approved"}:
                    ok, reason = self._service.validate_current(change_set.change_set_id)
                    if not ok:
                        warning = reason
                        current = self._service.get(change_set.change_set_id)
                        if current is not None:
                            self._change_set = current
                            change_set = current
                            state = change_set.state.value
            except ProposalError as exc:
                warning = str(exc)
        lines = [
            f"Workspace: {change_set.workspace_id}",
            (
                f"State: {state} | Review: {change_set.review_status} | "
                f"Approval: {change_set.approval_status}"
            ),
            (
                f"Files: {len(included)} included / {len(change_set.files)} total | "
                f"+{change_set.total_additions} -{change_set.total_deletions}"
            ),
            (
                f"Application: {change_set.application_status} | Verification: "
                f"{change_set.verification_status} | Rollback: "
                f"{change_set.rollback_status} | Project checks: "
                f"{change_set.project_checks_status}"
            ),
            f"Transaction: {change_set.transaction_id or 'none'}",
        ]
        if change_set.partial_failure:
            lines.append("PARTIAL FAILURE: one or more files require review or recovery.")
        if change_set.recovery_status:
            lines.append(f"Recovery: {change_set.recovery_status}")
        if change_set.last_error:
            lines.append(f"Last error: {change_set.last_error}")
        if warning:
            lines.append(f"Warning: {warning}")
        self.status_label.setText("\n".join(lines))
        self._refresh_file_list()
        self._refresh_diff()
        self._refresh_buttons(state)
        self._notify_state_changed()

    def _notify_state_changed(self) -> None:
        if self._on_state_changed is None:
            return
        try:
            self._on_state_changed(self._change_set.change_set_id)
        except Exception:
            pass

    def _refresh_file_list(self) -> None:
        if self.file_list is None:
            return
        current_id = ""
        selected = self._selected_file()
        if selected is not None:
            current_id = selected.proposal_id
        self.file_list.blockSignals(True)
        self.file_list.clear()
        target_row = 0
        for index, item in enumerate(self._change_set.files):
            status = "included" if item.included else "excluded"
            if item.validation_status != "valid":
                status = item.validation_status
            label = (
                f"{item.file_path} · {status} · review:{item.review_status} · "
                f"apply:{item.application_status} · verify:{item.verification_status}"
            )
            entry = QListWidgetItem(label)
            entry.setData(Qt.ItemDataRole.UserRole, item.proposal_id)
            self.file_list.addItem(entry)
            if item.proposal_id == current_id:
                target_row = index
        self.file_list.blockSignals(False)
        if self.file_list.count():
            self.file_list.setCurrentRow(
                min(target_row, self.file_list.count() - 1)
            )

    def _refresh_diff(self) -> None:
        item = self._selected_file()
        if item is None:
            self.file_detail_label.setText("No file proposal selected.")
            return
        warnings = []
        if item.validation_status != "valid":
            warnings.append(f"validation={item.validation_status}")
        if not item.included:
            warnings.append("excluded from the change set")
        detail = [
            f"File: {item.file_path}",
            f"Proposal: {item.proposal_id}",
            (
                f"Included: {item.included} | Review: {item.review_status} | "
                f"Validation: {item.validation_status}"
            ),
            (
                f"Application: {item.application_status} | Verification: "
                f"{item.verification_status}"
            ),
            f"Original SHA-256: {item.original_hash}",
            f"Proposed SHA-256: {item.proposed_hash}",
            f"Changed line ranges: {item.changed_ranges or 'none'}",
            f"Summary: {item.summary}",
        ]
        if warnings:
            detail.append("Warning: " + "; ".join(warnings))
        self.file_detail_label.setText("\n".join(detail))
        try:
            self.diff_view.set_diff(item.original_content, item.proposed_content)
        except Exception:
            pass

    def _refresh_buttons(self, state: str) -> None:
        change_set = self._change_set
        item = self._selected_file()
        editable = state in {"ready_for_review", "reviewed", "approved"}
        self.review_file_btn.setEnabled(
            bool(
                item
                and item.included
                and item.review_status != "reviewed"
                and state in {"ready_for_review", "reviewed"}
            )
        )
        self.exclude_file_btn.setEnabled(bool(item and item.included and editable))
        self.include_file_btn.setEnabled(bool(item and not item.included and editable))
        self.review_all_btn.setEnabled(state == "ready_for_review")
        self.reject_change_set_btn.setEnabled(
            state in {"ready_for_review", "reviewed", "approved"}
        )
        self.approve_change_set_btn.setEnabled(state == "reviewed")
        self.apply_change_set_btn.setEnabled(
            state == "approved" and change_set.approval_status == "approved"
        )
        self.verify_change_set_btn.setEnabled(state == "applied")
        self.rollback_change_set_btn.setEnabled(
            bool(
                change_set.transaction_id
                and state
                in {
                    "applied",
                    "verified",
                    "failed",
                    "partial_failure",
                    "manual_recovery_required",
                }
                and change_set.rollback_status != "rolled_back"
            )
        )

    def _append_message(self, message: str) -> None:
        self.status_label.setText(
            f"{self.status_label.text()}\n{message}" if self.status_label.text() else message
        )

    def _selected_proposal_id(self) -> str:
        item = self._selected_file()
        return item.proposal_id if item is not None else ""

    def _run_service_action(self, action: Callable[[], object], label: str) -> bool:
        try:
            action()
        except ProposalError as exc:
            self._refresh()
            self._append_message(f"{label} blocked: {exc}")
            return False
        self._refresh()
        return True

    def _review_selected(self) -> None:
        proposal_id = self._selected_proposal_id()
        if not proposal_id or self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.review_file(
                self._change_set.change_set_id,
                proposal_id,
                actor="user",
                workspace_root=self._change_set.workspace_root,
            ),
            "Review",
        ):
            self._append_message("File reviewed")

    def _review_all(self) -> None:
        if self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.review_all(
                self._change_set.change_set_id,
                actor="user",
                workspace_root=self._change_set.workspace_root,
            ),
            "Review",
        ):
            self._append_message("All included files reviewed; approval is separate")

    def _exclude_selected(self) -> None:
        proposal_id = self._selected_proposal_id()
        if not proposal_id or self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.exclude_file(
                self._change_set.change_set_id,
                proposal_id,
                actor="user",
                workspace_root=self._change_set.workspace_root,
            ),
            "Exclude",
        ):
            self._append_message(
                "File excluded; approval was invalidated and fresh review is required"
            )

    def _include_selected(self) -> None:
        proposal_id = self._selected_proposal_id()
        if not proposal_id or self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.include_file(
                self._change_set.change_set_id,
                proposal_id,
                actor="user",
                workspace_root=self._change_set.workspace_root,
            ),
            "Include",
        ):
            self._append_message(
                "File included; approval was invalidated and fresh review is required"
            )

    def _reject_change_set(self) -> None:
        if self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.reject(
                self._change_set.change_set_id,
                actor="user",
                reason="rejected in change set review dialog",
            ),
            "Reject",
        ):
            self._append_message("Change set rejected; no files were written")

    def _approve_change_set(self) -> None:
        if self._service is None:
            return
        if self._run_service_action(
            lambda: self._service.approve(
                self._change_set.change_set_id,
                actor="user",
                workspace_root=self._change_set.workspace_root,
            ),
            "Approval",
        ):
            self._append_message(
                "Change set approved; no files were written. Apply is a separate explicit action"
            )

    def _apply_change_set(self) -> None:
        if self._service is None:
            return
        if self._on_before_apply is not None:
            try:
                ok, message = self._on_before_apply()
            except Exception as exc:
                ok, message = False, str(exc)
            if not ok:
                self._refresh()
                self._append_message(
                    f"Apply blocked: {message or 'unsaved buffer resolution required'}"
                )
                return
        try:
            decision = self._service.apply_change_set(
                self._change_set.change_set_id,
                workspace_root=self._change_set.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh()
            self._append_message(f"Apply blocked: {exc}")
            return
        self._refresh()
        if decision.allowed:
            self._notify_files_changed("apply")
            self._append_message(
                f"Applied change set: {decision.status} | transaction: "
                f"{decision.transaction_id} | verification has not run"
            )
        elif decision.partial_failure or decision.requires_manual_recovery:
            self._notify_files_changed("apply")
            self._append_message(
                f"Partial failure: {decision.reason} | failed files: "
                f"{', '.join(decision.failed_files) or 'none'} | conflicting files: "
                f"{', '.join(decision.conflicting_files) or 'none'}"
            )
        else:
            self._append_message(f"Apply blocked: {decision.reason}")

    def _verify_change_set(self) -> None:
        if self._service is None:
            return
        try:
            decision = self._service.verify_change_set(
                self._change_set.change_set_id,
                workspace_root=self._change_set.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh()
            self._append_message(f"Verification blocked: {exc}")
            return
        self._refresh()
        if decision.allowed:
            self._append_message(
                "Verification passed: all files, backups, and transaction records are valid"
            )
        else:
            self._append_message(
                f"Verification {decision.status or 'failed'}: {decision.reason}"
            )

    def _rollback_change_set(self) -> None:
        if self._service is None:
            return
        confirmed = True
        if self._confirm_rollback is not None:
            try:
                confirmed = bool(self._confirm_rollback())
            except Exception:
                confirmed = False
        else:
            answer = QMessageBox.question(
                self,
                "Roll Back Change Set",
                "Restore every file in this change set from its verified backup?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            confirmed = answer == QMessageBox.StandardButton.Yes
        if not confirmed:
            self._append_message("Rollback cancelled")
            return
        try:
            decision = self._service.rollback_change_set(
                self._change_set.change_set_id,
                workspace_root=self._change_set.workspace_root,
                actor="user",
            )
        except ProposalError as exc:
            self._refresh()
            self._append_message(f"Rollback blocked: {exc}")
            return
        self._refresh()
        if decision.allowed:
            self._notify_files_changed("rollback")
            self._append_message(
                "Rollback complete: all files restored and verified from backups"
            )
        elif decision.partial_failure or decision.requires_manual_recovery:
            self._notify_files_changed("rollback")
            self._append_message(
                f"Partial rollback: {decision.reason} | failed files: "
                f"{', '.join(decision.failed_files) or 'none'} | conflicting files: "
                f"{', '.join(decision.conflicting_files) or 'none'}"
            )
        else:
            self._append_message(
                f"Rollback {decision.status or 'failed'}: {decision.reason}"
            )

    def _notify_files_changed(self, action: str) -> None:
        if self._on_after_file_change is None:
            return
        for item in self._change_set.included_files:
            path = str(Path(self._change_set.workspace_root) / item.file_path)
            try:
                self._on_after_file_change(path, action)
            except Exception:
                pass
