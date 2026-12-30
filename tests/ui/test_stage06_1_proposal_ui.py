"""Stage 06.1 controlled proposal review UI tests (approval never writes)."""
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


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _proposal(tmp_path: Path, *, ttl: float = 60.0):
    root = tmp_path / "project"
    root.mkdir(exist_ok=True)
    target = root / "sample.py"
    target.write_text("def value():\n    return 1\n", encoding="utf-8")
    service = ChangeProposalService()
    change = service.create_proposal(
        root,
        "sample.py",
        target.read_text(encoding="utf-8"),
        "def value():\n    return 2\n",
        summary="Return two instead of one",
        instruction="Propose a correction",
        task_id="t1",
        ttl_seconds=ttl,
    )
    return root, target, service, change


def _dialog(qapp, change, service):
    dialog = DiffReviewDialog(
        None,
        title="Review agent change proposal",
        path=change.file_path,
        original=change.original_content,
        proposed=change.proposed_content,
        read_only=True,
        proposal=change,
        proposal_service=service,
    )
    dialog.show()
    qapp.processEvents()
    return dialog


def test_proposal_dialog_displays_context_and_approve_never_writes(qapp, tmp_path: Path) -> None:
    root, target, service, change = _proposal(tmp_path)
    before = _sha(target)
    dialog = _dialog(qapp, change, service)
    text = dialog.proposal_status_label.text()
    assert "sample.py" in text
    assert str(root.resolve()) in text
    assert change.original_hash in text
    assert "Return two instead of one" in text
    assert "State: ready_for_review" in text
    assert dialog.apply_btn.isHidden()
    assert dialog.review_proposal_btn.isEnabled()
    assert not dialog.approve_proposal_btn.isEnabled()
    dialog._review_proposal()
    assert service.get(change.proposal_id).state is ProposalState.REVIEWED
    assert dialog.approve_proposal_btn.isEnabled()
    dialog._approve_proposal()
    assert service.get(change.proposal_id).state is ProposalState.APPROVED
    assert service.get(change.proposal_id).approval_status == "approved"
    assert _sha(target) == before
    assert dialog.apply_btn.isHidden()
    dialog.close()


def test_proposal_dialog_reject_control(qapp, tmp_path: Path) -> None:
    _root, target, service, change = _proposal(tmp_path)
    before = _sha(target)
    dialog = _dialog(qapp, change, service)
    dialog._reject_proposal()
    assert service.get(change.proposal_id).state is ProposalState.REJECTED
    assert not dialog.approve_proposal_btn.isEnabled()
    assert _sha(target) == before
    dialog.close()


def test_proposal_dialog_marks_stale_proposal_and_disables_approval(
    qapp, tmp_path: Path
) -> None:
    _root, target, service, change = _proposal(tmp_path)
    target.write_text("def value():\n    return 99\n", encoding="utf-8")
    dialog = _dialog(qapp, change, service)
    assert service.get(change.proposal_id).state is ProposalState.INVALIDATED
    text = dialog.proposal_status_label.text()
    assert "Warning:" in text
    assert "changed" in text.lower()
    assert not dialog.approve_proposal_btn.isEnabled()
    assert not dialog.review_proposal_btn.isEnabled()
    dialog.close()
