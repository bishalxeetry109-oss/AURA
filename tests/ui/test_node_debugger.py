import json
import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
BRIDGE = Path(__file__).resolve().parents[2] / "src" / "aura" / "core" / "node_debug_bridge.js"


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_node_bridge_breakpoint_evaluate_and_stdin(tmp_path: Path) -> None:
    target = tmp_path / "app.js"
    target.write_text(
        "function add(a, b) {\n"
        "  const total = a + b;\n"
        "  return total;\n"
        "}\n"
        "const answer = add(2, 3);\n"
        "console.log('answer', answer);\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps(
        {str(target): [{"line": 3, "condition": ""}]}
    )
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [NODE, str(BRIDGE), str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    connection, _address = server.accept()
    events: list[dict] = []
    output: list[str] = []
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("@@AURA_DEBUG@@"):
                payload = json.loads(line[len("@@AURA_DEBUG@@") :])
                events.append(payload)
                if payload.get("event") == "stopped":
                    connection.sendall(
                        (
                            json.dumps({"cmd": "evaluate", "expression": "total"}) + "\n"
                        ).encode()
                    )
                    connection.sendall((json.dumps({"cmd": "continue"}) + "\n").encode())
            else:
                output.append(line.strip())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)

    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped, "node debugger never paused"
    assert stopped[0]["reason"] == "breakpoint"
    assert stopped[0]["frames"][0]["line"] == 3
    assert stopped[0]["frames"][0]["name"] == "add"
    assert stopped[0]["variables"]["total"] == "5"
    evaluated = [event for event in events if event.get("event") == "evaluated"]
    assert evaluated and evaluated[0]["ok"] is True
    assert evaluated[0]["value"] == "5"
    assert any(event.get("event") == "finished" and event.get("exit") == 0 for event in events)
    assert any("answer 5" in line for line in output)
    assert process.returncode == 0


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_node_bridge_typescript_breakpoint(tmp_path: Path) -> None:
    target = tmp_path / "app.ts"
    target.write_text(
        "function add(a: number, b: number): number {\n"
        "  const total: number = a + b;\n"
        "  return total;\n"
        "}\n"
        "console.log('ts-answer', add(4, 5));\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps(
        {str(target): [{"line": 3, "condition": ""}]}
    )
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [NODE, str(BRIDGE), str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    connection, _address = server.accept()
    events: list[dict] = []
    output: list[str] = []
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("@@AURA_DEBUG@@"):
                payload = json.loads(line[len("@@AURA_DEBUG@@") :])
                events.append(payload)
                if payload.get("event") == "stopped":
                    connection.sendall(
                        (
                            json.dumps({"cmd": "evaluate", "expression": "total"}) + "\n"
                        ).encode()
                    )
                    connection.sendall((json.dumps({"cmd": "continue"}) + "\n").encode())
            else:
                output.append(line.strip())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped and stopped[0]["frames"][0]["line"] == 3
    assert stopped[0]["variables"]["total"] == "9"
    assert any(event.get("event") == "evaluated" and event.get("value") == "9" for event in events)
    assert any("ts-answer 9" in line for line in output)
    assert process.returncode == 0


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_node_bridge_typescript_transform_syntax(tmp_path: Path) -> None:
    target = tmp_path / "enum.ts"
    target.write_text(
        "enum Color { Red, Blue }\n"
        "const c: Color = Color.Blue;\n"
        "function pick(value: Color): Color {\n"
        "  return value;\n"
        "}\n"
        "console.log('enum-ts', pick(c));\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_BREAKPOINTS"] = json.dumps(
        {str(target): [{"line": 4, "condition": ""}]}
    )
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [NODE, str(BRIDGE), str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    connection, _address = server.accept()
    events: list[dict] = []
    output: list[str] = []
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("@@AURA_DEBUG@@"):
                payload = json.loads(line[len("@@AURA_DEBUG@@") :])
                events.append(payload)
                if payload.get("event") == "stopped":
                    connection.sendall(
                        (
                            json.dumps({"cmd": "evaluate", "expression": "value"}) + "\n"
                        ).encode()
                    )
                    connection.sendall((json.dumps({"cmd": "continue"}) + "\n").encode())
            else:
                output.append(line.strip())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped and stopped[0]["frames"][0]["line"] == 4
    assert stopped[0]["variables"]["value"] == "1"
    assert any(event.get("event") == "evaluated" and event.get("value") == "1" for event in events)
    assert any("enum-ts 1" in line for line in output)
    assert process.returncode == 0


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_node_bridge_interactive_stdin(tmp_path: Path) -> None:
    target = tmp_path / "ask.js"
    target.write_text(
        "const readline = require('readline');\n"
        "const rl = readline.createInterface({ input: process.stdin });\n"
        "rl.question('name? ', (name) => {\n"
        "  console.log('Hello', name);\n"
        "  rl.close();\n"
        "});\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    process = subprocess.Popen(
        [NODE, str(BRIDGE), str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    connection, _address = server.accept()
    output: list[str] = []
    try:
        assert process.stdin is not None
        assert process.stdout is not None
        process.stdin.write("Ada\n")
        process.stdin.flush()
        process.stdin.close()
        for line in process.stdout:
            if not line.startswith("@@AURA_DEBUG@@"):
                output.append(line.strip())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)
    assert process.returncode == 0
    assert any("Hello Ada" in line for line in output)


@pytest.mark.skipif(not NODE, reason="node is not installed")
def test_node_bridge_pauses_on_uncaught_exception(tmp_path: Path) -> None:
    target = tmp_path / "boom.js"
    target.write_text(
        "function boom() {\n"
        "  throw new Error('kaboom');\n"
        "}\n"
        "boom();\n",
        encoding="utf-8",
    )
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    env = dict(os.environ)
    env["AURA_DEBUG_PORT"] = str(port)
    env["AURA_DEBUG_ROOTS"] = json.dumps([str(tmp_path)])
    env["AURA_DEBUG_PAUSE_EXCEPTIONS"] = "1"
    process = subprocess.Popen(
        [NODE, str(BRIDGE), str(target)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        cwd=str(tmp_path),
    )
    connection, _address = server.accept()
    events: list[dict] = []
    try:
        assert process.stdout is not None
        for line in process.stdout:
            if line.startswith("@@AURA_DEBUG@@"):
                payload = json.loads(line[len("@@AURA_DEBUG@@") :])
                events.append(payload)
                if payload.get("event") == "stopped":
                    connection.sendall((json.dumps({"cmd": "continue"}) + "\n").encode())
    finally:
        connection.close()
        server.close()
        process.wait(timeout=15)
    stopped = [event for event in events if event.get("event") == "stopped"]
    assert stopped and stopped[0]["reason"] == "exception"
    assert stopped[0]["frames"][0]["line"] == 2
    assert stopped[0]["frames"][0]["name"] == "boom"
