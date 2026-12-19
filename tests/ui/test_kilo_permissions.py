"""KiloWorker permission routing: policy decisions resolve without asking."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.integrations.kilo_acp import ACPOption, PermissionRequest
from aura.ui.widgets.chat_panel import KiloWorker


class _FakeClient:
    def __init__(self) -> None:
        self.resolved: list[tuple[object, str | None]] = []

    def resolve_permission(self, request_id, option_id) -> None:  # noqa: ANN001 - fake ACP client
        self.resolved.append((request_id, option_id))


_OPTIONS = (
    ACPOption("allow-once", "Allow once", "allow_once"),
    ACPOption("reject-once", "Reject once", "reject_once"),
)


def _request(tool_call: dict) -> PermissionRequest:
    return PermissionRequest(request_id=7, session_id="s1", tool_call=tool_call, options=_OPTIONS)


def _worker(client: _FakeClient, mode: str, **kwargs) -> KiloWorker:
    return KiloWorker(
        None,  # type: ignore[arg-type] - cli unused on the permission path
        client,  # type: ignore[arg-type]
        "",
        "",
        "",
        approval_mode=mode,
        **kwargs,
    )


def test_trusted_edit_auto_allows(qapp) -> None:
    client = _FakeClient()
    worker = _worker(client, "trusted")
    asked: list[object] = []
    worker.permission_requested.connect(asked.append)
    worker._request_permission(_request({"kind": "edit", "title": "Edit src/aura/core/x.py"}))
    assert client.resolved == [(7, "allow-once")]
    assert asked == []


def test_trusted_delete_asks_user(qapp) -> None:
    client = _FakeClient()
    worker = _worker(client, "trusted")
    asked: list[object] = []
    worker.permission_requested.connect(asked.append)
    worker._request_permission(_request({"kind": "delete", "title": "Delete file"}))
    assert client.resolved == []
    assert len(asked) == 1


def test_blocked_command_auto_denies(qapp) -> None:
    client = _FakeClient()
    worker = _worker(client, "trusted")
    worker._request_permission(
        _request({"kind": "execute", "title": "Run rm -rf /", "rawInput": {"command": "rm -rf /"}})
    )
    assert client.resolved == [(7, "reject-once")]


def test_no_policy_and_no_auto_approve_asks(qapp) -> None:
    client = _FakeClient()
    worker = _worker(client, "")
    asked: list[object] = []
    worker.permission_requested.connect(asked.append)
    worker._request_permission(_request({"kind": "edit", "title": "Edit"}))
    assert client.resolved == []
    assert len(asked) == 1
