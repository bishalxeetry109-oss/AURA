"""QWebChannel bridge between the local Monaco page and Python.

The JavaScript side only ever calls these narrow slots. Filesystem, LSP and
workspace access remain in Python; no Node/Electron APIs are exposed to the
page. The class is importable without Qt WebEngine so it can be unit-tested.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from aura.ui.qt import QObject, Signal, Slot


class MonacoBridge(QObject):
    lspResponse = Signal(str, str)
    diagnosticsUpdated = Signal(str, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._on_ready: Callable[[], None] | None = None
        self._on_text_changed: Callable[[dict[str, Any]], None] | None = None
        self._on_cursor_changed: Callable[[dict[str, Any]], None] | None = None
        self._on_content_action: Callable[[dict[str, Any]], None] | None = None
        self._on_lsp_request: Callable[[str, dict[str, Any]], None] | None = None
        self._on_apply_edits: Callable[[dict[str, Any]], None] | None = None
        self._on_editor_failed: Callable[[str], None] | None = None
        self.ready_count = 0
        self.last_error = ""

    def set_callbacks(
        self,
        *,
        on_ready: Callable[[], None] | None = None,
        on_text_changed: Callable[[dict[str, Any]], None] | None = None,
        on_cursor_changed: Callable[[dict[str, Any]], None] | None = None,
        on_content_action: Callable[[dict[str, Any]], None] | None = None,
        on_lsp_request: Callable[[str, dict[str, Any]], None] | None = None,
        on_apply_edits: Callable[[dict[str, Any]], None] | None = None,
        on_editor_failed: Callable[[str], None] | None = None,
    ) -> None:
        self._on_ready = on_ready
        self._on_text_changed = on_text_changed
        self._on_cursor_changed = on_cursor_changed
        self._on_content_action = on_content_action
        self._on_lsp_request = on_lsp_request
        self._on_apply_edits = on_apply_edits
        self._on_editor_failed = on_editor_failed

    @staticmethod
    def _parse(payload: str) -> dict[str, Any]:
        if isinstance(payload, dict):
            return payload
        try:
            data = json.loads(payload or "{}")
            return data if isinstance(data, dict) else {}
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def _invoke(callback: Callable[..., Any] | None, *args: Any) -> None:
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:
            pass

    @Slot()
    def ready(self) -> None:
        self.ready_count += 1
        self._invoke(self._on_ready)

    @Slot(str)
    def textChanged(self, payload: str) -> None:
        self._invoke(self._on_text_changed, self._parse(payload))

    @Slot(str)
    def cursorChanged(self, payload: str) -> None:
        self._invoke(self._on_cursor_changed, self._parse(payload))

    @Slot(str)
    def contentAction(self, payload: str) -> None:
        self._invoke(self._on_content_action, self._parse(payload))

    @Slot(str, str)
    def lspRequest(self, request_id: str, payload: str) -> None:
        self._invoke(self._on_lsp_request, str(request_id), self._parse(payload))

    @Slot(str)
    def applyEditsRequested(self, payload: str) -> None:
        self._invoke(self._on_apply_edits, self._parse(payload))

    @Slot(str)
    def editorFailed(self, payload: str) -> None:
        data = self._parse(payload)
        self.last_error = str(data.get("message") or "Editor failed")
        self._invoke(self._on_editor_failed, self.last_error)

    # -- Python -> JavaScript ------------------------------------------------
    def respond_lsp(self, request_id: str, result: dict[str, Any]) -> None:
        try:
            self.lspResponse.emit(str(request_id), json.dumps(result, ensure_ascii=False))
        except RuntimeError:
            pass

    def push_diagnostics(self, path: str, diagnostics: list[dict[str, Any]]) -> None:
        try:
            self.diagnosticsUpdated.emit(str(path), json.dumps(diagnostics, ensure_ascii=False))
        except RuntimeError:
            pass
