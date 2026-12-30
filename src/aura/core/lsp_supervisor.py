"""Workspace-level LSP supervisor: one language server per detected language.

Editor tabs already run a per-file LSP client, but agent edits often touch
files that were never opened — those get no diagnostics. This supervisor
starts a server per language present in the workspace (bounded), keeps the
document set in sync for files reported by the workspace file watcher, and
aggregates ``publishDiagnostics`` results for injection into agent prompts.

Everything is best-effort: missing servers, spawn failures and protocol
errors are swallowed so the IDE keeps working without any LSP installed.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

from aura.core.lsp_client import (
    LSPClient,
    _path_to_uri,
    _uri_to_path,
    language_id_for_path,
    language_server_command,
)
from aura.core.project_index import IGNORE_DIRS, _is_secret

MAX_SCAN_FILES = 2500
MAX_SERVERS = 3
MAX_SYNC_FILES = 20
MAX_DIAGNOSTICS = 200

_SEV_NAMES = {1: "error", 2: "warning", 3: "info", 4: "hint"}


def detect_languages(root: str | Path, *, max_files: int = MAX_SCAN_FILES) -> list[str]:
    """Languages with a known LSP server present in ``root``, by file count."""
    base = Path(root)
    if not base.is_dir():
        return []
    counts: dict[str, int] = {}
    scanned = 0
    for _dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d not in IGNORE_DIRS]
        for name in filenames:
            if scanned >= max_files:
                break
            if name.startswith(".") or _is_secret(name):
                continue
            lang = language_id_for_path(name)
            if lang is None or language_server_command(lang) is None:
                continue
            scanned += 1
            counts[lang] = counts.get(lang, 0) + 1
        if scanned >= max_files:
            break
    return [lang for lang, _ in sorted(counts.items(), key=lambda kv: -kv[1])]


def format_diagnostic_rows(rows: list[dict], *, max_chars: int = 4000) -> str:
    """Render aggregated diagnostic rows as compact prompt text."""
    lines = [
        f"{r['path']}:{r['line']}:{r['column']} "
        f"{_SEV_NAMES.get(r['severity'], 'info')}: {r['message']}"
        for r in rows[:MAX_DIAGNOSTICS]
    ]
    return "\n".join(lines)[:max_chars]


class WorkspaceLSP:
    """Manages one LSP server per language for a workspace root."""

    def __init__(self, root: str | Path) -> None:
        self.root = str(Path(root).absolute())
        self._clients: dict[str, LSPClient] = {}
        self._starting: set[str] = set()
        self._open_docs: dict[str, str] = {}  # uri -> language_id
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stopped = False

    # -- lifecycle -------------------------------------------------------
    def start(self, languages: list[str] | None = None) -> None:
        """Spawn servers on a daemon thread; returns immediately.

        ``languages=None`` defers workspace scanning to the worker thread so
        the caller never blocks on filesystem I/O.
        """
        if self._thread is not None and self._thread.is_alive():
            return
        self._stopped = False
        self._thread = threading.Thread(
            target=self._start_servers, args=(languages,), daemon=True, name="workspace-lsp"
        )
        self._thread.start()

    def _start_servers(self, languages: list[str] | None) -> None:
        if languages is None:
            languages = detect_languages(self.root)
        started = 0
        for lang in languages:
            if self._stopped or started >= MAX_SERVERS:
                return
            command = language_server_command(lang)
            if not command:
                continue
            started += 1
            try:
                client = LSPClient(command, cwd=self.root)
                client.start(timeout=8.0)
            except Exception:
                continue
            with self._lock:
                if self._stopped:
                    try:
                        client.shutdown(timeout=2.0)
                    except Exception:
                        pass
                    return
                self._clients[lang] = client

    def shutdown(self, timeout: float = 3.0) -> None:
        self._stopped = True
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
            self._open_docs.clear()
        for client in clients:
            try:
                client.shutdown(timeout=timeout)
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout + 1.0)
        self._thread = None

    @property
    def running(self) -> bool:
        with self._lock:
            return bool(self._clients)

    # -- document sync ----------------------------------------------------
    def sync_file(self, path: str | Path) -> None:
        """didOpen/didChange a file on its language's server (best-effort)."""
        target = Path(path)
        if not target.is_absolute():
            target = Path(self.root) / target
        lang = language_id_for_path(target.name)
        command = language_server_command(lang) if lang else None
        if lang is None or command is None:
            return
        client = self._client_for(lang)
        if client is None:
            self._ensure_client(lang, command)
            return
        uri = _path_to_uri(target)
        try:
            if not target.is_file():
                if uri in self._open_docs:
                    client.close_document(target)
                    self._open_docs.pop(uri, None)
                return
            text = target.read_text(encoding="utf-8", errors="replace")
            if len(text) > 1_000_000:
                return
            if uri in self._open_docs:
                client.change_document(target, text)
            else:
                client.open_document(target, lang, text)
                self._open_docs[uri] = lang
        except Exception:
            pass

    def _client_for(self, lang: str) -> LSPClient | None:
        with self._lock:
            return self._clients.get(lang)

    # -- editor bridge -----------------------------------------------------
    def client_for_path(self, path: str | Path) -> LSPClient | None:
        lang = language_id_for_path(path)
        if lang is None:
            return None
        return self._client_for(lang)

    def request(self, method: str, path: str | Path, params: dict | None = None) -> dict:
        """Forward a Monaco request to the workspace language server."""
        from aura.core.lsp_bridge import LSPBridge

        client = self.client_for_path(path)
        if client is None:
            lang = language_id_for_path(path)
            command = language_server_command(lang) if lang else None
            if lang is None or command is None:
                return {
                    "ok": False,
                    "unsupported": True,
                    "error": "No language server is configured for this language",
                }
            self._ensure_client(lang, command)
            return {
                "ok": False,
                "unsupported": True,
                "error": "Language server is starting; retry in a moment",
            }
        return LSPBridge(client).request(method, path, params or {})

    def diagnostics_for(self, path: str | Path) -> list[dict]:
        """Raw LSP diagnostics for one file from the workspace server."""
        client = self.client_for_path(path)
        if client is None:
            return []
        try:
            return list(client.diagnostics_for(path))
        except Exception:
            return []

    def _ensure_client(self, lang: str, command: list[str]) -> None:
        """Start a server lazily for a language seen via file sync."""
        with self._lock:
            if lang in self._clients or lang in self._starting:
                return
            self._starting.add(lang)

        def _run() -> None:
            try:
                client = LSPClient(command, cwd=self.root)
                client.start(timeout=8.0)
                with self._lock:
                    if not self._stopped:
                        self._clients[lang] = client
                    else:
                        try:
                            client.shutdown(timeout=2.0)
                        except Exception:
                            pass
            except Exception:
                pass
            finally:
                with self._lock:
                    self._starting.discard(lang)

        threading.Thread(target=_run, daemon=True, name=f"lsp-{lang}").start()

    # -- diagnostics -------------------------------------------------------
    def diagnostics(self, *, limit: int = MAX_DIAGNOSTICS) -> list[dict]:
        """Aggregate publishDiagnostics across all running servers."""
        rows: list[dict] = []
        with self._lock:
            clients = list(self._clients.items())
        for _lang, client in clients:
            try:
                snapshot = client.all_diagnostics()
            except Exception:
                continue
            for uri, diags in snapshot.items():
                path = _uri_to_path(uri)
                for diag in diags[:100]:
                    start = diag.get("range", {}).get("start", {})
                    try:
                        line = int(start.get("line", 0)) + 1
                        column = int(start.get("character", 0)) + 1
                    except (TypeError, ValueError):
                        continue
                    try:
                        severity = int(diag.get("severity", 1) or 1)
                    except (TypeError, ValueError):
                        severity = 1
                    rows.append(
                        {
                            "path": path,
                            "line": line,
                            "column": column,
                            "severity": severity,
                            "message": str(diag.get("message", ""))[:300],
                            "source": str(diag.get("source", "") or "lsp"),
                        }
                    )
        rows.sort(key=lambda r: (r["severity"] != 1, r["path"], r["line"]))
        return rows[:limit]

    def diagnostics_text(self, *, limit: int = 40, max_chars: int = 4000) -> str:
        return format_diagnostic_rows(self.diagnostics(limit=limit), max_chars=max_chars)
