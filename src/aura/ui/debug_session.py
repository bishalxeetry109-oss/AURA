"""Qt wrapper around the stdio Python debug bridge."""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from aura.ui.qt import QObject, QProcess, QProcessEnvironment, Signal

try:
    from PySide6.QtNetwork import QHostAddress, QTcpServer  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    from PyQt6.QtNetwork import QHostAddress, QTcpServer  # type: ignore

SENTINEL = "@@AURA_DEBUG@@"


class PythonDebugSession(QObject):
    """Runs the Python debug bridge in a child process and relays events."""

    started = Signal(str)
    stopped = Signal(dict)
    evaluated = Signal(dict)
    output = Signal(str)
    finished = Signal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._process = QProcess(self)
        self._buffer = ""
        self._finished_emitted = False
        self._paused = False
        self._pause_on_exceptions = False
        self._socket = None
        self._pending: list[bytes] = []
        self._server = QTcpServer(self)
        self._server.newConnection.connect(self._on_new_connection)
        self._process.readyReadStandardOutput.connect(self._on_stdout)
        self._process.readyReadStandardError.connect(self._on_stderr)
        self._process.finished.connect(self._on_finished)

    def is_running(self) -> bool:
        return self._process.state() != QProcess.ProcessState.NotRunning

    def is_paused(self) -> bool:
        return self._paused

    def _on_new_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        if socket is None:
            return
        if self._socket is not None:
            try:
                self._socket.close()
            except Exception:
                pass
        self._socket = socket
        for payload in self._pending:
            socket.write(payload)
        self._pending.clear()
        socket.flush()

    def _close_channel(self) -> None:
        if self._socket is not None:
            try:
                self._socket.close()
            except Exception:
                pass
            self._socket = None
        if self._server.isListening():
            self._server.close()
        self._pending.clear()

    def start(
        self,
        script: str,
        breakpoints: dict | None = None,
        roots: list[str] | None = None,
        runtime: str = "python",
    ) -> bool:
        if self.is_running():
            self.stop()
        script_path = str(Path(script).resolve())
        self._close_channel()
        env = QProcessEnvironment.systemEnvironment()
        if self._server.listen(QHostAddress("127.0.0.1"), 0):
            env.insert("AURA_DEBUG_PORT", str(self._server.serverPort()))
        env.insert("AURA_DEBUG_BREAKPOINTS", json.dumps(breakpoints or {}))
        root_paths = [str(Path(root).resolve()) for root in (roots or [Path(script_path).parent])]
        env.insert("AURA_DEBUG_ROOTS", json.dumps(root_paths))
        env.insert("AURA_DEBUG_PAUSE_EXCEPTIONS", "1" if self._pause_on_exceptions else "0")
        env.insert("PYTHONUNBUFFERED", "1")
        src_root = str(Path(__file__).absolute().parents[2])
        existing = env.value("PYTHONPATH", "")
        env.insert("PYTHONPATH", src_root + (os.pathsep + existing if existing else ""))
        self._process.setProcessEnvironment(env)
        self._process.setWorkingDirectory(str(Path(script_path).parent))
        if runtime == "node":
            bridge = Path(__file__).absolute().parents[1] / "core" / "node_debug_bridge.js"
            self._process.setProgram(shutil.which("node") or "node")
            self._process.setArguments([str(bridge), script_path])
        else:
            self._process.setProgram(sys.executable)
            self._process.setArguments(["-u", "-m", "aura.core.py_debug_bridge", script_path])
        self._buffer = ""
        self._finished_emitted = False
        self._paused = False
        self._process.start()
        self.started.emit(script_path)
        return True

    def send(self, payload: dict) -> None:
        if not self.is_running():
            return
        data = (json.dumps(payload) + "\n").encode("utf-8")
        if self._socket is not None:
            try:
                self._socket.write(data)
                self._socket.flush()
                return
            except Exception:
                self._socket = None
        self._pending.append(data)

    def set_pause_on_exceptions(self, enabled: bool) -> None:
        self._pause_on_exceptions = bool(enabled)
        if self.is_running():
            self.send({"cmd": "pause_on_exceptions", "enabled": bool(enabled)})

    def write_stdin(self, text: str) -> None:
        """Send a line of input to the debugged program's stdin."""
        if self.is_running():
            self._process.write((str(text) + "\n").encode("utf-8"))

    def continue_(self) -> None:
        self._paused = False
        self.send({"cmd": "continue"})

    def step_over(self) -> None:
        self._paused = False
        self.send({"cmd": "next"})

    def step_into(self) -> None:
        self._paused = False
        self.send({"cmd": "step"})

    def step_out(self) -> None:
        self._paused = False
        self.send({"cmd": "return"})

    def evaluate(self, expression: str) -> None:
        self.send({"cmd": "evaluate", "expression": expression})

    def set_breakpoints(self, breakpoints: dict) -> None:
        self.send({"cmd": "breakpoints", "breakpoints": breakpoints})

    def stop(self) -> None:
        if not self.is_running():
            return
        self._paused = False
        self.send({"cmd": "quit"})
        if not self._process.waitForFinished(400):
            self._process.terminate()
            if not self._process.waitForFinished(300):
                self._process.kill()
        self._close_channel()

    def _on_stdout(self) -> None:
        data = bytes(self._process.readAllStandardOutput()).decode("utf-8", errors="replace")
        self._buffer += data
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._handle_line(line)

    def _handle_line(self, line: str) -> None:
        line = line.rstrip("\r")
        if not line:
            return
        if SENTINEL in line:
            prefix, _sep, payload_text = line.rpartition(SENTINEL)
            if prefix:
                self.output.emit(prefix.rstrip("\n"))
            try:
                payload = json.loads(payload_text)
            except json.JSONDecodeError:
                self.output.emit(line)
                return
            self._dispatch(payload)
        else:
            self.output.emit(line)

    def _dispatch(self, payload: dict) -> None:
        event = payload.get("event")
        if event == "stopped":
            self._paused = True
            self.stopped.emit(payload)
        elif event == "evaluated":
            self.evaluated.emit(payload)
        elif event == "finished":
            self._emit_finished(int(payload.get("exit", 0) or 0))

    def _emit_finished(self, code: int) -> None:
        if self._finished_emitted:
            return
        self._finished_emitted = True
        self._paused = False
        self._close_channel()
        self.finished.emit(code)

    def _on_stderr(self) -> None:
        data = bytes(self._process.readAllStandardError()).decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.strip():
                self.output.emit(line)

    def _on_finished(self, exit_code, _status=None) -> None:
        self._emit_finished(int(exit_code) if isinstance(exit_code, int) else 0)


class NodeDebugSession(PythonDebugSession):
    """Runs the Node inspector bridge with the same IDE protocol."""

    def start(self, script: str, breakpoints: dict | None = None, roots: list[str] | None = None) -> bool:
        return super().start(script, breakpoints, roots, runtime="node")
