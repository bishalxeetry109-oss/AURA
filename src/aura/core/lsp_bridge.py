"""Thin bridge between Monaco WebSocket-free requests and the existing LSP stack.

The bridge performs no LSP lifecycle of its own: it only forwards Monaco
requests to the ``LSPClient`` owned by the editor or to a ``WorkspaceLSP``
supervisor. Missing servers and unsupported server capabilities return a
structured ``unsupported`` result so the UI degrades gracefully.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from aura.core.lsp_client import LSPClient, language_id_for_path, language_server_command

_SUPPORTED_METHODS = {
    "completion",
    "hover",
    "definition",
    "implementation",
    "references",
    "rename",
    "documentSymbol",
    "formatting",
    "codeAction",
}


def _position(params: dict[str, Any]) -> tuple[int, int]:
    position = params.get("position")
    if isinstance(position, dict):
        try:
            return int(position.get("line", 0)), int(position.get("character", 0))
        except (TypeError, ValueError):
            return 0, 0
    try:
        return int(params.get("line", 0)), int(params.get("character", 0))
    except (TypeError, ValueError):
        return 0, 0


def _ok(result: Any) -> dict[str, Any]:
    return {"ok": True, "result": result}


def _error(message: str, *, unsupported: bool = False) -> dict[str, Any]:
    return {"ok": False, "unsupported": unsupported, "error": message}


class LSPBridge:
    """Synchronous LSP request adapter; call from a worker thread."""

    def __init__(self, client: LSPClient | None = None) -> None:
        self.client = client

    @property
    def available(self) -> bool:
        return self.client is not None

    def supports(self, method: str) -> bool:
        return method in _SUPPORTED_METHODS and self.client is not None

    def request(self, method: str, path: str | Path, params: dict[str, Any] | None = None) -> dict[str, Any]:
        method = str(method or "")
        params = dict(params or {})
        if method not in _SUPPORTED_METHODS:
            return _error(f"Unsupported editor request: {method}", unsupported=True)
        client = self.client
        if client is None:
            lang = language_id_for_path(path)
            if lang is None or language_server_command(lang) is None:
                return _error("No language server is configured for this language", unsupported=True)
            return _error("Language server is not running for this document", unsupported=True)
        try:
            if method == "completion":
                line, character = _position(params)
                return _ok(client.completion(path, line, character))
            if method == "hover":
                line, character = _position(params)
                return _ok(client.hover(path, line, character))
            if method == "definition":
                line, character = _position(params)
                return _ok(client.definition(path, line, character))
            if method == "implementation":
                line, character = _position(params)
                return _ok(client.implementation(path, line, character))
            if method == "references":
                line, character = _position(params)
                return _ok(client.references(path, line, character))
            if method == "rename":
                line, character = _position(params)
                new_name = str(params.get("newName") or params.get("new_name") or "")
                if not new_name:
                    return _error("Rename requires a newName")
                return _ok(client.rename(path, line, character, new_name))
            if method == "documentSymbol":
                return _ok(client.document_symbols(path))
            if method == "formatting":
                return _ok(
                    client.formatting(
                        path,
                        tab_size=int(params.get("tabSize", params.get("tab_size", 4)) or 4),
                        insert_spaces=bool(params.get("insertSpaces", params.get("insert_spaces", True))),
                    )
                )
            if method == "codeAction":
                line, character = _position(params)
                diagnostics = params.get("diagnostics")
                if not isinstance(diagnostics, list):
                    diagnostics = []
                return _ok(client.code_actions(path, line, character, diagnostics=diagnostics))
        except NotImplementedError:
            return _error(f"Language server does not support {method}", unsupported=True)
        except Exception as exc:
            return _error(f"{type(exc).__name__}: {exc}", unsupported=False)
        return _error("Unsupported request", unsupported=True)

    def diagnostics(self, path: str | Path) -> list[dict]:
        client = self.client
        if client is None:
            return []
        try:
            return list(client.diagnostics_for(path))
        except Exception:
            return []
