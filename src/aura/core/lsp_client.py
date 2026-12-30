"""Minimal JSON-RPC LSP client over stdio.

Starts a language server process, speaks the Language Server Protocol
(3.x) over stdin/stdout with Content-Length framed messages, and exposes
``textDocument/definition``, ``textDocument/hover`` and
``textDocument/references`` requests plus document sync notifications.

No third-party dependencies: stdlib ``json`` / ``subprocess`` / ``threading``
only. All blocking I/O happens on a background reader thread; results are
delivered to callers through :class:`concurrent.futures.Future` objects so
callers (Qt UI) can poll or wait without blocking the GUI thread.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path


def _path_to_uri(path: str | Path) -> str:
    p = Path(path).resolve()
    if os.name == "nt":
        # Windows: file:///C:/Users/... (drive letter after //)
        return f"file:///{p.as_posix()}"
    return f"file://{p.as_posix()}"

def _uri_to_path(uri: str) -> str:
    if not uri.startswith("file://"):
        return uri
    rest = uri[len("file://"):]
    if os.name == "nt" and len(rest) >= 3 and rest[0] == "/" and rest[2] == ":":
        # file:///C:/path -> C:/path
        return rest[1] + ":" + rest[3:]
    return rest

class LSPClient:
    """A single language-server session over stdio.

    Call :meth:`start` to launch the server and complete initialization, then
    :meth:`open_document` / :meth:`change_document` / :meth:`close_document`
    to keep the server's document state in sync, and
    :meth:`definition` / :meth:`hover` / :meth:`references` for queries.
    """

    def __init__(
        self,
        command: list[str],
        cwd: str | Path | None = None,
        *,
        initialize_params: dict | None = None,
    ) -> None:
        self.command = list(command)
        self.cwd = str(cwd) if cwd else os.getcwd()
        self._init_params = initialize_params or {}
        self._proc: subprocess.Popen[str] | None = None
        self._reader: threading.Thread | None = None
        self._writer_lock = threading.Lock()
        self._seq = 0
        self._pending: dict[int, Future] = {}
        self._handlers: dict[str, list[Callable[[dict], None]]] = {}
        self._diagnostics: dict[str, list[dict]] = {}
        self._initialized = False
        self._server_capabilities: dict = {}
        self._root_uri = _path_to_uri(self.cwd)
        self._open_docs: dict[str, int] = {}  # uri -> version

    # -- lifecycle -------------------------------------------------------

    def start(self, timeout: float = 10.0) -> None:
        """Launch the server process, initialize, and start the reader thread."""
        if self._proc is not None:
            return
        self._proc = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=self.cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert self._proc.stdin is not None and self._proc.stdout is not None
        self._reader = threading.Thread(target=self._read_loop, daemon=True, name="lsp-reader")
        self._reader.start()

        params = {
            "processId": os.getpid(),
            "rootUri": self._root_uri,
            "rootPath": self.cwd,
            "capabilities": {
                "textDocument": {
                    "synchronization": {
                        "dynamicRegistration": False,
                        "didSave": True,
                        "willSave": True,
                        "willSaveWaitUntil": False,
                    },
                    "completion": {
                        "dynamicRegistration": False,
                        "completionItem": {
                            "snippetSupport": True,
                            "documentationFormat": ["markdown", "plaintext"],
                        },
                    },
                    "hover": {
                        "dynamicRegistration": False,
                        "contentFormat": ["markdown", "plaintext"],
                    },
                    "definition": {"dynamicRegistration": False},
                    "references": {"dynamicRegistration": False},
                    "rename": {
                        "dynamicRegistration": False,
                        "prepareSupport": True,
                    },
                    "documentSymbol": {
                        "dynamicRegistration": False,
                        "hierarchicalDocumentSymbolSupport": True,
                    },
                    "formatting": {"dynamicRegistration": False},
                    "codeAction": {
                        "dynamicRegistration": False,
                        "codeActionLiteralSupport": {
                            "codeActionKind": {
                                "valueSet": [
                                    "quickfix",
                                    "refactor",
                                    "refactor.extract",
                                    "refactor.inline",
                                    "source",
                                ]
                            }
                        },
                    },
                    "publishDiagnostics": {"relatedInformation": True},
                },
                "workspace": {
                    "symbol": {"dynamicRegistration": False},
                    "applyEdit": True,
                },
            },
            "initializationOptions": {},
        }
        params.update(self._init_params)
        resp = self._send_request("initialize", params, timeout=timeout)
        self._initialized = True
        self._server_capabilities = (resp or {}).get("capabilities", {})
        self._send_notification("initialized", {})

    def shutdown(self, timeout: float = 5.0) -> None:
        """Shut down the server and close the process."""
        if self._proc is None:
            return
        if self._initialized:
            try:
                self._send_request("shutdown", {}, timeout=timeout)
            except Exception:
                pass
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
        except Exception:
            pass
        try:
            self._proc.wait(timeout=timeout)
        except Exception:
            self._proc.kill()
        self._proc = None
        self._reader = None
        self._initialized = False

    def is_running(self) -> bool:  # noqa: D401 (simple accessor)
        return self._proc is not None and self._proc.poll() is None

    # -- document sync ---------------------------------------------------

    def open_document(self, path: str | Path, language_id: str, text: str) -> None:
        uri = _path_to_uri(path)
        self._open_docs[uri] = 1
        params = {
            "textDocument": {
                "uri": uri,
                "languageId": language_id,
                "version": 1,
                "text": text,
            }
        }
        self._send_notification("textDocument/didOpen", params)

    def change_document(self, path: str | Path, text: str) -> None:
        uri = _path_to_uri(path)
        version = self._open_docs.get(uri, 0) + 1
        self._open_docs[uri] = version
        params = {
            "textDocument": {"uri": uri, "version": version},
            "contentChanges": [{"text": text}],
        }
        self._send_notification("textDocument/didChange", params)

    def close_document(self, path: str | Path) -> None:
        uri = _path_to_uri(path)
        self._open_docs.pop(uri, None)
        self._diagnostics.pop(uri, None)
        params = {"textDocument": {"uri": uri}}
        self._send_notification("textDocument/didClose", params)

    # -- notifications ----------------------------------------------------

    def on_notification(self, method: str, handler: Callable[[dict], None]) -> None:
        """Register a handler for a server->client notification method."""
        self._handlers.setdefault(method, []).append(handler)

    def diagnostics_for(self, path: str | Path) -> list[dict]:
        """Latest ``publishDiagnostics`` entries for ``path`` (may be empty)."""
        return list(self._diagnostics.get(_path_to_uri(path), ()))

    def all_diagnostics(self) -> dict[str, list[dict]]:
        """Snapshot of diagnostics for every URI the server has reported."""
        return {uri: list(diags) for uri, diags in self._diagnostics.items()}

    # -- requests --------------------------------------------------------

    def definition(
        self, path: str | Path, line: int, column: int, timeout: float = 10.0
    ) -> list[dict]:
        uri = _path_to_uri(path)
        params = {"textDocument": {"uri": uri}, "position": {"line": line, "character": column}}
        return self._send_request("textDocument/definition", params, timeout=timeout) or []

    def implementation(
        self, path: str | Path, line: int, column: int, timeout: float = 10.0
    ) -> list[dict]:
        uri = _path_to_uri(path)
        params = {"textDocument": {"uri": uri}, "position": {"line": line, "character": column}}
        return self._send_request("textDocument/implementation", params, timeout=timeout) or []

    def hover(
        self, path: str | Path, line: int, column: int, timeout: float = 10.0
    ) -> dict | None:
        uri = _path_to_uri(path)
        params = {"textDocument": {"uri": uri}, "position": {"line": line, "character": column}}
        return self._send_request("textDocument/hover", params, timeout=timeout)

    def references(
        self, path: str | Path, line: int, column: int, timeout: float = 10.0
    ) -> list[dict]:
        uri = _path_to_uri(path)
        params = {
            "textDocument": {"uri": uri},
            "position": {"line": line, "character": column},
            "context": {"includeDeclaration": False},
        }
        return self._send_request("textDocument/references", params, timeout=timeout) or []

    def completion(
        self, path: str | Path, line: int, column: int, timeout: float = 10.0
    ) -> dict | list | None:
        uri = _path_to_uri(path)
        params = {"textDocument": {"uri": uri}, "position": {"line": line, "character": column}}
        return self._send_request("textDocument/completion", params, timeout=timeout)

    def document_symbols(self, path: str | Path, timeout: float = 10.0) -> list[dict]:
        uri = _path_to_uri(path)
        params = {"textDocument": {"uri": uri}}
        return self._send_request("textDocument/documentSymbol", params, timeout=timeout) or []

    def formatting(
        self,
        path: str | Path,
        *,
        tab_size: int = 4,
        insert_spaces: bool = True,
        timeout: float = 10.0,
    ) -> list[dict]:
        uri = _path_to_uri(path)
        params = {
            "textDocument": {"uri": uri},
            "options": {"tabSize": tab_size, "insertSpaces": insert_spaces},
        }
        return self._send_request("textDocument/formatting", params, timeout=timeout) or []

    def rename(
        self,
        path: str | Path,
        line: int,
        column: int,
        new_name: str,
        timeout: float = 10.0,
    ) -> dict | None:
        uri = _path_to_uri(path)
        params = {
            "textDocument": {"uri": uri},
            "position": {"line": line, "character": column},
            "newName": new_name,
        }
        return self._send_request("textDocument/rename", params, timeout=timeout)

    def code_actions(
        self,
        path: str | Path,
        line: int,
        column: int,
        *,
        diagnostics: list[dict] | None = None,
        timeout: float = 10.0,
    ) -> list[dict]:
        uri = _path_to_uri(path)
        end_col = column + 1
        params = {
            "textDocument": {"uri": uri},
            "range": {
                "start": {"line": max(0, line), "character": max(0, column)},
                "end": {"line": max(0, line), "character": max(0, end_col)},
            },
            "context": {"diagnostics": list(diagnostics or [])},
        }
        return self._send_request("textDocument/codeAction", params, timeout=timeout) or []

    def did_save(self, path: str | Path, text: str | None = None) -> None:
        uri = _path_to_uri(path)
        params: dict = {"textDocument": {"uri": uri}}
        if text is not None:
            params["text"] = text
        self._send_notification("textDocument/didSave", params)

    def supports(self, capability: str) -> bool:
        """True when the server advertised a top-level or textDocument capability."""
        caps = self._server_capabilities or {}
        td = caps.get("textDocument") if isinstance(caps, dict) else None
        if isinstance(td, dict) and capability in td:
            return True
        return isinstance(caps, dict) and capability in caps

    # -- internal --------------------------------------------------------

    def _next_id(self) -> int:
        with self._writer_lock:
            self._seq += 1
            return self._seq

    def _send_request(self, method: str, params: dict, timeout: float = 10.0):
        req_id = self._next_id()
        future: Future = Future()
        self._pending[req_id] = future
        self._write({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        try:
            return future.result(timeout=timeout)
        except Exception:
            self._pending.pop(req_id, None)
            raise

    def _send_notification(self, method: str, params: dict) -> None:
        self._write({"jsonrpc": "2.0", "method": method, "params": params})

    def _write(self, message: dict) -> None:
        if self._proc is None or self._proc.stdin is None:
            return
        payload = json.dumps(message, ensure_ascii=False)
        header = f"Content-Length: {len(payload.encode('utf-8'))}\r\n\r\n"
        with self._writer_lock:
            self._proc.stdin.write(header + payload)
            self._proc.stdin.flush()

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        stream = self._proc.stdout
        while True:
            try:
                headers = {}
                while True:
                    line = stream.readline()
                    if not line:
                        return  # EOF
                    line = line.strip()
                    if not line:
                        break
                    if ":" in line:
                        key, _, value = line.partition(":")
                        headers[key.strip().lower()] = value.strip()
            except (OSError, ValueError):
                return
            try:
                length = int(headers.get("content-length", "0"))
            except (TypeError, ValueError):
                continue
            if length <= 0:
                continue
            try:
                body = stream.read(length)
            except OSError:
                return
            if len(body) < length:
                return
            try:
                message = json.loads(body)
            except json.JSONDecodeError:
                continue
            self._dispatch(message)

    def _dispatch(self, message: dict) -> None:
        if "id" in message and message["id"] in self._pending:
            future = self._pending.pop(message["id"])
            if "error" in message:
                future.set_exception(RuntimeError(str(message["error"])))
            else:
                future.set_result(message.get("result"))
            return
        method = message.get("method", "")
        if method == "textDocument/publishDiagnostics":
            params = message.get("params", {})
            uri = str(params.get("uri", ""))
            diags = params.get("diagnostics") or []
            if uri:
                self._diagnostics[uri] = list(diags)[:200]
        if method:
            for handler in list(self._handlers.get(method, [])):
                try:
                    handler(message.get("params", {}))
                except Exception:
                    pass

# -- convenience: language server command selection -----------------------

_LS_COMMANDS: dict[str, list[str]] = {
    "python": ["pylsp"],
    "typescript": ["typescript-language-server", "--stdio"],
    "javascript": ["typescript-language-server", "--stdio"],
    "go": ["gopls"],
    "rust": ["rust-analyzer"],
}

_LS_INSTALL_HINTS: dict[str, str] = {
    "python": "pip install python-lsp-server",
    "typescript": "npm install -g typescript typescript-language-server",
    "javascript": "npm install -g typescript typescript-language-server",
    "go": "go install golang.org/x/tools/gopls@latest",
    "rust": "rustup component add rust-analyzer",
}

_SUFFIX_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
}

def language_id_for_path(path: str | Path) -> str | None:
    """Map a file suffix to an LSP language id (None when unsupported)."""
    return _SUFFIX_TO_LANGUAGE.get(Path(path).suffix.lower())

def language_server_command(language_id: str) -> list[str] | None:
    """Return a default command for a language id, or None if unknown."""
    return _LS_COMMANDS.get(language_id)

def language_server_install_hint(language_id: str) -> str:
    """Return the install command for a language's default server, or ''."""
    return _LS_INSTALL_HINTS.get(language_id, "")
