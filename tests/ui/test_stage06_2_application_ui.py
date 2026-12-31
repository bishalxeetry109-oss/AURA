"""Stage 06.2 proposal application UI controls and conflict handling."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.change_proposals import ChangeProposalService, ProposalState
from aura.ui.widgets.diff_review import DiffReviewDialog

ORIGINAL = "def value():\n    return 1\n"
PROPOSED = "def value():\n    return 2\n"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _proposal(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir(exist_ok=True)
    target = root / "sample.py"
    target.write_bytes(ORIGINAL.encode("utf-8"))
    service = ChangeProposalService(application_root=tmp_path / "app-data")
    change = service.create_proposal(
        root,
        "sample.py",
        ORIGINAL,
        PROPOSED,
        summary="Return two instead of one",
        instruction="Propose a correction",
        task_id="t1",
        ttl_seconds=60.0,
    )
    return root, target, service, change


def _dialog(qapp, change, service, **kwargs):
    dialog = DiffReviewDialog(
        None,
        title="Review agent change proposal",
        path=change.file_path,
        original=change.original_content,
        proposed=change.proposed_content,
        read_only=True,
        proposal=change,
        proposal_service=service,
        **kwargs,
    )
    dialog.show()
    qapp.processEvents()
    return dialog


def test_ui_flow_separates_review_approve_apply_verify_and_rollback(
    qapp, tmp_path: Path
) -> None:
    root, target, service, change = _proposal(tmp_path)
    before = _sha(target)
    file_events: list[tuple[str, str]] = []
    dialog = _dialog(
        qapp,
        change,
        service,
        on_before_apply=lambda: (True, ""),
        on_after_file_change=lambda path, action: file_events.append((path, action)),
    )
    assert dialog.apply_btn.isHidden()
    assert dialog.review_proposal_btn.isEnabled()
    assert not dialog.approve_proposal_btn.isEnabled()
    assert not dialog.apply_proposal_btn.isEnabled()
    assert not dialog.verify_proposal_btn.isEnabled()
    assert not dialog.rollback_proposal_btn.isEnabled()

    dialog._review_proposal()
    assert service.get(change.proposal_id).state is ProposalState.REVIEWED
    assert dialog.approve_proposal_btn.isEnabled()
    assert not dialog.apply_proposal_btn.isEnabled()
    assert _sha(target) == before

    dialog._approve_proposal()
    assert service.get(change.proposal_id).state is ProposalState.APPROVED
    assert dialog.apply_proposal_btn.isEnabled()
    assert not dialog.verify_proposal_btn.isEnabled()
    assert _sha(target) == before
    assert "no file was written" in dialog.proposal_status_label.text()

    dialog._apply_proposal()
    assert service.get(change.proposal_id).state is ProposalState.APPLIED
    assert target.read_text(encoding="utf-8") == PROPOSED
    assert file_events == [(str(target.resolve()), "apply")]
    assert dialog.verify_proposal_btn.isEnabled()
    assert dialog.rollback_proposal_btn.isEnabled()
    assert not dialog.apply_proposal_btn.isEnabled()
    status = dialog.proposal_status_label.text()
    assert "Applied" in status
    assert "verification has not run" in status

    dialog._verify_proposal()
    assert service.get(change.proposal_id).state is ProposalState.VERIFIED
    assert service.get(change.proposal_id).verification_status == "verified"
    assert not dialog.verify_proposal_btn.isEnabled()
    assert dialog.rollback_proposal_btn.isEnabled()
    assert "Verification passed" in dialog.proposal_status_label.text()

    dialog._rollback_proposal()
    assert service.get(change.proposal_id).state is ProposalState.ROLLED_BACK
    assert target.read_text(encoding="utf-8") == ORIGINAL
    assert file_events[-1] == (str(target.resolve()), "rollback")
    assert not dialog.apply_proposal_btn.isEnabled()
    assert not dialog.verify_proposal_btn.isEnabled()
    assert not dialog.rollback_proposal_btn.isEnabled()
    assert "Rollback complete" in dialog.proposal_status_label.text()
    dialog.close()


def test_ui_blocks_apply_when_unsaved_buffer_callback_declines(
    qapp, tmp_path: Path
) -> None:
    root, target, service, change = _proposal(tmp_path)
    service.review(change.proposal_id, actor="user", workspace_root=root)
    service.approve(change.proposal_id, actor="user", workspace_root=root)
    before = _sha(target)
    dialog = _dialog(
        qapp,
        change,
        service,
        on_before_apply=lambda: (False, "save or cancel the unsaved editor buffer"),
    )
    dialog._apply_proposal()
    assert service.get(change.proposal_id).state is ProposalState.APPROVED
    assert _sha(target) == before
    assert "Apply blocked" in dialog.proposal_status_label.text()
    assert "unsaved editor buffer" in dialog.proposal_status_label.text()
    dialog.close()


def test_ui_reports_stale_proposal_and_rollback_conflict(
    qapp, tmp_path: Path
) -> None:
    root, target, service, change = _proposal(tmp_path)
    service.review(change.proposal_id, actor="user", workspace_root=root)
    service.approve(change.proposal_id, actor="user", workspace_root=root)
    dialog = _dialog(qapp, change, service)
    target.write_bytes(b"external user change\n")
    dialog._refresh_proposal_panel()
    assert service.get(change.proposal_id).state is ProposalState.INVALIDATED
    assert not dialog.apply_proposal_btn.isEnabled()
    assert "Warning:" in dialog.proposal_status_label.text()
    dialog._apply_proposal()
    assert target.read_bytes() == b"external user change\n"
    assert "Apply blocked" in dialog.proposal_status_label.text()
    dialog.close()

    root2 = tmp_path / "second"
    root2.mkdir()
    target2 = root2 / "sample.py"
    target2.write_bytes(ORIGINAL.encode("utf-8"))
    service2 = ChangeProposalService(application_root=tmp_path / "app-data-2")
    change2 = service2.create_proposal(
        root2,
        "sample.py",
        ORIGINAL,
        PROPOSED,
        summary="Return two",
        ttl_seconds=60.0,
    )
    service2.review(change2.proposal_id, actor="user", workspace_root=root2)
    service2.approve(change2.proposal_id, actor="user", workspace_root=root2)
    dialog2 = _dialog(qapp, change2, service2)
    dialog2._apply_proposal()
    assert service2.get(change2.proposal_id).state is ProposalState.APPLIED
    target2.write_bytes(b"newer user edit\n")
    dialog2._verify_proposal()
    assert service2.get(change2.proposal_id).state is ProposalState.FAILED
    assert dialog2.rollback_proposal_btn.isEnabled()
    dialog2._rollback_proposal()
    assert target2.read_bytes() == b"newer user edit\n"
    assert "Rollback conflict" in dialog2.proposal_status_label.text()
    dialog2.close()


def _main_window(qapp, tmp_path: Path):
    from aura.core.state import AppState
    from aura.storage.db import Storage
    from aura.ui.main_window import MainWindow

    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.storage = Storage(tmp_path / "state.db")
    state.initialize()
    win = MainWindow(state)
    win.show()
    qapp.processEvents()
    return win


def test_main_window_refreshes_editor_after_apply_and_rollback(
    qapp, tmp_path: Path
) -> None:
    win = _main_window(qapp, tmp_path)
    try:
        target = tmp_path / "editor_target.py"
        target.write_bytes(ORIGINAL.encode("utf-8"))
        editor = win.editor_tabs.open_file(str(target))
        qapp.processEvents()
        assert editor is not None and not editor.is_dirty()
        target.write_bytes(PROPOSED.encode("utf-8"))
        win._after_proposal_file_change(str(target), "apply")
        qapp.processEvents()
        assert editor.text().strip() == PROPOSED.strip()
        target.write_bytes(ORIGINAL.encode("utf-8"))
        win._after_proposal_file_change(str(target), "rollback")
        qapp.processEvents()
        assert editor.text().strip() == ORIGINAL.strip()
    finally:
        win.close()


def test_main_window_saves_dirty_editor_before_apply_and_revalidates(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    from aura.core.change_proposals import ProposalState
    from aura.ui.qt import QMessageBox

    win = _main_window(qapp, tmp_path)
    try:
        root = tmp_path / "dirty-workspace"
        root.mkdir()
        target = root / "sample.py"
        target.write_bytes(ORIGINAL.encode("utf-8"))
        service = ChangeProposalService(application_root=tmp_path / "dirty-app-data")
        change = service.create_proposal(
            root,
            "sample.py",
            ORIGINAL,
            PROPOSED,
            summary="Return two",
            ttl_seconds=60.0,
        )
        service.review(change.proposal_id, actor="user", workspace_root=root)
        service.approve(change.proposal_id, actor="user", workspace_root=root)
        editor = win.editor_tabs.open_file(str(target))
        qapp.processEvents()
        editor.editor.setPlainText(PROPOSED)
        qapp.processEvents()
        assert editor.is_dirty()
        monkeypatch.setattr(
            "aura.ui.main_window.QMessageBox.question",
            lambda *args, **kwargs: QMessageBox.StandardButton.Save,
        )
        ok, message = win._prepare_proposal_apply(change)
        assert ok is True
        assert message == ""
        assert target.read_text(encoding="utf-8") == PROPOSED
        assert not editor.is_dirty()
        decision = service.request_application(
            change.proposal_id, workspace_root=root, actor="user"
        )
        assert decision.allowed is False
        assert decision.status == "stale"
        assert service.get(change.proposal_id).state is ProposalState.INVALIDATED
        assert target.read_text(encoding="utf-8") == PROPOSED
    finally:
        win.close()
