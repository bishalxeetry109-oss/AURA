"""Warm test daemon: persistent pytest workers that skip cold-start cost.

A fresh ``python -m pytest`` per verify pays interpreter + pytest + test-module
import latency every time. This daemon keeps N worker processes alive; each
worker imports pytest once and then runs requested targets in-process, returning
results over a line-delimited JSON protocol. The daemon manager lazily spawns
workers, hands them out round-robin, and reuses idle ones, so repeated verifies
after the first pay only the test-module import delta.

Protocol (NDJSON, stdin request / stdout response):
  request : {"id": int, "targets": [relpath...], "cwd": str, "args": [str...]}
  response: {"id": int, "ok": bool, "exit_code": int, "output": str}

The worker is deliberately stateless between requests in terms of pytest
sessions (fresh ``pytest.main`` per request) but warm in the interpreter,
pytest plugins, and already-imported helper modules.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

_WORKER_ENTRY = "aura.core.test_daemon_worker"
_MAX_WORKERS = 4
_IDLE_TTL_S = 900.0


@dataclass
class _Worker:
    proc: subprocess.Popen
    lock: threading.Lock = field(default_factory=threading.Lock)
    busy: bool = False
    last_used: float = 0.0
    responses: queue.Queue[str] | None = None
    ready: threading.Event = field(default_factory=threading.Event)


class TestDaemon:
    """Manager for warm pytest worker processes."""

    def __init__(self, max_workers: int = _MAX_WORKERS, idle_ttl_s: float = _IDLE_TTL_S) -> None:
        self.max_workers = max(1, max_workers)
        self.idle_ttl_s = idle_ttl_s
        self._workers: list[_Worker] = []
        self._lock = threading.Lock()
        self._next = 0
        self._spawning = False
        self.spawn_count = 0

    # -- lifecycle ---------------------------------------------------------
    def ensure_workers(self, n: int | None = None) -> None:
        """Ensure at least ``n`` warm workers (spawns on demand, off caller's critical path)."""
        if self._spawning:
            return
        n = n or 1
        with self._lock:
            if len(self._workers) >= n:
                return
            if self._spawning:
                return
            self._spawning = True
        try:
            while True:
                with self._lock:
                    if len(self._workers) >= n or len(self._workers) >= self.max_workers:
                        break
                # Spawn outside the lock: _spawn_locked/_kill take it internally
                # and a non-reentrant lock would deadlock on the failure path.
                worker = self._spawn_locked()
                if worker is None:
                    break
                self.spawn_count += 1
        finally:
            with self._lock:
                self._spawning = False

    def _spawn_locked(self) -> _Worker | None:
        # Child must be able to import aura; inherit PYTHONPATH/cwd from parent.
        env = dict(os.environ)
        env.setdefault("PYTHONUNBUFFERED", "1")
        # Child must import `aura`; ensure the package root is on its path.
        package_root = str(Path(__file__).resolve().parent.parent.parent)
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = (
            package_root if not existing else package_root + os.pathsep + existing
        )
        proc = subprocess.Popen(
            [sys.executable, "-u", "-m", _WORKER_ENTRY],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
        )
        if proc.stdin is None or proc.stdout is None:
            proc.kill()
            return None
        worker = _Worker(proc=proc)
        # Single reader thread owns stdout: READY sets the event, JSON responses
        # are pushed to the worker's current response queue.
        threading.Thread(target=self._read_stdout, args=(worker,), daemon=True).start()
        if not worker.ready.wait(timeout=10):
            self._kill(worker)
            return None
        with self._lock:
            self._workers.append(worker)
        return worker

    def _read_stdout(self, worker: _Worker) -> None:
        """Drain stdout exactly once; READY then JSON responses."""
        assert worker.proc.stdout is not None
        for line in worker.proc.stdout:
            line = line.strip()
            if not line:
                continue
            if line == "READY":
                worker.ready.set()
                continue
            responses = worker.responses
            if responses is None:
                continue
            try:
                responses.put_nowait(line)
            except Exception:
                pass

    # -- dispatch ----------------------------------------------------------
    def run(
        self,
        targets: list[str],
        cwd: str,
        *,
        args: list[str] | None = None,
        timeout: float = 600.0,
    ) -> tuple[int, str]:
        """Run targets on a warm worker. Returns (exit_code, output)."""
        if not targets:
            return 0, ""
        self.ensure_workers(1)
        worker = self._acquire(timeout=timeout)
        if worker is None:
            # No warm worker (spawn failed / all busy & timed out): fall back to a cold run.
            return _cold_run(targets, cwd, args or [])

        req_id = id(worker)
        request = {
            "id": req_id,
            "targets": targets,
            "cwd": cwd,
            "args": args or [],
        }
        responses: queue.Queue[str] = queue.Queue()
        worker.responses = responses
        try:
            assert worker.proc.stdin is not None
            worker.proc.stdin.write(json.dumps(request) + "\n")
            worker.proc.stdin.flush()
        except (OSError, ValueError):
            self._release(worker)
            return _cold_run(targets, cwd, args or [])
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                line = responses.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") != req_id:
                continue
            self._release(worker)
            return int(msg.get("exit_code", 0)), str(msg.get("output") or "")
        self._release(worker)
        self._kill(worker)
        return 124, "test daemon timeout"

    def _release(self, worker: _Worker) -> None:
        with worker.lock:
            worker.busy = False
        worker.last_used = time.monotonic()

    def _acquire(self, timeout: float) -> _Worker | None:
        """Atomically claim a free worker (marks busy) or wait for one."""
        deadline = time.monotonic() + timeout
        while True:
            with self._lock:
                free = [w for w in self._workers if not w.busy and w.proc.poll() is None]
                if free:
                    w = free[self._next % len(free)]
                    self._next = (self._next + 1) % max(1, len(free))
                    with w.lock:
                        w.busy = True
                    return w
                if time.monotonic() >= deadline:
                    return None
            time.sleep(0.01)

    def _kill(self, worker: _Worker) -> None:
        try:
            worker.proc.kill()
            worker.proc.wait(timeout=5)
        except Exception:
            pass
        with self._lock:
            self._workers = [w for w in self._workers if w is not worker]

    # -- maintenance -------------------------------------------------------
    def reap(self) -> None:
        """Drop idle/dead workers beyond the low-water mark; keeps them warm."""
        now = time.monotonic()
        dead: list[_Worker] = []
        with self._lock:
            for w in self._workers:
                if w.proc.poll() is not None:
                    dead.append(w)
                elif now - w.last_used > self.idle_ttl_s and len(self._workers) - len(dead) > 1:
                    dead.append(w)
            for w in dead:
                self._workers.remove(w)
        for w in dead:
            self._kill(w)

    def shutdown(self) -> None:
        with self._lock:
            workers = list(self._workers)
            self._workers.clear()
        for w in workers:
            self._kill(w)

    def __enter__(self) -> TestDaemon:
        self.ensure_workers(1)
        return self

    def __exit__(self, *exc: object) -> None:
        self.shutdown()


_lock_global = threading.Lock()
_daemon_instance: TestDaemon | None = None


def get_daemon() -> TestDaemon:
    """Process-wide singleton daemon."""
    global _daemon_instance
    with _lock_global:
        if _daemon_instance is None:
            _daemon_instance = TestDaemon()
        return _daemon_instance


def _cold_run(targets: list[str], cwd: str, args: list[str]) -> tuple[int, str]:
    """Fallback: fresh subprocess when no warm worker is available."""
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args, *targets]
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd or None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            check=False,
        )
        output = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
        return proc.returncode, output
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 124, f"{type(exc).__name__}: {exc}"
