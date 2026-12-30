"""Monaco Editor embedded through Qt WebEngine with a native fallback.

Only the local vendored Monaco bundle under ``ui/assets/monaco`` is loaded.
JavaScript talks to Python through a narrow QWebChannel object; it never gets
filesystem access. When Qt WebEngine is not available (for example the current
Windows ARM64 PySide6 wheels ship WebEngine metadata without the native
module), ``monaco_available()`` returns False and the existing QPlainTextEdit
editor is used unchanged.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aura.ui.qt import QColor, QObject, QRunnable, QThreadPool, QTimer, QVBoxLayout, QWidget, Signal
from aura.ui.widgets.monaco_bridge import MonacoBridge

ASSETS_DIR = Path(__file__).absolute().parent.parent / "assets" / "monaco"
INDEX_HTML = ASSETS_DIR / "index.html"

try:  # pragma: no cover - depends on the installed Qt wheel
    from PySide6.QtCore import QUrl  # type: ignore
    from PySide6.QtWebChannel import QWebChannel  # type: ignore
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings  # type: ignore
    from PySide6.QtWebEngineWidgets import QWebEngineView  # type: ignore

    HAVE_WEBENGINE = True
    _WEBENGINE_IMPORT_ERROR = ""
except Exception as exc:  # pragma: no cover - expected on some ARM64 wheels
    QWebEnginePage = object  # type: ignore[assignment,misc]
    QWebEngineSettings = None  # type: ignore[assignment]
    QWebEngineView = None  # type: ignore[assignment]
    QWebChannel = None  # type: ignore[assignment]
    QUrl = None  # type: ignore[assignment]
    HAVE_WEBENGINE = False
    _WEBENGINE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

MONACO_VERSION = "0.52.2"


def monaco_assets_available() -> bool:
    return INDEX_HTML.is_file() and (ASSETS_DIR / "vs" / "loader.js").is_file()


def monaco_available() -> bool:
    return HAVE_WEBENGINE and monaco_assets_available()


def monaco_status() -> str:
    if not HAVE_WEBENGINE:
        return f"Qt WebEngine unavailable ({_WEBENGINE_IMPORT_ERROR})"
    if not monaco_assets_available():
        return "Bundled Monaco assets missing"
    return f"Monaco {MONACO_VERSION}"


def _line_col_offset(text: str, line: int, column: int) -> int:
    """Convert a Monaco 1-based line/UTF-16 column into a Python string index."""
    if line < 1:
        return 0
    start = 0
    current = 1
    while current < line:
        newline = text.find("\n", start)
        if newline == -1:
            return len(text)
        start = newline + 1
        current += 1
    newline = text.find("\n", start)
    line_text = text[start:] if newline == -1 else text[start:newline]
    units = max(0, int(column) - 1)
    if units <= 0 or not line_text:
        return start
    encoded = line_text.encode("utf-16-le")
    prefix = encoded[: units * 2]
    if len(prefix) < len(encoded) and len(prefix) % 2:
        prefix = prefix[:-1]
    try:
        chars = len(prefix.decode("utf-16-le"))
    except UnicodeDecodeError:
        chars = len(prefix[:-2].decode("utf-16-le", "ignore"))
    return start + min(chars, len(line_text))


def apply_monaco_changes(text: str, changes: list[Any]) -> str:
    """Apply Monaco's incremental content changes to a cached document string."""
    for change in changes:
        if not isinstance(change, dict):
            continue
        try:
            start_line = int(change.get("startLine", 1))
            start_column = int(change.get("startColumn", 1))
            end_line = int(change.get("endLine", start_line))
            end_column = int(change.get("endColumn", start_column))
        except (TypeError, ValueError):
            continue
        start = _line_col_offset(text, start_line, start_column)
        end = _line_col_offset(text, end_line, end_column)
        if end < start:
            start, end = end, start
        inserted = change.get("text")
        inserted = inserted if isinstance(inserted, str) else ""
        text = text[:start] + inserted + text[end:]
    return text


class _LspSignals(QObject):
    done = Signal(str, object)


class _LspRequestWorker(QRunnable):
    """Runs one LSP request off the GUI thread and returns a JSON-safe dict."""

    def __init__(
        self,
        request_id: str,
        handler: Callable[[str, str, dict[str, Any]], dict[str, Any]],
        method: str,
        path: str,
        params: dict[str, Any],
    ) -> None:
        super().__init__()
        self._request_id = request_id
        self._handler = handler
        self._method = method
        self._path = path
        self._params = params
        self.signals = _LspSignals()

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            result = self._handler(self._method, self._path, self._params)
        except Exception as exc:
            result = {
                "ok": False,
                "unsupported": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
        if not isinstance(result, dict):
            result = {"ok": True, "result": result}
        try:
            self.signals.done.emit(self._request_id, result)
        except RuntimeError:
            pass


if HAVE_WEBENGINE:  # pragma: no cover - requires Qt WebEngine

    class _MonacoPage(QWebEnginePage):  # type: ignore[misc,valid-type]
        """Only allows the local Monaco document and its own resources."""

        navigation_blocked = Signal(str)

        def __init__(self, root_dir: Path, parent: QObject | None = None) -> None:
            super().__init__(parent)
            self._root = root_dir.resolve()

        def acceptNavigationRequest(self, url, nav_type, is_main_frame) -> bool:  # noqa: N802
            try:
                scheme = (url.scheme() or "").lower()
                if scheme in {"qrc", "data", "blob", "about"}:
                    return True
                if scheme == "file":
                    target = Path(url.toLocalFile()).resolve()
                    try:
                        target.relative_to(self._root)
                        return True
                    except ValueError:
                        self.navigation_blocked.emit(str(url.toString()))
                        return False
                self.navigation_blocked.emit(str(url.toString()))
                return False
            except Exception:
                return False


class MonacoEditorWidget(QWidget):
    """Qt WebEngine host for one Monaco document."""

    ready = Signal()
    text_changed = Signal(str)
    cursor_changed = Signal(int, int)
    selection_changed = Signal(dict)
    save_requested = Signal(str)
    save_as_requested = Signal()
    inline_edit_requested = Signal(str, str)  # instruction/action, selected code
    action_requested = Signal(str, str)
    apply_edits_requested = Signal(str, list)
    failed = Signal(str)

    def __init__(
        self,
        *,
        path: str = "",
        text: str = "",
        language: str = "plaintext",
        tokens: dict | None = None,
        lsp_handler: Callable[[str, str, dict[str, Any]], dict[str, Any]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("monacoEditor")
        self._path = path
        self._text = text
        self._language = language or "plaintext"
        self._tokens = tokens or {}
        self._lsp_handler = lsp_handler
        self._pending_load: dict[str, Any] | None = None
        self._pending_theme = True
        self._pending_options: dict[str, Any] = {}
        self._ready = False
        self._failed = False
        self._selection = {
            "startLine": 1,
            "startColumn": 1,
            "endLine": 1,
            "endColumn": 1,
            "text": "",
        }
        self._diagnostics: dict[str, list[dict]] = {}
        self._workers: list[_LspRequestWorker] = []
        self._view = None
        self._page = None
        self._bridge = MonacoBridge(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        if HAVE_WEBENGINE and monaco_assets_available() and QWebEngineView is not None:
            self._build_webengine(layout)
        else:
            self._emit_failed(monaco_status())

    # -- construction --------------------------------------------------
    def _build_webengine(self, layout: QVBoxLayout) -> None:  # pragma: no cover
        self._view = QWebEngineView(self)
        self._page = _MonacoPage(ASSETS_DIR, self._view)
        self._page.navigation_blocked.connect(
            lambda url: self.action_requested.emit("navigationBlocked", url)
        )
        self._view.setPage(self._page)
        try:
            settings = self._view.settings()
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.AllowRunningInsecureContent, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
            settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, False)
        except Exception:
            pass
        try:
            self._view.page().setBackgroundColor(QColor(str(self._tokens.get("editor_bg", "#121316"))))
        except Exception:
            pass
        self._view.setContextMenuPolicy(self._view.contextMenuPolicy())  # keep Monaco's DOM menu
        self._view.loadFinished.connect(self._on_load_finished)
        try:
            self._view.renderProcessTerminated.connect(self._on_render_crashed)
        except Exception:
            pass
        self._channel = QWebChannel(self._view)
        self._bridge.set_callbacks(
            on_ready=self._on_ready,
            on_text_changed=self._on_text_changed,
            on_cursor_changed=self._on_cursor_changed,
            on_content_action=self._on_content_action,
            on_lsp_request=self._on_lsp_request,
            on_apply_edits=self._on_apply_edits,
            on_editor_failed=self._emit_failed,
        )
        self._channel.registerObject("kaliBridge", self._bridge)
        self._view.page().setWebChannel(self._channel)
        self._init_timer = QTimer(self)
        self._init_timer.setSingleShot(True)
        self._init_timer.setInterval(12000)
        self._init_timer.timeout.connect(self._on_init_timeout)
        self._init_timer.start()
        layout.addWidget(self._view, 1)
        self._view.setUrl(QUrl.fromLocalFile(str(INDEX_HTML.resolve())))

    def _on_load_finished(self, ok: bool) -> None:  # pragma: no cover
        if not ok:
            self._emit_failed("Monaco page failed to load")

    def _on_render_crashed(self, *_args) -> None:  # pragma: no cover
        self._emit_failed("Monaco WebEngine process terminated")

    def _on_init_timeout(self) -> None:  # pragma: no cover
        if not self._ready:
            self._emit_failed("Monaco editor initialization timed out")

    def _emit_failed(self, message: str) -> None:
        if self._failed:
            return
        self._failed = True
        try:
            self._init_timer.stop()  # type: ignore[attr-defined]
        except Exception:
            pass
        self.failed.emit(str(message))

    # -- bridge callbacks ---------------------------------------------
    def _on_ready(self) -> None:  # pragma: no cover
        if self._ready:
            return
        self._ready = True
        try:
            self._init_timer.stop()  # type: ignore[attr-defined]
        except Exception:
            pass
        if self._pending_theme:
            self.set_theme(self._tokens)
        if self._pending_options:
            self.set_options(self._pending_options)
        if self._pending_load is not None:
            payload = self._pending_load
            self._pending_load = None
            self._push_load(**payload)
        else:
            self._push_load(path=self._path, text=self._text, language=self._language)
        for path, diags in self._diagnostics.items():
            self.set_diagnostics(path, diags)
        self.ready.emit()

    def _on_text_changed(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        path = str(data.get("path") or self._path)
        text = data.get("text")
        if isinstance(text, str):
            self._text = text
        else:
            changes = data.get("changes")
            if isinstance(changes, list) and changes:
                self._text = apply_monaco_changes(self._text, changes)
        if path:
            self._path = path
        self.text_changed.emit(self._text)

    def _on_cursor_changed(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        try:
            line = int(data.get("line", 1))
            column = int(data.get("column", 1))
        except (TypeError, ValueError):
            line, column = 1, 1
        selection = data.get("selection")
        if isinstance(selection, dict):
            self._selection = selection
            self.selection_changed.emit(selection)
        self.cursor_changed.emit(line, column)

    def _on_content_action(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        action = str(data.get("action") or "")
        text = data.get("text")
        if isinstance(text, str):
            self._text = text
        if data.get("path"):
            self._path = str(data["path"])
        if action == "save":
            self.save_requested.emit(self._text)
        elif action == "saveAs":
            self.save_as_requested.emit()
        elif action == "inlineEdit":
            self.inline_edit_requested.emit("inlineEdit", str(self._selection.get("text") or ""))
        elif action == "explain":
            self.inline_edit_requested.emit("explain", str(self._selection.get("text") or self._text))
        else:
            self.action_requested.emit(action, json.dumps(data))

    def _on_lsp_request(self, request_id: str, data: dict[str, Any]) -> None:
        method = str(data.get("method") or "")
        path = str(data.get("path") or self._path)
        params = data.get("params") if isinstance(data.get("params"), dict) else {}
        handler = self._lsp_handler
        if handler is None:
            self._bridge.respond_lsp(
                request_id,
                {"ok": False, "unsupported": True, "error": "No language server bridge"},
            )
            return
        worker = _LspRequestWorker(request_id, handler, method, path, params)
        worker.signals.done.connect(self._on_lsp_worker_done)
        worker.signals.done.connect(worker.signals.deleteLater)
        self._workers.append(worker)
        QThreadPool.globalInstance().start(worker)

    def _on_lsp_worker_done(self, request_id: str, result: object) -> None:
        payload = result if isinstance(result, dict) else {"ok": True, "result": result}
        self._bridge.respond_lsp(request_id, payload)

    def _on_apply_edits(self, data: dict[str, Any]) -> None:
        path = str(data.get("path") or "")
        edits = data.get("edits") if isinstance(data.get("edits"), list) else []
        self.apply_edits_requested.emit(path, edits)

    # -- python -> javascript -----------------------------------------
    def _js(self, code: str) -> None:
        if not self._ready or self._view is None:
            return
        try:
            self._view.page().runJavaScript(code)
        except Exception:
            pass

    def _js_call(self, fn: str, payload: Any | None = None) -> None:
        if payload is None:
            self._js(f"window.kaliEditor && window.kaliEditor.{fn} && window.kaliEditor.{fn}();")
            return
        encoded = json.dumps(payload, ensure_ascii=False)
        js_literal = json.dumps(encoded)
        self._js(
            f"if (window.kaliEditor && window.kaliEditor.{fn}) "
            f"{{ window.kaliEditor.{fn}(JSON.parse({js_literal})); }}"
        )

    def _push_load(self, *, path: str, text: str, language: str) -> None:
        self._js_call(
            "loadFile",
            {"path": path, "text": text, "language": language or "plaintext", "readOnly": False},
        )

    def load(self, path: str, text: str, language: str = "plaintext") -> None:
        self._path = path
        self._text = text
        self._language = language or "plaintext"
        if self._ready:
            self._push_load(path=path, text=text, language=self._language)
        else:
            self._pending_load = {"path": path, "text": text, "language": self._language}

    def set_text(self, text: str) -> None:
        self._text = text
        self._js_call("setValue", {"text": text})

    def text(self) -> str:
        return self._text

    def dirty(self) -> bool:
        return False

    def selection(self) -> dict[str, Any]:
        return dict(self._selection)

    def set_theme(self, tokens: dict) -> None:
        self._tokens = tokens or {}
        if not self._ready:
            self._pending_theme = True
            return
        self._pending_theme = False
        self._js_call("setTheme", self._tokens)

    def set_options(self, options: dict[str, Any]) -> None:
        if not self._ready:
            self._pending_options.update(options or {})
            return
        self._js_call("setOptions", options or {})

    def goto_line(self, line: int, column: int = 1) -> None:
        self._js_call("gotoLine", {"line": line, "column": column})

    def set_diagnostics(self, path: str, diagnostics: list[dict]) -> None:
        self._diagnostics[path or self._path] = list(diagnostics or [])
        self._js_call("setDiagnostics", {"path": path or self._path, "diagnostics": list(diagnostics or [])})

    def apply_edits(self, edits: list[dict]) -> None:
        self._js_call("applyEdits", {"edits": list(edits or [])})

    def preview_edits(self, edits: list[dict]) -> None:
        self._js_call("previewEdits", {"edits": list(edits or [])})

    def accept_preview(self) -> None:
        self._js_call("acceptPreview")

    def reject_preview(self) -> None:
        self._js_call("rejectPreview")

    def set_ghost_text(self, text: str) -> None:
        self._js_call("setGhostText", {"text": text})

    def clear_ghost_text(self) -> None:
        self._js_call("clearGhostText")

    def accept_ghost_text(self) -> str:
        ghost = ""
        self._js_call("acceptGhostText")
        return ghost

    def run_action(self, action: str) -> None:
        self._js_call("runAction", {"action": action})

    def focus(self) -> None:
        if self._view is not None:
            try:
                self._view.setFocus()
            except Exception:
                pass
        self._js_call("focus")

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._js_call("resize")

    def is_ready(self) -> bool:
        return self._ready

    def describe(self) -> str:
        return monaco_status()

    def shutdown(self) -> None:
        self._js_call("dispose")
        try:
            if self._page is not None:
                self._page.deleteLater()
            if self._view is not None:
                self._view.setPage(None)  # type: ignore[arg-type]
                self._view.deleteLater()
        except Exception:
            pass
        self._page = None
        self._view = None
        self._ready = False
        self._workers.clear()
