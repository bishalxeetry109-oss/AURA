"""Minimal stdio JSON debug bridge for Python (no DAP dependency).

The IDE spawns this module in a child process with the target script. The
child runs the script under ``bdb`` and speaks newline-delimited JSON on
stdin/stdout prefixed with a sentinel so program output can pass through.
"""
from __future__ import annotations

import bdb
import json
import os
import socket
import sys
import traceback
from pathlib import Path

SENTINEL = "@@AURA_DEBUG@@"


class BridgeDebugger(bdb.Bdb):
    def __init__(self) -> None:
        super().__init__(skip=["bdb.py", "py_debug_bridge.py"])
        self._breakpoint_set: set[tuple[str, int]] = set()
        self._conditions: dict[tuple[str, int], str] = {}
        self._began = False
        self._pause_on_exceptions = os.environ.get("AURA_DEBUG_PAUSE_EXCEPTIONS") == "1"
        self._command_file = None
        try:
            roots = json.loads(os.environ.get("AURA_DEBUG_ROOTS", "") or "[]")
        except json.JSONDecodeError:
            roots = []
        self._roots = []
        for root in roots if isinstance(roots, list) else []:
            try:
                self._roots.append(str(Path(str(root)).resolve()))
            except OSError:
                continue

    def _is_project_file(self, filename: str) -> bool:
        if filename.startswith("<"):
            return False
        if not self._roots:
            return True
        try:
            resolved = str(Path(filename).resolve())
        except OSError:
            resolved = filename
        return any(resolved.startswith(root) for root in self._roots)

    def _send(self, event: str, **payload) -> None:
        message = {"event": event, **payload}
        sys.stdout.write(SENTINEL + json.dumps(message, default=str) + "\n")
        sys.stdout.flush()

    def _read_command(self) -> dict:
        stream = self._command_file or sys.stdin
        line = stream.readline()
        if not line:
            return {"cmd": "continue"}
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            return {"cmd": "continue"}
        return payload if isinstance(payload, dict) else {"cmd": "continue"}

    def _apply_breakpoints(self, mapping: dict) -> None:
        self.clear_all_breaks()
        self._breakpoint_set = set()
        self._conditions = {}
        for raw_path, rows in (mapping or {}).items():
            try:
                path = str(Path(raw_path).resolve())
            except OSError:
                continue
            for raw_row in rows or []:
                condition = ""
                if isinstance(raw_row, dict):
                    try:
                        line = int(raw_row.get("line"))
                    except (TypeError, ValueError):
                        continue
                    condition = str(raw_row.get("condition") or "").strip()
                else:
                    try:
                        line = int(raw_row)
                    except (TypeError, ValueError):
                        continue
                if line <= 0:
                    continue
                self.set_break(path, line)
                self._breakpoint_set.add((path, line))
                if condition:
                    self._conditions[(path, line)] = condition

    @staticmethod
    def _frames(frame) -> list[dict]:
        rows = []
        probe = frame
        while probe is not None:
            code = probe.f_code
            rows.append(
                {
                    "file": code.co_filename,
                    "line": probe.f_lineno,
                    "name": code.co_name,
                }
            )
            probe = probe.f_back
        return rows

    @staticmethod
    def _locals(frame) -> dict:
        values = {}
        for key, value in list(frame.f_locals.items()):
            if key.startswith("__"):
                continue
            try:
                text = repr(value)
            except Exception:
                text = "<unrepr>"
            values[key] = text[:300]
        return values

    def _pause(self, frame, reason: str) -> None:
        if not self._began:
            self._began = True
            if reason not in ("breakpoint", "exception"):
                self.set_continue()
                return
        self._send(
            "stopped",
            reason=reason,
            frames=self._frames(frame),
            variables=self._locals(frame),
        )
        while True:
            command = self._read_command()
            name = str(command.get("cmd", "continue"))
            if name in ("continue", "c"):
                return
            if name in ("next", "n"):
                self.set_next(frame)
                return
            if name in ("step", "s"):
                self.set_step()
                return
            if name in ("return", "r"):
                self.set_return(frame)
                return
            if name == "evaluate":
                expression = str(command.get("expression", ""))
                try:
                    value = eval(expression, frame.f_globals, frame.f_locals)  # noqa: S307
                    self._send(
                        "evaluated", ok=True, value=repr(value)[:1000], expression=expression
                    )
                except Exception as exc:  # noqa: BLE001
                    self._send(
                        "evaluated",
                        ok=False,
                        value=f"{type(exc).__name__}: {exc}",
                        expression=expression,
                    )
                continue
            if name == "breakpoints":
                self._apply_breakpoints(command.get("breakpoints", {}))
                self._send("breakpoints", ok=True)
                continue
            if name == "pause_on_exceptions":
                self._pause_on_exceptions = bool(command.get("enabled"))
                self._send(
                    "pause_on_exceptions",
                    ok=True,
                    enabled=self._pause_on_exceptions,
                )
                continue
            if name == "quit":
                self.set_quit()
                raise SystemExit(0)

    def user_line(self, frame) -> None:  # noqa: D102
        code = frame.f_code
        if not self._is_project_file(code.co_filename):
            self.set_next(frame)
            return
        try:
            path = str(Path(code.co_filename).resolve())
        except OSError:
            path = code.co_filename
        key = (path, frame.f_lineno)
        if key in self._conditions:
            try:
                if not eval(self._conditions[key], frame.f_globals, frame.f_locals):  # noqa: S307
                    self.set_continue()
                    return
            except Exception:  # noqa: BLE001 - an invalid condition stops like a plain breakpoint
                pass
        reason = "breakpoint" if key in self._breakpoint_set else "step"
        self._pause(frame, reason)

    def user_return(self, frame, return_value) -> None:  # noqa: D102
        if not self._is_project_file(frame.f_code.co_filename):
            return
        self._pause(frame, "step")

    def set_continue(self):  # noqa: D102
        if self._pause_on_exceptions:
            self._set_stopinfo(self.botframe, None, -1)
            return
        super().set_continue()

    def dispatch_call(self, frame, arg):  # noqa: D102
        if self.botframe is None:
            return super().dispatch_call(frame, arg)
        if self._pause_on_exceptions:
            return self.trace_dispatch
        return super().dispatch_call(frame, arg)

    def dispatch_exception(self, frame, arg):  # noqa: D102
        if self._pause_on_exceptions and self._is_project_file(frame.f_code.co_filename):
            exc_type = arg[0] if arg else None
            if exc_type not in (StopIteration, GeneratorExit):
                try:
                    self._pause(frame, "exception")
                except bdb.BdbQuit:
                    raise
        return self.trace_dispatch

    def user_exception(self, frame, exc_info) -> None:  # noqa: D102
        return


def _connect_command_socket() -> object | None:
    raw_port = os.environ.get("AURA_DEBUG_PORT", "").strip()
    if not raw_port:
        return None
    try:
        port = int(raw_port)
    except ValueError:
        return None
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        sock.settimeout(None)
        return sock.makefile("r", encoding="utf-8", newline="\n")
    except OSError:
        return None


def main() -> None:
    if len(sys.argv) < 2:
        sys.stderr.write("usage: py_debug_bridge <script>\n")
        raise SystemExit(2)
    target = str(Path(sys.argv[1]).resolve())
    debugger = BridgeDebugger()
    debugger._command_file = _connect_command_socket()
    try:
        breakpoints = json.loads(os.environ.get("AURA_DEBUG_BREAKPOINTS", "") or "{}")
    except json.JSONDecodeError:
        breakpoints = {}
    debugger._apply_breakpoints(breakpoints if isinstance(breakpoints, dict) else {})
    if not debugger._roots:
        debugger._roots = [str(Path(target).parent)]
    debugger._send("started", file=target)
    try:
        source = Path(target).read_text(encoding="utf-8")
    except OSError as exc:
        sys.stderr.write(f"Cannot read {target}: {exc}\n")
        debugger._send("finished", exit=2)
        return
    script_dir = str(Path(target).parent)
    sys.path.insert(0, script_dir)
    sys.argv = [target]
    namespace = {
        "__name__": "__main__",
        "__file__": target,
        "__package__": None,
        "__builtins__": __builtins__,
    }
    try:
        code = compile(source, target, "exec")
        debugger.runctx(code, namespace, namespace)
    except SystemExit as exc:
        code_value = exc.code if isinstance(exc.code, int) else 0
        debugger._send("finished", exit=code_value)
        return
    except BaseException:  # noqa: BLE001 - report all runtime failures to the IDE
        sys.stderr.write(traceback.format_exc())
        sys.stderr.flush()
        debugger._send("finished", exit=1)
        return
    debugger._send("finished", exit=0)


if __name__ == "__main__":
    main()
