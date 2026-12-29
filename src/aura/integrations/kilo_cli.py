"""Compatibility runner for the separately installed Kilo CLI.

The structured ACP client lives in ``kilo_acp``. This module intentionally
keeps only Kilo's legacy text-streaming path for versions without ACP.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from aura.integrations.kilo_process import (
    process_group_options,
    resolve_kilo_path,
    terminate_process_tree,
)

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

# Every probe here spawns the Node CLI (0.5-3s each); settings screens would
# otherwise pay 2-4 cold starts per refresh. Results are cached per resolved
# binary until the TTL expires or the binary's mtime changes (Kilo upgrade).
_DISCOVERY_TTL_SECONDS = 300.0
_ACP_PROBE_TIMEOUT = 30.0
_ACP_PROBE_ATTEMPTS = 2
_status_cache: dict[str, tuple[float, float, KiloStatus]] = {}
_models_cache: dict[str, tuple[float, float, list[str]]] = {}
_cache_lock = threading.Lock()


def _binary_mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0.0


def _cache_get(cache: dict, path: str):
    now = time.monotonic()
    with _cache_lock:
        entry = cache.get(path)
        if entry is None:
            return None
        deadline, mtime, value = entry
        if now > deadline or _binary_mtime(path) != mtime:
            cache.pop(path, None)
            return None
        return value


def _cache_put(cache: dict, path: str, value) -> None:
    with _cache_lock:
        cache[path] = (
            time.monotonic() + _DISCOVERY_TTL_SECONDS,
            _binary_mtime(path),
            value,
        )


_DISK_CACHE_FILE = "kilo_discovery.json"


def _disk_cache_enabled() -> bool:
    return not os.environ.get("PYTEST_CURRENT_TEST")


def _disk_cache_path():
    try:
        from aura.core.config import data_dir

        return data_dir() / _DISK_CACHE_FILE
    except Exception:
        return None


def _disk_cache_read() -> dict:
    path = _disk_cache_path()
    if path is None or not _disk_cache_enabled():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _disk_cache_write(data: dict) -> None:
    path = _disk_cache_path()
    if path is None or not _disk_cache_enabled():
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _disk_get(kind: str, path: str):
    """Return a persisted probe result when the binary and TTL still match."""
    with _cache_lock:
        entry = _disk_cache_read().get(kind, {}).get(path)
        if not isinstance(entry, dict):
            return None
        if float(entry.get("mtime", -1.0)) != _binary_mtime(path):
            return None
        if time.time() > float(entry.get("expires", 0.0)):
            return None
        return entry.get("value")


def _disk_put(kind: str, path: str, value) -> None:
    with _cache_lock:
        data = _disk_cache_read()
        bucket = data.setdefault(kind, {})
        if not isinstance(bucket, dict):
            bucket = {}
            data[kind] = bucket
        bucket[path] = {
            "mtime": _binary_mtime(path),
            "expires": time.time() + _DISCOVERY_TTL_SECONDS,
            "value": value,
        }
        _disk_cache_write(data)


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


@dataclass
class KiloStatus:
    available: bool
    path: str = ""
    version: str = ""
    error: str = ""
    acp_supported: bool = False
    acp_probe_inconclusive: bool = False


class KiloCLI:
    """Version probe and deliberate legacy ``kilo run`` fallback."""

    def __init__(self, binary: str = "kilo") -> None:
        self.binary = binary
        self._proc: subprocess.Popen | None = None
        self._process_lock = threading.Lock()

    def _command(self, path: str) -> list[str]:
        return resolve_kilo_path(path)

    def status(self, timeout: float = 15.0) -> KiloStatus:
        path = shutil.which(self.binary)
        if not path:
            return KiloStatus(False, error="kilo command not found in PATH")
        cached = _cache_get(_status_cache, path)
        if cached is not None:
            return cached
        persisted = _disk_get("status", path)
        if isinstance(persisted, dict):
            try:
                stored = KiloStatus(**persisted)
            except TypeError:
                stored = None
            if stored is not None:
                _cache_put(_status_cache, path, stored)
                return stored
        result = self._status_uncached(path, timeout)
        if result.available and not result.acp_probe_inconclusive:
            _cache_put(_status_cache, path, result)
            _disk_put(
                "status",
                path,
                {
                    "available": result.available,
                    "path": result.path,
                    "version": result.version,
                    "error": result.error,
                    "acp_supported": result.acp_supported,
                    "acp_probe_inconclusive": result.acp_probe_inconclusive,
                },
            )
        return result

    def _status_uncached(self, path: str, timeout: float) -> KiloStatus:
        try:
            command = self._command(path)
            proc = subprocess.run(
                [*command, "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError, RuntimeError) as exc:
            return KiloStatus(False, path=path, error=f"{type(exc).__name__}: {exc}")
        version = strip_ansi(proc.stdout).strip().splitlines()
        if proc.returncode != 0 or not version:
            error = strip_ansi(proc.stderr).strip() or "Kilo did not return a version"
            return KiloStatus(False, path=path, error=error)
        acp_supported, inconclusive = self._probe_acp_support(
            command, max(timeout, _ACP_PROBE_TIMEOUT)
        )
        return KiloStatus(
            True,
            path=path,
            version=version[-1],
            acp_supported=acp_supported,
            acp_probe_inconclusive=inconclusive,
        )

    def _probe_acp_support(self, command: list[str], timeout: float) -> tuple[bool, bool]:
        """Return ``(supported, inconclusive)`` for ``kilo acp --help``.

        A non-zero exit means the CLI has no ACP subcommand. A probe that times
        out or cannot launch is retried once and reported as inconclusive
        rather than as a confirmed lack of ACP support.
        """
        for _ in range(_ACP_PROBE_ATTEMPTS):
            try:
                acp_help = subprocess.run(
                    [*command, "acp", "--help"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
            except (OSError, subprocess.SubprocessError, RuntimeError):
                continue
            return acp_help.returncode == 0, False
        return False, True

    def available_models(self, timeout: float = 30.0) -> list[str]:
        """Return all model IDs reported by ``kilo models``, or an empty list on failure."""
        path = shutil.which(self.binary)
        if not path:
            return []
        cached = _cache_get(_models_cache, path)
        if cached is not None:
            return cached
        persisted = _disk_get("models", path)
        if isinstance(persisted, list):
            _cache_put(_models_cache, path, persisted)
            return persisted
        result = self._available_models_uncached(path, timeout)
        if result:
            _cache_put(_models_cache, path, result)
            _disk_put("models", path, result)
        return result

    def _available_models_uncached(self, path: str, timeout: float) -> list[str]:
        try:
            proc = subprocess.run(
                [*self._command(path), "models"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError, RuntimeError):
            return []
        if proc.returncode != 0:
            return []
        found: list[str] = []
        seen: set[str] = set()
        for line in strip_ansi(proc.stdout).splitlines():
            name = line.strip()
            if name and "/" in name and " " not in name and name not in seen:
                seen.add(name)
                found.append(name)
        return found

    def free_models(self, timeout: float = 30.0) -> list[str]:
        """Return model IDs Kilo labels as free, or an empty list on failure."""
        return [
            name for name in self.available_models(timeout=timeout)
            if "free" in name.lower()
        ]

    def auth_status(self, timeout: float = 10.0) -> dict[str, str | bool]:
        """Probe Kilo CLI authentication status safely without mutating credentials."""
        path = shutil.which(self.binary)
        if not path:
            return {"authenticated": False, "summary": "kilo not found in PATH"}
        for subcmd in (["auth", "status"], ["whoami"]):
            try:
                proc = subprocess.run(
                    [*self._command(path), *subcmd],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                )
            except (OSError, subprocess.SubprocessError, RuntimeError):
                continue
            combined = strip_ansi(f"{proc.stdout}\n{proc.stderr}").strip()
            if proc.returncode == 0 and combined:
                lower = combined.lower()
                unauth = any(tok in lower for tok in ("not logged", "unauthenticated", "login required"))
                return {"authenticated": not unauth, "summary": combined.splitlines()[0][:120]}
        return {"authenticated": False, "summary": "Unknown auth status"}

    def run_stream(
        self,
        prompt: str,
        *,
        model: str = "",
        cwd: str | None = None,
        auto_approve: bool = False,
        on_line: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> int:
        """Run ``kilo run`` and stream text lines. Returns the exit code."""
        path = shutil.which(self.binary)
        if not path:
            raise RuntimeError("kilo command not found in PATH")
        args = [*self._command(path), "run", prompt]
        if model:
            args.extend(["-m", model])
        if auto_approve:
            args.append("--auto")
        proc = subprocess.Popen(
            args,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            **process_group_options(),
        )
        with self._process_lock:
            self._proc = proc
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                if cancelled is not None and cancelled():
                    self.terminate_current()
                    break
                clean = strip_ansi(line).rstrip("\r\n")
                if clean and on_line is not None:
                    on_line(clean)
        finally:
            close = getattr(proc.stdout, "close", None)
            if close is not None:
                close()
        try:
            return proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            self.terminate_current()
            return proc.wait(timeout=10)
        finally:
            with self._process_lock:
                if self._proc is proc:
                    self._proc = None

    def terminate_current(self) -> None:
        with self._process_lock:
            proc = self._proc
        if proc is not None:
            terminate_process_tree(proc)

    def cancel_current(self) -> None:
        """Stop the active legacy runner."""
        self.terminate_current()
