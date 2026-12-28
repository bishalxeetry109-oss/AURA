"""IDE-local MCP context server (stdio, newline-delimited JSON-RPC).

Gives the Kilo agent deterministic, IDE-native project context it cannot see
on its own: the workspace outline, stored project facts, bounded code search,
git status/diff and checkpoint metadata. All tool output is sorted and bounded
so repeated calls return byte-stable results — that keeps the model prompt
prefix cache-friendly.

Launched by Kilo as::

    python -m aura.integrations.ide_context_server --root /path/to/project

The root defaults to ``AURA_IDE_ROOT`` or the process working directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from aura.core.ripgrep_search import format_hits, ripgrep_search
from aura.integrations.kilo_process import process_group_options, terminate_process_tree

MCP_PROTOCOL_VERSION = "2024-11-05"
CHECK_RESULTS_FILENAME = "check_results.json"
CHECK_CANCEL_FILENAME = "check_cancel.flag"


def check_cancel_path(results_path: Path | str) -> Path:
    return Path(results_path).with_name(CHECK_CANCEL_FILENAME)


def check_results_path(
    base_dir: Path | str, workspace_root: Path | str, scope: str = ""
) -> Path:
    """Return a workspace/task-scoped snapshot path for check results."""
    root = Path(workspace_root).resolve()
    root_hash = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:12]
    target = Path(base_dir) / "checks" / root_hash
    raw_scope = str(scope or "").strip()
    if raw_scope:
        key = re.sub(r"[^A-Za-z0-9._-]+", "-", raw_scope).strip(".-")[:64]
        digest = hashlib.sha256(raw_scope.encode("utf-8")).hexdigest()[:12]
        if key:
            target = target / f"{key}-{digest}"
    return target / CHECK_RESULTS_FILENAME
_MAX_SEARCH_FILES = 400
_MAX_SEARCH_HITS = 50
_MAX_OUTPUT_CHARS = 60_000
_MAX_DIFF_CHARS = 200_000
_TEXT_SUFFIXES = {
    ".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".java", ".c", ".h",
    ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".kt", ".kts", ".scala",
    ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".sql", ".html", ".css",
    ".scss", ".less", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
    ".conf", ".xml", ".md", ".markdown", ".rst", ".txt", ".env.example",
    ".gitignore", ".dockerignore", ".editorconfig", ".lua", ".r", ".m",
    ".mm", ".vue", ".svelte", ".ex", ".exs", ".erl", ".hs", ".clj", ".fs",
    ".fsx", ".dart", ".groovy", ".gradle", ".make", ".mk", ".cmake", ".proto",
}
_MAX_FILE_BYTES = 512_000


def _log(message: str) -> None:
    print(f"[ide-context] {message}", file=sys.stderr, flush=True)


def _is_text_path(path: Path) -> bool:
    name = path.name.lower()
    if name in {"makefile", "dockerfile", "procfile", "license", "notice", "authors"}:
        return True
    suffix = path.suffix.lower()
    if suffix in _TEXT_SUFFIXES:
        return True
    # Extensionless or unusual files: treat short, NUL-free heads as text.
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return False
        with path.open("rb") as handle:
            head = handle.read(8192)
        return b"\0" not in head
    except OSError:
        return False


class IdeContext:
    """Workspace-scoped context provider shared by all tools."""

    def __init__(self, root: Path, overlay_path: str = "", results_path: str = "") -> None:
        self.root = root.resolve()
        self._symbol_index = None
        self._symbols_indexed_at = 0.0
        self._embedding_cache = None
        self._embeddings_indexed_at = 0.0
        self._overlay_path: Path | None = Path(overlay_path) if overlay_path else None
        self._overlay_key: tuple[str, int, int] | None = None
        self._overlay_cache: dict[str, Any] = {"files": {}}
        self._results_path: Path | None = Path(results_path) if results_path else None
        self._cancel_path: Path | None = (
            check_cancel_path(results_path) if results_path else None
        )
        self._check_lock = threading.Lock()
        self._active_check: subprocess.Popen[str] | None = None
        self._check_cancelled = False
        self._lsp_clients: dict[str, object] = {}
        self._lsp_lock = threading.Lock()
        self._lsp_opened: set[tuple[int, str]] = set()

    # -- unsaved editor buffer overlay ---------------------------------
    def _snapshot(self) -> dict[str, Any]:
        """Return the validated IDE snapshot: buffers plus optional editor state."""
        path = self._overlay_path
        if path is None:
            env = os.environ.get("AURA_IDE_OVERLAY", "")
            if not env:
                return {"files": {}}
            path = Path(env)
            self._overlay_path = path
        try:
            stat = path.stat()
        except OSError:
            return {"files": {}}
        key = (str(path), stat.st_mtime_ns, stat.st_size)
        if key == self._overlay_key:
            return self._overlay_cache
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"files": {}}
        snapshot: dict[str, Any] = {"files": {}}
        if isinstance(payload, dict):
            raw_root = str(payload.get("root") or "")
            root_ok = True
            if raw_root:
                try:
                    root_ok = Path(raw_root).resolve() == self.root
                except OSError:
                    root_ok = False
            raw_files = payload.get("files")
            files: dict[str, str] = {}
            if root_ok and isinstance(raw_files, dict):
                for rel, text in raw_files.items():
                    if not isinstance(rel, str) or not isinstance(text, str):
                        continue
                    try:
                        target = (self.root / rel).resolve()
                        rel_norm = target.relative_to(self.root).as_posix()
                    except (OSError, ValueError):
                        continue
                    files[rel_norm] = text
            snapshot["files"] = files
            if root_ok:
                for key_name in ("open_editors", "diagnostics", "test_results"):
                    if key_name in payload:
                        snapshot[key_name] = payload[key_name]
        self._overlay_key = key
        self._overlay_cache = snapshot
        return snapshot

    def _overlay_files(self) -> dict[str, str]:
        """Return workspace-relative unsaved buffers from the IDE snapshot."""
        files = self._snapshot().get("files")
        return files if isinstance(files, dict) else {}

    def _overlay_text(self, target: Path) -> str:
        try:
            rel = target.resolve().relative_to(self.root).as_posix()
        except (OSError, ValueError):
            return ""
        return self._overlay_files().get(rel, "")

    def _overlay_search(self, query: str, limit: int) -> list[str]:
        needle = query.lower()
        rows: list[str] = []
        for rel, text in sorted(self._overlay_files().items()):
            for number, line in enumerate(text.splitlines(), 1):
                if needle in line.lower():
                    rows.append(f"{rel}:{number}: {line.strip()[:200]} [unsaved]")
                    if len(rows) >= limit:
                        return rows
        return rows

    # -- IDE state tools (from the workspace snapshot) ------------------
    def diagnostics(self, path: str = "", limit: int = 60) -> str:
        entries = self._snapshot().get("diagnostics")
        if not isinstance(entries, list):
            return "No IDE diagnostics are available for this workspace."
        try:
            cap = max(1, min(int(limit or 60), 200))
        except (TypeError, ValueError):
            cap = 60
        wanted = ""
        if str(path or "").strip():
            resolved, error = self._inside(path)
            if error:
                return error
            assert resolved is not None
            wanted = resolved.relative_to(self.root).as_posix()
        names = {1: "error", 2: "warning", 3: "info", 4: "hint"}
        rows: list[str] = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rel = str(entry.get("path") or "")
            if wanted and rel != wanted:
                continue
            severity = entry.get("severity")
            label = names.get(severity, str(severity or "info"))
            source = str(entry.get("source") or "")
            suffix = f" ({source})" if source else ""
            rows.append(
                f"{rel}:{entry.get('line', '?')}:{entry.get('column', '?')} "
                f"{label}: {str(entry.get('message') or '')[:300]}{suffix}"
            )
            if len(rows) >= cap:
                break
        if not rows:
            return (
                f"No IDE diagnostics for {wanted}."
                if wanted
                else "No IDE diagnostics for open editors."
            )
        return "\n".join(rows)

    def open_editors(self) -> str:
        entries = self._snapshot().get("open_editors")
        if not isinstance(entries, list) or not entries:
            return "No open editor state is available for this workspace."
        rows: list[str] = []
        for entry in entries[:50]:
            if not isinstance(entry, dict):
                continue
            rel = str(entry.get("path") or "")
            if not rel:
                continue
            flags = []
            if entry.get("active"):
                flags.append("active")
            if entry.get("dirty"):
                flags.append("unsaved")
            suffix = f" [{', '.join(flags)}]" if flags else ""
            rows.append(
                f"- {rel} (line {entry.get('line', 1)}, column {entry.get('column', 1)}){suffix}"
            )
        return "\n".join(rows) or "No open editor state is available for this workspace."

    def _recorded_test_result(self) -> dict[str, Any] | None:
        snapshot_result = self._snapshot().get("test_results")
        file_result: dict[str, Any] | None = None
        if self._results_path is not None:
            try:
                payload = json.loads(self._results_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                payload = None
            if isinstance(payload, dict):
                try:
                    same_root = Path(str(payload.get("workspace") or "")).resolve() == self.root
                except OSError:
                    same_root = False
                if same_root:
                    file_result = payload
        snapshot_dict = snapshot_result if isinstance(snapshot_result, dict) and snapshot_result else None
        if file_result and snapshot_dict:
            try:
                newer = float(file_result.get("updated_at") or 0) >= float(
                    snapshot_dict.get("updated_at") or 0
                )
            except (TypeError, ValueError):
                newer = True
            return file_result if newer else snapshot_dict
        return file_result or snapshot_dict

    def _check_command(
        self, target: str = "", kind: str = "test"
    ) -> tuple[list[str] | None, str]:
        kind = str(kind or "test").strip().lower()
        if kind not in {"test", "lint", "typecheck", "build"}:
            return None, f"Unsupported check kind {kind!r}; use test, lint, typecheck, or build."
        root = self.root
        target_rel = ""
        if str(target or "").strip():
            raw = Path(str(target).strip())
            if raw.is_absolute():
                return None, "target must be workspace-relative"
            try:
                resolved = (root / raw).resolve()
                target_rel = resolved.relative_to(root).as_posix()
            except (OSError, ValueError):
                return None, f"target escapes the workspace: {target}"
            if not resolved.exists():
                return None, f"target does not exist in the workspace: {target_rel}"
        pytest_markers = [
            root / "pytest.ini",
            root / "conftest.py",
            root / "tox.ini",
            root / "tests",
        ]
        is_python = any(marker.exists() for marker in pytest_markers)
        pyproject = root / "pyproject.toml"
        if pyproject.is_file():
            try:
                text = pyproject.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "[tool.pytest" in text or "pytest" in text:
                is_python = True
        scripts: dict[str, str] = {}
        package = root / "package.json"
        if package.is_file():
            try:
                data = json.loads(package.read_text(encoding="utf-8"))
                raw_scripts = (data or {}).get("scripts") or {}
                if isinstance(raw_scripts, dict):
                    scripts = {str(key): str(value) for key, value in raw_scripts.items()}
            except (OSError, ValueError, AttributeError):
                scripts = {}
        import shutil

        npm = shutil.which("npm")
        if kind == "lint":
            if is_python:
                import importlib.util

                if importlib.util.find_spec("ruff") is not None:
                    command = [sys.executable, "-m", "ruff", "check"]
                    if target_rel:
                        command.append(target_rel)
                    return command, "ruff" + (f" {target_rel}" if target_rel else "")
            if npm and scripts.get("lint"):
                return [npm, "run", "lint", "--silent"], "npm run lint"
            return None, "No supported lint command detected (ruff or package.json lint script)."
        if kind in {"typecheck", "build"}:
            if npm:
                candidates = (
                    ("typecheck", "type-check", "tsc")
                    if kind == "typecheck"
                    else ("build",)
                )
                for script_name in candidates:
                    if scripts.get(script_name):
                        return [npm, "run", script_name, "--silent"], f"npm run {script_name}"
            if kind == "typecheck" and is_python:
                import importlib.util

                if importlib.util.find_spec("mypy") is not None:
                    command = [sys.executable, "-m", "mypy", target_rel or "."]
                    return command, "mypy" + (f" {target_rel}" if target_rel else " .")
            hint = (
                " (package.json typecheck/tsc script or mypy)."
                if kind == "typecheck"
                else " (package.json build script)."
            )
            return None, f"No supported {kind} command detected{hint}"
        if is_python:
            command = [sys.executable, "-m", "pytest", "-q", "-x"]
            if target_rel:
                command.append(target_rel)
            return command, "pytest" + (f" {target_rel}" if target_rel else "")
        if npm and scripts.get("test") and "no test specified" not in scripts["test"].lower():
            return [npm, "test", "--silent"], "npm test"
        return (
            None,
            "No supported test command detected (looked for pytest config/tests and a package.json test script).",
        )

    def _clear_cancel_file(self) -> None:
        if self._cancel_path is None:
            return
        try:
            self._cancel_path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass

    def run_checks(self, target: str = "", kind: str = "test") -> str:
        """Run a detected project command (fixed allowlist, no shell)."""
        command, label = self._check_command(target, kind)
        if command is None:
            return f"Error: {label}"
        exit_code, output = self._execute_bounded_command(command, self.root, timeout=180)
        if exit_code == -1:
            return output
        ok = exit_code == 0
        self._store_check_result(command_label=label, exit_code=exit_code, ok=ok, output=output)
        tail = output if len(output) <= 6000 else "…\n" + output[-6000:]
        header = f"Check command: {label} — {'passed' if ok else 'failed'} (exit {exit_code})"
        return header + ("\n" + tail if tail else "\n(no output)")

    def _execute_bounded_command(
        self, command: list[str], cwd: str | Path, *, timeout: int = 180
    ) -> tuple[int, str]:
        """Run one process group with the shared lock, timeout and cancel flag.

        Returns ``(-1, message)`` when another check is already running.
        """
        with self._check_lock:
            if self._active_check is not None and self._active_check.poll() is None:
                return -1, "Error: a check is already running in this workspace."
        self._clear_cancel_file()
        try:
            proc = subprocess.Popen(
                command,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **process_group_options(),
            )
        except OSError as exc:
            return -1, f"Error: could not start the check command: {exc}"
        with self._check_lock:
            self._active_check = proc
            self._check_cancelled = False
        cancel_watch = threading.Event()
        watchdog: threading.Thread | None = None
        if self._cancel_path is not None:

            def _watch_cancel() -> None:
                while not cancel_watch.wait(0.1):
                    if self._cancel_path is not None and self._cancel_path.exists():
                        self.cancel_checks()
                        return

            watchdog = threading.Thread(
                target=_watch_cancel,
                name="kali-check-cancel",
                daemon=True,
            )
            watchdog.start()
        output = ""
        try:
            try:
                output, _ = proc.communicate(timeout=timeout)
                exit_code = proc.returncode if proc.returncode is not None else 1
                if self._check_cancelled:
                    exit_code = 130
                    output = ((output or "") + "\n[cancelled]").strip()
            except subprocess.TimeoutExpired:
                terminate_process_tree(proc)
                try:
                    partial, _ = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    partial = ""
                exit_code = 124
                output = ((partial or "") + f"\n[timed out after {timeout}s]").strip()
        finally:
            cancel_watch.set()
            if watchdog is not None:
                watchdog.join(timeout=1)
            with self._check_lock:
                if self._active_check is proc:
                    self._active_check = None
                self._check_cancelled = False
            self._clear_cancel_file()
        return exit_code, output.strip()

    def list_tasks(self) -> str:
        """List the project tasks available in this workspace."""
        from aura.core.task_runner import discover_tasks

        try:
            tasks = discover_tasks(self.root)
        except Exception as exc:
            return f"Error: could not read project tasks: {exc}"
        if not tasks:
            return "No project tasks were found."
        lines = []
        for task in tasks[:40]:
            command = " ".join([task.command, *task.args]).strip()
            lines.append(f"{task.id} [{task.kind}] {task.label}: {command}")
        return "\n".join(lines)

    def run_task(self, name: str) -> str:
        """Run one workspace task by id or label and report its exit status."""
        from aura.core.task_runner import discover_tasks

        wanted = str(name or "").strip()
        if not wanted:
            return "Error: 'name' is required."
        try:
            tasks = discover_tasks(self.root)
        except Exception as exc:
            return f"Error: could not read project tasks: {exc}"
        match = next((task for task in tasks if task.id == wanted), None)
        if match is None:
            lowered = wanted.casefold()
            match = next(
                (
                    task
                    for task in tasks
                    if task.label.casefold() == lowered
                    or task.id.casefold() == lowered
                ),
                None,
            )
        if match is None:
            return f"Error: unknown project task {wanted!r}."
        command = [match.command, *match.args]
        cwd = match.cwd or str(self.root)
        exit_code, output = self._execute_bounded_command(command, cwd, timeout=180)
        if exit_code == -1:
            return output
        ok = exit_code == 0
        tail = output if len(output) <= 6000 else "…\n" + output[-6000:]
        header = f"Task {match.label}: {'passed' if ok else 'failed'} (exit {exit_code})"
        return header + ("\n" + tail if tail else "\n(no output)")

    def cancel_checks(self) -> bool:
        """Terminate the running check process tree, if any. Returns whether one was running."""
        with self._check_lock:
            proc = self._active_check
            if proc is None or proc.poll() is not None:
                return False
            self._check_cancelled = True
        terminate_process_tree(proc)
        return True

    def _store_check_result(self, *, command_label: str, exit_code: int, ok: bool, output: str) -> None:
        if self._results_path is None:
            return
        payload = {
            "workspace": str(self.root),
            "command": command_label,
            "exit_code": exit_code,
            "ok": ok,
            "output": output[-20000:],
            "updated_at": time.time(),
        }
        try:
            self._results_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._results_path.with_name(f".{self._results_path.name}.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self._results_path)
        except OSError:
            pass

    def test_results(self, limit: int = 40) -> str:
        result = self._recorded_test_result()
        if not isinstance(result, dict) or not result:
            return "No test or verification results have been recorded yet."
        command = str(result.get("command") or "")
        status = "passed" if result.get("ok") else "failed"
        row = f"Last run: {command or '(unknown command)'} — {status}"
        if result.get("exit_code") is not None:
            row += f" (exit {result.get('exit_code')})"
        lines = [row]
        output = str(result.get("output") or "")
        if output:
            try:
                cap = max(1, min(int(limit or 40), 200))
            except (TypeError, ValueError):
                cap = 40
            out_lines = output.splitlines()
            if len(out_lines) > cap:
                out_lines = out_lines[:cap] + [f"... [{len(out_lines) - cap} more lines]"]
            lines.append("\n".join(out_lines))
        return "\n".join(lines)

    def dependencies(self) -> str:
        root = self.root
        rows: list[str] = []
        pkg = root / "package.json"
        if pkg.is_file():
            try:
                data = json.loads(pkg.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            if isinstance(data, dict):
                for section in ("dependencies", "devDependencies", "peerDependencies"):
                    deps = data.get(section)
                    if isinstance(deps, dict):
                        for name in sorted(deps)[:200]:
                            rows.append(f"npm {name} {deps[name]} ({section})")
        req = root / "requirements.txt"
        if req.is_file():
            try:
                text = req.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            for raw in text.splitlines()[:300]:
                line = raw.strip()
                if not line or line.startswith("#") or line.startswith("-"):
                    continue
                rows.append(f"pip {line}")
        pyproj = root / "pyproject.toml"
        if pyproj.is_file():
            try:
                import tomllib

                data = tomllib.loads(pyproj.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            project = data.get("project") if isinstance(data, dict) else None
            if isinstance(project, dict):
                for dep in project.get("dependencies") or []:
                    if isinstance(dep, str):
                        rows.append(f"pip {dep}")
                optional = project.get("optional-dependencies")
                if isinstance(optional, dict):
                    for group, deps in sorted(optional.items()):
                        for dep in deps or []:
                            if isinstance(dep, str):
                                rows.append(f"pip {dep} (optional: {group})")
        cargo = root / "Cargo.toml"
        if cargo.is_file():
            try:
                import tomllib

                data = tomllib.loads(cargo.read_text(encoding="utf-8"))
            except Exception:
                data = {}
            deps = data.get("dependencies") if isinstance(data, dict) else None
            if isinstance(deps, dict):
                for name in sorted(deps)[:200]:
                    rows.append(f"cargo {name}")
        gomod = root / "go.mod"
        if gomod.is_file():
            try:
                text = gomod.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            in_require = False
            for raw in text.splitlines()[:300]:
                line = raw.strip()
                if line.startswith("require ("):
                    in_require = True
                    continue
                if in_require and line == ")":
                    in_require = False
                    continue
                if in_require or line.startswith("require "):
                    dep = line[len("require "):].strip() if line.startswith("require ") else line
                    if dep:
                        rows.append(f"go {dep}")
        if not rows:
            return (
                "No dependency manifest found (looked for package.json, requirements.txt, "
                "pyproject.toml, Cargo.toml, go.mod)."
            )
        return "\n".join(rows[:400])

    # -- filesystem walk -------------------------------------------------
    def _iter_files(self, max_files: int = _MAX_SEARCH_FILES):
        from aura.core.project_index import IGNORE_DIRS, _is_secret

        count = 0
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = sorted(d for d in dirnames if d not in IGNORE_DIRS)
            base = Path(dirpath)
            for name in sorted(filenames):
                if count >= max_files:
                    return
                path = base / name
                try:
                    rel = path.resolve().relative_to(self.root).as_posix()
                except (OSError, ValueError):
                    continue
                if _is_secret(name):
                    continue
                count += 1
                yield path, rel

    def _read(self, path: Path, limit: int = _MAX_FILE_BYTES) -> str:
        overlay = self._overlay_text(path)
        if overlay:
            return overlay[:limit]
        try:
            data = path.read_bytes()
        except OSError:
            return ""
        if len(data) > limit or b"\0" in data[:8192]:
            return ""
        return data.decode("utf-8", errors="replace")

    def _inside(self, raw: str) -> tuple[Path | None, str]:
        """Resolve a workspace path and reject traversal or outside absolute paths."""
        value = str(raw or "").strip()
        if not value:
            return None, "Error: 'path' is required."
        candidate = Path(value)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        try:
            resolved = candidate.resolve()
        except OSError as exc:
            return None, f"Error: cannot resolve path {value!r}: {exc}"
        try:
            resolved.relative_to(self.root)
        except ValueError:
            return None, f"Error: path {value!r} is outside the workspace."
        return resolved, ""

    # -- on-demand language server evidence -------------------------------
    def _lsp_client_for(self, target: Path) -> tuple[Any | None, str]:
        from aura.core.lsp_client import (
            LSPClient,
            _path_to_uri,
            language_id_for_path,
            language_server_command,
        )
        from aura.core.project_index import _is_secret

        if _is_secret(target.name):
            return None, "Error: refusing to inspect a secret-like file."
        lang = language_id_for_path(target.name)
        if not lang:
            return None, f"Error: no language-server mapping for {target.name}."
        command = language_server_command(lang)
        if not command:
            return None, f"Error: no language server is configured for {lang}."
        with self._lsp_lock:
            client = self._lsp_clients.get(lang)
        if client is not None and not client.is_running():
            try:
                client.shutdown(timeout=1.0)
            except Exception:
                pass
            with self._lsp_lock:
                self._lsp_clients.pop(lang, None)
            client = None
        if client is None:
            try:
                client = LSPClient(command, cwd=str(self.root))
                client.start(timeout=8.0)
            except Exception as exc:
                return None, (
                    f"Error: could not start the {lang} language server: "
                    f"{type(exc).__name__}: {exc}"
                )
            with self._lsp_lock:
                self._lsp_clients[lang] = client
        try:
            text = self._overlay_text(target) or target.read_text(
                encoding="utf-8", errors="replace"
            )
        except OSError as exc:
            return None, f"Error: could not read {target.name}: {exc}"
        uri = _path_to_uri(target)
        key = (id(client), uri)
        try:
            if key in self._lsp_opened:
                client.change_document(target, text)
            else:
                client.open_document(target, lang, text)
                self._lsp_opened.add(key)
        except Exception:
            pass
        return client, ""

    def _lsp_position(self, raw_line: Any, raw_column: Any) -> tuple[int, int] | None:
        try:
            line = int(raw_line)
            column = int(raw_column)
        except (TypeError, ValueError):
            return None
        if line < 1 or column < 1:
            return None
        return line - 1, column - 1

    @staticmethod
    def _lsp_location_rows(
        items: object, root: Path, *, limit: int = 20
    ) -> list[str]:
        from aura.core.lsp_client import _uri_to_path

        raw_items = items if isinstance(items, list) else [items] if items else []
        rows: list[str] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            uri = str(item.get("uri") or item.get("targetUri") or "")
            if not uri:
                continue
            try:
                path = Path(_uri_to_path(uri)).resolve()
                rel = path.relative_to(root).as_posix()
            except (OSError, ValueError):
                rel = Path(_uri_to_path(uri)).name
            start = ((item.get("range") or item.get("targetSelectionRange") or {}) or {}).get(
                "start"
            ) or {}
            try:
                line = int(start.get("line", 0)) + 1
                column = int(start.get("character", 0)) + 1
            except (TypeError, ValueError):
                line, column = 1, 1
            rows.append(f"{rel}:{line}:{column}")
            if len(rows) >= limit:
                break
        return rows

    def _lsp_request_result(
        self,
        path: str,
        line: Any,
        column: Any,
        method: str,
        *,
        limit: int = 20,
    ) -> tuple[object | None, str, Path | None]:
        target, error = self._inside(path)
        if target is None:
            return None, error, None
        position = self._lsp_position(line, column)
        if position is None:
            return None, "Error: line and column must be positive integers.", target
        client, error = self._lsp_client_for(target)
        if client is None:
            return None, error, target
        try:
            if method == "hover":
                value = client.hover(target, position[0], position[1])
            elif method == "definition":
                value = client.definition(target, position[0], position[1])
            else:
                value = client.references(target, position[0], position[1])
        except Exception as exc:
            return None, f"Error: language-server request failed: {type(exc).__name__}: {exc}", target
        return value, "", target

    def lsp_diagnostics(self, path: str, limit: int = 40) -> str:
        target, error = self._inside(path)
        if target is None:
            return error
        client, error = self._lsp_client_for(target)
        if client is None:
            return error
        deadline = time.monotonic() + 1.0
        diags: list[dict] = []
        try:
            while True:
                diags = list(client.diagnostics_for(target))
                if diags or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        except Exception:
            diags = []
        if not diags:
            return f"No diagnostics reported yet for {path} (the language server may still be indexing)."
        try:
            rel = target.relative_to(self.root).as_posix()
        except ValueError:
            rel = target.name
        severity_names = {1: "error", 2: "warning", 3: "info", 4: "hint"}
        rows: list[str] = []
        for diag in diags[: max(1, min(int(limit or 40), 100))]:
            start = (diag.get("range") or {}).get("start") or {}
            try:
                line = int(start.get("line", 0)) + 1
                column = int(start.get("character", 0)) + 1
                severity = int(diag.get("severity", 1) or 1)
            except (TypeError, ValueError):
                line, column, severity = 1, 1, 1
            source = str(diag.get("source") or "lsp")
            rows.append(
                f"{rel}:{line}:{column} {severity_names.get(severity, 'info')}: "
                f"{str(diag.get('message') or '')[:300]} [{source}]"
            )
        return "\n".join(rows)

    def lsp_definition(self, path: str, line: Any, column: Any, limit: int = 20) -> str:
        value, error, _target = self._lsp_request_result(
            path, line, column, "definition"
        )
        if error:
            return error
        rows = self._lsp_location_rows(value, self.root, limit=limit)
        return "\n".join(rows) if rows else "No definitions found."

    def lsp_references(self, path: str, line: Any, column: Any, limit: int = 20) -> str:
        value, error, _target = self._lsp_request_result(
            path, line, column, "references"
        )
        if error:
            return error
        rows = self._lsp_location_rows(value, self.root, limit=limit)
        return "\n".join(rows) if rows else "No references found."

    def lsp_hover(self, path: str, line: Any, column: Any) -> str:
        value, error, _target = self._lsp_request_result(path, line, column, "hover")
        if error:
            return error
        if not value:
            return "No hover information."
        contents = value.get("contents") if isinstance(value, dict) else value
        parts: list[str] = []
        if isinstance(contents, list):
            for item in contents:
                if isinstance(item, dict):
                    parts.append(str(item.get("value") or ""))
                else:
                    parts.append(str(item))
        elif isinstance(contents, dict):
            parts.append(str(contents.get("value") or ""))
        else:
            parts.append(str(contents or ""))
        text = "\n".join(part for part in parts if part.strip()).strip()
        return text[:8000] if text else "No hover information."

    def close(self) -> None:
        with self._lsp_lock:
            clients = list(self._lsp_clients.values())
            self._lsp_clients.clear()
            self._lsp_opened.clear()
        for client in clients:
            try:
                client.shutdown(timeout=2.0)
            except Exception:
                pass

    def read_file(
        self,
        path: str,
        start_line: int = 1,
        end_line: int = 0,
        max_lines: int = 400,
    ) -> str:
        target, error = self._inside(path)
        if error:
            return error
        assert target is not None
        overlay = self._overlay_text(target)
        if not overlay and not target.is_file():
            return f"Error: file not found: {path}"
        from aura.core.project_index import _is_secret

        if _is_secret(target.name):
            return f"Error: refusing to read secret-like file: {path}"
        text = overlay if overlay else self._read(target)
        if not text and not overlay and target.is_file() and target.stat().st_size:
            return f"Error: could not read text file: {path}"
        lines = text.splitlines()
        try:
            first = max(1, int(start_line or 1))
            cap = max(1, min(int(max_lines or 400), 800))
            last = int(end_line or 0)
        except (TypeError, ValueError):
            first, last, cap = 1, 0, 400
        if last <= 0:
            last = min(len(lines), first + cap - 1)
        else:
            last = min(last, first + cap - 1, len(lines))
        if not lines:
            return f"{target.relative_to(self.root).as_posix()} (empty)"
        if first > len(lines):
            return f"Error: start_line {first} is beyond EOF ({len(lines)} lines): {path}"
        numbered = "\n".join(
            f"{number:>5}| {lines[number - 1]}" for number in range(first, last + 1)
        )
        rel = target.relative_to(self.root).as_posix()
        suffix = " [unsaved editor buffer]" if overlay else ""
        return f"{rel} (lines {first}-{last} of {len(lines)}){suffix}\n{numbered}"

    def list_files(self, path: str = "", limit: int = 200) -> str:
        base = self.root
        if str(path or "").strip():
            resolved, error = self._inside(path)
            if error:
                return error
            assert resolved is not None
            base = resolved
        if not base.is_dir():
            return f"Error: not a directory: {path}"
        from aura.core.project_index import IGNORE_DIRS, _is_secret

        try:
            cap = max(1, min(int(limit or 200), 500))
        except (TypeError, ValueError):
            cap = 200
        rows: list[str] = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(
                d for d in dirnames if d not in IGNORE_DIRS and not d.startswith(".")
            )
            folder = Path(dirpath)
            try:
                rel_dir = folder.relative_to(self.root).as_posix()
            except ValueError:
                continue
            for name in sorted(filenames):
                if len(rows) >= cap:
                    break
                if _is_secret(name):
                    continue
                rel = f"{rel_dir}/{name}" if rel_dir else name
                rows.append(rel)
            if len(rows) >= cap:
                break
        if not rows:
            return f"No files found under {path or '.'}."
        suffix = f"\n[stopped at {cap} files]" if len(rows) >= cap else ""
        return "\n".join(rows) + suffix

    def find_files(self, query: str, limit: int = 100) -> str:
        needle = str(query or "").strip().lower()
        if not needle:
            return "Error: 'query' is required."
        try:
            cap = max(1, min(int(limit or 100), 300))
        except (TypeError, ValueError):
            cap = 100
        matches = [rel for _path, rel in self._iter_files(max_files=5000) if needle in rel.lower()]
        if not matches:
            return f"No filename matches for {query!r}."
        suffix = f"\n[stopped at {cap} files]" if len(matches) > cap else ""
        return "\n".join(matches[:cap]) + suffix

    # -- storage ---------------------------------------------------------
    def _storage(self):
        try:
            from aura.core.config import data_dir
            from aura.storage.db import Storage

            return Storage(data_dir() / "state.db")
        except Exception as exc:
            _log(f"storage unavailable: {exc}")
            return None

    def _facts(self) -> list[tuple[str, str, str]]:
        storage = self._storage()
        if storage is None:
            return []
        try:
            rows = storage.project_memory(str(self.root))
            return sorted(
                {(r.kind, r.content, r.source) for r in rows},
                key=lambda t: (t[0], t[1], t[2]),
            )
        except Exception as exc:
            _log(f"project_memory failed: {exc}")
            return []

    def _symbol_store(self):
        if self._symbol_index is None:
            try:
                from aura.core.config import data_dir
                from aura.core.symbol_index import SymbolIndex

                self._symbol_index = SymbolIndex(data_dir() / "symbols.db")
            except Exception as exc:
                _log(f"symbol index unavailable: {exc}")
                return None
        if time.monotonic() - self._symbols_indexed_at > 30.0:
            try:
                self._symbol_index.index_project(self.root)
            except Exception as exc:
                _log(f"symbol index build failed: {exc}")
                return None
            self._symbols_indexed_at = time.monotonic()
        return self._symbol_index

    def _embedding_store(self):
        if self._embedding_cache is None:
            try:
                from aura.core.config import AppConfig, data_dir
                from aura.core.embedding_cache import get_embedding_cache

                cfg = AppConfig()
                embed_model = ""
                try:
                    embed_model = cfg.ai.embed_model or ""
                except Exception:
                    embed_model = ""
                self._embedding_cache = get_embedding_cache(
                    self.root,
                    model=embed_model,
                    chunk_lines=getattr(cfg.ai, "embed_chunk_lines", 40) or 40,
                    data_dir=data_dir(),
                )
            except Exception as exc:
                _log(f"embedding cache unavailable: {exc}")
                return None
        if time.monotonic() - self._embeddings_indexed_at > 30.0:
            try:
                self._embedding_cache.index_project(self.root)
            except Exception as exc:
                _log(f"embedding index build failed: {exc}")
                return None
            self._embeddings_indexed_at = time.monotonic()
        return self._embedding_cache

    # -- tools -------------------------------------------------------------
    def _overlay_symbols(self) -> list[Any]:
        """Symbols extracted from unsaved editor buffers (override disk symbols)."""
        try:
            files = self._snapshot().get("files") or {}
        except Exception:
            return []
        if not isinstance(files, dict) or not files:
            return []
        from aura.core.symbol_index import extract_symbols

        symbols: list[Any] = []
        for rel, text in files.items():
            if not isinstance(rel, str) or not isinstance(text, str) or not text.strip():
                continue
            try:
                symbols.extend(extract_symbols(text, rel))
            except Exception:
                continue
        return symbols

    @staticmethod
    def _symbol_matches(symbol: Any, query: str) -> bool:
        if not query.strip():
            return True
        lowered = query.lower()
        return any(
            lowered in str(part or "").lower()
            for part in (
                getattr(symbol, "name", ""),
                getattr(symbol, "qualified", ""),
                getattr(symbol, "signature", ""),
            )
        )

    def _combined_symbols(self, index: Any, query: str, cap: int) -> list[Any]:
        overlay = self._overlay_symbols()
        overlay_paths = {getattr(symbol, "path", "") for symbol in overlay}
        disk = [
            symbol
            for symbol in index.search(self.root, query, limit=cap)
            if symbol.path not in overlay_paths
        ]
        combined = disk + [
            symbol for symbol in overlay if self._symbol_matches(symbol, query)
        ]
        combined.sort(key=lambda symbol: (symbol.path, symbol.line_start, symbol.qualified))
        return combined[:cap]

    def symbol_search(self, query: str, limit: int = 25) -> str:
        index = self._symbol_store()
        if index is None:
            return "Error: symbol index unavailable."
        try:
            cap = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            cap = 25
        symbols = self._combined_symbols(index, query or "", cap)
        if not symbols:
            return f"No symbols matching {query!r}."
        lines = [
            f"{s.path}:{s.line_start}-{s.line_end} {s.kind} {s.qualified} — {s.signature}"
            for s in symbols
        ]
        return "\n".join(lines)

    def repo_map(self, query: str = "", limit: int = 25) -> str:
        index = self._symbol_store()
        if index is None:
            return "Error: symbol index unavailable."
        try:
            cap = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            cap = 25
        symbols = self._combined_symbols(index, query or "", cap)
        if not symbols:
            return "No symbols indexed for this project yet."
        lines = [
            f"- {s.path}:{s.line_start}-{s.line_end} {s.kind} {s.qualified} — {s.signature}"
            for s in symbols
        ]
        return "\n".join(lines)

    def semantic_search(self, query: str, limit: int = 8, min_score: float = 0.0) -> str:
        cache = self._embedding_store()
        if cache is None:
            return "Error: embedding cache unavailable."
        try:
            cap = max(1, min(int(limit), 25))
            threshold = float(min_score or 0.0)
        except (TypeError, ValueError):
            cap, threshold = 8, 0.0
        hits = list(cache.search(self.root, query or "", limit=cap, min_score=threshold))
        overlay_hits = self._overlay_semantic_hits(cache, query or "", cap, threshold)
        if overlay_hits:
            overlay_keys = {(o.path, o.line_start) for o in overlay_hits}
            hits = [h for h in hits if (h.path, h.line_start) not in overlay_keys]
            merged = hits + overlay_hits
            merged.sort(key=lambda h: h.score, reverse=True)
            hits = merged[:cap]
        if not hits:
            return f"No semantic matches for {query!r}. Try a different query or run an index build."
        lines = [
            f"{h.path}:{h.line_start}-{h.line_end} (score {h.score:.3f}) — {h.text[:160]}"
            for h in hits
        ]
        return "\n".join(lines)

    def _overlay_semantic_hits(self, cache, query: str, limit: int, min_score: float):
        """Rank unsaved editor buffers with the same local hash embedder."""
        files = self._overlay_files()
        if not files or not query.strip():
            return []
        from aura.core.embedding_cache import EmbeddingHit, _cosine, _hash_embed

        dim = int(getattr(cache, "dim", 256) or 256)
        chunk_lines = max(1, int(getattr(cache, "chunk_lines", 40) or 40))
        qvec = _hash_embed(query, dim)
        hits: list[EmbeddingHit] = []
        for rel, text in sorted(files.items()):
            lines = text.splitlines()
            if not lines:
                continue
            start = 0
            step = max(1, chunk_lines - 5)
            while start < len(lines):
                end = min(len(lines), start + chunk_lines)
                body = "\n".join(lines[start:end])
                if body.strip():
                    score = max(0.0, _cosine(qvec, _hash_embed(body, dim)))
                    if score >= min_score:
                        hits.append(
                            EmbeddingHit(
                                path=rel,
                                line_start=start + 1,
                                line_end=end,
                                text=body,
                                score=min(1.0, score),
                            )
                        )
                start += step
                if len(hits) >= 200:
                    break
            if len(hits) >= 200:
                break
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[: max(1, limit)]

    def preview_search_replace(self, path: str, patch: str) -> str:
        """Dry-run a SEARCH/REPLACE patch against a file; never writes."""
        if not path.strip():
            return "Error: 'path' is required."
        if not patch.strip():
            return "Error: 'patch' is required."
        target = (self.root / path).resolve()
        try:
            target.relative_to(self.root)
        except ValueError:
            return f"Error: path {path!r} is outside the workspace."
        if not target.is_file():
            return f"Error: file not found: {path}"
        content = self._read(target)
        if not content:
            return f"Error: could not read text file: {path}"
        from aura.core.fast_apply import apply_search_replace

        result = apply_search_replace(content, patch)
        if not result.ok:
            return f"Preview FAILED for {path} after {result.applied} block(s): {result.error}"
        import difflib

        diff = list(
            difflib.unified_diff(
                content.splitlines(keepends=True),
                result.content.splitlines(keepends=True),
                fromfile=path,
                tofile=path + " (patched)",
            )
        )
        preview = "".join(diff[:120])
        if len(diff) > 120:
            preview += f"... [{len(diff) - 120} more diff lines]\n"
        return f"Preview OK for {path}: {result.applied} block(s) via {result.match_kind}\n{preview}"

    def outline(self) -> str:
        from aura.core.project_index import LANGUAGE_BY_SUFFIX

        languages: dict[str, int] = {}
        top_dirs: dict[str, int] = {}
        manifests: list[str] = []
        file_count = 0
        for _path, rel in self._iter_files(max_files=5000):
            file_count += 1
            suffix = Path(rel).suffix.lower()
            lang = LANGUAGE_BY_SUFFIX.get(suffix)
            if lang:
                languages[lang] = languages.get(lang, 0) + 1
            parts = rel.split("/")
            if len(parts) > 1:
                top_dirs[parts[0]] = top_dirs.get(parts[0], 0) + 1
            if parts[-1] in {
                "pyproject.toml", "package.json", "Cargo.toml", "go.mod",
                "pom.xml", "requirements.txt", "composer.json", "Gemfile",
                "README.md",
            }:
                manifests.append(rel)
        lines = [
            f"root: {self.root}",
            f"files_scanned: {file_count}",
            "languages:",
        ]
        for lang, count in sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))[:10]:
            lines.append(f"  {lang}: {count}")
        lines.append("top_level_dirs:")
        for name, count in sorted(top_dirs.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
            lines.append(f"  {name}/: {count}")
        if manifests:
            lines.append("manifests_and_docs:")
            for rel in sorted(set(manifests)):
                lines.append(f"  {rel}")
        facts = self._facts()
        if facts:
            lines.append(f"stored_project_facts: {len(facts)} (see ide_project_facts)")
        return "\n".join(lines)

    def facts(self, query: str = "") -> str:
        facts = self._facts()
        if query.strip():
            tokens = [t for t in query.lower().split() if len(t) > 2]
            if tokens:
                def score(item: tuple[str, str, str]) -> int:
                    text = " ".join(item).lower()
                    return sum(1 for t in tokens if t in text)

                facts = sorted(facts, key=score, reverse=True)
                facts = [f for f in facts if score(f) > 0] or facts
        if not facts:
            return "No stored project facts. The IDE builds them via project memory scan."
        lines = [f"[{kind}] {content} ({source})" for kind, content, source in facts[:40]]
        return "\n".join(lines)

    def search(self, query: str, limit: int = 20) -> str:
        if not query.strip():
            return "Error: 'query' is required."
        try:
            cap = max(1, min(int(limit), _MAX_SEARCH_HITS))
        except (TypeError, ValueError):
            cap = 20
        hits = ripgrep_search(self.root, query, limit=cap, max_files=_MAX_SEARCH_FILES)
        overlay_rows = self._overlay_search(query, cap)
        if not hits and not overlay_rows:
            return f"No matches for {query!r}."
        parts: list[str] = []
        if overlay_rows:
            parts.append(
                "Unsaved editor buffer matches:\n" + "\n".join(overlay_rows)
            )
        if hits:
            parts.append(format_hits(hits, query))
        out = "\n\n".join(parts)
        if len(hits) > cap:
            out += f"\n[stopped at {cap} hits]"
        return out

    def git_status(self) -> str:
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            status = adapter.status()
        except Exception as exc:
            return f"Error: {exc}"
        lines = [f"branch: {status.branch or '(detached)'}"]
        entries = sorted(
            status.entries,
            key=lambda e: (e.path, e.index_status, e.worktree_status),
        )
        if not entries:
            lines.append("working tree clean")
        for entry in entries[:100]:
            flag = f"{entry.index_status}{entry.worktree_status}".strip() or "??"
            rename = f" <- {entry.renamed_from}" if entry.renamed_from else ""
            lines.append(f"  {flag} {entry.path}{rename}")
        if len(entries) > 100:
            lines.append(f"  ... {len(entries) - 100} more")
        return "\n".join(lines)

    def git_diff(self, path: str = "", staged: bool = False) -> str:
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            diff = adapter.diff(path or None, staged=bool(staged))
        except Exception as exc:
            return f"Error: {exc}"
        if not diff.strip():
            return "No diff."
        from aura.core.output_truncate import truncate_output

        return truncate_output(diff, max_lines=400, max_chars=_MAX_DIFF_CHARS)

    def git_log(self, path: str = "", limit: int = 20) -> str:
        """Recent commit history for the repository or one workspace file."""
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            try:
                cap = max(1, min(int(limit or 20), 50))
            except (TypeError, ValueError):
                cap = 20
            if str(path or "").strip():
                target, error = self._inside(path)
                if error:
                    return error
                assert target is not None
                rel = target.relative_to(self.root).as_posix()
                entries = adapter.file_log(rel, n=cap)
            else:
                entries = adapter.log(n=cap)
        except Exception as exc:
            return f"Error: {exc}"
        if not entries:
            return "No commits found."
        lines = []
        for entry in entries[:cap]:
            short = str(entry.get("hash") or "")[:10]
            lines.append(
                f"{short} {entry.get('date') or ''} {entry.get('author') or ''}: "
                f"{entry.get('subject') or ''}".rstrip()
            )
        return "\n".join(lines)

    def git_blame(self, path: str, line: int = 1) -> str:
        """Blame metadata for one line of a workspace file."""
        try:
            from aura.integrations.git import GitAdapter
        except Exception as exc:
            return f"Error: git integration unavailable ({exc})"
        target, error = self._inside(path)
        if error:
            return error
        assert target is not None
        if not target.is_file():
            return f"Error: file not found: {path}"
        if line is None or line == "":
            number = 1
        else:
            try:
                number = int(line)
            except (TypeError, ValueError):
                return "Error: 'line' must be an integer."
        if number < 1:
            return "Error: 'line' must be 1 or greater."
        adapter = GitAdapter(self.root)
        try:
            if not adapter.is_repo():
                return f"{self.root} is not a git repository."
            rel = target.relative_to(self.root).as_posix()
            info = adapter.blame_line(rel, number)
        except Exception as exc:
            return f"Error: {exc}"
        if not info:
            return f"Error: no blame information for {rel}:{number}."
        return (
            f"{rel}:{number} — {str(info.get('hash') or '')[:10]} "
            f"{info.get('author') or 'unknown'}: {info.get('summary') or ''}".rstrip()
        )

    def checkpoints(self) -> str:
        try:
            from aura.storage.checkpoints import CheckpointManager
        except Exception as exc:
            return f"Error: checkpoint support unavailable ({exc})"
        try:
            manager = CheckpointManager()
            items = manager.list(self.root)[:25]
        except Exception as exc:
            return f"Error: {exc}"
        if not items:
            return "No checkpoints for this project."
        lines = []
        for cp in items:
            stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(cp.created_at))
            lines.append(f"{cp.id}  {stamp}  {cp.label}  ({len(cp.files)} files)")
        return "\n".join(lines)


_TOOLS: list[dict[str, Any]] = [
    {
        "name": "ide_read_file",
        "description": "Read a workspace file with line numbers (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "filePath": {"type": "string"},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
                "max_lines": {"type": "integer"},
            },
        },
    },
    {
        "name": "ide_list_files",
        "description": "List workspace files under an optional directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "filePath": {"type": "string"},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "name": "ide_find_files",
        "description": "Find files whose path contains a query.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "ide_project_outline",
        "description": "Workspace overview: languages, dirs, manifests.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_project_facts",
        "description": "Stored project facts and notes.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
        },
    },
    {
        "name": "ide_search_code",
        "description": "Case-insensitive text search across workspace files.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "ide_git_status",
        "description": "Git branch and status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_git_diff",
        "description": "Unified git diff for a path or the whole workspace.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "staged": {"type": "boolean"}},
        },
    },
    {
        "name": "ide_git_log",
        "description": (
            "Recent commit history (newest first) for the repository or one "
            "workspace file."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "name": "ide_git_blame",
        "description": "Blame metadata (commit, author, summary) for one line of a file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "line": {"type": "integer"},
            },
            "required": ["path", "line"],
        },
    },
    {
        "name": "ide_symbol_search",
        "description": "Search classes, functions, and methods by name.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
            "required": ["query"],
        },
    },
    {
        "name": "ide_repo_map",
        "description": "Signatures of the most relevant symbols.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer"}},
        },
    },
    {
        "name": "ide_preview_search_replace",
        "description": "Dry-run a SEARCH/REPLACE patch; returns a diff.",
        "inputSchema": {
            "type": "object",
            "properties": {"path": {"type": "string"}, "patch": {"type": "string"}},
            "required": ["path", "patch"],
        },
    },
    {
        "name": "ide_semantic_search",
        "description": "Semantic plus keyword code search.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "limit": {"type": "integer"},
                "min_score": {"type": "number"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ide_list_checkpoints",
        "description": "List IDE checkpoints, newest first.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_diagnostics",
        "description": "LSP diagnostics from the IDE for open editors (optionally one path).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "limit": {"type": "integer"},
            },
        },
    },
    {
        "name": "ide_test_results",
        "description": "Most recent test or verification run recorded by the IDE.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
    },
    {
        "name": "ide_dependencies",
        "description": "Declared project dependencies from workspace manifests (read-only).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_open_files",
        "description": "Editors currently open in the IDE with active/dirty/cursor state.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_run_checks",
        "description": (
            "Run a detected project check (tests, lint, typecheck, or build) in the "
            "workspace and return a compact pass/fail result. No free-form command can "
            "be supplied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "description": "Optional workspace-relative target path.",
                },
                "kind": {
                    "type": "string",
                    "enum": ["test", "lint", "typecheck", "build"],
                    "description": "Which detected check to run. Defaults to test.",
                },
            },
        },
    },
    {
        "name": "ide_lsp_diagnostics",
        "description": "Read fresh language-server diagnostics for one workspace file.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative file path."},
                "limit": {"type": "integer", "description": "Maximum diagnostics (default 40)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "ide_lsp_definition",
        "description": "Resolve the definition location for a 1-based file position.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative file path."},
                "line": {"type": "integer", "description": "1-based line number."},
                "column": {"type": "integer", "description": "1-based column number."},
                "limit": {"type": "integer", "description": "Maximum locations (default 20)."},
            },
            "required": ["path", "line", "column"],
        },
    },
    {
        "name": "ide_lsp_references",
        "description": "Find references for a symbol at a 1-based file position.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative file path."},
                "line": {"type": "integer", "description": "1-based line number."},
                "column": {"type": "integer", "description": "1-based column number."},
                "limit": {"type": "integer", "description": "Maximum locations (default 20)."},
            },
            "required": ["path", "line", "column"],
        },
    },
    {
        "name": "ide_lsp_hover",
        "description": "Read the language-server hover/type information for a 1-based file position.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace-relative file path."},
                "line": {"type": "integer", "description": "1-based line number."},
                "column": {"type": "integer", "description": "1-based column number."},
            },
            "required": ["path", "line", "column"],
        },
    },
]

_TASK_TOOLS: list[dict[str, Any]] = [
    {
        "name": "ide_list_tasks",
        "description": "List project tasks defined for this workspace (.kali/tasks.json or detected).",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ide_run_task",
        "description": (
            "Run one named project task. This executes a workspace command; Kilo "
            "requires explicit user approval for every call."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
]
TASK_TOOL_NAMES: tuple[str, ...] = tuple(t["name"] for t in _TASK_TOOLS)
_TOOL_NAMES = {t["name"] for t in _TOOLS} | set(TASK_TOOL_NAMES)
# Explicit read-only MCP allowlist exposed to the compact Kilo agent.
READ_ONLY_TOOL_NAMES: tuple[str, ...] = tuple(t["name"] for t in _TOOLS)


def read_only_tool_names(
    *, lean: bool = False, allow_checks: bool = True
) -> list[str]:
    """Tool names exposed to the agent, honoring the lean and check-run settings."""
    names = list(READ_ONLY_TOOL_NAMES)
    if not allow_checks:
        names = [name for name in names if name != "ide_run_checks"]
    if lean:
        lean_names = {
            "ide_read_file",
            "ide_list_files",
            "ide_search_code",
            "ide_git_diff",
            "ide_git_status",
        }
        names = [name for name in names if name in lean_names]
    return names


def _call_tool(ctx: IdeContext, name: str, arguments: dict[str, Any]) -> str:
    if name == "ide_read_file":
        path = arguments.get("path") or arguments.get("filePath") or arguments.get("file_path")
        return ctx.read_file(
            str(path or ""),
            arguments.get("start_line", 1),
            arguments.get("end_line", 0),
            arguments.get("max_lines", 400),
        )
    if name == "ide_list_files":
        path = arguments.get("path") or arguments.get("filePath") or arguments.get("file_path")
        return ctx.list_files(str(path or ""), arguments.get("limit", 200))
    if name == "ide_find_files":
        query = arguments.get("query") or arguments.get("pattern") or arguments.get("name")
        return ctx.find_files(str(query or ""), arguments.get("limit", 100))
    if name == "ide_project_outline":
        return ctx.outline()
    if name == "ide_project_facts":
        return ctx.facts(str(arguments.get("query") or ""))
    if name == "ide_search_code":
        return ctx.search(str(arguments.get("query") or ""), arguments.get("limit", 20))
    if name == "ide_git_status":
        return ctx.git_status()
    if name == "ide_git_diff":
        return ctx.git_diff(
            str(arguments.get("path") or ""), bool(arguments.get("staged", False))
        )
    if name == "ide_git_log":
        return ctx.git_log(
            str(arguments.get("path") or ""), arguments.get("limit", 20)
        )
    if name == "ide_git_blame":
        return ctx.git_blame(
            str(arguments.get("path") or ""), arguments.get("line", 1)
        )
    if name == "ide_symbol_search":
        return ctx.symbol_search(str(arguments.get("query") or ""), arguments.get("limit", 25))
    if name == "ide_repo_map":
        return ctx.repo_map(str(arguments.get("query") or ""), arguments.get("limit", 25))
    if name == "ide_semantic_search":
        return ctx.semantic_search(
            str(arguments.get("query") or ""),
            arguments.get("limit", 8),
            float(arguments.get("min_score") or 0.0),
        )
    if name == "ide_preview_search_replace":
        return ctx.preview_search_replace(
            str(arguments.get("path") or ""), str(arguments.get("patch") or "")
        )
    if name == "ide_list_checkpoints":
        return ctx.checkpoints()
    if name == "ide_diagnostics":
        return ctx.diagnostics(
            str(arguments.get("path") or ""), arguments.get("limit", 60)
        )
    if name == "ide_test_results":
        return ctx.test_results(arguments.get("limit", 40))
    if name == "ide_dependencies":
        return ctx.dependencies()
    if name == "ide_open_files":
        return ctx.open_editors()
    if name == "ide_run_checks":
        return ctx.run_checks(
            str(arguments.get("target") or ""),
            str(arguments.get("kind") or "test"),
        )
    if name == "ide_list_tasks":
        return ctx.list_tasks()
    if name == "ide_run_task":
        return ctx.run_task(str(arguments.get("name") or ""))
    if name == "ide_lsp_diagnostics":
        return ctx.lsp_diagnostics(
            str(arguments.get("path") or ""),
            arguments.get("limit", 40),
        )
    if name == "ide_lsp_definition":
        return ctx.lsp_definition(
            str(arguments.get("path") or ""),
            arguments.get("line"),
            arguments.get("column"),
            arguments.get("limit", 20),
        )
    if name == "ide_lsp_references":
        return ctx.lsp_references(
            str(arguments.get("path") or ""),
            arguments.get("line"),
            arguments.get("column"),
            arguments.get("limit", 20),
        )
    if name == "ide_lsp_hover":
        return ctx.lsp_hover(
            str(arguments.get("path") or ""),
            arguments.get("line"),
            arguments.get("column"),
        )
    return f"Error: unknown tool {name!r}"


def _result(request_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _dispatch(ctx: IdeContext, message: dict[str, Any]) -> dict[str, Any] | None:
    method = message.get("method")
    request_id = message.get("id")
    if not isinstance(method, str):
        return None
    # Notifications (no id) never get a response.
    if request_id is None:
        return None
    params = message.get("params") or {}
    if not isinstance(params, dict):
        params = {}

    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "kali-ide-context", "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": [*_TOOLS, *_TASK_TOOLS]})
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name not in _TOOL_NAMES:
            return _error(request_id, -32602, f"Unknown tool: {name}")
        try:
            text = _call_tool(ctx, name, arguments)
        except Exception as exc:  # tools must never crash the server
            _log(f"tool {name} failed: {exc}")
            text = f"Error: {type(exc).__name__}: {exc}"
            return _result(
                request_id,
                {"content": [{"type": "text", "text": text}], "isError": True},
            )
        if len(text) > _MAX_OUTPUT_CHARS:
            from aura.core.output_truncate import truncate_chars

            text = truncate_chars(text, _MAX_OUTPUT_CHARS)
        return _result(
            request_id,
            {"content": [{"type": "text", "text": text}], "isError": False},
        )
    if method in {"resources/list", "resources/templates/list", "prompts/list"}:
        key = method.split("/")[0]
        return _result(request_id, {key: []})
    return _error(request_id, -32601, f"Method not found: {method}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="KALI IDE context MCP server")
    parser.add_argument("--root", default="", help="Workspace root (default: cwd)")
    parser.add_argument(
        "--overlay",
        default="",
        help="Path to the IDE unsaved-buffer snapshot JSON (optional)",
    )
    parser.add_argument(
        "--results",
        default="",
        help="Path to the check-results snapshot JSON in the app data dir (optional)",
    )
    args = parser.parse_args(argv)
    root = Path(args.root or os.environ.get("AURA_IDE_ROOT") or os.getcwd())
    overlay = args.overlay or os.environ.get("AURA_IDE_OVERLAY", "")
    results = args.results or os.environ.get("AURA_IDE_RESULTS", "")
    ctx = IdeContext(root, overlay_path=overlay, results_path=results)
    _log(f"serving context for {ctx.root}")
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            try:
                response = _dispatch(ctx, message)
            except Exception as exc:  # keep the server alive on any bug
                _log(f"dispatch failed: {exc}")
                response = _error(message.get("id"), -32603, f"Internal error: {exc}")
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
