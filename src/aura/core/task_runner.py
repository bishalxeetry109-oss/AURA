"""Project task discovery and execution (Stage UI-17).

Discovers real tasks from project configuration files (pyproject.toml,
package.json, Makefile, Cargo.toml, go.mod) and runs them through the existing
``ProcessSupervisor``. Nothing runs automatically; every execution is an
explicit user action.
"""
from __future__ import annotations

import json
import re
import sys
import time
import tomllib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aura.core.process_supervisor import ProcessSession, ProcessSupervisor


@dataclass
class ProjectTask:
    id: str
    label: str
    kind: str
    command: str
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    source: str = ""

    def argv(self) -> list[str]:
        return [self.command, *self.args]


@dataclass
class TaskRun:
    id: str
    task_id: str
    label: str
    command: str
    session_id: str = ""
    status: str = "running"
    exit_code: int | None = None
    started_at: float = 0.0
    finished_at: float | None = None
    output: str = ""

    @property
    def duration(self) -> float:
        end = self.finished_at or time.time()
        return max(0.0, end - self.started_at) if self.started_at else 0.0


def _safe_json(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def _safe_toml(path: Path) -> dict[str, Any] | None:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _makefile_targets(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    targets: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
        if not match:
            continue
        name = match.group(1)
        if name.startswith(".") or name in targets:
            continue
        targets.append(name)
    return targets


def discover_tasks(root: str | Path) -> list[ProjectTask]:
    """Return runnable tasks discovered from real project files."""
    base = Path(root)
    if not base.is_dir():
        return []
    tasks: list[ProjectTask] = []

    def add(task_id: str, label: str, kind: str, command: str, args: list[str], source: str) -> None:
        tasks.append(
            ProjectTask(
                id=task_id,
                label=label,
                kind=kind,
                command=command,
                args=list(args),
                cwd=str(base),
                source=source,
            )
        )

    pyproject = base / "pyproject.toml"
    if pyproject.is_file():
        data = _safe_toml(pyproject) or {}
        python = sys.executable or "python"
        has_tests = any(
            (base / name).exists() for name in ("tests", "test")
        ) or any(base.glob("test_*.py"))
        if has_tests:
            add("pytest", "Test: pytest", "test", python, ["-m", "pytest", "-q"], "pyproject.toml")
        tool = data.get("tool") if isinstance(data.get("tool"), dict) else {}
        if isinstance(tool.get("ruff"), dict):
            add("ruff", "Lint: ruff", "lint", python, ["-m", "ruff", "check", "."], "pyproject.toml")
        if isinstance(tool.get("mypy"), dict):
            add("mypy", "Type check: mypy", "typecheck", python, ["-m", "mypy", "."], "pyproject.toml")
        add("python-build", "Build: python -m build", "build", python, ["-m", "build"], "pyproject.toml")

    package = base / "package.json"
    if package.is_file():
        data = _safe_json(package) or {}
        scripts = data.get("scripts") if isinstance(data.get("scripts"), dict) else {}
        for name, body in scripts.items():
            if not isinstance(name, str) or not str(body).strip():
                continue
            kind = "test" if "test" in name.lower() else "build" if "build" in name.lower() else "run"
            add(f"npm:{name}", f"npm: {name}", kind, "npm", ["run", name], "package.json")

    makefile = base / "Makefile"
    if makefile.is_file():
        for target in _makefile_targets(makefile):
            kind = target if target in ("build", "test", "run", "lint", "format") else "custom"
            add(f"make:{target}", f"make {target}", kind, "make", [target], "Makefile")

    cargo = base / "Cargo.toml"
    if cargo.is_file():
        add("cargo:build", "Cargo: build", "build", "cargo", ["build"], "Cargo.toml")
        add("cargo:test", "Cargo: test", "test", "cargo", ["test"], "Cargo.toml")
        add("cargo:run", "Cargo: run", "run", "cargo", ["run"], "Cargo.toml")

    gomod = base / "go.mod"
    if gomod.is_file():
        add("go:build", "Go: build", "build", "go", ["build", "./..."], "go.mod")
        add("go:test", "Go: test", "test", "go", ["test", "./..."], "go.mod")

    for task in _custom_tasks(base):
        tasks.append(task)

    return tasks


def _custom_tasks(base: Path) -> list[ProjectTask]:
    """Read explicit project-local task definitions from ``.kali/tasks.json``."""
    path = base / ".kali" / "tasks.json"
    if not path.is_file():
        return []
    data = _safe_json(path)
    if data is None:
        return []
    entries = data.get("tasks") if isinstance(data.get("tasks"), list) else []
    out: list[ProjectTask] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        label = str(entry.get("label") or "").strip()
        command = str(entry.get("command") or "").strip()
        if not label or not command:
            continue
        raw_args = entry.get("args")
        args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        cwd = str(entry.get("cwd") or base)
        try:
            resolved = Path(cwd) if Path(cwd).is_absolute() else (base / cwd)
            resolved.relative_to(base)
            workdir = str(resolved.resolve())
        except Exception:
            workdir = str(base)
        out.append(
            ProjectTask(
                id=f"custom:{index}:{label}",
                label=label,
                kind=str(entry.get("kind") or entry.get("group") or "custom"),
                command=command,
                args=args,
                cwd=workdir,
                source=".kali/tasks.json",
            )
        )
    return out


class TaskRunner:
    """Run discovered tasks through the shared process supervisor."""

    MAX_OUTPUT_CHARS = 200_000

    def __init__(self, supervisor: ProcessSupervisor | None = None) -> None:
        self._supervisor = supervisor or ProcessSupervisor()
        self._runs: dict[str, TaskRun] = {}
        self._sessions: dict[str, str] = {}
        self._history: list[str] = []

    def history(self, limit: int = 50) -> list[TaskRun]:
        return [self._runs[run_id] for run_id in self._history[-limit:]][::-1]

    def get(self, run_id: str) -> TaskRun | None:
        return self._runs.get(run_id)

    def is_running(self, task_id: str | None = None) -> bool:
        for run in self._runs.values():
            if run.status == "running" and (task_id is None or run.task_id == task_id):
                return True
        return False

    def run(
        self,
        task: ProjectTask,
        *,
        on_output: Callable[[str, str], None] | None = None,
        on_finished: Callable[[TaskRun], None] | None = None,
        timeout: int = 600,
    ) -> TaskRun:
        run = TaskRun(
            id=uuid.uuid4().hex[:12],
            task_id=task.id,
            label=task.label,
            command=" ".join(task.argv()),
            started_at=time.time(),
        )
        self._runs[run.id] = run
        self._history.append(run.id)

        def handle_output(session_id: str, stream: str, text: str) -> None:
            if session_id != run.session_id:
                return
            if len(run.output) < self.MAX_OUTPUT_CHARS:
                run.output = (run.output + text)[-self.MAX_OUTPUT_CHARS :]
            if on_output is not None:
                on_output(stream, text)

        def handle_finished(session: ProcessSession) -> None:
            run.exit_code = session.exit_code
            run.finished_at = time.time()
            if session.cancelled:
                run.status = "cancelled"
            elif session.timed_out:
                run.status = "timed_out"
            elif session.exit_code == 0:
                run.status = "completed"
            else:
                run.status = "failed"
            if on_finished is not None:
                on_finished(run)

        session = self._supervisor.start(
            task.command,
            cwd=task.cwd or str(Path.cwd()),
            argv=task.argv(),
            title=f"Task: {task.label}",
            timeout=timeout,
            scope="task",
            task_id=task.id,
            on_output=handle_output,
            on_finished=handle_finished,
        )
        run.session_id = session.id
        self._sessions[run.id] = session.id
        return run

    def cancel(self, run_id: str) -> bool:
        session_id = self._sessions.get(run_id)
        if not session_id:
            return False
        return bool(self._supervisor.stop(session_id))
