"""Stage 08: review native Kilo ACP file modifications before they hit disk."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura.core.change_proposals import ChangeProposalService
from aura.core.change_sets import ChangeSetService, ChangeSetState
from aura.core.native_change_review import (
    approve_native_change_set,
    create_native_change_set,
    reject_native_change_set,
    review_permission_request,
    stale_changes,
)
from aura.services.agent_coordinator import AgentCoordinator

# Shapes captured live from Kilo CLI 7.8.40 (scripts run in Stage 08).
WRITE_TOOL_CALL = {
    "toolCallId": "call_stub_1",
    "title": "C:\\ws\\notes.txt",
    "kind": "edit",
    "status": "pending",
    "locations": [{"path": "C:\\ws\\notes.txt"}],
    "rawInput": {
        "filepath": "C:\\ws\\notes.txt",
        "diff": "Index: ...",
        "filediff": {"file": "C:\\ws\\notes.txt", "additions": 1, "deletions": 0},
    },
    "content": [
        {
            "type": "diff",
            "path": "C:\\ws\\notes.txt",
            "oldText": "",
            "newText": "hello stage 08",
        }
    ],
}

EDIT_TOOL_CALL = {
    "toolCallId": "call_stub_2",
    "title": "app.py",
    "kind": "edit",
    "content": [
        {
            "type": "diff",
            "path": "app.py",
            "oldText": "def foo():\r\n    return 1\r\n",
            "newText": "def bar():\r\n    return 1\r\n",
        }
    ],
}


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    root.mkdir()
    (root / "app.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
    return root


def test_kilo_write_request_is_reviewable(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tool_call = json.loads(json.dumps(WRITE_TOOL_CALL))
    tool_call["content"][0]["path"] = str(root / "notes.txt")
    review = review_permission_request(tool_call, root)
    assert review.reviewable
    assert not review.has_outside_workspace
    change = review.changes[0]
    assert change.path == "notes.txt"
    assert change.operation == "create"
    assert change.new_text == "hello stage 08"
    assert change.additions == 1 and change.deletions == 0
    assert "notes.txt" in review.summary


def test_kilo_edit_request_carries_full_file_diff(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review = review_permission_request(EDIT_TOOL_CALL, root)
    assert review.reviewable
    change = review.changes[0]
    assert change.path == "app.py"
    assert change.operation == "modify"
    assert change.additions == 1 and change.deletions == 1
    assert "def bar()" in change.new_text


def test_absolute_path_outside_workspace_is_flagged(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    outside = tmp_path / "outside.txt"
    tool_call = json.loads(json.dumps(WRITE_TOOL_CALL))
    tool_call["content"][0]["path"] = str(outside)
    review = review_permission_request(tool_call, root)
    assert review.reviewable
    assert review.has_outside_workspace
    assert [item.path for item in review.outside_workspace] == [str(outside)]


def test_parent_traversal_is_outside_workspace(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    tool_call = json.loads(json.dumps(WRITE_TOOL_CALL))
    tool_call["content"][0]["path"] = "../escape.txt"
    review = review_permission_request(tool_call, root)
    assert review.has_outside_workspace


def test_symlink_escape_is_outside_workspace(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    outside_dir = tmp_path / "elsewhere"
    outside_dir.mkdir()
    link = root / "link.txt"
    try:
        link.symlink_to(outside_dir / "target.txt")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not permitted on this platform")
    tool_call = json.loads(json.dumps(WRITE_TOOL_CALL))
    tool_call["content"][0]["path"] = "link.txt"
    review = review_permission_request(tool_call, root)
    assert review.has_outside_workspace


def test_request_without_content_is_not_reviewable() -> None:
    review = review_permission_request({"kind": "edit", "title": "Edit x.py"}, "/ws")
    assert not review.reviewable
    assert review.changes == ()


def test_bash_request_exposes_the_command() -> None:
    review = review_permission_request(
        {"kind": "execute", "title": "rm -f temp.txt", "rawInput": {"command": "rm -f temp.txt"}},
        "/ws",
    )
    assert not review.reviewable
    assert review.command == "rm -f temp.txt"
    assert review.summary == "run rm -f temp.txt"


def test_stale_changes_detects_disk_drift(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    review = review_permission_request(EDIT_TOOL_CALL, root)
    assert stale_changes(review, root) == []
    (root / "app.py").write_text("def foo():\n    return 99\n", encoding="utf-8")
    assert stale_changes(review, root) == ["app.py"]


def _service(tmp_path: Path) -> ChangeSetService:
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    return ChangeSetService(proposal_service)


def test_native_review_records_an_approved_change_set(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    service = _service(tmp_path)
    review = review_permission_request(EDIT_TOOL_CALL, root)
    change_set_id = create_native_change_set(service, review, workspace_root=root, task_id="t1")
    assert change_set_id
    recorded = service.get(change_set_id)
    assert recorded is not None
    assert recorded.state is ChangeSetState.READY_FOR_REVIEW
    assert approve_native_change_set(service, change_set_id, workspace_root=root)
    assert service.get(change_set_id).state is ChangeSetState.APPROVED
    assert service.get(change_set_id).approval_status == "approved"


def test_native_review_rejects_on_denial(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    service = _service(tmp_path)
    review = review_permission_request(EDIT_TOOL_CALL, root)
    change_set_id = create_native_change_set(service, review, workspace_root=root)
    assert reject_native_change_set(service, change_set_id)
    assert service.get(change_set_id).state is ChangeSetState.REJECTED


def test_outside_workspace_change_is_not_recorded(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    service = _service(tmp_path)
    tool_call = json.loads(json.dumps(WRITE_TOOL_CALL))
    tool_call["content"][0]["path"] = str(tmp_path / "outside.txt")
    review = review_permission_request(tool_call, root)
    assert create_native_change_set(service, review, workspace_root=root) == ""


def test_stale_proposal_is_not_recorded(tmp_path: Path) -> None:
    root = _workspace(tmp_path)
    service = _service(tmp_path)
    (root / "app.py").write_text("changed\n", encoding="utf-8")
    review = review_permission_request(EDIT_TOOL_CALL, root)
    assert create_native_change_set(service, review, workspace_root=root) == ""
