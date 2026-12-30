"""Kilo ACP permission decisions."""
from __future__ import annotations

from aura.core.permissions import decide_kilo_permission


def _call(kind: str, title: str = "", name: str = "", command: str = "") -> dict:
    return {"kind": kind, "title": title, "name": name, "rawInput": {"command": command} if command else {}}


def test_trusted_mode_allows_read_edit_and_tests():
    assert decide_kilo_permission("trusted", _call("read", "Read file")) == "allow"
    assert decide_kilo_permission("trusted", _call("edit", "Edit file")) == "allow"
    assert decide_kilo_permission("trusted", _call("execute", "Run pytest", command="python -m pytest -q")) == "allow"
    assert decide_kilo_permission("trusted", _call("execute", "Git status", command="git status --short")) == "allow"


def test_trusted_mode_asks_for_delete_and_installs():
    assert decide_kilo_permission("trusted", _call("delete", "Delete file")) == "ask"
    assert (
        decide_kilo_permission("trusted", _call("execute", "Install", command="pip install requests"))
        == "ask"
    )


def test_blocked_commands_always_deny():
    assert decide_kilo_permission("advanced", _call("execute", "rm -rf /", command="rm -rf /")) == "deny"
    assert (
        decide_kilo_permission("trusted", _call("execute", "Force push", command="git push --force origin main"))
        == "deny"
    )
    assert (
        decide_kilo_permission("trusted", _call("execute", "x", command="echo hi"), deny_patterns=[r"echo\s+hi"])
        == "deny"
    )


def test_supervised_mode_asks_for_edits_but_allows_readonly_commands():
    assert decide_kilo_permission("supervised", _call("edit", "Edit")) == "ask"
    assert decide_kilo_permission("supervised", _call("read", "Read")) == "allow"
    assert decide_kilo_permission("supervised", _call("execute", "pytest", command="pytest -q")) == "allow"
    assert decide_kilo_permission("supervised", _call("execute", "build", command="python -m compileall src")) == "ask"


def test_auto_approve_tools_override_and_unknown_asks():
    assert (
        decide_kilo_permission("supervised", _call("edit", "Edit"), auto_approve_tools=("edit",)) == "allow"
    )
    assert decide_kilo_permission("trusted", _call("fetch", "Fetch URL")) == "ask"
    assert decide_kilo_permission("advanced", _call("execute", "x", command="python -m pytest")) == "allow"
