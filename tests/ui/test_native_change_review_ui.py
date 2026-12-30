"""Stage 08: native Kilo writes are reviewed before Kilo applies them."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_acp import ACPOption, PermissionRequest
from aura.ui.widgets.chat_panel import ChatPanel, KiloWorker

_OPTIONS = (
    ACPOption("once", "Allow once", "allow_once"),
    ACPOption("reject", "Reject", "reject_once"),
)


class _FakeClient:
    def __init__(self) -> None:
        self.resolved: list[tuple[object, str | None]] = []

    def resolve_permission(self, request_id, option_id) -> None:  # noqa: ANN001 - fake ACP client
        self.resolved.append((request_id, option_id))


def _write_request(path: str, body: str = "hello") -> PermissionRequest:
    tool_call = {
        "toolCallId": "call_1",
        "title": path,
        "kind": "edit",
        "status": "pending",
        "content": [{"type": "diff", "path": path, "oldText": "", "newText": body}],
    }
    return PermissionRequest(
        request_id=11, session_id="s1", tool_call=tool_call, options=_OPTIONS
    )


def _worker(client: _FakeClient, cwd: str, mode: str = "") -> KiloWorker:
    return KiloWorker(
        None,  # type: ignore[arg-type] - cli unused on the permission path
        client,  # type: ignore[arg-type]
        "",
        "",
        cwd,
        approval_mode=mode,
    )


def test_outside_workspace_write_is_denied_even_when_trusted(qapp, tmp_path: Path) -> None:
    client = _FakeClient()
    worker = _worker(client, str(tmp_path), mode="trusted")
    asked: list[object] = []
    worker.permission_requested.connect(asked.append)
    outside = str(tmp_path.parent / "escape.txt")
    worker._request_permission(_write_request(outside))
    assert client.resolved == [(11, "reject")]
    assert asked == []
    assert worker.last_permission_review.has_outside_workspace


def test_inside_workspace_write_asks_with_reviewable_change(qapp, tmp_path: Path) -> None:
    client = _FakeClient()
    worker = _worker(client, str(tmp_path))
    asked: list[object] = []
    worker.permission_requested.connect(asked.append)
    worker._request_permission(_write_request(str(tmp_path / "notes.txt")))
    assert client.resolved == []
    assert len(asked) == 1
    review = worker.last_permission_review
    assert review.reviewable
    assert review.changes[0].path == "notes.txt"
    assert not review.has_outside_workspace


def test_approval_card_renders_the_native_file_diff(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)
    root = app_state.workspace.root
    panel._kilo_task_cwd = str(root)
    request = _write_request(str(Path(root) / "notes.txt"), "hello stage 08")
    panel._on_kilo_permission(request)
    assert "notes.txt" in panel.approval_heading.text()
    diff_text = panel.approval_diff.toPlainText()
    assert "hello stage 08" in diff_text
    panel.deleteLater()


def test_resolving_approval_reaches_the_worker(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)
    root = app_state.workspace.root
    panel._kilo_task_cwd = str(root)
    client = _FakeClient()
    panel._kilo_worker = _worker(client, str(root))  # type: ignore[assignment]
    request = _write_request(str(Path(root) / "notes.txt"))
    panel._on_kilo_permission(request)
    panel._resolve_kilo_permission_inline(_OPTIONS[0])
    assert client.resolved == [(11, "once")]
    panel.deleteLater()
