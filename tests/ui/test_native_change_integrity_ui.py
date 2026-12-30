"""Stage 09: approved native Kilo changes are verified after the write."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_acp import ACPOption, PermissionRequest
from aura.ui.widgets.chat_panel import ChatPanel

_OPTIONS = (
    ACPOption("once", "Allow once", "allow_once"),
    ACPOption("reject", "Reject", "reject_once"),
)


class _FakeWorker:
    def __init__(self) -> None:
        self.resolved: list[tuple[object, str | None]] = []

    def resolve_permission(self, request_id, option_id) -> None:  # noqa: ANN001 - fake worker
        self.resolved.append((request_id, option_id))

    def isRunning(self) -> bool:  # noqa: N802 - Qt worker API
        return False


def _edit_request(path: str, old: str, new: str) -> PermissionRequest:
    tool_call = {
        "toolCallId": "call_1",
        "title": path,
        "kind": "edit",
        "status": "pending",
        "content": [{"type": "diff", "path": path, "oldText": old, "newText": new}],
    }
    return PermissionRequest(
        request_id=21, session_id="s1", tool_call=tool_call, options=_OPTIONS
    )


def _panel(app_state) -> ChatPanel:
    panel = ChatPanel(app_state)
    panel._kilo_task_cwd = str(app_state.workspace.root)
    panel._kilo_session_id = "s1"
    return panel


def test_exact_write_is_reported_verified(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = _panel(app_state)
    panel._kilo_worker = _FakeWorker()  # type: ignore[assignment]
    panel._on_kilo_permission(_edit_request(str(target), "line one\n", "line two\n"))
    panel._resolve_kilo_permission_inline(_OPTIONS[0])
    record = panel._native_change_ledger.for_tool_call("call_1")[0]
    assert record.approved_at > 0
    assert record.verification_status == "pending"

    # Kilo writes exactly what was approved, then emits tool completion.
    target.write_text("line two\n", encoding="utf-8")
    panel._verify_native_changes("call_1")
    assert record.verification_status == "verified"
    assert "Verified app.py" in panel.transcript.toPlainText()
    panel.deleteLater()


def test_unexpected_content_is_reported_as_mismatch(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = _panel(app_state)
    panel._kilo_worker = _FakeWorker()  # type: ignore[assignment]
    panel._on_kilo_permission(_edit_request(str(target), "line one\n", "line two\n"))
    panel._resolve_kilo_permission_inline(_OPTIONS[0])
    target.write_text("something else entirely\n", encoding="utf-8")
    panel._verify_native_changes("call_1")
    record = panel._native_change_ledger.for_tool_call("call_1")[0]
    assert record.verification_status == "mismatch"
    transcript = panel.transcript.toPlainText()
    assert "WARNING: mismatch" in transcript
    assert "differs from the approved content" in transcript
    panel.deleteLater()


def test_external_change_before_approval_blocks_the_write(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = _panel(app_state)
    worker = _FakeWorker()
    panel._kilo_worker = worker  # type: ignore[assignment]
    panel._on_kilo_permission(_edit_request(str(target), "line one\n", "line two\n"))
    target.write_text("external edit\n", encoding="utf-8")
    panel._resolve_kilo_permission_inline(_OPTIONS[0])
    assert worker.resolved == [(21, None)]
    assert "Stale proposal rejected" in panel.transcript.toPlainText()
    record = panel._native_change_ledger.for_tool_call("call_1")[0]
    assert record.verification_status == "rejected"
    assert target.read_text(encoding="utf-8") == "external edit\n"
    panel.deleteLater()


def test_rejection_marks_records_rejected(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = _panel(app_state)
    panel._kilo_worker = _FakeWorker()  # type: ignore[assignment]
    panel._on_kilo_permission(_edit_request(str(target), "line one\n", "line two\n"))
    panel._resolve_kilo_permission_inline(_OPTIONS[1])
    record = panel._native_change_ledger.for_tool_call("call_1")[0]
    assert record.verification_status == "rejected"
    assert target.read_text(encoding="utf-8") == "line one\n"
    panel.deleteLater()


def test_approval_snapshots_a_pre_write_backup(qapp, app_state, tmp_path: Path) -> None:
    root = app_state.workspace.root
    target = Path(root) / "app.py"
    target.write_text("line one\n", encoding="utf-8")
    panel = _panel(app_state)
    panel._kilo_worker = _FakeWorker()  # type: ignore[assignment]
    panel._on_kilo_permission(_edit_request(str(target), "line one\n", "line two\n"))
    panel._resolve_kilo_permission_inline(_OPTIONS[0])
    record = panel._native_change_ledger.for_tool_call("call_1")[0]
    assert record.backup_checkpoint_id
    panel.deleteLater()
