"""Phase 3 core logic: Kilo ACP permission decisions + auto-verify loop."""
from __future__ import annotations

from aura.core.permissions import decide_kilo_permission
from aura.core.verify_loop import compact_failures, failure_signature, next_verify_action

PASS_OUTPUT = "tests/unit/test_x.py::test_ok PASSED\n1 passed in 0.12s\n"
FAIL_OUTPUT = (
    "tests/unit/test_x.py::test_bad FAILED\n"
    "=========================== short test summary info ============================\n"
    "FAILED tests/unit/test_x.py::test_bad - AssertionError: boom (0.42s)\n"
    "1 failed, 1 passed in 0.42s\n"
)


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


def test_failure_signature_stable_and_specific():
    assert failure_signature(PASS_OUTPUT) == ""
    sig_a = failure_signature(FAIL_OUTPUT)
    sig_b = failure_signature(FAIL_OUTPUT.replace("0.42s", "9.99s"))
    assert sig_a and sig_a == sig_b  # timing noise ignored
    other = FAIL_OUTPUT.replace("test_bad", "test_worse")
    assert failure_signature(other) != sig_a


def test_compact_failures_bounded_and_informative():
    compact = compact_failures(FAIL_OUTPUT)
    assert "FAILED" in compact and "test_bad" in compact
    huge = ("x" * 100 + "\n") * 500 + FAIL_OUTPUT
    assert len(compact_failures(huge)) <= 4000


def _action(exit_code: int, retries_used: int, signature: str, last_signature: str, max_retries: int = 3) -> str:
    return next_verify_action(
        exit_code=exit_code,
        retries_used=retries_used,
        max_retries=max_retries,
        signature=signature,
        last_signature=last_signature,
    )[0]


def test_next_verify_action_bounds():
    assert _action(0, 0, "", "") == "pass"
    assert _action(1, 0, "a", "") == "retry"
    assert _action(1, 3, "b", "a") == "stop"
    action, reason = next_verify_action(
        exit_code=1, retries_used=1, max_retries=3, signature="a", last_signature="a"
    )
    assert action == "stop" and "identical" in reason
