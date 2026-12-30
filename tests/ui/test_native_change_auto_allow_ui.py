"""Stage 10: auto-allowed native writes are recorded, backed up and verified."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.native_change_review import review_permission_request
from aura.integrations.kilo_acp import ACPOption, PermissionRequest
from aura.ui.widgets.chat_panel import ChatPanel, KiloWorker

_OPTIONS = (
    ACPOption("once", "Allow once", "allow_once"),
    ACPOption("reject", "Reject", "reject_once"),
)


class _FakeClient:
    def __init__(self) -> None:
        self.resolved: list[tuple[object, str | None]] = []

    def resolve_permission(self, request_id, option_id) -> None:  # noqa: ANN001 - fake client
        self.resolved.append((request_id, option_id))


def _edit_request(path: str, old: str, new: str) -> PermissionRequest:
    tool_call = {
        "toolCallId": "call_auto_1",
        "title": path,
        "kind": "edit",
        "status": "pending",
        "content": [{"type": "diff", "path": path, "oldText": old, "newText": new}],
    }
    return PermissionRequest(
        request_id=31, session_id="s1", tool_call=tool_call, options=_OPTIONS
    )


def test_trusted_mode_emits_auto_allowed_for_reviewable_write(qapp, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    target = root / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    client = _FakeClient()
    worker = KiloWorker(
        None,  # type: ignore[arg-type] - cli unused on the permission path
        client,  # type: ignore[arg-type]
        "",
        "",
        str(root),
        approval_mode="trusted",
    )
    payloads: list[object] = []
    worker.native_change_auto_allowed.connect(payloads.append)
    worker._request_permission(_edit_request(str(target), "line one\n", "line two\n"))
    assert client.resolved == [(31, "once")]
    assert len(payloads) == 1
    payload = payloads[0]
    assert payload["mode"] == "trusted"
    assert payload["review"].reviewable
    assert payload["review"].changes[0].path == "app.py"


def test_legacy_auto_approve_emits_mode(qapp, tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    target = root / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    client = _FakeClient()
    worker = KiloWorker(
        None,  # type: ignore[arg-type]
        client,  # type: ignore[arg-type]
        "",
        "",
        str(root),
        auto_approve=True,
    )
    payloads: list[object] = []
    worker.native_change_auto_allowed.connect(payloads.append)
    worker._request_permission(_edit_request(str(target), "line one\n", "line two\n"))
    assert len(payloads) == 1
    assert payloads[0]["mode"] == "auto_approve"


def test_auto_allowed_write_is_backed_up_and_verifiable(qapp, app_state) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = ChatPanel(app_state)
    panel._kilo_task_cwd = str(root)
    panel._kilo_session_id = "s1"
    request = _edit_request(str(target), "line one\n", "line two\n")
    review = review_permission_request(request.tool_call, root)
    panel._on_kilo_native_auto_allowed({"request": request, "review": review, "mode": "trusted"})

    records = panel._native_change_ledger.for_tool_call("call_auto_1")
    assert len(records) == 1
    record = records[0]
    assert record.permission_mode == "trusted"
    assert record.auto_allowed
    assert record.approved_at > 0
    assert record.backup_checkpoint_id
    assert "Auto-allowed" in panel.transcript.toPlainText()

    target.write_text("line two\n", encoding="utf-8")
    panel._verify_native_changes("call_auto_1")
    assert record.verification_status == "verified"
    panel.deleteLater()


def test_auto_allowed_mismatch_is_reported(qapp, app_state) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = ChatPanel(app_state)
    panel._kilo_task_cwd = str(root)
    panel._kilo_session_id = "s1"
    request = _edit_request(str(target), "line one\n", "line two\n")
    review = review_permission_request(request.tool_call, root)
    panel._on_kilo_native_auto_allowed({"request": request, "review": review, "mode": "advanced"})
    target.write_text("something else\n", encoding="utf-8")
    panel._verify_native_changes("call_auto_1")
    record = panel._native_change_ledger.for_tool_call("call_auto_1")[0]
    assert record.verification_status == "mismatch"
    assert "WARNING: mismatch" in panel.transcript.toPlainText()
    panel.deleteLater()
