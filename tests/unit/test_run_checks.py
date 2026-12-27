"""Unit tests for the model-invoked verification bridge (ide_run_checks)."""
from __future__ import annotations

import json
from pathlib import Path

from aura.integrations.ide_context_server import (
    READ_ONLY_TOOL_NAMES,
    IdeContext,
    _call_tool,
)


def _py_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    (root / "tests").mkdir(parents=True)
    (root / "tests" / "test_app.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return root


def test_run_checks_is_registered_readonly_tool() -> None:
    assert "ide_run_checks" in READ_ONLY_TOOL_NAMES


def test_detects_pytest_command_and_validates_target(tmp_path: Path) -> None:
    root = _py_workspace(tmp_path)
    ctx = IdeContext(root)
    command, label = ctx._check_command()
    assert command is not None
    assert command[1:5] == ["-m", "pytest", "-q", "-x"]
    assert label == "pytest"
    command, label = ctx._check_command("tests/test_app.py")
    assert command is not None and command[-1] == "tests/test_app.py"
    assert label == "pytest tests/test_app.py"
    assert ctx._check_command("../outside.py")[0] is None
    assert ctx._check_command(str(root / "tests" / "test_app.py"))[0] is None
    assert ctx._check_command("tests/missing.py")[0] is None


class _FakeCheckProc:
    def __init__(self, output: str = "", returncode: int | None = 0, timeout_first: bool = False) -> None:
        self._output = output
        self.returncode = returncode
        self._timeout_first = timeout_first
        self.killed = False

    def communicate(self, timeout=None):
        import subprocess

        if self._timeout_first:
            self._timeout_first = False
            raise subprocess.TimeoutExpired(cmd=["pytest"], timeout=timeout or 1, output=self._output)
        return self._output, None

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = -9
        self.killed = True


def test_run_checks_runs_fixed_command_and_records_result(tmp_path: Path, monkeypatch) -> None:
    root = _py_workspace(tmp_path)
    results = tmp_path / "check_results.json"
    ctx = IdeContext(root, results_path=str(results))
    calls: list[dict] = []

    def fake_popen(cmd, **kwargs):
        calls.append({"cmd": cmd, **kwargs})
        return _FakeCheckProc("2 passed in 0.01s\n")

    monkeypatch.setattr("subprocess.Popen", fake_popen)
    out = _call_tool(ctx, "ide_run_checks", {})
    assert "Check command: pytest — passed (exit 0)" in out
    assert "2 passed" in out
    assert calls and calls[0]["cmd"][1:5] == ["-m", "pytest", "-q", "-x"]
    assert calls[0]["cwd"] == str(root.resolve())
    payload = json.loads(results.read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert payload["exit_code"] == 0
    assert payload["workspace"] == str(root.resolve())
    assert "2 passed" in ctx.test_results()


def test_run_checks_reports_failure_and_truncates(tmp_path: Path, monkeypatch) -> None:
    root = _py_workspace(tmp_path)
    ctx = IdeContext(root)
    long_output = "x" * 9000 + "\nFAILED test_app.py::test_ok"

    monkeypatch.setattr("subprocess.Popen", lambda cmd, **kwargs: _FakeCheckProc(long_output, returncode=1))
    out = ctx.run_checks()
    assert "failed (exit 1)" in out
    assert "FAILED test_app.py::test_ok" in out
    assert len(out) < 7000


def test_run_checks_timeout_kills_process_tree(tmp_path: Path, monkeypatch) -> None:
    root = _py_workspace(tmp_path)
    ctx = IdeContext(root)
    proc = _FakeCheckProc("partial", returncode=None, timeout_first=True)
    killed: list[object] = []
    monkeypatch.setattr("subprocess.Popen", lambda cmd, **kwargs: proc)
    monkeypatch.setattr(
        "aura.integrations.ide_context_server.terminate_process_tree",
        lambda victim: killed.append(victim),
    )
    out = ctx.run_checks()
    assert "failed (exit 124)" in out
    assert "timed out" in out
    assert killed == [proc]

    empty = tmp_path / "empty"
    empty.mkdir()
    assert IdeContext(empty).run_checks().startswith("Error: No supported test command detected")


def test_cancel_checks_kills_running_check(tmp_path: Path, monkeypatch) -> None:
    import threading

    root = _py_workspace(tmp_path)
    ctx = IdeContext(root)
    started = threading.Event()
    released = threading.Event()

    class BlockingProc(_FakeCheckProc):
        def communicate(self, timeout=None):
            started.set()
            released.wait(timeout=5)
            return "partial", None

    proc = BlockingProc(returncode=None)
    monkeypatch.setattr("subprocess.Popen", lambda cmd, **kwargs: proc)

    def fake_terminate(victim):
        victim.returncode = -9
        released.set()

    monkeypatch.setattr("aura.integrations.ide_context_server.terminate_process_tree", fake_terminate)
    results: list[str] = []
    worker = threading.Thread(target=lambda: results.append(ctx.run_checks()))
    worker.start()
    assert started.wait(5)
    assert ctx.cancel_checks() is True
    worker.join(5)
    assert not worker.is_alive()
    assert "[cancelled]" in results[0]
    assert "exit 130" in results[0]
    assert ctx.cancel_checks() is False


def test_test_results_prefers_newer_file_result(tmp_path: Path) -> None:
    root = tmp_path / "ws"
    root.mkdir()
    overlay = tmp_path / "overlay.json"
    overlay.write_text(
        json.dumps(
            {
                "root": str(root),
                "files": {},
                "test_results": {
                    "command": "old",
                    "ok": False,
                    "exit_code": 1,
                    "output": "old output",
                    "updated_at": 100.0,
                },
            }
        ),
        encoding="utf-8",
    )
    results = tmp_path / "check_results.json"
    results.write_text(
        json.dumps(
            {
                "workspace": str(root),
                "command": "pytest",
                "ok": True,
                "exit_code": 0,
                "output": "1 passed",
                "updated_at": 200.0,
            }
        ),
        encoding="utf-8",
    )
    ctx = IdeContext(root, overlay_path=str(overlay), results_path=str(results))
    out = ctx.test_results()
    assert "pytest" in out and "passed" in out
    # A snapshot newer than the file wins.
    overlay.write_text(
        json.dumps(
            {
                "root": str(root),
                "files": {},
                "test_results": {
                    "command": "snapshot-run",
                    "ok": True,
                    "exit_code": 0,
                    "output": "snapshot output",
                    "updated_at": 300.0,
                },
            }
        ),
        encoding="utf-8",
    )
    assert "snapshot-run" in ctx.test_results()


def test_read_only_tool_names_respects_settings() -> None:
    from aura.integrations.ide_context_server import read_only_tool_names

    full = read_only_tool_names()
    assert "ide_run_checks" in full
    assert "ide_run_checks" not in read_only_tool_names(allow_checks=False)
    lean = read_only_tool_names(lean=True)
    assert set(lean) <= {"ide_read_file", "ide_list_files", "ide_search_code", "ide_git_diff", "ide_git_status"}
    assert "ide_run_checks" not in lean
