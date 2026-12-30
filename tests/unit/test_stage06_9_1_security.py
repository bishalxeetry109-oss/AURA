"""Negative security checks for the permission boundary."""
from __future__ import annotations

from aura.core.permissions import decide_kilo_permission, is_blocked


def test_permission_policy_denies_blocked_commands() -> None:
    assert is_blocked("rm -rf /")
    assert decide_kilo_permission(
        "advanced",
        {"title": "Run shell", "kind": "execute", "rawInput": {"command": "rm -rf /"}},
    ) == "deny"
    assert decide_kilo_permission(
        "supervised",
        {"title": "Write file", "kind": "edit", "rawInput": {}},
    ) == "ask"
    assert decide_kilo_permission(
        "trusted",
        {"title": "Delete file", "kind": "delete", "rawInput": {}},
    ) == "ask"
