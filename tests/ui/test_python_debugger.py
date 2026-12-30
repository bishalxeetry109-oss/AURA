import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    try:
        import PyQt6  # noqa: F401
    except Exception:
        pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.debug_console import DebugConsole
from aura.ui.widgets.run_debug_panel import RunDebugPanel


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def test_run_debug_panel_paused_state(qapp) -> None:
    panel = RunDebugPanel()
    payload = {
        "reason": "breakpoint",
        "frames": [
            {"file": "C:/app/main.py", "line": 12, "name": "main"},
            {"file": "C:/app/main.py", "line": 30, "name": "<module>"},
        ],
        "variables": {"x": "42", "name": "'demo'"},
    }
    panel.set_paused(payload)
    assert panel.variables_list.count() == 2
    assert panel.variables_list.item(0).text() == "name = 'demo'"
    assert panel.variables_list.item(1).text() == "x = 42"
    assert "main" in panel.call_stack_list.item(0).text()
    assert "main.py:12" in panel.call_stack_list.item(0).text()
    assert "Paused on Breakpoint" in panel.status_label.text()
    assert panel.step_over_button.isEnabled()

    step_events = []
    panel.step_over_requested.connect(lambda: step_events.append("over"))
    panel.continue_requested.connect(lambda: step_events.append("continue"))
    panel.step_over_button.click()
    panel.continue_button.click()
    assert step_events == ["over", "continue"]

    panel.set_paused(None)
    assert not panel.step_over_button.isEnabled()
    assert "Call stack appears when paused." == panel.call_stack_list.item(0).text()
    panel.close()


def test_watch_expressions_add_and_update(qapp) -> None:
    panel = RunDebugPanel()
    added: list[str] = []
    panel.watch_added.connect(added.append)
    panel.watch_input.setText("len(items)")
    panel.watch_input.returnPressed.emit()
    assert panel.watch_expressions() == ["len(items)"]
    assert added == ["len(items)"]
    panel.set_paused({"reason": "breakpoint", "frames": [], "variables": {}})
    assert panel.watch_list.item(0).text() == "len(items) = —"
    panel.set_watch_result("len(items)", "3", True)
    assert panel.watch_list.item(0).text() == "len(items) = 3"
    panel._on_watch_double_clicked(panel.watch_list.item(0))
    assert panel.watch_expressions() == []
    assert panel.watch_list.item(0).text() == "Add expressions to watch during a session."
    panel.close()


def test_conditional_breakpoint_payload(qapp) -> None:
    panel = RunDebugPanel()
    panel.set_breakpoint("C:/app.py", 4)
    panel.set_breakpoint("C:/app.py", 7)
    changes: list[tuple[str, int, str]] = []
    panel.breakpoint_condition_changed.connect(
        lambda path, line, condition: changes.append((path, line, condition))
    )
    panel.set_breakpoint_condition("C:/app.py", 4, "i == 2")
    assert panel.condition_for("C:/app.py", 4) == "i == 2"
    assert panel.breakpoints_payload()["C:/app.py"] == [
        {"line": 4, "condition": "i == 2"},
        {"line": 7, "condition": ""},
    ]
    assert "if i == 2" in panel.breakpoints_list.item(0).text()
    panel.set_breakpoint_condition("C:/app.py", 4, "")
    assert changes[-1] == ("C:/app.py", 4, "")
    assert panel.breakpoints_payload()["C:/app.py"][0]["condition"] == ""
    panel.close()


def test_debug_console_submits_expression(qapp) -> None:
    console = DebugConsole()
    requested: list[str] = []
    console.evaluate_requested.connect(requested.append)
    console.input.setText("x + 1")
    console.input.returnPressed.emit()
    assert requested == ["x + 1"]
    assert console.input.text() == ""
    assert console.output.toPlainText() == "> x + 1"
    console.log("3")
    assert console.output.toPlainText() == "> x + 1\n3"
    console.clear_output()
    assert console.output.toPlainText() == ""
    console.close()


def _run_bridge(tmp_path: Path, breakpoints: dict) -> tuple[list[dict], int]:
    target = tmp_path / "target.py"
    target.write_text(
        "def compute(n):\n"
        "    total = 0\n"
        "    for i in range(n):\n"
        "        total += i\n"
        "    return total\n"
        "\n"
        "print('done', compute(3))\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONUNBUFFERED"] = "1"
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps(breakpoints(target))
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", "aura.core.py_debug_bridge", str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    events: list[dict] = []

    def send(payload: dict) -> None:
        assert process.stdin is not None
        process.stdin.write(json.dumps(payload) + "\n")
        process.stdin.flush()

    try:
        assert process.stdout is not None
        for line in process.stdout:
            if not line.startswith("@@AURA_DEBUG@@"):
                continue
            payload = json.loads(line[len("@@AURA_DEBUG@@") :])
            events.append(payload)
            if payload.get("event") == "stopped":
                if payload.get("reason") == "breakpoint" and payload.get("frames"):
                    send({"cmd": "evaluate", "expression": "total"})
                send({"cmd": "continue"})
    finally:
        process.wait(timeout=15)
    return events, process.returncode


def test_bridge_stops_at_breakpoint_and_evaluates(tmp_path: Path) -> None:
    target = tmp_path / "target.py"
    target.write_text(
        "def compute(n):\n"
        "    total = 0\n"
        "    for i in range(n):\n"
        "        total += i\n"
        "    return total\n"
        "\n"
        "print('done', compute(3))\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONUNBUFFERED"] = "1"
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps({str(target): [4]})
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", "aura.core.py_debug_bridge", str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    events: list[dict] = []

    def send(payload: dict) -> None:
        assert process.stdin is not None
        process.stdin.write(json.dumps(payload) + "\n")
        process.stdin.flush()

    try:
        assert process.stdout is not None
        for line in process.stdout:
            if not line.startswith("@@AURA_DEBUG@@"):
                continue
            payload = json.loads(line[len("@@AURA_DEBUG@@") :])
            events.append(payload)
            if payload.get("event") == "stopped":
                send({"cmd": "evaluate", "expression": "total"})
                send({"cmd": "continue"})
    finally:
        process.wait(timeout=15)

    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped, "debugger never paused"
    assert stopped[0]["reason"] == "breakpoint"
    assert stopped[0]["frames"][0]["line"] == 4
    assert stopped[0]["frames"][0]["name"] == "compute"
    assert stopped[0]["variables"]["total"] == "0"
    evaluated = [event for event in events if event.get("event") == "evaluated"]
    assert evaluated and evaluated[0]["ok"] is True
    assert evaluated[0]["value"] == "0"
    assert evaluated[0]["expression"] == "total"
    assert any(event.get("event") == "finished" and event.get("exit") == 0 for event in events)
    assert process.returncode == 0


def test_bridge_command_socket_and_program_stdin(tmp_path: Path) -> None:
    target = tmp_path / "ask.py"
    target.write_text(
        "def f(x):\n"
        "    y = x + 1\n"
        "    return y\n"
        "name = input('name? ')\n"
        "print('Hello', name)\n"
        "print(f(1))\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONUNBUFFERED"] = "1"
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps({str(target): [{"line": 2, "condition": ""}]})
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", "aura.core.py_debug_bridge", str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    events: list[dict] = []
    output: list[str] = []
    connection, _address = server.accept()
    try:
        assert process.stdin is not None
        process.stdin.write("Ada\n")
        process.stdin.flush()
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("@@AURA_DEBUG@@"):
                payload = json.loads(line[len("@@AURA_DEBUG@@") :])
                events.append(payload)
                if payload.get("event") == "stopped":
                    connection.sendall((json.dumps({"cmd": "continue"}) + "\n").encode())
            else:
                output.append(line.strip())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped and stopped[0]["reason"] == "breakpoint"
    assert process.returncode == 0
    assert any("Hello Ada" in line for line in output)


def test_bridge_conditional_breakpoint_filters_hits(tmp_path: Path) -> None:
    events, code = _run_bridge(
        tmp_path,
        lambda target: {str(target): [{"line": 4, "condition": "i == 2"}]},
    )
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert len(stopped) == 1
    assert stopped[0]["variables"]["i"] == "2"
    assert stopped[0]["variables"]["total"] == "1"
    assert code == 0


def test_bridge_pauses_on_exception(tmp_path: Path) -> None:
    target = tmp_path / "boom.py"
    target.write_text(
        "def boom():\n"
        "    raise ValueError('kaboom')\n"
        "\n"
        "boom()\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2] / "src")
    env["PYTHONUNBUFFERED"] = "1"
    env["AURA_DEBUG_BREAKPOINTS"] = "{}"
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    env["AURA_DEBUG_PAUSE_EXCEPTIONS"] = "1"
    process = subprocess.Popen(
        [sys.executable, "-u", "-m", "aura.core.py_debug_bridge", str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    events: list[dict] = []
    try:
        assert process.stdin is not None
        assert process.stdout is not None
        for line in process.stdout:
            if not line.startswith("@@AURA_DEBUG@@"):
                continue
            payload = json.loads(line[len("@@AURA_DEBUG@@") :])
            events.append(payload)
            if payload.get("event") == "stopped":
                process.stdin.write(json.dumps({"cmd": "continue"}) + "\n")
                process.stdin.flush()
    finally:
        process.wait(timeout=15)
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped and stopped[0]["reason"] == "exception"
    assert stopped[0]["frames"][0]["name"] == "boom"
    assert stopped[0]["frames"][0]["line"] == 2
    assert any(event.get("event") == "finished" and event.get("exit") == 1 for event in events)
