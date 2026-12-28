"""Tracked background task execution for the desktop application.

Services use this instead of ad-hoc threads so every long-running operation is
named, cancellable, observable and cleaned up on shutdown. Callbacks run on the
worker thread; Qt consumers connect signals (queued automatically) and never
touch widgets from here.
"""
from __future__ import annotations

import inspect
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TaskHandle:
    task_id: str
    name: str
    kind: str
    cancel_event: threading.Event = field(default_factory=threading.Event)
    state: str = "pending"
    created_at: float = field(default_factory=time.monotonic)
    started_at: float | None = None
    finished_at: float | None = None
    error: str = ""
    result: Any = None
    thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.state in {"pending", "running"}

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    @property
    def elapsed_seconds(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        start = self.started_at if self.started_at is not None else self.created_at
        return max(0.0, end - start)

    def cancel(self) -> bool:
        if not self.running:
            return False
        self.cancel_event.set()
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "name": self.name,
            "kind": self.kind,
            "state": self.state,
            "cancelled": self.cancelled,
            "elapsed_seconds": self.elapsed_seconds,
            "error": self.error,
        }


class TaskManager:
    """Runs zero-argument callables on named daemon threads with bookkeeping."""

    def __init__(self, *, max_history: int = 100) -> None:
        self._lock = threading.RLock()
        self._tasks: dict[str, TaskHandle] = {}
        self._max_history = max(1, max_history)

    def submit(
        self,
        name: str,
        fn: Callable[..., Any],
        *,
        kind: str = "",
        args: tuple[Any, ...] = (),
        kwargs: dict[str, Any] | None = None,
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> TaskHandle:
        task = TaskHandle(task_id=uuid.uuid4().hex[:12], name=name, kind=kind or name)
        with self._lock:
            self._tasks[task.task_id] = task
        call_kwargs = dict(kwargs or {})
        pass_handle = False
        try:
            params = list(inspect.signature(fn).parameters.values())
            positional = [
                p
                for p in params
                if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            has_varargs = any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in params)
            pass_handle = has_varargs or len(positional) > len(args)
        except (TypeError, ValueError):
            pass_handle = False

        def runner() -> None:
            task.state = "running"
            task.started_at = time.monotonic()
            try:
                if task.cancelled:
                    task.state = "cancelled"
                    task.finished_at = time.monotonic()
                    return
                call_args = args + ((task,) if pass_handle else ())
                result = fn(*call_args, **call_kwargs)
                if task.cancelled and task.state == "running":
                    task.state = "cancelled"
                else:
                    task.state = "completed"
                task.result = result
                if on_done is not None:
                    try:
                        on_done(result)
                    except Exception:
                        pass
            except Exception as exc:
                task.error = f"{type(exc).__name__}: {exc}"
                task.state = "cancelled" if task.cancelled else "failed"
                if on_error is not None:
                    try:
                        on_error(task.error)
                    except Exception:
                        pass
            finally:
                task.finished_at = time.monotonic()
                self._prune()

        thread = threading.Thread(target=runner, daemon=True, name=f"kali-{task.kind}-{task.task_id[:6]}")
        task.thread = thread
        thread.start()
        return task

    def get(self, task_id: str) -> TaskHandle | None:
        with self._lock:
            return self._tasks.get(task_id)

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            task = self._tasks.get(task_id)
        return task.cancel() if task is not None else False

    def cancel_kind(self, kind: str) -> int:
        with self._lock:
            targets = [t for t in self._tasks.values() if t.kind == kind and t.running]
        return sum(1 for task in targets if task.cancel())

    def active_tasks(self, kind: str | None = None) -> list[TaskHandle]:
        with self._lock:
            return [
                task
                for task in self._tasks.values()
                if task.running and (kind is None or task.kind == kind)
            ]

    def has_active(self, kind: str | None = None) -> bool:
        return bool(self.active_tasks(kind))

    def history(self) -> list[TaskHandle]:
        with self._lock:
            return sorted(self._tasks.values(), key=lambda t: t.created_at, reverse=True)

    def wait_all(self, timeout: float | None = None) -> bool:
        deadline = None if timeout is None else time.monotonic() + timeout
        for task in self.active_tasks():
            thread = task.thread
            if thread is None:
                continue
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            thread.join(remaining)
        return not self.active_tasks()

    def shutdown(self, timeout: float = 2.0) -> None:
        for task in self.active_tasks():
            task.cancel()
        self.wait_all(timeout=timeout)
        with self._lock:
            self._tasks = {k: v for k, v in self._tasks.items() if v is not None and v.state != "completed"}
        self._prune(force=True)

    def _prune(self, *, force: bool = False) -> None:
        with self._lock:
            if len(self._tasks) <= self._max_history:
                return
            finished = sorted(
                (t for t in self._tasks.values() if not t.running),
                key=lambda t: t.finished_at or t.created_at,
            )
            excess = len(self._tasks) - self._max_history
            for task in finished[:excess]:
                self._tasks.pop(task.task_id, None)
