"""Code editor: QPlainTextEdit with line numbers, Pygments highlighting, and find/replace."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aura.core.editor_ai_api import (
    normalize_edits,
    surrounding_context,
    unified_diff_for_edits,
)
from aura.core.inline_completion import (
    DEFAULT_COMPLETION_BASE_URL,
    DEFAULT_COMPLETION_MODEL,
    CompletionRequest,
    InlineCompletionController,
    make_ollama_fim_poster,
)
from aura.core.lsp_bridge import LSPBridge
from aura.core.lsp_client import (
    LSPClient,
    _uri_to_path,
    language_id_for_path,
    language_server_command,
)
from aura.ui.qt import (
    QAction,
    QApplication,
    QColor,
    QCursor,
    QDesktopServices,
    QEvent,
    QFont,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLinearGradient,
    QLineEdit,
    QMenu,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPlainTextEdit,
    QPoint,
    QPushButton,
    QRectF,
    QRegularExpression,
    QSize,
    Qt,
    QTextCursor,
    QTextDocument,
    QThread,
    QTimer,
    QToolButton,
    QToolTip,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.theme.tokens import muted_color
from aura.ui.widgets.diff_view import UnifiedDiffHighlighter
from aura.ui.widgets.file_icons import file_icon, ui_icon
from aura.ui.widgets.monaco_editor import MonacoEditorWidget, monaco_available, monaco_status

try:
    from PySide6.QtGui import QKeySequence, QShortcut  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtGui import QKeySequence, QShortcut  # type: ignore
    except Exception:
        QShortcut = None  # type: ignore
        QKeySequence = None  # type: ignore
from aura.ui.widgets.highlighter import HAVE_PYGMENTS, PygmentsHighlighter

MAX_HIGHLIGHT_BYTES = 2_000_000


class _InlinePromptBar(QWidget):
    """Cursor-style inline edit prompt, floating over the editor surface."""

    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlinePromptBar")
        self.setFixedHeight(36)
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 10, 4)
        row.setSpacing(8)
        key = QLabel("Ctrl+K")
        key.setObjectName("inlinePromptKey")
        row.addWidget(key)
        self.input = QLineEdit()
        self.input.setObjectName("inlinePromptInput")
        self.input.setPlaceholderText("Edit selection with AI\u2026  (Enter to run, Esc to cancel)")
        self.input.returnPressed.connect(self._submit)
        row.addWidget(self.input, 1)
        self.hide()

    def _submit(self) -> None:
        text = self.input.text().strip()
        if text:
            self.submitted.emit(text)
            self.input.clear()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            return
        super().keyPressEvent(event)


class _InlineDiffPreview(QWidget):
    """In-place unified diff of the AI edit, with Accept / Reject."""

    accepted = Signal()
    rejected = Signal()

    def __init__(self, tokens: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("inlineDiffPreview")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(6)
        title = QLabel("AI edit")
        title.setObjectName("inlineDiffTitle")
        top.addWidget(title)
        top.addStretch(1)
        reject_btn = QPushButton("Reject")
        reject_btn.setObjectName("inlineRejectButton")
        reject_btn.clicked.connect(self.rejected.emit)
        top.addWidget(reject_btn)
        accept_btn = QPushButton("Accept")
        accept_btn.setObjectName("inlineAcceptButton")
        accept_btn.clicked.connect(self.accepted.emit)
        top.addWidget(accept_btn)
        lay.addLayout(top)
        self.diff_view = QPlainTextEdit()
        self.diff_view.setObjectName("inlineDiffView")
        self.diff_view.setReadOnly(True)
        self.diff_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.diff_view.setFixedHeight(190)
        mono = QFont("JetBrains Mono", 9)
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.diff_view.setFont(mono)
        self._highlighter = UnifiedDiffHighlighter(self.diff_view.document(), tokens)
        lay.addWidget(self.diff_view)
        self.hide()

    def set_diff(self, diff_text: str) -> None:
        self.diff_view.setPlainText(diff_text)
        self._highlighter.rehighlight()

    def set_tokens(self, tokens: dict) -> None:
        self._highlighter.set_tokens(tokens)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.rejected.emit()
            return
        super().keyPressEvent(event)


PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}

# File extension -> language id for LSP document sync.
def _language_id(path: str | Path) -> str | None:
    return language_id_for_path(path)


def _preserve_case(matched: str, replacement: str) -> str:
    """Mirror the matched text's letter case onto the replacement string."""
    if not matched or not replacement:
        return replacement
    if matched.isupper():
        return replacement.upper()
    if matched.islower():
        return replacement.lower()
    if matched[0].isupper() and (len(matched) < 2 or matched[1:].islower()):
        return replacement[:1].upper() + replacement[1:].lower()
    if matched[0].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def _monaco_language(path: str | Path) -> str:
    """Map a file to the Monaco language id used by the local bundle."""
    suffix = Path(path or "").suffix.lower()
    mapping = {
        ".py": "python",
        ".pyw": "python",
        ".pyi": "python",
        ".js": "javascript",
        ".mjs": "javascript",
        ".cjs": "javascript",
        ".jsx": "javascript",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".json": "json",
        ".jsonc": "json",
        ".md": "markdown",
        ".markdown": "markdown",
        ".html": "html",
        ".htm": "html",
        ".css": "css",
        ".scss": "scss",
        ".less": "less",
        ".xml": "xml",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".toml": "ini",
        ".ini": "ini",
        ".cfg": "ini",
        ".sh": "shell",
        ".bash": "shell",
        ".zsh": "shell",
        ".ps1": "powershell",
        ".bat": "bat",
        ".cmd": "bat",
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cc": "cpp",
        ".cxx": "cpp",
        ".hpp": "cpp",
        ".cs": "csharp",
        ".java": "java",
        ".go": "go",
        ".rs": "rust",
        ".rb": "ruby",
        ".php": "php",
        ".sql": "sql",
        ".dockerfile": "dockerfile",
        ".lua": "lua",
        ".swift": "swift",
        ".kt": "kotlin",
        ".r": "r",
        ".dart": "dart",
    }
    if Path(path or "").name.lower() == "dockerfile":
        return "dockerfile"
    return mapping.get(suffix, "plaintext")


class CodeMinimap(QWidget):
    """VS Code-style minimap: a density map that always fits the dock height.

    The document is bucketed into one screen row per pixel (or 3 px rows for a
    short document), drawing each row's content width in a muted tone. A
    translucent viewport rectangle tracks the editor scroll position, and the
    widget supports click-to-jump, drag-to-scroll and wheel scrolling.
    """

    def __init__(self, editor: QPlainTextEdit, tokens: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("codeMinimap")
        self._editor = editor
        self._tokens = tokens
        self._pixmap: QPixmap | None = None
        self._cache_key: tuple | None = None
        self._markers: list[tuple[int, int]] = []
        self._hover = False
        self._dragging = False
        self._drag_start_y = 0.0
        self._drag_start_value = 0.0
        self.setFixedWidth(84)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        sb = editor.verticalScrollBar()
        sb.valueChanged.connect(lambda _v: self.update())
        editor.textChanged.connect(self._invalidate)
        self._invalidate()

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self._invalidate()

    def set_markers(self, markers) -> None:
        """Problem markers as (line, severity) pairs, 1 = error … 4 = hint."""
        self._markers = []
        for marker in markers or []:
            try:
                line, severity = marker
                self._markers.append((int(line), int(severity)))
            except (TypeError, ValueError):
                continue
        self.update()

    def _invalidate(self) -> None:
        self._cache_key = None
        self.update()

    def _render(self, height: int) -> QPixmap:
        doc = self._editor.document()
        lines = max(doc.blockCount(), 1)
        w = max(self.width() - 8, 10)
        # Short documents keep a readable 3 px rhythm; long documents are
        # bucketed into one row per pixel so the whole file always fits.
        if lines <= height // 3:
            row_h, bucket, rows = 3, 1.0, lines
        else:
            rows = max(height, 1)
            row_h = 1
            bucket = lines / rows
        pm = QPixmap(w, max(rows * row_h, 1))
        pm.fill(QColor(str(self._tokens.get("editor_bg", "#121316"))))
        painter = QPainter(pm)
        base = QColor(str(self._tokens.get("text_muted", "#989aa3")))
        base.setAlpha(96)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(base)
        char_w = max(w / 100.0, 0.5)
        for row in range(rows):
            if bucket <= 1.0:
                text = doc.findBlockByNumber(row).text().rstrip()
                if not text:
                    continue
                indent = len(text) - len(text.lstrip())
                left = min(indent * char_w, w - 2)
                width = max(min((len(text) - indent) * char_w, w - left), 1.5)
                painter.drawRect(QRectF(left, row * row_h + 1, width, max(row_h - 1, 1)))
            else:
                start = int(row * bucket)
                end = min(int((row + 1) * bucket) + 1, lines)
                left_sum = 0
                width_sum = 0
                count = 0
                for line_no in range(start, end):
                    text = doc.findBlockByNumber(line_no).text().rstrip()
                    if text:
                        indent = len(text) - len(text.lstrip())
                        left_sum += indent
                        width_sum += max(len(text) - indent, 1)
                        count += 1
                if count:
                    left = min((left_sum / count) * char_w, w - 2)
                    width = max(min((width_sum / count) * char_w, w - left), 1.5)
                    painter.drawRect(QRectF(left, row, width, 1))
        painter.end()
        return pm

    def _viewport_rect(self) -> QRectF:
        sb = self._editor.verticalScrollBar()
        h = max(self.height(), 1)
        if sb.maximum() <= 0:
            return QRectF(2, 0, max(self.width() - 4, 1), h)
        total = sb.maximum() + sb.pageStep()
        top = sb.value() / total * h
        vp_h = max(sb.pageStep() / total * h, 6.0)
        top = min(top, max(h - vp_h, 0.0))
        return QRectF(2, top, max(self.width() - 4, 1), vp_h)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(str(self._tokens.get("editor_bg", "#121316"))))
        edge = QColor(str(self._tokens.get("border", "#26272d")))
        edge.setAlpha(110)
        painter.setPen(QPen(edge, 1.0))
        painter.drawLine(0, 0, 0, self.height())
        painter.setPen(Qt.PenStyle.NoPen)
        key = (self._editor.document().revision(), self.width(), self.height())
        if self._cache_key != key or self._pixmap is None or self._pixmap.isNull():
            try:
                self._pixmap = self._render(max(self.height(), 1))
                self._cache_key = key
            except Exception:
                self._pixmap = None
        if self._pixmap is not None:
            painter.drawPixmap(4, 0, self._pixmap)
        self._paint_markers(painter)
        vp = self._viewport_rect()
        active = self._hover or self._dragging
        overlay = QColor(str(self._tokens.get("accent", "#6c94f5")))
        overlay.setAlpha(46 if active else 30)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        thumb = QPainterPath()
        thumb.addRoundedRect(vp, 3.0, 3.0)
        painter.fillPath(thumb, overlay)
        border = QColor(str(self._tokens.get("accent" if active else "border_strong", "#363a41")))
        border.setAlpha(150 if active else 130)
        painter.setPen(QPen(border, 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(thumb)
        painter.end()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def _paint_markers(self, painter: QPainter) -> None:
        if not self._markers:
            return
        lines = max(self._editor.document().blockCount(), 1)
        h = max(self.height(), 1)
        palette = {1: "error", 2: "warning", 3: "accent", 4: "text_muted"}
        painter.setPen(Qt.PenStyle.NoPen)
        for line, severity in self._markers:
            y = min(max((line - 1) / max(lines - 1, 1), 0.0), 1.0) * (h - 3)
            color = QColor(str(self._tokens.get(palette.get(severity, "text_muted"), "#6c94f5")))
            painter.setBrush(color)
            painter.drawRect(QRectF(self.width() - 4, y, 3, 3))

    def _jump_to(self, y: float) -> None:
        sb = self._editor.verticalScrollBar()
        h = max(self.height(), 1)
        frac = max(min((y - self._viewport_rect().height() / 2) / h, 1.0), 0.0)
        sb.setValue(int(frac * sb.maximum()))

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        y = event.position().y() if hasattr(event, "position") else float(event.pos().y())
        self._jump_to(y)
        self._dragging = True
        self._drag_start_y = y
        self._drag_start_value = float(self._editor.verticalScrollBar().value())
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._dragging:
            return
        y = event.position().y() if hasattr(event, "position") else float(event.pos().y())
        h = max(self.height(), 1)
        sb = self._editor.verticalScrollBar()
        delta = (y - self._drag_start_y) / h * sb.maximum()
        sb.setValue(int(max(min(self._drag_start_value + delta, sb.maximum()), 0)))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._dragging = False
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        sb = self._editor.verticalScrollBar()
        steps = event.angleDelta().y() // 120
        sb.setValue(sb.value() - steps * 40)
        event.accept()


class _HoverWorker(QThread):
    """Runs one LSP textDocument/hover request off the GUI thread."""

    done = Signal(str)

    def __init__(self, client, path: str, line: int, column: int, parent=None) -> None:
        super().__init__(parent)
        self._client = client
        self._path = path
        self._line = line
        self._column = column

    def run(self) -> None:  # noqa: N802
        text = ""
        try:
            result = self._client.hover(self._path, self._line, self._column, timeout=3.0)
            if isinstance(result, str):
                text = result
            elif isinstance(result, dict):
                contents = result.get("contents")
                if isinstance(contents, str):
                    text = contents
                elif isinstance(contents, dict):
                    text = str(contents.get("value") or "")
                elif isinstance(contents, list):
                    parts = []
                    for item in contents:
                        if isinstance(item, str):
                            parts.append(item)
                        elif isinstance(item, dict):
                            parts.append(str(item.get("value") or ""))
                    text = "\n".join(part for part in parts if part)
        except Exception:
            text = ""
        self.done.emit(text.strip())


class _CompletionWorker(QThread):
    """Runs one FIM request off the GUI thread (poster failures yield '')."""

    finished_with_result = Signal(int, str)  # request id, raw completion

    def __init__(
        self,
        controller: InlineCompletionController,
        request: CompletionRequest,
        parent: QWidget | None = None,
        *,
        coordinator: Any | None = None,
        lease: Any | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._request = request
        self._coordinator = coordinator
        self._lease = lease

    def run(self) -> None:  # noqa: D102 (QThread API)
        try:
            if self._lease is not None and self._lease.cancelled.is_set():
                self.finished_with_result.emit(self._request.request_id, "")
                return
            raw = self._controller.fetch(self._request)
            if self._lease is not None and self._lease.cancelled.is_set():
                raw = ""
            self.finished_with_result.emit(self._request.request_id, raw)
        finally:
            if self._lease is not None and self._coordinator is not None:
                try:
                    self._coordinator.release_helper(
                        self._lease.token,
                        cancelled=bool(self._lease.cancelled.is_set()),
                    )
                except Exception:
                    pass
                self._lease = None


class _LineNumberArea(QWidget):
    def __init__(self, editor: CodeEditorWidget) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):  # noqa: N802
        return self._editor.line_number_area_size()

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position() if hasattr(event, "position") else event.pos()
        block = self._editor.cursorForPosition(QPoint(0, int(pos.y()))).blockNumber()
        if 12 <= pos.x() <= 26:
            self._editor.toggle_fold(block)
            event.accept()
            return
        self._editor.breakpoint_clicked.emit(block + 1)
        event.accept()


class CodeEditorWidget(QPlainTextEdit):
    """The raw text widget; use :class:`CodeEditor` from the UI layer."""

    breakpoint_clicked = Signal(int)
    files_dropped = Signal(list)
    hover_requested = Signal(int, int)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            paths = [
                str(Path(url.toLocalFile()))
                for url in event.mimeData().urls()
                if url.isLocalFile() and url.toLocalFile()
            ]
            if paths:
                self.files_dropped.emit(paths)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._gutter = _LineNumberArea(self)
        self._line_numbers_visible = True
        self._breakpoints: set[int] = set()
        self._use_tabs = False
        self._gutter_bg = QColor(DEFAULT_TOKENS["gutter_bg"])
        self._gutter_fg = QColor(DEFAULT_TOKENS["gutter_fg"])
        self._gutter_current = QColor(DEFAULT_TOKENS["gutter_current"])
        self._current_line_bg = QColor(DEFAULT_TOKENS["current_line"])
        self._tokens = DEFAULT_TOKENS
        self._font_size = 11
        self.apply_theme(DEFAULT_TOKENS)

        font = QFont("JetBrains Mono", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._on_update_request)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        # Code folding: indent-derived regions, toggleable from the gutter.
        self._fold_regions: dict[int, int] = {}
        self._folded: set[int] = set()
        self._sticky_scroll_enabled = True
        self._extra_ranges: list[tuple[int, int]] = []
        self._multi_word = ""
        self._box_anchor: tuple[int, int] | None = None
        self._box_range: tuple[int, int, int, int] | None = None
        self._alt_click_pos: int | None = None
        self._alt_click_anchor: tuple[int, int] | None = None
        self._alt_click_point: tuple[float, float] | None = None
        self._fold_timer = QTimer(self)
        self._fold_timer.setSingleShot(True)
        self._fold_timer.setInterval(180)
        self._fold_timer.timeout.connect(self._recompute_folds)
        self.textChanged.connect(self._fold_timer.start)

        self._update_gutter_width(0)
        self._highlight_current_line()

        # Inline ghost-text completion (Phase 5): debounced Ollama FIM.
        self._ghost_text = ""
        self._ghost_color = QColor(DEFAULT_TOKENS["editor_fg"])
        self._ghost_color.setAlpha(125)
        self._completion_enabled = True
        self._completion_suppressed: Callable[[], bool] | None = None
        self._completion_coordinator: Any | None = None
        self._completion_model = DEFAULT_COMPLETION_MODEL
        self._completion_controller = InlineCompletionController(
            make_ollama_fim_poster(DEFAULT_COMPLETION_BASE_URL), DEFAULT_COMPLETION_MODEL
        )
        self._completion_anchor: tuple[int, int] | None = None  # (request id, cursor position)
        self._completion_worker: _CompletionWorker | None = None
        self._completion_timer = QTimer(self)
        self._completion_timer.setSingleShot(True)
        self._completion_timer.setInterval(400)
        self._completion_timer.timeout.connect(self._request_completion)
        self.textChanged.connect(self._on_completion_text_changed)
        self._debug_variables: dict[str, str] = {}
        self._debug_line = 0
        self._debug_tooltip_word = ""
        self._diagnostics: list[dict] = []
        self._hover_tooltip_key = ""
        self._last_hover_cell: tuple[int, int] | None = None
        self._last_mouse_global = None
        self.viewport().setMouseTracking(True)
        self._git_diff: dict[int, str] = {}
        self._render_whitespace = False
        self._indent_guides = True
        self._auto_closing_brackets = True
        self._rulers = False

    # -- debug hover / inline values -----------------------------------
    def set_debug_variables(self, variables: dict | None, line: int | None = None) -> None:
        """Show variable values as tooltips and inline values while paused."""
        self._debug_variables = {
            str(name): str(value) for name, value in (variables or {}).items()
        }
        try:
            self._debug_line = max(0, int(line or 0))
        except (TypeError, ValueError):
            self._debug_line = 0
        if not self._debug_variables:
            self._debug_tooltip_word = ""
            QToolTip.hideText()
        self.viewport().update()

    def debug_inline_text(self, line_text: str) -> str:
        """Inline `name = value` text for identifiers present on a line."""
        if not self._debug_variables or not line_text:
            return ""
        parts: list[str] = []
        seen: set[str] = set()
        for match in re.finditer(r"[A-Za-z_$][A-Za-z0-9_$]*", line_text):
            word = match.group(0)
            if word in seen or word not in self._debug_variables:
                continue
            seen.add(word)
            parts.append(f"{word} = {self._debug_variables[word]}")
        return "   ".join(parts)

    def _debug_word_at_point(self, point: QPoint) -> str:
        cursor = self.cursorForPosition(point)
        text = cursor.block().text()
        column = cursor.positionInBlock()
        if not text or column > len(text):
            return ""
        start = column
        end = column
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] in "_$"):
            start -= 1
        while end < len(text) and (text[end].isalnum() or text[end] in "_$"):
            end += 1
        return text[start:end]

    def set_diagnostics(self, diagnostics: list[dict] | None) -> None:
        """Store LSP diagnostics for inline squiggles and hover messages."""
        cleaned: list[dict] = []
        for diag in diagnostics or []:
            if not isinstance(diag, dict):
                continue
            try:
                line = max(1, int(diag.get("line") or 1))
            except (TypeError, ValueError):
                continue
            cleaned.append(
                {
                    "line": line,
                    "column": max(1, int(diag.get("column") or 1)),
                    "endLine": max(line, int(diag.get("endLine") or line)),
                    "endColumn": max(0, int(diag.get("endColumn") or 0)),
                    "severity": int(diag.get("severity") or 3),
                    "message": str(diag.get("message") or ""),
                    "source": str(diag.get("source") or ""),
                }
            )
        self._diagnostics = cleaned
        self.viewport().update()

    def diagnostic_at(self, line: int, column: int) -> dict | None:
        for diag in self._diagnostics:
            start_line = int(diag.get("line") or 1)
            end_line = int(diag.get("endLine") or start_line)
            if not (start_line <= line <= end_line):
                continue
            start_col = int(diag.get("column") or 1)
            end_col = int(diag.get("endColumn") or 0)
            if line == start_line and column < start_col:
                continue
            if line == end_line and end_col > 0 and column > end_col:
                continue
            return diag
        return None

    def _update_debug_tooltip(self, event) -> None:
        pos = event.position() if hasattr(event, "position") else event.pos()
        point = pos.toPoint() if hasattr(pos, "toPoint") else pos
        word = self._debug_word_at_point(point) if self._debug_variables else ""
        value = self._debug_variables.get(word) if word else None
        if value is not None:
            key = f"debug:{word}:{value}"
            if key != self._hover_tooltip_key:
                self._hover_tooltip_key = key
                self._debug_tooltip_word = word
                global_pos = (
                    event.globalPosition().toPoint()
                    if hasattr(event, "globalPosition")
                    else event.globalPos()
                )
                QToolTip.showText(global_pos, f"{word} = {value}", self.viewport())
            return
        cursor = self.cursorForPosition(point)
        line = cursor.blockNumber() + 1
        column = cursor.positionInBlock() + 1
        global_pos = (
            event.globalPosition().toPoint()
            if hasattr(event, "globalPosition")
            else event.globalPos()
        )
        if self._diagnostics:
            diagnostic = self.diagnostic_at(line, column)
            if diagnostic is not None:
                message = str(diagnostic.get("message") or "Problem")
                source = str(diagnostic.get("source") or "")
                text = f"{message}\n{source}" if source else message
                key = f"diag:{diagnostic.get('line')}:{diagnostic.get('column')}:{message}"
                if key != self._hover_tooltip_key:
                    self._hover_tooltip_key = key
                    QToolTip.showText(global_pos, text, self.viewport())
                return
        if self._hover_tooltip_key or self._debug_tooltip_word:
            self._hover_tooltip_key = ""
            self._debug_tooltip_word = ""
            QToolTip.hideText()
        cell = (line, column)
        self._last_mouse_global = global_pos
        if cell != self._last_hover_cell:
            self._last_hover_cell = cell
            self.hover_requested.emit(line, column)

    def show_hover_tooltip(self, text: str) -> None:
        if not text:
            return
        self._hover_tooltip_key = "lsp"
        position = self._last_mouse_global or QCursor.pos()
        QToolTip.showText(position, text[:1500], self.viewport())

    # -- theme ---------------------------------------------------------
    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self._gutter_bg = QColor(tokens["gutter_bg"])
        self._gutter_fg = QColor(tokens["gutter_fg"])
        self._gutter_current = QColor(tokens["gutter_current"])
        self._current_line_bg = QColor(tokens["current_line"])
        # font-size must live in the widget stylesheet: the app-level QSS sets
        # font-size:10pt on every QPlainTextEdit, which would otherwise
        # override the user's editor font-size preference.
        self.setStyleSheet(
            f"QPlainTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['editor_fg']}; "
            f"border:none; padding:6px 4px; font-size:{self._font_size}pt; "
            f"selection-background-color:{tokens['selection']}; "
            f"selection-color:{tokens['text']}; }}"
        )
        self._ghost_color = QColor(tokens["editor_fg"])
        self._ghost_color.setAlpha(125)
        self._gutter.update()
        self.viewport().update()

    def set_font_size(self, size: int) -> None:
        """Update the editor font size and refresh the stylesheet so it wins
        over the app-level QSS font-size."""
        self._font_size = size
        self.apply_theme(self._tokens)

    # -- gutter --------------------------------------------------------
    def line_number_area_size(self):
        from aura.ui.qt import QSize

        if not self._line_numbers_visible:
            return QSize(0, 0)
        digits = max(3, len(str(max(1, self.blockCount()))))
        return QSize(30 + self.fontMetrics().horizontalAdvance("9") * digits, 0)

    def set_line_numbers_visible(self, visible: bool) -> None:
        self._line_numbers_visible = bool(visible)
        self._gutter.setVisible(self._line_numbers_visible)
        self._update_gutter_width(0)
        if self._line_numbers_visible:
            self._gutter.update()

    def _update_gutter_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_size().width(), 0, 0, 0)

    def _on_update_request(self, rect, dy: int) -> None:
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(cr.left(), cr.top(), self.line_number_area_size().width(), cr.height())

    def paintEvent(self, event):  # noqa: N802
        # Paint the current-line band and indent guides, let Qt draw the text,
        # then overlay bracket-match boxes and folded-line chips.
        painter = QPainter(self.viewport())
        block = self.textCursor().block()
        if block.isValid():
            top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
            height = round(self.blockBoundingRect(block).height())
            painter.fillRect(0, top, self.viewport().width(), height, self._current_line_bg)
        self._paint_word_highlights(painter)
        self._paint_rulers(painter)
        self._paint_indent_guides(painter)
        painter.end()
        super().paintEvent(event)
        self._paint_box_selection()
        self._paint_bracket_matches()
        self._paint_fold_indicators()
        self._paint_sticky_scroll()
        self._paint_extra_cursors()
        self._paint_ghost()
        self._paint_debug_inline()
        self._paint_diagnostics()
        self._paint_whitespace()
        self._paint_scroll_edge()

    def _paint_scroll_edge(self) -> None:
        """Fade content as it slides under the top and bottom viewport edges."""
        bar = self.verticalScrollBar()
        if bar is None:
            return
        value = bar.value()
        maximum = bar.maximum()
        if value <= 0 and maximum <= 0:
            return
        viewport = self.viewport()
        width = viewport.width()
        height = viewport.height()
        if width <= 0 or height <= 0:
            return
        bg = QColor(str(self._tokens.get("editor_bg") or self._tokens.get("bg") or "#121316"))
        band = max(18, min(44, int(height * 0.09)))
        painter = QPainter(viewport)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

        sticky = self._sticky_scroll_enabled and bool(self._sticky_header_blocks())
        if value > 0 and not sticky:
            fade = QLinearGradient(0.0, 0.0, 0.0, float(band))
            strong = QColor(bg)
            strong.setAlpha(235)
            mid = QColor(bg)
            mid.setAlpha(120)
            clear = QColor(bg)
            clear.setAlpha(0)
            fade.setColorAt(0.0, strong)
            fade.setColorAt(0.45, mid)
            fade.setColorAt(1.0, clear)
            painter.setBrush(fade)
            painter.drawRect(0, 0, width, band)
            spec = QColor(
                str(self._tokens.get("accent_soft") or self._tokens.get("accent") or "#8aabf9")
            )
            spec.setAlpha(64)
            painter.setBrush(spec)
            painter.drawRect(0, 0, width, 1)

        if maximum > 0 and value < maximum:
            fade = QLinearGradient(0.0, float(height), 0.0, float(height - band))
            strong = QColor(bg)
            strong.setAlpha(225)
            clear = QColor(bg)
            clear.setAlpha(0)
            fade.setColorAt(0.0, strong)
            fade.setColorAt(1.0, clear)
            painter.setBrush(fade)
            painter.drawRect(0, height - band, width, band)
        painter.end()

    def set_render_whitespace(self, enabled: bool) -> None:
        self._render_whitespace = bool(enabled)
        self.viewport().update()

    def renders_whitespace(self) -> bool:
        return self._render_whitespace

    def set_indent_guides(self, enabled: bool) -> None:
        self._indent_guides = bool(enabled)
        self.viewport().update()

    def shows_indent_guides(self) -> bool:
        return self._indent_guides

    def set_auto_closing_brackets(self, enabled: bool) -> None:
        self._auto_closing_brackets = bool(enabled)

    def auto_closes_brackets(self) -> bool:
        return self._auto_closing_brackets

    def _paint_whitespace(self) -> None:
        if not self._render_whitespace:
            return
        color = QColor(str(self._tokens.get("text_faint", "#82848e")))
        color.setAlpha(110)
        painter = QPainter(self.viewport())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        offset = self.contentOffset()
        metrics = self.fontMetrics()
        block = self.firstVisibleBlock()
        drawn = 0
        while block.isValid() and drawn < 5000:
            top = round(self.blockBoundingGeometry(block).translated(offset).top())
            if top > self.viewport().height():
                break
            if block.isVisible():
                text = block.text()
                for index, ch in enumerate(text):
                    if ch not in (" ", "\t"):
                        continue
                    cursor = QTextCursor(block)
                    cursor.setPosition(block.position() + index)
                    rect = self.cursorRect(cursor)
                    mid_y = rect.top() + metrics.height() // 2
                    if ch == " ":
                        painter.drawEllipse(rect.left() + rect.width() // 2, mid_y, 2, 2)
                    else:
                        painter.fillRect(rect.left() + 1, mid_y, max(rect.width() - 2, 2), 1, color)
                    drawn += 1
                    if drawn >= 5000:
                        break
            block = block.next()
        painter.end()

    def _paint_diagnostics(self) -> None:
        if not self._diagnostics:
            return
        painter = QPainter(self.viewport())
        severity_colors = {
            1: str(self._tokens.get("error", "#df556b")),
            2: str(self._tokens.get("warning", "#d8a54a")),
            3: str(self._tokens.get("accent", "#6c94f5")),
            4: str(self._tokens.get("text_muted", "#989aa3")),
        }
        for diag in self._diagnostics:
            start_line = int(diag.get("line") or 1)
            end_line = min(int(diag.get("endLine") or start_line), start_line + 20)
            color = QColor(severity_colors.get(int(diag.get("severity") or 3), "#6c94f5"))
            for line_number in range(start_line, end_line + 1):
                block = self.document().findBlockByNumber(line_number - 1)
                if not block.isValid() or not block.isVisible():
                    continue
                text = block.text()
                start_col = int(diag.get("column") or 1) - 1 if line_number == start_line else 0
                if line_number == end_line and int(diag.get("endColumn") or 0) > 0:
                    end_col = int(diag.get("endColumn") or 1) - 1
                else:
                    end_col = len(text)
                start_col = max(0, min(start_col, len(text)))
                end_col = max(start_col, min(end_col, len(text)))
                start_cursor = QTextCursor(block)
                start_cursor.setPosition(block.position() + start_col)
                end_cursor = QTextCursor(block)
                end_cursor.setPosition(block.position() + end_col)
                left = self.cursorRect(start_cursor)
                right = self.cursorRect(end_cursor)
                x1 = left.left()
                x2 = max(right.left(), x1 + 4)
                y = left.bottom() - 1
                path = QPainterPath()
                path.moveTo(x1, y)
                x = x1
                up = True
                while x < x2:
                    x = min(x + 2, x2)
                    path.lineTo(x, y - (2 if up else 0))
                    up = not up
                painter.setPen(color)
                painter.drawPath(path)
        painter.end()

    def _paint_debug_inline(self) -> None:
        if not self._debug_variables:
            return
        block = (
            self.document().findBlockByNumber(self._debug_line - 1)
            if self._debug_line > 0
            else self.textCursor().block()
        )
        if not block.isValid() or not block.isVisible():
            return
        label = self.debug_inline_text(block.text())
        if not label:
            return
        end_cursor = QTextCursor(block)
        end_cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        rect = self.cursorRect(end_cursor)
        x = rect.right() + 14
        if x > self.viewport().width() - 40:
            return
        painter = QPainter(self.viewport())
        painter.setFont(self.font())
        color = QColor(str(self._tokens.get("text_muted", "#989aa3")))
        painter.setPen(color)
        metrics = self.fontMetrics()
        painter.drawText(x, rect.top() + metrics.ascent(), label)
        painter.end()

    def set_rulers(self, enabled: bool) -> None:
        self._rulers = bool(enabled)
        self.viewport().update()

    def shows_rulers(self) -> bool:
        return self._rulers

    def _paint_rulers(self, painter: QPainter) -> None:
        if not self._rulers:
            return
        color = QColor(str(self._tokens.get("border_strong", "#34353d")))
        color.setAlpha(95)
        char_width = max(1, self.fontMetrics().horizontalAdvance(" "))
        start_x = self.contentOffset().x() + 4
        height = self.viewport().height()
        painter.setPen(color)
        for column in (80, 120):
            x = int(start_x + column * char_width)
            if 0 < x < self.viewport().width():
                painter.drawLine(x, 0, x, height)

    def word_at_cursor(self) -> str:
        cursor = self.textCursor()
        if cursor.hasSelection():
            return ""
        block = cursor.block()
        text = block.text()
        pos = cursor.positionInBlock()
        if not text or pos > len(text):
            return ""
        start = pos
        end = pos
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] in "_$"):
            start -= 1
        while end < len(text) and (text[end].isalnum() or text[end] in "_$"):
            end += 1
        word = text[start:end]
        return word if len(word) >= 2 else ""

    def _paint_word_highlights(self, painter: QPainter) -> None:
        word = self.word_at_cursor()
        if not word:
            return
        color = QColor(str(self._tokens.get("selection", "#26314b")))
        color.setAlpha(135)
        pattern = re.compile(rf"(?<![A-Za-z0-9_$]){re.escape(word)}(?![A-Za-z0-9_$])")
        offset = self.contentOffset()
        block = self.firstVisibleBlock()
        count = 0
        while block.isValid() and count < 500:
            top = round(self.blockBoundingGeometry(block).translated(offset).top())
            bottom = top + round(self.blockBoundingRect(block).height())
            if block.isVisible() and top >= -self.viewport().height() and bottom <= self.viewport().height() * 2:
                text = block.text()
                if word in text:
                    for match in pattern.finditer(text):
                        start_cursor = QTextCursor(block)
                        start_cursor.setPosition(block.position() + match.start())
                        end_cursor = QTextCursor(block)
                        end_cursor.setPosition(block.position() + match.end())
                        left = self.cursorRect(start_cursor)
                        right = self.cursorRect(end_cursor)
                        rect = left.united(right)
                        painter.fillRect(rect, color)
                        count += 1
            block = block.next()
        
    def _paint_indent_guides(self, painter: QPainter) -> None:
        if not self._indent_guides:
            return
        color = QColor(str(self._tokens.get("border_strong", self._tokens.get("border", "#26272d"))))
        color.setAlpha(95)
        metrics = self.fontMetrics()
        space = max(1, metrics.horizontalAdvance(" "))
        tab_cols = max(1, int(round(self.tabStopDistance() / space)))
        offset = self.contentOffset()
        viewport_h = self.viewport().height()
        block = self.firstVisibleBlock()
        while block.isValid():
            top = round(self.blockBoundingGeometry(block).translated(offset).top())
            if top > viewport_h:
                break
            if block.isVisible():
                text = block.text()
                stripped = text.lstrip(" \t")
                if stripped:
                    prefix = text[: len(text) - len(stripped)].expandtabs(tab_cols)
                    levels = len(prefix) // tab_cols
                    height = round(self.blockBoundingRect(block).height())
                    for level in range(1, levels + 1):
                        x = offset.x() + 4 + level * tab_cols * space
                        if x > self.viewport().width():
                            break
                        painter.fillRect(QRectF(x, top, 1, height), color)
            block = block.next()

    def _paint_bracket_matches(self) -> None:
        positions = self.bracket_match_positions()
        if len(positions) != 2:
            return
        painter = QPainter(self.viewport())
        accent = str(self._tokens.get("accent", "#6c94f5"))
        fill = QColor(accent)
        fill.setAlpha(55)
        border = QColor(accent)
        border.setAlpha(180)
        doc = self.document()
        for pos in positions:
            cursor = QTextCursor(doc)
            cursor.setPosition(pos)
            cursor.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
            rect = self.cursorRect(cursor)
            box = QRectF(rect.x() - 1, rect.y() + 1, max(rect.width() + 1, 6), max(rect.height() - 2, 8))
            painter.fillRect(box, fill)
            painter.setPen(border)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box.adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()

    def _paint_fold_indicators(self) -> None:
        if not self._folded:
            return
        painter = QPainter(self.viewport())
        painter.setFont(self.font())
        metrics = self.fontMetrics()
        doc = self.document()
        offset = self.contentOffset()
        text_color = QColor(str(self._tokens.get("text_muted", "#989aa3")))
        bg = QColor(str(self._tokens.get("surface_alt", "#1f2026")))
        border = QColor(str(self._tokens.get("border_strong", "#363a41")))
        for start in sorted(self._folded):
            block = doc.findBlockByNumber(start)
            if not block.isValid() or not block.isVisible():
                continue
            top = round(self.blockBoundingGeometry(block).translated(offset).top())
            if top < -metrics.height() or top > self.viewport().height():
                continue
            x = offset.x() + 4 + metrics.horizontalAdvance(block.text()) + 8
            rect = QRectF(x, top + 2, 26, max(metrics.height() - 3, 14))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(border)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(text_color)
            painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), "\u22ef")
        painter.end()

    # -- multi-cursor ---------------------------------------------------
    def clear_extra_cursors(self) -> None:
        if self._extra_ranges:
            self._extra_ranges = []
            self.viewport().update()

    def extra_cursor_ranges(self) -> list[tuple[int, int]]:
        return list(self._extra_ranges)

    def add_cursors_to_line_ends(self) -> int:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return 0
        doc = self.document()
        first = doc.findBlock(cursor.selectionStart())
        last = doc.findBlock(max(cursor.selectionEnd() - 1, cursor.selectionStart()))
        if not first.isValid():
            return 0
        positions: list[int] = []
        block = first
        while block.isValid():
            positions.append(block.position() + len(block.text()))
            if block == last:
                break
            block = block.next()
        if not positions:
            return 0
        cursor.setPosition(positions[0])
        self.setTextCursor(cursor)
        self._extra_ranges = [(pos, pos) for pos in positions[1:]]
        self._multi_word = ""
        self.viewport().update()
        return len(positions)

    def add_cursor_at(self, pos: int) -> None:
        pos = max(0, min(int(pos), len(self.toPlainText())))
        existing = {self.textCursor().position()} | {start for start, _ in self._extra_ranges}
        if pos not in existing:
            self._extra_ranges.append((pos, pos))
            self._multi_word = ""
            self.viewport().update()

    def add_next_occurrence(self) -> bool:
        cursor = self.textCursor()
        text = self.toPlainText()
        word = cursor.selectedText().strip() if cursor.hasSelection() else ""
        if not word:
            probe = QTextCursor(cursor)
            probe.select(QTextCursor.SelectionType.WordUnderCursor)
            word = probe.selectedText().strip()
            if not word or not word.isidentifier():
                return False
            cursor.setPosition(probe.selectionStart())
            cursor.setPosition(probe.selectionEnd(), QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
        if word != self._multi_word:
            self._extra_ranges = []
            self._multi_word = word
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])")
        spans = [(match.start(), match.end()) for match in pattern.finditer(text)]
        if not spans:
            return False
        used = {self.textCursor().selectionStart()} | {start for start, _ in self._extra_ranges}
        cutoff = max(used)
        ordered = sorted(spans)
        next_span = next((span for span in ordered if span[0] > cutoff and span[0] not in used), None)
        if next_span is None:
            next_span = next((span for span in ordered if span[0] not in used), None)
        if next_span is None:
            return False
        self._extra_ranges.append(next_span)
        self.viewport().update()
        return True

    def select_all_occurrences(self) -> int:
        cursor = self.textCursor()
        word = cursor.selectedText().strip() if cursor.hasSelection() else ""
        if not word:
            probe = QTextCursor(cursor)
            probe.select(QTextCursor.SelectionType.WordUnderCursor)
            word = probe.selectedText().strip()
            if not word or not word.isidentifier():
                return 0
            cursor.setPosition(probe.selectionStart())
            cursor.setPosition(probe.selectionEnd(), QTextCursor.MoveMode.KeepAnchor)
            self.setTextCursor(cursor)
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])")
        spans = [(match.start(), match.end()) for match in pattern.finditer(self.toPlainText())]
        main_start = self.textCursor().selectionStart()
        self._extra_ranges = [span for span in spans if span[0] != main_start]
        self._multi_word = word
        self.viewport().update()
        return len(spans)

    def add_cursor_above(self) -> bool:
        return self._add_cursor_vertical(-1)

    def add_cursor_below(self) -> bool:
        return self._add_cursor_vertical(1)

    def _add_cursor_vertical(self, direction: int) -> bool:
        doc = self.document()
        main = self.textCursor().block()
        column = self.textCursor().positionInBlock()
        numbers = [main.blockNumber()] + [
            doc.findBlock(position).blockNumber() for position, _ in self._extra_ranges
        ]
        target_number = (min(numbers) if direction < 0 else max(numbers)) + direction
        target = doc.findBlockByNumber(target_number)
        if not target.isValid():
            return False
        if not target.isVisible():
            probe_number = target_number + direction
            while True:
                probe = doc.findBlockByNumber(probe_number)
                if not probe.isValid():
                    return False
                if probe.isVisible():
                    target = probe
                    break
                probe_number += direction
        position = target.position() + min(column, len(target.text()))
        self.add_cursor_at(position)
        return True

    def _apply_multi_edit(self, mode: str, text: str = "") -> None:
        doc = self.document()
        original_len = doc.characterCount() - 1
        main_cursor = self.textCursor()
        items: list[tuple[int, int, bool]] = [
            (main_cursor.selectionStart(), main_cursor.selectionEnd(), True)
        ]
        items.extend((start, end, False) for start, end in self._extra_ranges)
        plans: list[tuple[int, int, bool, int, int]] = []
        for start, end, is_main in items:
            selected = end - start
            if mode == "insert":
                raw, delta = start + len(text), len(text) - selected
            elif mode == "backspace":
                if selected:
                    raw, delta = start, -selected
                elif start > 0:
                    raw, delta = start - 1, -1
                else:
                    raw, delta = 0, 0
            else:
                if selected:
                    raw, delta = start, -selected
                elif start < original_len:
                    raw, delta = start, -1
                else:
                    raw, delta = start, 0
            plans.append((start, end, is_main, raw, delta))
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for start, end, _is_main, _raw, _delta in sorted(
            plans, key=lambda plan: plan[0], reverse=True
        ):
            cursor = QTextCursor(doc)
            if mode == "insert":
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(text)
            elif mode == "backspace":
                if end > start:
                    cursor.setPosition(start)
                    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
                elif start > 0:
                    cursor.setPosition(start)
                    cursor.setPosition(start - 1, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
            else:
                if end > start:
                    cursor.setPosition(start)
                    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
                else:
                    cursor.setPosition(start)
                    cursor.movePosition(
                        QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor
                    )
                    if cursor.position() > cursor.selectionStart():
                        cursor.removeSelectedText()
        edit.endEditBlock()
        shift = 0
        main_pos = 0
        extras: list[tuple[int, int]] = []
        for _start, _end, is_main, raw, delta in sorted(plans, key=lambda plan: plan[0]):
            final = raw + shift
            if is_main:
                main_pos = final
            else:
                extras.append((final, final))
            shift += delta
        cursor = QTextCursor(doc)
        cursor.setPosition(max(0, min(main_pos, len(self.toPlainText()))))
        self.setTextCursor(cursor)
        self._extra_ranges = sorted(extras)
        self.viewport().update()

    def _paint_extra_cursors(self) -> None:
        if not self._extra_ranges:
            return
        doc = self.document()
        painter = QPainter(self.viewport())
        accent = QColor(str(self._tokens.get("accent", "#6c94f5")))
        fill = QColor(accent)
        fill.setAlpha(55)
        last = max(doc.characterCount() - 1, 0)
        for start, end in self._extra_ranges:
            cursor = QTextCursor(doc)
            cursor.setPosition(max(0, min(start, last)))
            if end > start:
                cursor.setPosition(max(start, min(end, last)), QTextCursor.MoveMode.KeepAnchor)
                painter.fillRect(self.cursorRect(cursor), fill)
            caret = self.cursorRect(cursor)
            painter.fillRect(QRectF(caret.x(), caret.y(), 2, caret.height()), accent)
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position() if hasattr(event, "position") else event.pos()
        if event.button() == Qt.MouseButton.LeftButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                point = pos.toPoint() if hasattr(pos, "toPoint") else pos
                cursor = self.cursorForPosition(point)
                url = self.url_at(cursor.block().text(), cursor.positionInBlock())
                if url:
                    QDesktopServices.openUrl(QUrl(url))
                    event.accept()
                    return
            if event.modifiers() & Qt.KeyboardModifier.AltModifier:
                point = pos.toPoint() if hasattr(pos, "toPoint") else pos
                cursor = self.cursorForPosition(point)
                self._box_anchor = None
                self._box_range = None
                self._alt_click_pos = cursor.position()
                self._alt_click_anchor = (cursor.blockNumber(), cursor.positionInBlock())
                self._alt_click_point = (float(point.x()), float(point.y()))
                event.accept()
                return
            headers = self._sticky_header_blocks() if self._sticky_scroll_enabled else []
            if headers:
                line_h = max(self.fontMetrics().height(), 1)
                y = float(pos.y())
                if y < len(headers) * line_h:
                    index = min(int(y // line_h), len(headers) - 1)
                    block = self.document().findBlockByNumber(headers[index])
                    if block.isValid():
                        target = QTextCursor(block)
                        target.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                        self.setTextCursor(target)
                        self.ensureCursorVisible()
                        event.accept()
                        return
        if self._extra_ranges:
            self.clear_extra_cursors()
        self.clear_box_selection()
        super().mousePressEvent(event)

    @staticmethod
    def url_at(text: str, pos: int) -> str | None:
        for match in re.finditer(r"https?://[^\s)\]}>'\"<]+", text):
            start, end = match.span()
            if start <= pos <= end:
                return match.group(0).rstrip(".,;:")
        return None

    def set_sticky_scroll(self, enabled: bool) -> None:
        self._sticky_scroll_enabled = bool(enabled)
        self.viewport().update()

    def _sticky_header_blocks(self) -> list[int]:
        if not self._fold_regions:
            return []
        top = self.firstVisibleBlock().blockNumber()
        headers = [start for start, end in self._fold_regions.items() if start < top <= end]
        headers.sort()
        return headers[-2:]

    def _paint_sticky_scroll(self) -> None:
        if not self._sticky_scroll_enabled:
            return
        headers = self._sticky_header_blocks()
        if not headers:
            return
        line_h = self.fontMetrics().height()
        doc = self.document()
        painter = QPainter(self.viewport())
        painter.setFont(self.font())
        bg = QColor(str(self._tokens.get("surface", "#191a1f")))
        bg.setAlpha(250)
        border = QColor(str(self._tokens.get("border", "#26272d")))
        fg = QColor(str(self._tokens.get("text", "#e8e9ee")))
        x = int(self.contentOffset().x()) + 4
        for index, start in enumerate(headers):
            block = doc.findBlockByNumber(start)
            if not block.isValid() or not block.text().strip():
                continue
            y = index * line_h
            painter.fillRect(0, y, self.viewport().width(), line_h, bg)
            painter.setPen(border)
            painter.drawLine(0, y + line_h - 1, self.viewport().width(), y + line_h - 1)
            painter.setPen(fg)
            painter.drawText(
                x,
                y,
                max(self.viewport().width() - x - 4, 10),
                line_h,
                int(Qt.AlignmentFlag.AlignLeft) | int(Qt.AlignmentFlag.AlignVCenter),
                block.text().rstrip(),
            )
        painter.end()

    def _line_indent(self, line: str) -> int:
        expanded = line.expandtabs(4)
        return len(expanded) - len(expanded.lstrip())

    def refresh_folds(self) -> None:
        self._recompute_folds()

    def _recompute_folds(self) -> None:
        lines = self.toPlainText().split("\n")
        count = len(lines)
        indents = [self._line_indent(line) for line in lines]
        regions: dict[int, int] = {}
        for i in range(count - 1):
            if not lines[i].strip():
                continue
            base = indents[i]
            j = i + 1
            while j < count and not lines[j].strip():
                j += 1
            if j >= count or indents[j] <= base:
                continue
            end = j
            k = j + 1
            while k < count:
                if lines[k].strip():
                    if indents[k] <= base:
                        break
                    end = k
                k += 1
            regions[i] = end
        self._fold_regions = regions
        self._folded = {start for start in self._folded if start in regions}
        self._apply_folds()

    def _apply_folds(self) -> None:
        hidden: set[int] = set()
        for start in self._folded:
            end = self._fold_regions.get(start)
            if end is not None:
                hidden.update(range(start + 1, end + 1))
        doc = self.document()
        block = doc.begin()
        changed = False
        while block.isValid():
            want_visible = block.blockNumber() not in hidden
            if block.isVisible() != want_visible:
                block.setVisible(want_visible)
                changed = True
            block = block.next()
        if changed:
            doc.adjustSize()
            self._update_gutter_width(self.blockCount())
            self.viewport().update()
            self._gutter.update()

    def toggle_fold(self, block_number: int) -> bool:
        if block_number not in self._fold_regions:
            return False
        if block_number in self._folded:
            self._folded.discard(block_number)
        else:
            self._folded.add(block_number)
            end = self._fold_regions[block_number]
            cursor = self.textCursor()
            if block_number < cursor.blockNumber() <= end:
                start_block = self.document().findBlockByNumber(block_number)
                cursor.setPosition(start_block.position() + len(start_block.text()))
                self.setTextCursor(cursor)
        self._apply_folds()
        self._gutter.update()
        self.viewport().update()
        return True

    def folded_ranges(self) -> list[tuple[int, int]]:
        return sorted((start, self._fold_regions[start]) for start in self._folded)

    def transform_selection(self, mode: str) -> bool:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return False
        text = cursor.selectedText().replace("\u2029", "\n")
        if mode == "upper":
            replacement = text.upper()
        elif mode == "lower":
            replacement = text.lower()
        elif mode == "title":
            replacement = text.title()
        elif mode in {"snake", "kebab", "camel", "pascal"}:
            parts = [
                part
                for part in re.split(r"[^A-Za-z0-9]+|(?<=[a-z0-9])(?=[A-Z])", text)
                if part
            ]
            if not parts:
                return False
            if mode == "snake":
                replacement = "_".join(part.lower() for part in parts)
            elif mode == "kebab":
                replacement = "-".join(part.lower() for part in parts)
            elif mode == "pascal":
                replacement = "".join(part[:1].upper() + part[1:].lower() for part in parts)
            else:
                head = parts[0].lower()
                replacement = head + "".join(part[:1].upper() + part[1:].lower() for part in parts[1:])
        else:
            return False
        cursor.insertText(replacement)
        self.setTextCursor(cursor)
        return True

    def sort_selection_lines(self, descending: bool = False) -> bool:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return False
        text = cursor.selectedText().replace("\u2029", "\n")
        trailing_newline = text.endswith("\n")
        lines = text[:-1].split("\n") if trailing_newline else text.split("\n")
        if len(lines) < 2:
            return False
        lines.sort(reverse=bool(descending))
        replacement = "\n".join(lines) + ("\n" if trailing_newline else "")
        cursor.insertText(replacement)
        self.setTextCursor(cursor)
        return True

    def trim_trailing_whitespace(self) -> int:
        doc = self.document()
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        changed = 0
        block = doc.begin()
        while block.isValid():
            line = block.text()
            stripped = line.rstrip(" \t")
            if stripped != line:
                tail = QTextCursor(doc)
                tail.setPosition(block.position() + len(stripped))
                tail.setPosition(block.position() + len(line), QTextCursor.MoveMode.KeepAnchor)
                tail.removeSelectedText()
                changed += 1
            block = block.next()
        cursor.endEditBlock()
        if changed:
            self.viewport().update()
        return changed

    def duplicate_selection(self) -> bool:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return False
        text = cursor.selectedText()
        if not text:
            return False
        start = cursor.selectionStart()
        cursor.insertText(text + text)
        cursor.setPosition(start + len(text))
        cursor.setPosition(start + len(text) * 2, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)
        return True

    def transpose_characters(self) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection() or cursor.positionInBlock() == 0:
            return False
        block = cursor.block()
        text = block.text()
        if len(text) < 2:
            return False
        pos = cursor.positionInBlock()
        if pos >= len(text):
            pos = len(text)
            new_text = text[:-2] + text[-1] + text[-2]
            new_pos = pos
        else:
            new_text = text[: pos - 1] + text[pos] + text[pos - 1] + text[pos + 1:]
            new_pos = pos + 1
        edit = QTextCursor(self.document())
        edit.setPosition(block.position())
        edit.setPosition(block.position() + len(text), QTextCursor.MoveMode.KeepAnchor)
        edit.insertText(new_text)
        result = QTextCursor(self.document())
        result.setPosition(block.position() + new_pos)
        self.setTextCursor(result)
        return True

    def delete_all_left(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
            self.setTextCursor(cursor)
            return
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self.setTextCursor(cursor)

    def delete_all_right(self) -> None:
        cursor = self.textCursor()
        if cursor.hasSelection():
            cursor.removeSelectedText()
            self.setTextCursor(cursor)
            return
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        self.setTextCursor(cursor)

    def fold_all(self) -> int:
        self._recompute_folds()
        self._folded = set(self._fold_regions)
        self._apply_folds()
        self._gutter.update()
        self.viewport().update()
        return len(self._folded)

    def unfold_all(self) -> None:
        self._folded.clear()
        self._apply_folds()
        self._gutter.update()
        self.viewport().update()

    def fold_at_cursor(self, fold: bool = True) -> bool:
        block = self.textCursor().blockNumber()
        if fold:
            for start in sorted(self._fold_regions, reverse=True):
                if start <= block <= self._fold_regions[start] and start not in self._folded:
                    return self.toggle_fold(start)
        else:
            for start in sorted(self._folded, reverse=True):
                end = self._fold_regions.get(start)
                if end is not None and start <= block <= end:
                    return self.toggle_fold(start)
        return False

    def bracket_match_positions(self) -> list[int]:
        text = self.toPlainText()
        pos = self.textCursor().position()
        for probe in (pos - 1, pos):
            if 0 <= probe < len(text) and text[probe] in "()[]{}":
                match = self._matching_bracket(text, probe)
                if match is not None:
                    return sorted((probe, match))
        return []

    @staticmethod
    def _matching_bracket(text: str, pos: int) -> int | None:
        pairs = {"(": ")", "[": "]", "{": "}"}
        reverse = {value: key for key, value in pairs.items()}
        char = text[pos]
        if char in pairs:
            opener, closer, step = char, pairs[char], 1
        else:
            opener, closer, step = reverse[char], char, -1
        depth = 0
        i = pos
        while 0 <= i < len(text):
            current = text[i]
            if current == (opener if step == 1 else closer):
                depth += 1
            elif current == (closer if step == 1 else opener):
                depth -= 1
                if depth == 0:
                    return i
            i += step
        return None

    def _paint_fold_chevron(
        self, painter: QPainter, cx: float, top: float, height: float, folded: bool, color: QColor
    ) -> None:
        cy = top + height / 2
        path = QPainterPath()
        if folded:
            path.moveTo(cx - 2, cy - 4)
            path.lineTo(cx + 3, cy)
            path.lineTo(cx - 2, cy + 4)
        else:
            path.moveTo(cx - 4, cy - 2)
            path.lineTo(cx + 4, cy - 2)
            path.lineTo(cx, cy + 3)
        path.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPath(path)

    def _paint_ghost(self) -> None:
        if not self._ghost_text:
            return
        painter = QPainter(self.viewport())
        painter.setFont(self.font())
        painter.setPen(self._ghost_color)
        metrics = self.fontMetrics()
        rect = self.cursorRect()
        char_width = max(1, metrics.horizontalAdvance(" "))
        cursor = self.textCursor()
        line_start_x = rect.x() - cursor.positionInBlock() * char_width
        for index, line in enumerate(self._ghost_text.split("\n")):
            if not line:
                continue
            indent = len(line) - len(line.lstrip())
            x = rect.x() if index == 0 else line_start_x + indent * char_width
            y = rect.y() + metrics.ascent() + index * metrics.height()
            painter.drawText(x, y, line if index == 0 else line.lstrip())
        painter.end()

    def paint_line_numbers(self, event) -> None:
        if not self._line_numbers_visible:
            return
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), self._gutter_bg)
        self._paint_gutter_edge(painter, event.rect())
        painter.setFont(self.font())
        metrics = self.fontMetrics()
        chevron_color = QColor(str(self._tokens.get("text_muted", "#989aa3")))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current = self.textCursor().blockNumber()
        width = self._gutter.width() - 6

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                if (block_number + 1) in self._breakpoints:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor("#e51400"))
                    dot = 8
                    painter.drawEllipse(2, top + max(0, (metrics.height() - dot) // 2), dot, dot)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                marker = self._git_diff.get(block_number + 1)
                if marker:
                    marker_colors = {
                        "added": str(self._tokens.get("success", "#2ea043")),
                        "modified": str(self._tokens.get("warning", "#d7a64a")),
                        "deleted": str(self._tokens.get("error", "#f14c4c")),
                    }
                    painter.fillRect(
                        12,
                        top + 1,
                        3,
                        max(2, metrics.height() - 1),
                        QColor(marker_colors.get(marker, "#d7a64a")),
                    )
                if block_number in self._fold_regions:
                    self._paint_fold_chevron(
                        painter, 19, top, metrics.height(), block_number in self._folded, chevron_color
                    )
                painter.setPen(self._gutter_fg if block_number != current else self._gutter_current)
                painter.drawText(30, top, max(width - 30, 10), metrics.height(),
                                 int(Qt.AlignmentFlag.AlignRight), number)
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def _paint_gutter_edge(self, painter: QPainter, rect) -> None:
        """Shade the gutter's right edge, weighted by the theme's material."""
        width = self._gutter.width()
        if width <= 8:
            return
        shadow_scale = max(
            0.55, float(self._tokens.get("shadow_weight") or 0.40) / 0.40
        )
        spec_scale = max(
            0.45, float(self._tokens.get("specular_weight") or 0.88) / 0.88
        )
        border = QColor(str(self._tokens.get("border") or "#26272d"))
        shade = QColor(border)
        shade.setAlphaF(min(1.0, 0.05 * shadow_scale))
        clear = QColor(border)
        clear.setAlphaF(0.0)
        if rect.height() > 0:
            grad = QLinearGradient(width - 7.0, 0.0, width - 1.0, 0.0)
            grad.setColorAt(0.0, clear)
            grad.setColorAt(1.0, shade)
            painter.save()
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(grad)
            painter.drawRect(width - 7, rect.top(), 6, rect.height())
            painter.restore()
        line = QColor(border)
        line.setAlphaF(min(1.0, 0.55 * spec_scale))
        painter.setPen(QPen(line, 1.0))
        painter.drawLine(width - 1, rect.top(), width - 1, rect.bottom())

    # -- git diff markers ----------------------------------------------
    def set_git_diff(self, markers: dict[int, str] | None) -> None:
        cleaned: dict[int, str] = {}
        for line, status in (markers or {}).items():
            try:
                number = int(line)
            except (TypeError, ValueError):
                continue
            if number > 0:
                cleaned[number] = str(status)
        self._git_diff = cleaned
        self._gutter.update()

    def git_diff_markers(self) -> dict[int, str]:
        return dict(self._git_diff)

    # -- breakpoints ---------------------------------------------------
    def set_use_tabs(self, enabled: bool) -> None:
        self._use_tabs = bool(enabled)

    def uses_tabs(self) -> bool:
        return self._use_tabs

    def _indent_width(self) -> int:
        space = max(1, self.fontMetrics().horizontalAdvance(" "))
        return max(1, round(self.tabStopDistance() / space))

    def _owner_editor(self):
        widget = self.parent()
        while widget is not None:
            if isinstance(widget, CodeEditor):
                return widget
            widget = widget.parent()
        return None

    def set_breakpoints(self, lines) -> None:
        self._breakpoints = {int(line) for line in lines if int(line) > 0}
        self._gutter.update()

    def breakpoint_lines(self) -> list[int]:
        return sorted(self._breakpoints)

    def toggle_breakpoint(self, line: int) -> bool:
        line = int(line)
        if line in self._breakpoints:
            self._breakpoints.discard(line)
            enabled = False
        else:
            self._breakpoints.add(line)
            enabled = True
        self._gutter.update()
        return enabled

    # -- current line --------------------------------------------------
    def _highlight_current_line(self) -> None:
        # PySide6 exposes ExtraSelection only on QTextEdit, so build a light
        # full-width background by painting behind the cursor's block instead.
        self.viewport().update()

    # -- inline completion (ghost text) --------------------------------
    @property
    def ghost_text(self) -> str:
        return self._ghost_text

    def configure_completion(
        self,
        enabled: bool,
        model: str = DEFAULT_COMPLETION_MODEL,
        base_url: str = DEFAULT_COMPLETION_BASE_URL,
        suppressed: Callable[[], bool] | None = None,
        coordinator: Any | None = None,
    ) -> None:
        self._completion_enabled = bool(enabled)
        self._completion_suppressed = suppressed
        self._completion_coordinator = coordinator
        self._completion_model = model or DEFAULT_COMPLETION_MODEL
        self._completion_timer.stop()
        self._clear_ghost()
        self._completion_controller = InlineCompletionController(
            make_ollama_fim_poster(base_url or DEFAULT_COMPLETION_BASE_URL),
            model or DEFAULT_COMPLETION_MODEL,
        )

    def _clear_ghost(self) -> None:
        self._ghost_text = ""
        self._completion_anchor = None
        self._completion_controller.invalidate()
        self.viewport().update()

    def _on_completion_text_changed(self) -> None:
        self._ghost_text = ""
        if not self._completion_enabled or not self.document().isModified():
            self._completion_timer.stop()
            return
        cursor = self.textCursor()
        if cursor.hasSelection():
            self._completion_timer.stop()
            return
        text = self.toPlainText()
        position = cursor.position()
        request_id = self._completion_controller.schedule(text[:position], text[position:], time.monotonic())
        if request_id is None:
            self._completion_timer.stop()
            return
        self._completion_timer.start()

    def _request_completion(self) -> None:
        if not self._completion_enabled:
            return
        if self._completion_suppressed is not None and self._completion_suppressed():
            return
        if self.textCursor().hasSelection() or not self.document().isModified():
            return
        request = self._completion_controller.poll(time.monotonic())
        if request is None:
            return
        lease = self._acquire_completion_lease(request.request_id)
        if lease is False:
            return
        self._completion_anchor = (request.request_id, self.textCursor().position())
        worker = _CompletionWorker(
            self._completion_controller,
            request,
            self,
            coordinator=self._completion_coordinator,
            lease=lease,
        )
        worker.finished_with_result.connect(self._on_completion_finished)
        worker.finished.connect(worker.deleteLater)
        self._completion_worker = worker
        worker.start()

    def _acquire_completion_lease(self, request_id: int):
        coordinator = self._completion_coordinator
        if coordinator is None:
            return None
        try:
            return coordinator.acquire_helper(
                "ghost_text",
                key=f"ghost:{self._completion_model}:{request_id}",
                model=self._completion_model,
                allow_during_agent=False,
            )
        except Exception:
            return False

    def _on_completion_finished(self, request_id: int, raw: str) -> None:
        cleaned = self._completion_controller.accept_result(request_id, raw)
        if not cleaned:
            return
        anchor = self._completion_anchor
        if anchor is None or anchor[0] != request_id or anchor[1] != self.textCursor().position():
            return
        if self._completion_suppressed is not None and self._completion_suppressed():
            return
        self._ghost_text = cleaned
        self.viewport().update()

    # -- editing helpers -----------------------------------------------
    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        text = event.text()

        # Ghost text: Tab accepts, Esc dismisses, anything else dismisses and
        # falls through to normal editing (which reschedules completion).
        if self._ghost_text:
            if key == int(Qt.Key.Key_Tab) and not event.modifiers():
                ghost = self._ghost_text
                self._clear_ghost()
                self.insertPlainText(ghost)
                event.accept()
                return
            if key == int(Qt.Key.Key_Escape):
                self._clear_ghost()
                event.accept()
                return
            self._clear_ghost()

        # Ctrl+Shift+[ / ] fold or unfold the enclosing region (VS Code).
        mods = event.modifiers()
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)
        meta = bool(mods & Qt.KeyboardModifier.MetaModifier)

        if self._box_range is not None:
            if key == int(Qt.Key.Key_Escape):
                self.clear_box_selection()
                event.accept()
                return
            if ctrl and key in (int(Qt.Key.Key_C), int(Qt.Key.Key_X)):
                QApplication.clipboard().setText(self.box_selection_text())
                if key == int(Qt.Key.Key_X):
                    self._box_delete(False)
                event.accept()
                return
            if key == int(Qt.Key.Key_Backspace) and not ctrl and not alt:
                self._box_delete(True)
                event.accept()
                return
            if key == int(Qt.Key.Key_Delete) and not ctrl and not alt:
                self._box_delete(False)
                event.accept()
                return
            if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)) and not ctrl and not alt:
                self._box_apply_text("\n")
                event.accept()
                return
            if text and text.isprintable() and not ctrl and not alt and not meta:
                self._box_apply_text(text)
                event.accept()
                return
            self.clear_box_selection()

        if ctrl and alt and key == int(Qt.Key.Key_Up):
            self.add_cursor_above()
            event.accept()
            return
        if ctrl and alt and key == int(Qt.Key.Key_Down):
            self.add_cursor_below()
            event.accept()
            return
        if ctrl and shift and key == int(Qt.Key.Key_L):
            self.select_all_occurrences()
            event.accept()
            return

        if self._extra_ranges:
            if key == int(Qt.Key.Key_Escape):
                self.clear_extra_cursors()
                event.accept()
                return
            if key == int(Qt.Key.Key_D) and ctrl and not shift and not alt:
                self.add_next_occurrence()
                event.accept()
                return
            if key == int(Qt.Key.Key_Backspace) and not ctrl and not alt:
                self._apply_multi_edit("backspace")
                event.accept()
                return
            if key == int(Qt.Key.Key_Delete) and not ctrl and not alt:
                self._apply_multi_edit("delete")
                event.accept()
                return
            if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)) and not ctrl and not alt:
                self._apply_multi_edit("insert", "\n")
                event.accept()
                return
            if text and text.isprintable() and not ctrl and not alt and not meta:
                self._apply_multi_edit("insert", text)
                event.accept()
                return
            self.clear_extra_cursors()

        if not ctrl and not alt and not meta and self._auto_closing_brackets:
            cursor = self.textCursor()
            if text and text in ")]}" and not cursor.hasSelection():
                line_text = cursor.block().text()
                pos = cursor.positionInBlock()
                if pos < len(line_text) and line_text[pos] == text:
                    cursor.movePosition(QTextCursor.MoveOperation.Right)
                    self.setTextCursor(cursor)
                    event.accept()
                    return
            if key == int(Qt.Key.Key_Backspace) and not cursor.hasSelection():
                line_text = cursor.block().text()
                pos = cursor.positionInBlock()
                if (
                    0 < pos < len(line_text)
                    and line_text[pos - 1] in PAIRS
                    and line_text[pos] == PAIRS[line_text[pos - 1]]
                ):
                    cursor.beginEditBlock()
                    cursor.setPosition(cursor.position() - 1)
                    cursor.setPosition(cursor.position() + 2, QTextCursor.MoveMode.KeepAnchor)
                    cursor.removeSelectedText()
                    cursor.endEditBlock()
                    self.setTextCursor(cursor)
                    event.accept()
                    return

        if key == int(Qt.Key.Key_D) and ctrl and not shift and not alt:
            if self.add_next_occurrence():
                event.accept()
                return

        if mods & Qt.KeyboardModifier.ControlModifier and mods & Qt.KeyboardModifier.ShiftModifier:
            if key == int(Qt.Key.Key_BracketLeft):
                self.fold_at_cursor(True)
                event.accept()
                return
            if key == int(Qt.Key.Key_BracketRight):
                self.fold_at_cursor(False)
                event.accept()
                return

        if key == int(Qt.Key.Key_F2):
            parent = self._owner_editor()
            if parent is not None:
                parent.rename_symbol()
            event.accept()
            return

        if key == int(Qt.Key.Key_F3):
            parent = self._owner_editor()
            if parent is not None:
                if shift:
                    parent.find_prev()
                else:
                    parent.find_next()
            event.accept()
            return

        if (
            key == int(Qt.Key.Key_F)
            and mods & Qt.KeyboardModifier.ShiftModifier
            and mods & Qt.KeyboardModifier.AltModifier
        ):
            parent = self._owner_editor()
            if parent is not None:
                parent.format_document()
            event.accept()
            return

        # Auto-indent: keep the current indentation, add one level after a block opener
        if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
            cursor = self.textCursor()
            block_text = cursor.block().text()
            pos = cursor.positionInBlock()
            line = block_text[:pos]
            after = block_text[pos:]
            base_indent = line[: len(line) - len(line.lstrip())]
            unit = "\t" if self._use_tabs else " " * self._indent_width()
            opener = line.rstrip()[-1:] if line.rstrip() else ""
            if opener in PAIRS and after.startswith(PAIRS[opener]):
                cursor.beginEditBlock()
                cursor.insertText(f"\n{base_indent}{unit}\n{base_indent}")
                cursor.endEditBlock()
                cursor.setPosition(cursor.position() - 1 - len(base_indent))
                self.setTextCursor(cursor)
                return
            indent = base_indent
            if line.rstrip().endswith((":", "{", "[", "(")):
                indent += unit
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return

        if text and text in ")]}" and not ctrl and not alt and not meta:
            cursor = self.textCursor()
            line = cursor.block().text()[: cursor.positionInBlock()]
            if line and not line.strip():
                width = self._indent_width()
                if line.endswith("\t"):
                    replacement = line[:-1]
                else:
                    remove = min(width, len(line))
                    replacement = line[: len(line) - remove]
                cursor.beginEditBlock()
                cursor.setPosition(cursor.block().position())
                cursor.setPosition(cursor.block().position() + len(line), QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(replacement)
                cursor.endEditBlock()
                self.setTextCursor(cursor)

        if text and text in PAIRS and self._auto_closing_brackets:
            cursor = self.textCursor()
            if cursor.hasSelection():
                selected = cursor.selectedText()
                cursor.insertText(f"{text}{selected}{PAIRS[text]}")
                return
            if text in ('"', "'"):
                after = cursor.block().text()[cursor.positionInBlock(): cursor.positionInBlock() + 1]
                if after == text:
                    cursor.movePosition(QTextCursor.MoveOperation.Right)
                    self.setTextCursor(cursor)
                    return
            super().keyPressEvent(event)
            self.insertPlainText(PAIRS[text])
            cursor = self.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)
            return

        # Shift+Tab / Backtab outdents the current line or selection
        if key == int(Qt.Key.Key_Backtab) or (
            key == int(Qt.Key.Key_Tab) and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            parent = self._owner_editor()
            if parent is not None:
                parent.outdent_lines()
                event.accept()
                return

        # Tab indents a multi-line selection, or inserts a tab/spaces otherwise
        if key == int(Qt.Key.Key_Tab) and not event.modifiers():
            cursor = self.textCursor()
            spans_blocks = bool(
                cursor.hasSelection()
                and self.document().findBlock(cursor.selectionStart())
                != self.document().findBlock(cursor.selectionEnd())
            )
            if spans_blocks:
                parent = self._owner_editor()
                if parent is not None:
                    parent.indent_lines()
                    event.accept()
                    return
            self.insertPlainText("\t" if self._use_tabs else " " * int(self.tabStopDistance()))
            return

        super().keyPressEvent(event)
        self._ensure_visible_cursor()

    def _ensure_visible_cursor(self) -> None:
        """Move the caret out of a folded (hidden) block after navigation."""
        cursor = self.textCursor()
        block = cursor.block()
        if not block.isValid() or block.isVisible():
            return
        probe = block.previous()
        while probe.isValid() and not probe.isVisible():
            probe = probe.previous()
        if not probe.isValid():
            probe = block.next()
            while probe.isValid() and not probe.isVisible():
                probe = probe.next()
        if probe.isValid():
            target = QTextCursor(probe)
            target.movePosition(QTextCursor.MoveOperation.EndOfBlock)
            self.setTextCursor(target)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._update_debug_tooltip(event)
        if (
            self._alt_click_pos is not None
            and self._alt_click_anchor is not None
            and event.buttons() & Qt.MouseButton.LeftButton
        ):
            pos = event.position() if hasattr(event, "position") else event.pos()
            point = pos.toPoint() if hasattr(pos, "toPoint") else pos
            anchor = self._alt_click_anchor
            origin = self._alt_click_point or (float(point.x()), float(point.y()))
            dx = float(point.x()) - origin[0]
            dy = float(point.y()) - origin[1]
            if dx * dx + dy * dy >= 16.0:
                cursor = self.cursorForPosition(point)
                self._alt_click_pos = None
                self._alt_click_anchor = None
                self._alt_click_point = None
                self._extra_ranges = []
                self._box_anchor = anchor
                self._update_box_range(
                    anchor[0], anchor[1], cursor.blockNumber(), cursor.positionInBlock()
                )
            event.accept()
            return
        if self._box_anchor is not None and event.buttons() & Qt.MouseButton.LeftButton:
            pos = event.position() if hasattr(event, "position") else event.pos()
            point = pos.toPoint() if hasattr(pos, "toPoint") else pos
            cursor = self.cursorForPosition(point)
            start_block, start_col = self._box_anchor
            self._update_box_range(
                start_block, start_col, cursor.blockNumber(), cursor.positionInBlock()
            )
            event.accept()
            return
        super().mouseMoveEvent(event)

    def _update_box_range(
        self, start_block: int, start_col: int, end_block: int, end_col: int
    ) -> None:
        low_line, high_line = sorted((start_block, end_block))
        low_col, high_col = sorted((start_col, end_col))
        self._box_range = (low_line, low_col, high_line, high_col)
        self._extra_ranges = []
        self.viewport().update()

    def clear_box_selection(self) -> None:
        if self._box_range is not None:
            self._box_range = None
            self.viewport().update()

    def _box_segments(self) -> list[tuple[int, int, int]]:
        if self._box_range is None:
            return []
        low, low_col, high, high_col = self._box_range
        doc = self.document()
        segments: list[tuple[int, int, int]] = []
        for number in range(low, high + 1):
            block = doc.findBlockByNumber(number)
            if not block.isValid() or not block.isVisible():
                continue
            start = block.position() + min(low_col, len(block.text()))
            end = block.position() + min(high_col, len(block.text()))
            segments.append((number, start, end))
        return segments

    def box_selection_text(self) -> str:
        doc = self.document()
        lines: list[str] = []
        for _number, start, end in self._box_segments():
            cursor = QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            lines.append(cursor.selectedText())
        return "\n".join(lines)

    def _box_apply_text(self, text: str) -> None:
        segments = self._box_segments()
        if not segments:
            self.clear_box_selection()
            return
        doc = self.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for _number, start, end in reversed(segments):
            cursor = QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(text)
        edit.endEditBlock()
        first_start = segments[0][1]
        self._box_range = None
        cursor = QTextCursor(doc)
        cursor.setPosition(min(first_start + len(text), len(self.toPlainText())))
        self.setTextCursor(cursor)
        self.viewport().update()

    def _box_delete(self, backspace: bool) -> None:
        segments = self._box_segments()
        if not segments:
            self.clear_box_selection()
            return
        doc = self.document()
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for number, start, end in reversed(segments):
            block = doc.findBlockByNumber(number)
            cur_start, cur_end = start, end
            if cur_start == cur_end:
                if backspace:
                    if cur_start > block.position():
                        cur_start -= 1
                elif cur_end < block.position() + len(block.text()):
                    cur_end += 1
            if cur_end > cur_start:
                cursor = QTextCursor(doc)
                cursor.setPosition(cur_start)
                cursor.setPosition(cur_end, QTextCursor.MoveMode.KeepAnchor)
                cursor.removeSelectedText()
        edit.endEditBlock()
        first_start = segments[0][1]
        self._box_range = None
        cursor = QTextCursor(doc)
        cursor.setPosition(min(first_start, len(self.toPlainText())))
        self.setTextCursor(cursor)
        self.viewport().update()

    def _paint_box_selection(self) -> None:
        if self._box_range is None:
            return
        low, low_col, high, high_col = self._box_range
        doc = self.document()
        first = doc.findBlockByNumber(low)
        last = doc.findBlockByNumber(high)
        if not first.isValid() or not last.isValid():
            return
        start_cursor = QTextCursor(first)
        start_cursor.setPosition(first.position() + min(low_col, len(first.text())))
        end_cursor = QTextCursor(last)
        end_cursor.setPosition(last.position() + min(high_col, len(last.text())))
        start_rect = self.cursorRect(start_cursor)
        end_rect = self.cursorRect(end_cursor)
        left = min(start_rect.x(), end_rect.x())
        right = max(start_rect.x(), end_rect.x())
        if right - left < 2:
            right = left + 2
        rect = QRectF(
            left,
            start_rect.y(),
            right - left,
            end_rect.y() + end_rect.height() - start_rect.y(),
        )
        painter = QPainter(self.viewport())
        fill = QColor(str(self._tokens.get("accent", "#6c94f5")))
        fill.setAlpha(70)
        painter.fillRect(rect, fill)
        painter.end()

    def _set_box_cursors(self, start_block: int, end_block: int, column: int) -> None:
        doc = self.document()
        low, high = sorted((start_block, end_block))
        positions: list[int] = []
        for number in range(low, high + 1):
            block = doc.findBlockByNumber(number)
            if not block.isValid() or not block.isVisible():
                continue
            positions.append(block.position() + min(column, len(block.text())))
        if not positions:
            return
        main = QTextCursor(doc)
        main.setPosition(positions[0])
        self.setTextCursor(main)
        self._extra_ranges = [(position, position) for position in positions[1:]]
        self._multi_word = ""
        self.viewport().update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._alt_click_pos is not None and event.button() == Qt.MouseButton.LeftButton:
            pos = self._alt_click_pos
            self._alt_click_pos = None
            self._alt_click_anchor = None
            self._alt_click_point = None
            self.add_cursor_at(pos)
            event.accept()
            return
        if self._box_anchor is not None and event.button() == Qt.MouseButton.LeftButton:
            self._box_anchor = None
            event.accept()
            return
        # Ctrl+click: go to definition via LSP.
        if event.button() == Qt.MouseButton.LeftButton and \
                event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            cursor = self.cursorForPosition(event.pos())
            block = cursor.block()
            line = block.blockNumber()  # 0-based
            column = cursor.positionInBlock()  # 0-based
            parent_editor = self.parent()
            if isinstance(parent_editor, CodeEditor):
                parent_editor.goto_definition(line, column)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event):  # noqa: N802
        menu = self.createStandardContextMenu()
        parent_editor = self.parent()
        if isinstance(parent_editor, CodeEditor):
            menu.addSeparator()
            cursor_pos = self.textCursor()
            line = cursor_pos.blockNumber()
            column = cursor_pos.positionInBlock()
            goto_action = QAction("Go to Definition", menu)
            goto_action.triggered.connect(
                lambda _checked=False, ed=parent_editor, ln=line, col=column: ed.goto_definition(ln, col)
            )
            menu.addAction(goto_action)
            comment_action = QAction("Toggle Line Comment", menu)
            comment_action.triggered.connect(lambda _checked=False, ed=parent_editor: ed.toggle_line_comment())
            menu.addAction(comment_action)
            rename_action = QAction("Rename Symbol", menu)
            rename_action.triggered.connect(lambda _checked=False, ed=parent_editor: ed.rename_symbol())
            menu.addAction(rename_action)
            format_action = QAction("Format Document", menu)
            format_action.triggered.connect(lambda _checked=False, ed=parent_editor: ed.format_document())
            menu.addAction(format_action)
            menu.addSeparator()
            ai_menu = menu.addMenu("Agent Actions")
            actions = [
                ("Explain with Agent", "explain"),
                ("Review for Bugs", "review"),
                ("Refactor Code", "refactor"),
                ("Fix this Error", "fix"),
                ("Generate Unit Tests", "tests"),
                ("Optimize Function", "optimize"),
                ("Add Documentation", "docs"),
                ("Propose a Fix", "apply"),
                ("Explain Diagnostics", "diagnostics"),
                ("Multi-file Edit with Agent", "multi_file"),
            ]
            for label, action_id in actions:
                act = QAction(label, menu)
                act.triggered.connect(
                    lambda _checked=False, aid=action_id, ed=parent_editor: ed._emit_ai_action(aid)
                )
                ai_menu.addAction(act)
        menu.exec(event.globalPos())


class _BreadcrumbBar(QWidget):
    """VS Code-style path + symbol breadcrumb above the editor surface."""

    symbol_activated = Signal(int)
    directory_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("breadcrumbBar")
        self.setVisible(False)
        self._symbol_provider = None
        self._cursor_line = 1
        self._symbol_button: QToolButton | None = None
        self._symbol_menu: QMenu | None = None
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(12, 2, 12, 2)
        self._row.setSpacing(4)
        self._row.addStretch(1)

    def set_symbol_provider(self, provider) -> None:
        self._symbol_provider = provider
        self._update_symbol_label()

    def set_cursor_line(self, line: int) -> None:
        self._cursor_line = max(1, int(line or 1))
        self._update_symbol_label()

    def _symbols(self) -> list[tuple[str, int, str]]:
        provider = getattr(self, "_symbol_provider", None)
        if not callable(provider):
            return []
        try:
            return list(provider())
        except Exception:
            return []

    def _current_symbol_name(self) -> str:
        current = ""
        for name, line, _kind in self._symbols():
            if int(line) <= self._cursor_line:
                current = str(name)
            else:
                break
        return current

    def _update_symbol_label(self) -> None:
        button = getattr(self, "_symbol_button", None)
        if button is None:
            return
        name = self._current_symbol_name()
        button.setText(name if name else "Symbols")
        button.setToolTip(
            f"Current symbol: {name}\nClick to jump to a symbol (Ctrl+Shift+O)"
            if name
            else "Go to Symbol in Editor (Ctrl+Shift+O)"
        )

    def _populate_symbol_menu(self) -> None:
        menu = getattr(self, "_symbol_menu", None)
        if menu is None:
            return
        menu.clear()
        symbols = self._symbols()
        if not symbols:
            action = menu.addAction("No symbols in this file")
            action.setEnabled(False)
            return
        for name, line, kind in symbols:
            indent = "    " if kind == "method" else ""
            action = menu.addAction(f"{indent}{name}   :{line}")
            action.triggered.connect(lambda _checked=False, ln=int(line): self.symbol_activated.emit(ln))

    def show_symbol_menu(self) -> None:
        button = getattr(self, "_symbol_button", None)
        menu = getattr(self, "_symbol_menu", None)
        if button is not None and menu is not None:
            self._populate_symbol_menu()
            menu.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _add_symbol_button(self) -> None:
        if self._symbol_button is not None:
            try:
                self._row.removeWidget(self._symbol_button)
            except Exception:
                pass
            self._symbol_button.deleteLater()
            self._symbol_button = None
        sep = QLabel("")
        sep.setFixedSize(10, 10)
        sep_icon = ui_icon("chevron_right", muted_color(), size=10)
        if not sep_icon.isNull():
            sep.setPixmap(sep_icon.pixmap(10, 10))
        self._row.insertWidget(self._row.count() - 1, sep)

        button = QToolButton(self)
        button.setObjectName("breadcrumbSymbol")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        menu.aboutToShow.connect(self._populate_symbol_menu)
        button.setMenu(menu)
        button.clicked.connect(self._populate_symbol_menu)
        self._symbol_menu = menu
        self._symbol_button = button
        self._row.insertWidget(self._row.count() - 1, button)
        self._update_symbol_label()

    def set_path(self, path: str, root: str = "") -> None:
        while self._row.count() > 1:
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._symbol_button = None
        self._symbol_menu = None
        self.setVisible(bool(path))
        if not path:
            return
        segments = self._segments(path, root)
        for index, segment in enumerate(segments):
            if index:
                sep = QLabel("")
                sep.setFixedSize(10, 10)
                sep_icon = ui_icon("chevron_right", muted_color(), size=10)
                if not sep_icon.isNull():
                    sep.setPixmap(sep_icon.pixmap(10, 10))
                self._row.insertWidget(self._row.count() - 1, sep)
            is_file = index == len(segments) - 1
            if is_file:
                file_icon_pm = file_icon(path, 14).pixmap(14, 14)
                if not file_icon_pm.isNull():
                    holder = QWidget()
                    holder_layout = QHBoxLayout(holder)
                    holder_layout.setContentsMargins(0, 0, 0, 0)
                    holder_layout.setSpacing(4)
                    icon_label = QLabel("")
                    icon_label.setPixmap(file_icon_pm)
                    icon_label.setFixedSize(14, 14)
                    holder_layout.addWidget(icon_label)
                    name_label = QLabel(segment)
                    name_label.setObjectName("breadcrumbFile")
                    name_label.setToolTip(path)
                    holder_layout.addWidget(name_label)
                    self._row.insertWidget(self._row.count() - 1, holder)
                    continue
            if is_file:
                label = QLabel(segment)
                label.setObjectName("breadcrumbFile")
                label.setToolTip(path)
                self._row.insertWidget(self._row.count() - 1, label)
                continue
            depth = (len(segments) - 2) - index
            try:
                directory = Path(path).parents[max(0, depth)]
            except (IndexError, ValueError):
                directory = Path(path).parent
            button = QToolButton()
            button.setObjectName("breadcrumbSegment")
            button.setText(segment)
            button.setToolTip(str(directory))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoRaise(True)
            button.clicked.connect(
                lambda _checked=False, d=str(directory): self.directory_clicked.emit(d)
            )
            self._row.insertWidget(self._row.count() - 1, button)
        self._add_symbol_button()

    @staticmethod
    def _segments(path: str, root: str) -> list[str]:
        target = Path(path)
        rel = None
        if root:
            try:
                rel = target.resolve().relative_to(Path(root).resolve())
            except (OSError, ValueError):
                rel = None
        if rel is not None and rel.parts:
            return list(rel.parts)
        anchor = target.anchor
        parts = [part for part in target.parts if part not in (anchor, "")]
        return parts[-4:] if len(parts) > 4 else parts


class CodeEditor(QWidget):
    """Tab content widget: text area + optional find bar."""

    text_changed = Signal()
    cursor_position_changed = Signal(int, int)
    save_requested = Signal()
    save_as_requested = Signal()
    ai_action_requested = Signal(str, str, str)  # action, file_path, code
    breakpoint_toggled = Signal(str, int, bool)  # file_path, line, enabled
    file_activated = Signal(str)
    files_dropped = Signal(list)
    definition_reached = Signal(str, int, int)  # file_path, line, column
    lsp_diagnostics_ready = Signal(str, object)
    engine_fallback = Signal(str)

    def __init__(
        self,
        path: str | None = None,
        parent: QWidget | None = None,
        tokens: dict | None = None,
        workspace_root: str | None = None,
        engine: str = "auto",
    ) -> None:
        super().__init__(parent)
        self.path = path
        self.encoding = "utf-8"
        self._eol = "\n"
        self._use_tabs = False
        self._language_override = ""
        self._workspace_root = workspace_root or ""
        self._dirty = False
        self._tokens = tokens or DEFAULT_TOKENS
        self._engine_preference = (engine or "auto").lower()
        self._monaco: MonacoEditorWidget | None = None
        self._monaco_failed = False
        self._monaco_error = ""
        self._text_cache = ""
        self._cursor_cache = {"line": 1, "column": 1}
        self._selection_cache = {
            "startLine": 1,
            "startColumn": 1,
            "endLine": 1,
            "endColumn": 1,
            "text": "",
        }
        self._pending_ai_edits: list[dict[str, Any]] = []
        self._completion_settings = {
            "enabled": True,
            "model": DEFAULT_COMPLETION_MODEL,
            "base_url": DEFAULT_COMPLETION_BASE_URL,
            "suppressed": None,
        }
        self._monaco_completion_controller = InlineCompletionController(
            make_ollama_fim_poster(DEFAULT_COMPLETION_BASE_URL), DEFAULT_COMPLETION_MODEL
        )
        self._monaco_completion_timer = QTimer(self)
        self._monaco_completion_timer.setSingleShot(True)
        self._monaco_completion_timer.setInterval(400)
        self._monaco_completion_timer.timeout.connect(self._request_monaco_completion)
        self._monaco_completion_worker: _CompletionWorker | None = None
        self._monaco_completion_anchor: tuple[int, int, int, int] | None = None
        self._monaco_ghost_text = ""
        self._hover_coords = (1, 1)
        self._hover_worker: _HoverWorker | None = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setSingleShot(True)
        self._hover_timer.setInterval(350)
        self._hover_timer.timeout.connect(self._request_lsp_hover)
        self._git_baseline: str | None = None
        self._git_baseline_path = ""
        self._git_gutter_timer = QTimer(self)
        self._git_gutter_timer.setSingleShot(True)
        self._git_gutter_timer.setInterval(350)
        self._git_gutter_timer.timeout.connect(self._update_git_markers)
        self._inline_selection = {
            "startLine": 1,
            "startColumn": 1,
            "endLine": 1,
            "endColumn": 1,
            "text": "",
        }
        self._lsp_lock = threading.Lock()
        self._lsp_supervisor = None
        self._highlighter: PygmentsHighlighter | None = None
        self._bracket_colorization = True
        self._lsp_client: LSPClient | None = None
        self._lsp_change_timer = QTimer(self)
        self._lsp_change_timer.setSingleShot(True)
        self._lsp_change_timer.setInterval(800)
        self._lsp_change_timer.timeout.connect(self._send_lsp_change)
        self._build_ui()
        self.editor.hover_requested.connect(self._schedule_lsp_hover)
        self.editor.textChanged.connect(self._git_gutter_timer.start)
        self.lsp_diagnostics_ready.connect(self._push_monaco_diagnostics)
        self.apply_theme(self._tokens)
        if path:
            self.load(path)
        elif self._should_use_monaco():
            self._ensure_monaco()

    inline_edit_requested = Signal(str, str)

    # -- breakpoints -------------------------------------------------------
    def set_breakpoints(self, lines) -> None:
        self.editor.set_breakpoints(lines)

    def breakpoint_lines(self) -> list[int]:
        return self.editor.breakpoint_lines()

    def toggle_breakpoint(self, line: int | None = None) -> bool:
        if line is None:
            line = self.editor.textCursor().blockNumber() + 1
        enabled = self.editor.toggle_breakpoint(int(line))
        self.breakpoint_toggled.emit(str(self.path or ""), int(line), enabled)
        return enabled

    def set_debug_variables(self, variables: dict | None, line: int | None = None) -> None:
        """Expose paused-frame locals as editor hover and inline values."""
        self.editor.set_debug_variables(variables, line)

    def fold_at_cursor(self) -> bool:
        return self.editor.fold_at_cursor(True)

    def unfold_at_cursor(self) -> bool:
        return self.editor.fold_at_cursor(False)

    def fold_all(self) -> int:
        return self.editor.fold_all()

    def unfold_all(self) -> None:
        self.editor.unfold_all()

    def set_render_whitespace(self, enabled: bool) -> None:
        self.editor.set_render_whitespace(enabled)

    def renders_whitespace(self) -> bool:
        return self.editor.renders_whitespace()

    def set_indent_guides(self, enabled: bool) -> None:
        self.editor.set_indent_guides(enabled)

    def shows_indent_guides(self) -> bool:
        return self.editor.shows_indent_guides()

    def set_auto_closing_brackets(self, enabled: bool) -> None:
        self.editor.set_auto_closing_brackets(enabled)

    def auto_closes_brackets(self) -> bool:
        return self.editor.auto_closes_brackets()

    def set_minimap_visible(self, visible: bool) -> None:
        minimap = getattr(self, "minimap", None)
        if minimap is not None:
            minimap.setVisible(bool(visible))

    def minimap_is_visible(self) -> bool:
        minimap = getattr(self, "minimap", None)
        return bool(minimap is not None and not minimap.isHidden())

    def set_rulers(self, enabled: bool) -> None:
        self.editor.set_rulers(enabled)

    def shows_rulers(self) -> bool:
        return self.editor.shows_rulers()

    def transform_uppercase(self) -> bool:
        return self.editor.transform_selection("upper")

    def transform_lowercase(self) -> bool:
        return self.editor.transform_selection("lower")

    def transform_titlecase(self) -> bool:
        return self.editor.transform_selection("title")

    def select_line(self) -> bool:
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        if not cursor.hasSelection():
            return False
        self.editor.setTextCursor(cursor)
        return True

    def transform_snake_case(self) -> bool:
        return self.editor.transform_selection("snake")

    def transform_kebab_case(self) -> bool:
        return self.editor.transform_selection("kebab")

    def transform_camel_case(self) -> bool:
        return self.editor.transform_selection("camel")

    def transform_pascal_case(self) -> bool:
        return self.editor.transform_selection("pascal")

    def sort_lines_ascending(self) -> bool:
        return self.editor.sort_selection_lines(False)

    def sort_lines_descending(self) -> bool:
        return self.editor.sort_selection_lines(True)

    def trim_trailing_whitespace(self) -> int:
        return self.editor.trim_trailing_whitespace()

    def ensure_final_newline(self) -> bool:
        text = self.editor.toPlainText()
        if not text or text.endswith("\n"):
            return False
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText("\n")
        self.editor.setTextCursor(cursor)
        return True

    def detect_indentation(self) -> tuple[int, bool] | None:
        lines = self.editor.toPlainText().splitlines()
        tab_lines = sum(1 for line in lines if line.startswith("\t") and line.strip())
        space_indents = [
            len(line) - len(line.lstrip(" "))
            for line in lines
            if line.startswith(" ") and line.strip()
        ]
        if tab_lines and tab_lines >= len(space_indents):
            width = self.tab_width()
            self.set_use_tabs(True)
            self.set_tab_width(width)
            return width, True
        if space_indents:
            width = max(1, min(min(space_indents), 8))
            self.set_use_tabs(False)
            self.set_tab_width(width)
            return width, False
        return None

    # -- AI inline edit (Cursor Ctrl+K) -----------------------------------
    def _ensure_inline_widgets(self) -> None:
        if getattr(self, "_inline_prompt", None) is None:
            self._inline_prompt = _InlinePromptBar(self)
            self._inline_prompt.submitted.connect(self._on_inline_submit)
        if getattr(self, "_inline_preview", None) is None:
            self._inline_preview = _InlineDiffPreview(self._tokens, self)
            self._inline_preview.accepted.connect(self._handle_preview_accept)
            self._inline_preview.rejected.connect(self._handle_preview_reject)
        if getattr(self, "_inline_shortcut", None) is None and QShortcut is not None:
            self._inline_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
            self._inline_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            self._inline_shortcut.activated.connect(self.show_inline_prompt)

    def show_inline_prompt(self) -> None:
        """Open the inline prompt anchored to the current selection."""
        self._ensure_inline_widgets()
        if self.engine_name() == "monaco":
            selection = self.get_selection()
            self._inline_selection = selection
            self._inline_old = selection.get("text") or self._current_line_text()
            self._inline_preview.hide()
            prompt = self._inline_prompt
            prompt.resize(max(self.width() - 24, 280), prompt.height())
            prompt.move(12, 8)
            prompt.show()
            prompt.raise_()
            prompt.input.setFocus()
            prompt.input.selectAll()
            return
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            self.editor.setTextCursor(cursor)
        self._inline_anchor = (cursor.selectionStart(), cursor.selectionEnd())
        self._inline_old = cursor.selectedText().replace(chr(0x2029), chr(10))
        self._inline_preview.hide()
        prompt = self._inline_prompt
        prompt.resize(max(self.width() - 24, 280), prompt.height())
        prompt.move(12, self.editor.y() + 6)
        prompt.show()
        prompt.raise_()
        prompt.input.setFocus()
        prompt.input.selectAll()

    def _current_line_text(self) -> str:
        line = int(self.get_cursor_position().get("line", 1))
        lines = self.text().splitlines()
        if 1 <= line <= len(lines):
            return lines[line - 1]
        return ""

    def _on_inline_submit(self, instruction: str) -> None:
        self._inline_prompt.hide()
        self.inline_edit_requested.emit(instruction, self._inline_old or "")

    def show_inline_diff(self, new_text: str) -> None:
        """Show the in-place unified diff for the pending AI edit."""
        import difflib

        self._ensure_inline_widgets()
        self._inline_new = new_text
        old_lines = (self._inline_old or "").splitlines() or [""]
        new_lines = (new_text or "").splitlines() or [""]
        diff = chr(10).join(
            difflib.unified_diff(
                old_lines, new_lines, fromfile="current", tofile="ai edit", lineterm=""
            )
        )
        if not diff.strip():
            self._dismiss_inline()
            return
        preview = self._inline_preview
        preview.set_diff(diff)
        preview.resize(max(self.width() - 24, 320), preview.sizeHint().height())
        preview.move(12, self.editor.y() + 6)
        preview.show()
        preview.raise_()

    def _accept_inline_edit(self) -> None:
        if self.engine_name() == "monaco":
            selection = getattr(self, "_inline_selection", None) or {}
            if selection.get("text"):
                range_info = {
                    "startLine": selection.get("startLine", 1),
                    "startColumn": selection.get("startColumn", 1),
                    "endLine": selection.get("endLine", selection.get("startLine", 1)),
                    "endColumn": selection.get("endColumn", selection.get("startColumn", 1)),
                }
            else:
                line = int(self.get_cursor_position().get("line", 1))
                lines = self.text().splitlines()
                content = lines[line - 1] if 1 <= line <= len(lines) else ""
                range_info = {
                    "startLine": line,
                    "startColumn": 1,
                    "endLine": line,
                    "endColumn": len(content) + 1,
                }
            self.apply_edits([{**range_info, "text": self._inline_new or ""}])
            self._dismiss_inline()
            return
        start, end = getattr(self, "_inline_anchor", (0, 0))
        cursor = self.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(self._inline_new or "")
        self._dismiss_inline()

    def _dismiss_inline(self) -> None:
        self._inline_preview.hide()
        self._inline_prompt.hide()

    def _handle_preview_accept(self) -> None:
        if self._pending_ai_edits:
            self.accept_preview()
        else:
            self._accept_inline_edit()

    def _handle_preview_reject(self) -> None:
        if self._pending_ai_edits:
            self.reject_preview()
            self._dismiss_inline()
        else:
            self._dismiss_inline()

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.editor.apply_theme(tokens)
        if self._highlighter is not None:
            self._highlighter.set_colors(tokens["syntax"])
        preview = getattr(self, "_inline_preview", None)
        if preview is not None:
            preview.set_tokens(tokens)
        minimap = getattr(self, "minimap", None)
        if minimap is not None:
            minimap.set_tokens(tokens)
        monaco = getattr(self, "_monaco", None)
        if monaco is not None:
            monaco.set_theme(tokens)

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._root_layout = layout

        self.breadcrumb = _BreadcrumbBar(self)
        self.breadcrumb.set_symbol_provider(self._breadcrumb_symbols)
        self.breadcrumb.symbol_activated.connect(self.goto_line)
        self.breadcrumb.directory_clicked.connect(self._show_breadcrumb_directory)
        layout.addWidget(self.breadcrumb)

        self.find_bar = self._build_find_bar()
        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        self.editor = CodeEditorWidget(self)
        self._definition_peek = None
        self.editor.textChanged.connect(self._on_changed)
        self.editor.cursorPositionChanged.connect(self._emit_cursor)
        self.editor.cursorPositionChanged.connect(self._hide_definition_peek)
        self.editor.breakpoint_clicked.connect(self.toggle_breakpoint)
        self.editor.files_dropped.connect(self.files_dropped.emit)
        self.minimap = CodeMinimap(self.editor, self._tokens, self)
        editor_row = QWidget(self)
        editor_h = QHBoxLayout(editor_row)
        editor_h.setContentsMargins(0, 0, 0, 0)
        editor_h.setSpacing(0)
        editor_h.addWidget(self.editor, 1)
        editor_h.addWidget(self.minimap)
        self._editor_row = editor_row
        layout.addWidget(editor_row, 1)

        if HAVE_PYGMENTS:
            self._highlighter = PygmentsHighlighter(self.editor.document(), self.path)
            self._highlighter.set_bracket_colors(self._bracket_colorization)

    # -- engine selection / Monaco host ---------------------------------
    def _should_use_monaco(self) -> bool:
        if self._engine_preference == "native":
            return False
        if self._monaco_failed:
            return False
        if self._engine_preference == "monaco":
            return monaco_available()
        return monaco_available()

    def _ensure_monaco(self) -> MonacoEditorWidget | None:
        if self._monaco is not None:
            return self._monaco
        if not self._should_use_monaco():
            return None
        widget = MonacoEditorWidget(
            path=self.path or "",
            text=self._text_cache or self.editor.toPlainText(),
            language=_monaco_language(self.path or ""),
            tokens=self._tokens,
            lsp_handler=self._monaco_lsp_request,
            parent=self,
        )
        widget.ready.connect(self._on_monaco_ready)
        widget.text_changed.connect(self._on_monaco_text_changed)
        widget.cursor_changed.connect(self._on_monaco_cursor)
        widget.save_requested.connect(self._on_monaco_save_requested)
        widget.save_as_requested.connect(self.save_as_requested.emit)
        widget.inline_edit_requested.connect(self._on_monaco_inline_action)
        widget.action_requested.connect(self._on_monaco_action)
        widget.apply_edits_requested.connect(self._on_monaco_apply_edits_requested)
        widget.failed.connect(self._on_monaco_failed)
        self._monaco = widget
        index = self._root_layout.indexOf(self._editor_row)
        self._root_layout.insertWidget(max(0, index), widget, 1)
        self._editor_row.hide()
        self.find_bar.hide()
        self._send_editor_preferences()
        return widget

    def _send_editor_preferences(self) -> None:
        monaco = self._monaco
        if monaco is None:
            return
        family, size = self.editor.font().family(), self.editor.font().pointSize()
        monaco.set_options(
            {
                "fontFamily": family,
                "fontSize": max(9, int(size or 11)),
                "tabSize": self.tab_width(),
                "wordWrap": self.editor.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth,
            }
        )

    def _on_monaco_ready(self) -> None:
        if self._monaco is None:
            return
        self._monaco.set_theme(self._tokens)
        self._send_editor_preferences()
        self._push_monaco_diagnostics(self.path or "", self.lsp_diagnostics())

    def _on_monaco_text_changed(self, text: str) -> None:
        self._text_cache = text
        self._dirty = True
        self._monaco_ghost_text = ""
        if self._monaco is not None:
            self._monaco.clear_ghost_text()
        self._monaco_completion_controller.invalidate()
        self._monaco_completion_timer.stop()
        self._schedule_monaco_completion()
        self.text_changed.emit()
        self._lsp_change_timer.start()

    def _on_monaco_cursor(self, line: int, column: int) -> None:
        self._cursor_cache = {"line": line, "column": column}
        if self._monaco is not None:
            self._selection_cache = self._monaco.selection()
        self._monaco_completion_controller.invalidate()
        self._monaco_completion_timer.stop()
        self._schedule_monaco_completion()
        self.cursor_position_changed.emit(line, column)

    def _monaco_prefix_and_suffix(self) -> tuple[str, str]:
        text = self.text()
        cursor = self.get_cursor_position()
        line = max(1, int(cursor.get("line", 1)))
        column = max(1, int(cursor.get("column", 1)))
        lines = text.splitlines(keepends=True)
        offset = 0
        if lines:
            safe_line = min(line, len(lines))
            offset = sum(len(item) for item in lines[: safe_line - 1])
            content = lines[safe_line - 1].rstrip("\r\n")
            offset += max(0, min(column - 1, len(content)))
        return text[:offset], text[offset:]

    def _schedule_monaco_completion(self) -> None:
        settings = self._completion_settings
        if not settings.get("enabled"):
            return
        suppressed = settings.get("suppressed")
        if callable(suppressed) and suppressed():
            return
        if self._selection_cache.get("text"):
            return
        prefix, suffix = self._monaco_prefix_and_suffix()
        if not (prefix.strip() or suffix.strip()):
            return
        request_id = self._monaco_completion_controller.schedule(prefix, suffix, time.monotonic())
        if request_id is None:
            return
        self._monaco_completion_timer.start()

    def _request_monaco_completion(self) -> None:
        if self.engine_name() != "monaco" or self._monaco is None:
            return
        settings = self._completion_settings
        if not settings.get("enabled"):
            return
        suppressed = settings.get("suppressed")
        if callable(suppressed) and suppressed():
            return
        request = self._monaco_completion_controller.poll(time.monotonic())
        if request is None:
            return
        cursor = self.get_cursor_position()
        prefix, _suffix = self._monaco_prefix_and_suffix()
        coordinator = getattr(self, "_completion_coordinator", None)
        lease = None
        if coordinator is not None:
            try:
                lease = coordinator.acquire_helper(
                    "ghost_text",
                    key=f"monaco-ghost:{self.path}:{request.request_id}",
                    model=str(self._completion_settings.get("model", "")),
                    allow_during_agent=False,
                )
            except Exception:
                return
        self._monaco_completion_anchor = (
            request.request_id,
            int(cursor.get("line", 1)),
            int(cursor.get("column", 1)),
            len(prefix),
        )
        worker = _CompletionWorker(
            self._monaco_completion_controller,
            request,
            self,
            coordinator=coordinator,
            lease=lease,
        )
        worker.finished_with_result.connect(self._on_monaco_completion_finished)
        worker.finished.connect(worker.deleteLater)
        self._monaco_completion_worker = worker
        worker.start()

    def _on_monaco_completion_finished(self, request_id: int, raw: str) -> None:
        cleaned = self._monaco_completion_controller.accept_result(request_id, raw)
        if not cleaned or self._monaco is None:
            return
        cursor = self.get_cursor_position()
        prefix, _suffix = self._monaco_prefix_and_suffix()
        anchor = self._monaco_completion_anchor
        current = (
            request_id,
            int(cursor.get("line", 1)),
            int(cursor.get("column", 1)),
            len(prefix),
        )
        if anchor != current:
            return
        suppressed = self._completion_settings.get("suppressed")
        if callable(suppressed) and suppressed():
            return
        self._monaco_ghost_text = cleaned
        self._monaco.set_ghost_text(cleaned)

    def _on_monaco_save_requested(self, text: str) -> None:
        self._text_cache = text
        self.save_requested.emit()

    def _on_monaco_inline_action(self, action: str, code: str) -> None:
        if action == "inlineEdit":
            self._inline_old = code
            self._inline_selection = self.get_selection()
            self._ensure_inline_widgets()
            prompt = self._inline_prompt
            prompt.resize(max(self.width() - 24, 280), prompt.height())
            prompt.move(12, 8)
            prompt.show()
            prompt.raise_()
            prompt.input.setFocus()
            return
        if action == "explain":
            self.ai_action_requested.emit("explain", str(self.path or ""), code)
            return
        self._emit_ai_action(action)

    def _on_monaco_action(self, action: str, payload: str) -> None:
        if action == "navigationBlocked":
            self.engine_fallback.emit(f"Blocked external navigation: {payload}")
            return
        self.ai_action_requested.emit(action, str(self.path or ""), self.selected_or_all_text())

    def _on_monaco_apply_edits_requested(self, path: str, edits: list) -> None:
        tabs = self.parent()
        handler = getattr(tabs, "apply_edits_to_path", None)
        if callable(handler):
            handler(path, edits)

    def _on_monaco_failed(self, message: str) -> None:
        self._monaco_error = message
        self._monaco_failed = True
        self._recover_native(message)

    def _recover_native(self, message: str = "") -> None:
        """Return to the native editor after a WebEngine/Monaco failure."""
        text = self._text_cache or (self._monaco.text() if self._monaco is not None else "")
        monaco = self._monaco
        if monaco is not None:
            try:
                monaco.hide()
                monaco.shutdown()
                monaco.deleteLater()
            except Exception:
                pass
        self._monaco = None
        self._editor_row.show()
        if text and self.editor.toPlainText() != text:
            self.editor.blockSignals(True)
            self.editor.setPlainText(text)
            self.editor.blockSignals(False)
        if self._dirty:
            self.editor.document().setModified(True)
            self._dirty = True
        self.engine_fallback.emit(message or "Monaco unavailable; using native editor")

    def engine_name(self) -> str:
        if self._monaco is not None and not self._monaco_failed:
            return "monaco"
        return "native"

    def set_engine_mode(self, mode: str) -> None:
        mode = (mode or "auto").lower()
        self._engine_preference = mode
        if mode == "native":
            if self._monaco is not None:
                self._recover_native("Switched to native editor")
            return
        if mode in {"auto", "monaco"} and self._monaco is None and not self._monaco_failed:
            if self._should_use_monaco():
                self._ensure_monaco()
                if self._monaco is not None:
                    self._monaco.load(self.path or "", self.text(), _monaco_language(self.path or ""))

    def monaco_status(self) -> str:
        if self._monaco is not None:
            return self._monaco.describe()
        return monaco_status()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self._monaco is None and self._should_use_monaco():
            self._ensure_monaco()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj is getattr(self, "find_edit", None) and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Escape:
                bar = getattr(self, "find_bar", None)
                if bar is not None:
                    bar.setVisible(False)
                self.editor.setFocus()
                return True
            if (
                event.key() in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter))
                and event.modifiers() == Qt.KeyboardModifier.ShiftModifier
            ):
                self.find_prev()
                return True
            if (
                event.key() in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter))
                and event.modifiers() & Qt.KeyboardModifier.AltModifier
            ):
                self.select_all_find_matches()
                return True
        return super().eventFilter(obj, event)

    def _build_find_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("find_bar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        replace_row = QHBoxLayout()
        replace_row.setContentsMargins(0, 0, 0, 0)
        replace_row.setSpacing(6)

        muted = str(self._tokens.get("text_muted") or "#8b8e96")
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find in file…")
        self.find_edit.setAccessibleName("Find in file")
        self.find_edit.setMaximumWidth(260)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_edit.textChanged.connect(self._refresh_match_count)
        self.find_edit.installEventFilter(self)

        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with…")
        self.replace_edit.setAccessibleName("Replace with")
        self.replace_edit.setMaximumWidth(260)
        self.replace_edit.returnPressed.connect(self.replace_current)

        self.match_label = QLabel("")
        self.match_label.setObjectName("mutedLabel")

        self.find_case_button = self._find_option_button("Aa", "Match Case")
        self.find_word_button = self._find_option_button("ab", "Match Whole Word")
        self.find_regex_button = self._find_option_button(".*", "Use Regular Expression")
        self.find_preserve_button = self._find_option_button("AB", "Preserve Case")
        self.find_selection_button = self._find_option_button("Sel", "Find in Selection")
        self.find_selection_button.setAccessibleName("Find in Selection")
        self.find_selection_button.toggled.connect(self._reset_find_scope)
        self._find_scope = None

        prev_btn = QPushButton("")
        prev_btn.setObjectName("compactButton")
        prev_btn.setProperty("secondary", True)
        prev_btn.setFixedWidth(28)
        prev_icon = ui_icon("arrow_up", muted, size=14)
        prev_btn.setAccessibleName("Previous match")
        prev_btn.setToolTip("Previous match")
        if not prev_icon.isNull():
            prev_btn.setIcon(prev_icon)
            prev_btn.setIconSize(QSize(14, 14))
        prev_btn.clicked.connect(self.find_prev)
        next_btn = QPushButton("")
        next_btn.setObjectName("compactButton")
        next_btn.setProperty("secondary", True)
        next_btn.setFixedWidth(28)
        next_icon = ui_icon("arrow_down", muted, size=14)
        next_btn.setAccessibleName("Next match")
        next_btn.setToolTip("Next match")
        if not next_icon.isNull():
            next_btn.setIcon(next_icon)
            next_btn.setIconSize(QSize(14, 14))
        next_btn.clicked.connect(self.find_next)
        replace_btn = QPushButton("Replace")
        replace_btn.setObjectName("compactButton")
        replace_btn.setProperty("secondary", True)
        replace_btn.clicked.connect(self.replace_current)
        replace_all_btn = QPushButton("All")
        replace_all_btn.setObjectName("compactButton")
        replace_all_btn.setProperty("secondary", True)
        replace_all_btn.clicked.connect(self.replace_all)
        close_btn = QPushButton("")
        close_btn.setObjectName("compactButton")
        close_btn.setProperty("secondary", True)
        close_btn.setFixedWidth(28)
        close_icon = ui_icon("close", muted, size=14)
        close_btn.setAccessibleName("Close find bar")
        close_btn.setToolTip("Close find bar")
        if not close_icon.isNull():
            close_btn.setIcon(close_icon)
            close_btn.setIconSize(QSize(14, 14))
        close_btn.clicked.connect(lambda: self.find_bar.setVisible(False))

        for w in (
            self.find_edit,
            self.find_case_button,
            self.find_word_button,
            self.find_regex_button,
            self.find_preserve_button,
            self.find_selection_button,
            prev_btn,
            next_btn,
            self.match_label,
        ):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(close_btn)
        for w in (self.replace_edit, replace_btn, replace_all_btn):
            replace_row.addWidget(w)
        replace_row.addStretch(1)
        outer.addLayout(row)
        outer.addLayout(replace_row)
        return bar

    def _find_option_button(self, text: str, tip: str) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName("searchOptionButton")
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)
        btn.setCheckable(True)
        btn.setAutoRaise(True)
        btn.setFixedHeight(22)
        btn.toggled.connect(lambda _checked=False: self._refresh_match_count())
        return btn

    def _find_pattern(self):
        needle = self.find_edit.text()
        if not needle:
            return None
        case_sensitive = bool(getattr(self, "find_case_button", None) and self.find_case_button.isChecked())
        whole_word = bool(getattr(self, "find_word_button", None) and self.find_word_button.isChecked())
        use_regex = bool(getattr(self, "find_regex_button", None) and self.find_regex_button.isChecked())
        body = needle if use_regex else re.escape(needle)
        if whole_word:
            body = rf"\b(?:{body})\b"
        flags = 0 if case_sensitive else re.IGNORECASE
        try:
            return re.compile(body, flags)
        except re.error:
            return None

    # -- public API ----------------------------------------------------
    def toggle_find(self) -> None:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.run_action("actions.find")
            return
        visible = not self.find_bar.isVisible()
        self.find_bar.setVisible(visible)
        if visible:
            cursor = self.editor.textCursor()
            if cursor.hasSelection():
                self.find_edit.setText(cursor.selectedText())
            self.find_edit.setFocus()
            self.find_edit.selectAll()

    def toggle_replace(self) -> None:
        """Open the find bar with the replace field focused (VS Code Ctrl+H)."""
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.run_action("editor.action.startFindReplaceAction")
            return
        self.find_bar.setVisible(True)
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            self.find_edit.setText(cursor.selectedText())
        self.replace_edit.setFocus()
        self.replace_edit.selectAll()

    def select_all_find_matches(self) -> int:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.run_action("editor.action.selectAllMatches")
            return 0
        pattern = self._find_pattern()
        if pattern is None:
            return 0
        text = self.editor.toPlainText()
        bounds = self._find_scope_bounds()
        offset = bounds[0] if bounds is not None else 0
        scope = text[bounds[0]:bounds[1]] if bounds is not None else text
        spans = [(offset + match.start(), offset + match.end()) for match in pattern.finditer(scope)]
        if not spans:
            return 0
        cursor = self.editor.textCursor()
        cursor.setPosition(spans[0][0])
        cursor.setPosition(spans[0][1], QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        self.editor._extra_ranges = spans[1:]  # noqa: SLF001
        self.editor._multi_word = ""  # noqa: SLF001
        self.editor.viewport().update()
        self.match_label.setText(f"{len(spans)} selected")
        return len(spans)

    def find_next(self) -> None:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.run_action("editor.action.nextMatchFindAction")
            return
        self._do_find(backwards=False)

    def find_prev(self) -> None:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.run_action("editor.action.previousMatchFindAction")
            return
        self._do_find(backwards=True)

    def _reset_find_scope(self, *_args) -> None:
        self._find_scope = None
        self._refresh_match_count()

    def _find_scope_bounds(self):
        """"Return (start, end) of the selection when Find in Selection is on."""
        button = getattr(self, "find_selection_button", None)
        if not (button is not None and button.isChecked()):
            self._find_scope = None
            return None
        cursor = self.editor.textCursor()
        stored = getattr(self, "_find_scope", None)
        if cursor.hasSelection():
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            if stored is None or not (stored[0] <= start and end <= stored[1]):
                stored = (start, end)
            self._find_scope = stored
        return stored

    def _find_in_bounds(self, pattern, backwards: bool, bounds) -> bool:
        start, end = bounds
        doc = self.editor.document()
        expression = QRegularExpression(pattern.pattern)
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        current = self.editor.textCursor()
        if current.hasSelection() and start <= current.selectionStart() and current.selectionEnd() <= end:
            first = current.selectionStart() if backwards else current.selectionEnd()
        else:
            first = end if backwards else start
        for position in (first, end if backwards else start):
            cursor = QTextCursor(doc)
            cursor.setPosition(position)
            found = doc.find(expression, cursor, flags)
            if found is None or found.isNull():
                continue
            if start <= found.selectionStart() and found.selectionEnd() <= end:
                self.editor.setTextCursor(found)
                return True
        return False

    def _do_find(self, backwards: bool) -> None:
        pattern = self._find_pattern()
        if pattern is None:
            return
        bounds = self._find_scope_bounds()
        if bounds is not None and self._find_in_bounds(pattern, backwards, bounds):
            return
        if bounds is not None:
            return
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if not self.editor.find(QRegularExpression(pattern.pattern), flags):
            # wrap around
            cursor = self.editor.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start
            )
            self.editor.setTextCursor(cursor)
            self.editor.find(QRegularExpression(pattern.pattern), flags)

    def _refresh_match_count(self) -> None:
        needle = self.find_edit.text()
        if not needle:
            self.match_label.setText("")
            return
        pattern = self._find_pattern()
        if pattern is None:
            self.match_label.setText("Invalid pattern")
            return
        text = self.editor.toPlainText()
        bounds = self._find_scope_bounds()
        if bounds is not None:
            text = text[bounds[0]:bounds[1]]
        count = sum(1 for _ in pattern.finditer(text))
        self.match_label.setText(f"{count} match{'es' if count != 1 else ''}")

    def _replacement_for(self, match, replacement: str) -> str:
        """Build one replacement text: regex backrefs plus optional case matching."""
        result = replacement
        if self.find_regex_button.isChecked():
            try:
                result = match.expand(re.sub(r"\$(\d+)", r"\\\1", replacement))
            except Exception:
                result = replacement
        if self.find_preserve_button.isChecked():
            result = _preserve_case(match.group(0), result)
        return result

    def replace_current(self) -> None:
        pattern = self._find_pattern()
        cursor = self.editor.textCursor()
        if pattern is not None and cursor.hasSelection():
            selected = cursor.selectedText()
            match = pattern.fullmatch(selected)
            if match is not None:
                cursor.insertText(self._replacement_for(match, self.replace_edit.text()))
        self.find_next()

    def replace_all(self) -> None:
        replacement = self.replace_edit.text()
        pattern = self._find_pattern()
        if pattern is None:
            return
        bounds = self._find_scope_bounds()
        if bounds is not None:
            start, end = bounds
            scoped = self.editor.toPlainText()[start:end]
            new_text, count = pattern.subn(
                lambda match: self._replacement_for(match, replacement), scoped
            )
            if count:
                cursor = QTextCursor(self.editor.document())
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(new_text)
                self._find_scope = (start, start + len(new_text))
            self._refresh_match_count()
            return
        text = self.editor.toPlainText()
        new_text, count = pattern.subn(
            lambda match: self._replacement_for(match, replacement), text
        )
        if count:
            self.editor.setPlainText(new_text)
        self._refresh_match_count()

    # -- file IO -------------------------------------------------------
    def load(self, path: str) -> None:
        self.path = path
        self._update_breadcrumb()
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        text = ""
        try:
            data = Path(path).read_bytes()
            if data.startswith(b"\xef\xbb\xbf"):
                self.encoding = "utf-8-sig"
            elif data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
                self.encoding = "utf-16"
            else:
                self.encoding = "utf-8"
            text = data.decode(self.encoding, errors="replace")
        except OSError:
            text = ""
        self._eol = "\r\n" if "\r\n" in text else "\n"
        text = text.replace("\r\n", "\n")
        self._text_cache = text
        if self._should_use_monaco():
            monaco = self._ensure_monaco()
            if monaco is not None:
                monaco.load(path, text, _monaco_language(path))
            else:
                self.editor.setPlainText(text)
        else:
            self.editor.setPlainText(text)
        if self._highlighter is not None:
            self._highlighter.set_path(path if size <= MAX_HIGHLIGHT_BYTES else None)
        self._dirty = False
        self.editor.document().setModified(False)
        # Monaco starts language servers lazily on the first editor request so
        # opening a large file never blocks the GUI thread on a server spawn.
        if self.engine_name() != "monaco":
            self._start_lsp(path, text)
        self.refresh_git_gutter()

    def _breadcrumb_directory_files(self, directory: str) -> list[str]:
        base = Path(directory)
        if not base.is_dir():
            return []
        try:
            entries = sorted(
                base.iterdir(),
                key=lambda p: (p.is_dir(), p.name.lower()),
            )
        except OSError:
            return []
        return [str(p) for p in entries if p.is_file() and not p.name.startswith(".")][:40]

    def _show_breadcrumb_directory(self, directory: str) -> None:
        menu = QMenu(self)
        files = self._breadcrumb_directory_files(directory)
        if not files:
            empty = menu.addAction("No files in this folder")
            empty.setEnabled(False)
        for path in files:
            action = menu.addAction(Path(path).name)
            icon = file_icon(path, 14)
            if not icon.isNull():
                action.setIcon(icon)
            action.setToolTip(path)
            action.triggered.connect(
                lambda _checked=False, p=path: self.file_activated.emit(p)
            )
        menu.exec(QCursor.pos())

    def set_workspace_root(self, root: str) -> None:
        self._workspace_root = root or ""
        self._update_breadcrumb()
        self.refresh_git_gutter()

    # -- git gutter markers ------------------------------------------------
    def refresh_git_gutter(self) -> None:
        path = self.path or ""
        if not path or not Path(path).is_file():
            self._git_baseline = None
            self._git_baseline_path = ""
            self.editor.set_git_diff({})
            return
        try:
            from aura.core.git_gutter import git_original_for_file

            inside, original = git_original_for_file(path, self._workspace_root)
        except Exception:
            inside, original = False, ""
        self._git_baseline = original if inside else None
        self._git_baseline_path = path if inside else ""
        self._update_git_markers()

    def _update_git_markers(self) -> None:
        baseline = getattr(self, "_git_baseline", None)
        if baseline is None or self._git_baseline_path != (self.path or ""):
            self.editor.set_git_diff({})
            return
        try:
            from aura.core.git_gutter import markers_for_text

            markers = markers_for_text(baseline, self.text())
        except Exception:
            markers = {}
        self.editor.set_git_diff(markers)

    def _update_breadcrumb(self) -> None:
        bar = getattr(self, "breadcrumb", None)
        if bar is not None:
            bar.set_path(self.path or "", self._workspace_root)

    def _breadcrumb_symbols(self) -> list[tuple[str, int, str]]:
        if not self.path:
            return []
        try:
            text = self.text()[:400_000]
        except Exception:
            return []
        try:
            from aura.core.symbol_index import extract_symbols

            symbols = extract_symbols(text, Path(self.path).name)
        except Exception:
            return []
        return [(item.name, int(item.line_start), item.kind) for item in symbols[:200]]

    def show_symbol_menu(self) -> None:
        bar = getattr(self, "breadcrumb", None)
        if bar is not None:
            bar.show_symbol_menu()

    # -- LSP -------------------------------------------------------------

    def _start_lsp(self, path: str, text: str) -> None:
        """Start the language server for this file and sync the open document."""
        if not path:
            return
        lang = _language_id(path)
        if lang is None:
            return
        command = language_server_command(lang)
        if not command:
            return
        try:
            client = LSPClient(command, cwd=str(Path(path).resolve().parent))
            client.start(timeout=5.0)
            client.open_document(path, lang, text)
            client.on_notification(
                "textDocument/publishDiagnostics",
                self._on_lsp_diagnostics_notification,
            )
            with self._lsp_lock:
                self._lsp_client = client
        except Exception:
            # LSP is a best-effort enhancement; never block editing on it.
            with self._lsp_lock:
                self._lsp_client = None

    def _on_lsp_diagnostics_notification(self, params: dict) -> None:
        """Push server diagnostics to Monaco without touching Qt widgets directly."""
        try:
            uri = str(params.get("uri", ""))
            path = _uri_to_path(uri) if uri else (self.path or "")
            self.lsp_diagnostics_ready.emit(path, list(params.get("diagnostics") or []))
        except Exception:
            pass

    def set_diagnostic_markers(self, markers) -> None:
        """Forward (line, severity) pairs to the minimap problem markers."""
        minimap = getattr(self, "minimap", None)
        if minimap is not None:
            minimap.set_markers(markers)

    def set_diagnostics(self, diagnostics: list[dict] | None) -> None:
        """Expose full diagnostics for squiggles and hover on the native editor."""
        self.editor.set_diagnostics(diagnostics)

    def _push_monaco_diagnostics(self, path: str, raw_diagnostics: object) -> None:
        monaco = self._monaco
        if monaco is None:
            return
        diagnostics = self._normalize_diagnostics(raw_diagnostics, path=path)
        monaco.set_diagnostics(path or self.path or "", diagnostics)

    def _normalize_diagnostics(self, raw: object, *, path: str = "") -> list[dict]:
        rows: list[dict] = []
        for diag in raw or []:
            if not isinstance(diag, dict):
                continue
            start = diag.get("range", {}).get("start", {}) if isinstance(diag.get("range"), dict) else {}
            end = diag.get("range", {}).get("end", start) if isinstance(diag.get("range"), dict) else {}
            try:
                line = int(start.get("line", 0)) + 1
                column = int(start.get("character", 0)) + 1
                end_line = int(end.get("line", start.get("line", 0))) + 1
                end_column = int(end.get("character", start.get("character", 0))) + 1
            except (TypeError, ValueError):
                continue
            try:
                severity = int(diag.get("severity", 1) or 1)
            except (TypeError, ValueError):
                severity = 1
            rows.append(
                {
                    "path": path or self.path or "",
                    "line": line,
                    "column": column,
                    "endLine": end_line,
                    "endColumn": end_column,
                    "severity": severity,
                    "message": str(diag.get("message", ""))[:600],
                    "source": str(diag.get("source", "") or "lsp"),
                }
            )
        return rows

    def _stop_lsp(self) -> None:
        with self._lsp_lock:
            client = self._lsp_client
            self._lsp_client = None
        if client is not None:
            try:
                client.close_document(self.path or "")
            except Exception:
                pass
            try:
                client.shutdown(timeout=2.0)
            except Exception:
                pass
        if self._monaco is not None:
            try:
                self._monaco.shutdown()
            except Exception:
                pass

    def _send_lsp_change(self) -> None:
        client = self._lsp_client
        if client is None or not self.path:
            return
        try:
            client.change_document(self.path, self.text())
        except Exception:
            pass

    def set_lsp_supervisor(self, supervisor) -> None:
        self._lsp_supervisor = supervisor

    def _monaco_lsp_request(self, method: str, path: str, params: dict[str, Any]) -> dict[str, Any]:
        """Handle a Monaco LSP request on a worker thread.

        Prefers the document's own server and falls back to the workspace
        supervisor, so no second LSP infrastructure is created.
        """
        target = path or self.path or ""
        client = self._lsp_client
        if client is None and target:
            try:
                self._start_lsp(target, self.text())
            except Exception:
                pass
            client = self._lsp_client
        if client is not None:
            return LSPBridge(client).request(method, target, params)
        supervisor = self._lsp_supervisor
        if supervisor is not None and target:
            try:
                supervisor.sync_file(target)
            except Exception:
                pass
            try:
                return supervisor.request(method, target, params)
            except Exception as exc:
                return {"ok": False, "unsupported": False, "error": f"{type(exc).__name__}: {exc}"}
        return {
            "ok": False,
            "unsupported": True,
            "error": "No language server is available for this file",
        }

    def lsp_diagnostics(self) -> list[dict]:
        """Latest LSP diagnostics for this file, lines/columns made 1-based."""
        if not self.path:
            return []
        raw: list[dict] = []
        client = self._lsp_client
        if client is not None:
            try:
                raw = list(client.diagnostics_for(self.path))
            except Exception:
                raw = []
        if not raw and self._lsp_supervisor is not None:
            try:
                raw = list(self._lsp_supervisor.diagnostics_for(self.path))
            except Exception:
                raw = []
        rows = self._normalize_diagnostics(raw)
        return [
            {
                "line": row["line"],
                "column": row["column"],
                "severity": row["severity"],
                "message": row["message"][:300],
                "source": row["source"],
            }
            for row in rows
        ]

    def goto_definition(self, line: int, column: int) -> None:
        """Send textDocument/definition and emit definition_reached if found."""
        if self._lsp_client is None or not self.path:
            return
        try:
            result = self._lsp_client.definition(self.path, line, column, timeout=5.0)
        except Exception:
            return
        if not result:
            return
        loc = result[0]
        uri = loc.get("uri", "")
        rng = loc.get("range", {})
        start = rng.get("start", {})
        target_path = _uri_to_path(uri) if uri else self.path
        target_line = int(start.get("line", 0)) + 1  # LSP is 0-based
        target_col = int(start.get("character", 0)) + 1
        self.definition_reached.emit(target_path, target_line, target_col)

    def goto_implementation(self, line: int, column: int) -> None:
        """Send textDocument/implementation and jump to the first result."""
        if self._lsp_client is None or not self.path:
            return
        try:
            result = self._lsp_client.implementation(self.path, line, column, timeout=5.0)
        except Exception:
            return
        if not result:
            return
        loc = result[0]
        uri = loc.get("uri", "")
        rng = loc.get("range", {})
        start = rng.get("start", {})
        target_path = _uri_to_path(uri) if uri else self.path
        target_line = int(start.get("line", 0)) + 1
        target_col = int(start.get("character", 0)) + 1
        self.definition_reached.emit(target_path, target_line, target_col)

    def peek_definition(self, line: int, column: int) -> bool:
        """Resolve the definition and preview it inline (Alt+F12)."""
        if self._lsp_client is None or not self.path:
            return False
        try:
            result = self._lsp_client.definition(self.path, line, column, timeout=5.0)
        except Exception:
            return False
        if not result:
            return False
        loc = result[0]
        uri = loc.get("uri", "")
        rng = loc.get("range", {})
        start = rng.get("start", {})
        target_path = _uri_to_path(uri) if uri else self.path
        target_line = int(start.get("line", 0)) + 1
        target_col = int(start.get("character", 0)) + 1
        return self.show_definition_peek(target_path, target_line, target_col)

    def show_definition_peek(self, path: str, line: int, column: int) -> bool:
        """Show the inline peek card for ``path:line`` with nearby source."""
        if Path(path) == Path(self.path or ""):
            source = self.toPlainText()
        else:
            try:
                source = Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return False
        lines = source.splitlines()
        if not lines:
            return False
        line = max(1, min(int(line), len(lines)))
        start = max(1, line - 6)
        end = min(len(lines), line + 9)
        excerpt = "\n".join(
            f"{number:>4}  {lines[number - 1]}" for number in range(start, end + 1)
        )
        peek = self._ensure_definition_peek()
        peek.show_definition(path, line, column, excerpt, start)
        self._position_definition_peek(peek)
        return True

    def _ensure_definition_peek(self):
        peek = getattr(self, "_definition_peek", None)
        if peek is None:
            from aura.ui.widgets.definition_peek import DefinitionPeek

            peek = DefinitionPeek(self)
            peek.open_requested.connect(self.definition_reached.emit)
            self._definition_peek = peek
        return peek

    def _position_definition_peek(self, peek) -> None:
        rect = self.editor.cursorRect()
        origin = self.editor.viewport().mapTo(self, rect.bottomLeft())
        width = min(560, max(320, self.width() - 32))
        height = min(230, max(140, self.height() - 32))
        x = max(8, min(origin.x(), self.width() - width - 8))
        y = max(8, min(origin.y() + 8, self.height() - height - 8))
        peek.setGeometry(x, y, width, height)
        peek.raise_()

    def _hide_definition_peek(self, *_args) -> None:
        peek = getattr(self, "_definition_peek", None)
        if peek is not None and peek.isVisible():
            peek.hide()

    def _schedule_lsp_hover(self, line: int, column: int) -> None:
        if self._lsp_client is None or not self.path:
            return
        self._hover_coords = (int(line), int(column))
        self._hover_timer.start()

    def _request_lsp_hover(self) -> None:
        client = self._lsp_client
        if client is None or not self.path:
            return
        if self._hover_worker is not None and self._hover_worker.isRunning():
            return
        line, column = self._hover_coords
        worker = _HoverWorker(client, self.path, max(0, line - 1), max(0, column - 1), self)
        worker.done.connect(self.editor.show_hover_tooltip)
        worker.finished.connect(worker.deleteLater)
        self._hover_worker = worker
        worker.start()

    def lsp_rename(
        self, line: int, column: int, new_name: str, timeout: float = 4.0
    ) -> dict | None:
        """Return a WorkspaceEdit for LSP rename at a 1-based position."""
        client = self._lsp_client
        if client is None or not self.path or not new_name:
            return None
        try:
            result = client.rename(
                self.path,
                max(0, int(line) - 1),
                max(0, int(column) - 1),
                str(new_name),
                timeout=timeout,
            )
        except Exception:
            return None
        return result if isinstance(result, dict) else None

    def code_actions(self, line: int, column: int, timeout: float = 4.0) -> list[dict]:
        """Return LSP code actions available at a 1-based cursor position."""
        client = self._lsp_client
        if client is None or not self.path:
            return []
        try:
            result = client.code_actions(
                self.path, max(0, int(line) - 1), max(0, int(column) - 1), timeout=timeout
            )
        except Exception:
            return []
        return [item for item in result or [] if isinstance(item, dict)]

    def apply_code_action(self, action: dict) -> bool:
        """Apply a CodeAction's WorkspaceEdit to open buffers and/or files."""
        edit = action.get("edit") if isinstance(action, dict) else None
        if not isinstance(edit, dict):
            return False
        changes: dict[str, list[dict]] = {}
        raw_changes = edit.get("changes")
        if isinstance(raw_changes, dict):
            for uri, edits in raw_changes.items():
                changes[str(uri)] = list(edits or [])
        for change in edit.get("documentChanges") or []:
            if not isinstance(change, dict):
                continue
            document = change.get("textDocument") or {}
            uri = str(document.get("uri") or change.get("uri") or "")
            if uri:
                changes.setdefault(uri, []).extend(list(change.get("edits") or []))
        if not changes:
            return False
        from aura.core.lsp_edits import apply_text_edits

        parent = self.parent()
        while parent is not None and not hasattr(parent, "editor_for_path"):
            parent = parent.parent()
        applied = False
        for uri, edits in changes.items():
            target = _uri_to_path(uri) if uri else (self.path or "")
            if not target:
                continue
            target_editor = None
            try:
                target_resolved = Path(target).resolve()
            except OSError:
                target_resolved = Path(target)
            if self.path:
                try:
                    if Path(self.path).resolve() == target_resolved:
                        target_editor = self
                except OSError:
                    pass
            if target_editor is None and parent is not None and hasattr(parent, "editor_for_path"):
                target_editor = parent.editor_for_path(target)
                if target_editor is None and hasattr(parent, "editor_for_path"):
                    target_editor = parent.editor_for_path(str(target_resolved))
            if target_editor is self:
                text = self.editor.toPlainText()
            elif target_editor is not None:
                text = target_editor.editor.toPlainText()
            else:
                try:
                    text = Path(target).read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
            updated = apply_text_edits(text, edits)
            if target_editor is not None:
                target_editor.set_text(updated)
                try:
                    target_editor.editor.document().setModified(True)
                    target_editor._dirty = True
                except Exception:
                    pass
            else:
                try:
                    Path(target).write_text(updated, encoding="utf-8")
                except OSError:
                    continue
            applied = True
        return applied

    def references(self, line: int, column: int, timeout: float = 4.0) -> list[dict]:
        """Return LSP reference locations as path/line/column dicts (1-based)."""
        client = self._lsp_client
        if client is None or not self.path:
            return []
        try:
            result = client.references(
                self.path, max(0, int(line) - 1), max(0, int(column) - 1), timeout=timeout
            )
        except Exception:
            return []
        rows: list[dict] = []
        for location in result or []:
            if not isinstance(location, dict):
                continue
            uri = str(location.get("uri") or "")
            rng = location.get("range") or {}
            start = rng.get("start") or {} if isinstance(rng, dict) else {}
            rows.append(
                {
                    "path": _uri_to_path(uri) if uri else self.path,
                    "line": int(start.get("line", 0) or 0) + 1,
                    "column": int(start.get("character", 0) or 0) + 1,
                }
            )
        return rows

    def show_hover(self, line: int, column: int) -> str | None:
        """Send textDocument/hover and return the plain-text contents, or None."""
        if self._lsp_client is None or not self.path:
            return None
        try:
            result = self._lsp_client.hover(self.path, line, column, timeout=5.0)
        except Exception:
            return None
        if not result:
            return None
        contents = result.get("contents")
        if isinstance(contents, str):
            return contents
        if isinstance(contents, dict):
            return contents.get("value")
        return None

    def save(self, path: str | None = None) -> str:
        target = path or self.path
        if not target:
            raise ValueError("No path to save")
        text = self.text().replace("\r\n", "\n")
        if self._eol == "\r\n":
            text = text.replace("\n", "\r\n")
        Path(target).write_bytes(text.encode(self.encoding or "utf-8", errors="replace"))
        if self.path != target:
            self.path = target
            self._text_cache = text
            if self._highlighter is not None:
                self._highlighter.set_path(target)
            if self._monaco is not None:
                self._monaco.load(target, text, _monaco_language(target))
        self._dirty = False
        self.editor.document().setModified(False)
        self._update_breadcrumb()
        self.refresh_git_gutter()
        client = self._lsp_client
        if client is not None:
            try:
                client.did_save(target, text)
            except Exception:
                pass
        return target

    def reload_from_disk(self) -> bool:
        if not self.path or self._dirty:
            return False
        pos = self.get_cursor_position()
        self.load(self.path)
        if self.engine_name() != "monaco":
            cursor = self.editor.textCursor()
            cursor.setPosition(min(pos.get("line", 1), len(self.editor.toPlainText())))
            self.editor.setTextCursor(cursor)
        return True

    def text(self) -> str:
        if self._monaco is not None and not self._monaco_failed:
            return self._monaco.text()
        return self.editor.toPlainText()

    def set_text(self, text: str) -> None:
        self._text_cache = text
        self.editor.clear_extra_cursors()
        if self._monaco is not None and not self._monaco_failed:
            self._monaco.set_text(text)
        else:
            self.editor.blockSignals(True)
            self.editor.setPlainText(text)
            self.editor.blockSignals(False)
        self._dirty = False
        self.editor.document().setModified(False)

    def is_dirty(self) -> bool:
        return self._dirty

    def goto_line(self, line: int, column: int = 1) -> None:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.goto_line(line, column)
            return
        block = self.editor.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        cursor.movePosition(
            QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, max(0, column - 1)
        )
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        self.editor.setFocus()

    # -- settings ------------------------------------------------------
    def set_font(self, family: str, size: int) -> None:
        font = QFont(family, size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.editor.setFont(font)
        self.editor.set_font_size(size)
        self.editor.setTabStopDistance(self.tab_width() * self.editor.fontMetrics().horizontalAdvance(" "))
        if self._highlighter is not None:
            self._highlighter.set_font(font)
        self._send_editor_preferences()

    def set_tab_width(self, width: int) -> None:
        self.editor.setTabStopDistance(width * self.editor.fontMetrics().horizontalAdvance(" "))
        self._send_editor_preferences()

    def tab_width(self) -> int:
        space = max(1, self.editor.fontMetrics().horizontalAdvance(" "))
        return max(1, round(self.editor.tabStopDistance() / space))

    def set_use_tabs(self, enabled: bool) -> None:
        self._use_tabs = bool(enabled)
        self.editor.set_use_tabs(self._use_tabs)

    def uses_tabs(self) -> bool:
        return self._use_tabs

    _LANGUAGE_ALIASES = {
        "python": "python",
        "javascript": "javascript",
        "typescript": "typescript",
        "tsx": "tsx",
        "jsx": "jsx",
        "json": "json",
        "jsonc": "json",
        "markdown": "markdown",
        "html": "html",
        "css": "css",
        "rust": "rust",
        "go": "go",
        "cpp": "cpp",
        "c": "c",
        "csharp": "csharp",
        "java": "java",
        "ruby": "ruby",
        "php": "php",
        "shell": "bash",
        "yaml": "yaml",
        "toml": "toml",
        "xml": "xml",
        "sql": "sql",
        "plaintext": None,
    }

    def set_bracket_colorization(self, enabled: bool) -> None:
        self._bracket_colorization = bool(enabled)
        if self._highlighter is not None:
            self._highlighter.set_bracket_colors(self._bracket_colorization)

    def bracket_colorization_enabled(self) -> bool:
        return self._bracket_colorization

    def set_language_mode(self, language_id: str) -> None:
        self._language_override = language_id or ""
        if self._highlighter is not None:
            alias = self._LANGUAGE_ALIASES.get(self._language_override, self._language_override or None)
            self._highlighter.set_language(alias)

    def language_mode(self) -> str:
        return self._language_override

    def set_encoding(self, encoding: str) -> None:
        self.encoding = encoding or "utf-8"

    def encoding_name(self) -> str:
        return self.encoding

    def set_eol(self, eol: str) -> None:
        self._eol = "\r\n" if eol == "\r\n" else "\n"

    def eol(self) -> str:
        return self._eol

    def set_word_wrap(self, enabled: bool) -> None:
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self._send_editor_preferences()

    def configure_completion(
        self, enabled: bool, model: str, base_url: str, suppressed=None, coordinator=None
    ) -> None:
        base = base_url or DEFAULT_COMPLETION_BASE_URL
        self._completion_coordinator = coordinator
        self._completion_settings = {
            "enabled": bool(enabled),
            "model": model or DEFAULT_COMPLETION_MODEL,
            "base_url": base,
            "suppressed": suppressed,
            "coordinator": coordinator,
        }
        self._monaco_completion_controller = InlineCompletionController(
            make_ollama_fim_poster(base), model or DEFAULT_COMPLETION_MODEL
        )
        if not enabled:
            self._monaco_completion_timer.stop()
            if self._monaco is not None:
                self._monaco.clear_ghost_text()
            self._monaco_ghost_text = ""
        coordinator = getattr(self, "_completion_coordinator", None)
        self.editor.configure_completion(enabled, model, base, suppressed, coordinator)
        monaco = self._monaco
        if monaco is not None:
            monaco.set_options({"wordWrap": self.editor.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth})

    # -- AI editing foundation (Cursor-style APIs) ---------------------
    def get_selected_text(self) -> str:
        if self.engine_name() == "monaco":
            return str(self.get_selection().get("text") or "")
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n")
        return ""

    def get_current_file(self) -> str:
        return str(self.path or "")

    def get_cursor_position(self) -> dict[str, int]:
        if self.engine_name() == "monaco":
            return {
                "line": int(self._cursor_cache.get("line", 1)),
                "column": int(self._cursor_cache.get("column", 1)),
            }
        cursor = self.editor.textCursor()
        return {"line": cursor.blockNumber() + 1, "column": cursor.positionInBlock() + 1}

    def get_selection(self) -> dict[str, Any]:
        if self.engine_name() == "monaco":
            return dict(self._selection_cache)
        cursor = self.editor.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        doc = self.editor.document()
        start_block = doc.findBlock(start)
        end_block = doc.findBlock(end)
        return {
            "startLine": start_block.blockNumber() + 1,
            "startColumn": start - start_block.position() + 1,
            "endLine": end_block.blockNumber() + 1,
            "endColumn": end - end_block.position() + 1,
            "text": cursor.selectedText().replace("\u2029", "\n") if cursor.hasSelection() else "",
        }

    def get_surrounding_context(self, before: int = 10, after: int = 10) -> dict[str, Any]:
        cursor = self.get_cursor_position()
        return surrounding_context(
            self.text(),
            int(cursor.get("line", 1)),
            int(cursor.get("column", 1)),
            before=before,
            after=after,
        )

    def apply_edits(self, edits: list[dict[str, Any]] | dict[str, Any] | None) -> int:
        normalized = normalize_edits(edits)
        if not normalized:
            return 0
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.apply_edits(normalized)
            self._dirty = True
            return len(normalized)
        doc = self.editor.document()
        start_offsets: list[tuple[int, int, str]] = []
        for edit in normalized:
            start_block = doc.findBlockByNumber(max(0, edit["startLine"] - 1))
            end_block = doc.findBlockByNumber(max(0, edit["endLine"] - 1))
            if not start_block.isValid() or not end_block.isValid():
                continue
            start = start_block.position() + max(0, edit["startColumn"] - 1)
            end = end_block.position() + max(0, edit["endColumn"] - 1)
            start_offsets.append((start, max(start, end), edit["text"]))
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        try:
            for start, end, replacement in sorted(start_offsets, key=lambda item: (item[0], item[1]), reverse=True):
                cursor.setPosition(start)
                cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(replacement)
        finally:
            cursor.endEditBlock()
        self._dirty = True
        self.editor.document().setModified(True)
        self.text_changed.emit()
        self._lsp_change_timer.start()
        return len(start_offsets)

    def apply_multiple_edits(self, edits: list[dict[str, Any]] | dict[str, Any] | None) -> int:
        return self.apply_edits(edits)

    def preview_edits(self, edits: list[dict[str, Any]] | dict[str, Any] | None) -> bool:
        normalized = normalize_edits(edits)
        if not normalized:
            return False
        self._pending_ai_edits = normalized
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.preview_edits(normalized)
            return True
        self._ensure_inline_widgets()
        diff = unified_diff_for_edits(self.text(), normalized, self.path or "")
        if not diff.strip():
            return False
        self._inline_preview.set_diff(diff)
        self._inline_preview.resize(max(self.width() - 24, 320), self._inline_preview.sizeHint().height())
        self._inline_preview.move(12, self.editor.y() + 6)
        self._inline_preview.show()
        self._inline_preview.raise_()
        return True

    def accept_preview(self) -> bool:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.accept_preview()
            self._pending_ai_edits = []
            return True
        edits = list(self._pending_ai_edits)
        self._pending_ai_edits = []
        preview = getattr(self, "_inline_preview", None)
        if preview is not None:
            preview.hide()
        if not edits:
            return False
        self.apply_edits(edits)
        return True

    def reject_preview(self) -> None:
        self._pending_ai_edits = []
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.reject_preview()
            return
        preview = getattr(self, "_inline_preview", None)
        if preview is not None:
            preview.hide()

    def set_ghost_text(self, text: str) -> None:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco_ghost_text = str(text or "")
            self._monaco.set_ghost_text(text)
            return
        self.editor._ghost_text = str(text or "")  # noqa: SLF001
        self.editor.viewport().update()

    def clear_ghost_text(self) -> None:
        self._monaco_ghost_text = ""
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco.clear_ghost_text()
            return
        self.editor._ghost_text = ""  # noqa: SLF001
        self.editor.viewport().update()

    def accept_ghost_text(self) -> str:
        if self.engine_name() == "monaco" and self._monaco is not None:
            self._monaco_ghost_text = ""
            return self._monaco.accept_ghost_text()
        ghost = self.editor._ghost_text  # noqa: SLF001
        self.editor._ghost_text = ""  # noqa: SLF001
        if ghost:
            self.editor.insertPlainText(ghost)
        return ghost

    # -- signals -------------------------------------------------------
    def _on_changed(self) -> None:
        if self.engine_name() == "monaco":
            return
        if not self.editor.document().isModified():
            return
        self._text_cache = self.editor.toPlainText()
        self._dirty = True
        self.text_changed.emit()
        self._lsp_change_timer.start()

    def _emit_cursor(self) -> None:
        if self.engine_name() == "monaco":
            return
        cursor = self.editor.textCursor()
        self._cursor_cache = {
            "line": cursor.blockNumber() + 1,
            "column": cursor.positionInBlock() + 1,
        }
        bar = getattr(self, "breadcrumb", None)
        if bar is not None:
            bar.set_cursor_line(cursor.blockNumber() + 1)
        self.cursor_position_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)

    # -- VS Code-style line operations (Selection menu) ------------------
    def _comment_token(self) -> str:
        suffix = Path(self.path).suffix.lower() if self.path else ""
        if suffix in {
            ".py", ".pyw", ".toml", ".yaml", ".yml", ".sh", ".bash", ".rb",
            ".ps1", ".cfg", ".ini", ".env", ".dockerfile",
        }:
            return "#"
        if suffix in {".html", ".htm", ".xml", ".svg", ".vue"}:
            return "<!--"
        return "//"

    def _block_comment_tokens(self) -> tuple[str, str]:
        suffix = Path(self.path).suffix.lower() if self.path else ""
        if suffix in {".py", ".pyw"}:
            return ('"""', '"""')
        if suffix in {".html", ".htm", ".xml", ".svg", ".vue"}:
            return ("<!--", "-->")
        if suffix in {".sql", ".css", ".scss", ".less", ".c", ".h", ".cpp", ".java"}:
            return ("/*", "*/")
        return ("/*", "*/")

    def toggle_block_comment(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.blockComment")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        opening, closing = self._block_comment_tokens()
        text = cursor.selectedText().replace("\u2029", "\n")
        stripped = text.strip()
        if (
            len(stripped) >= len(opening) + len(closing)
            and stripped.startswith(opening)
            and stripped.endswith(closing)
        ):
            replacement = stripped[len(opening): len(stripped) - len(closing)]
        else:
            replacement = f"{opening}{text}{closing}"
        cursor.insertText(replacement)
        self.editor.setTextCursor(cursor)

    def toggle_line_comment(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.commentLine")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        doc = self.editor.document()
        start_block = doc.findBlock(min(cursor.selectionStart(), cursor.selectionEnd()))
        end_block = doc.findBlock(max(cursor.selectionStart(), cursor.selectionEnd()))
        start, end = start_block.blockNumber(), end_block.blockNumber()
        token = self._comment_token()
        lines = [doc.findBlockByNumber(i).text() for i in range(start, end + 1)]
        meaningful = [ln for ln in lines if ln.strip()]
        all_commented = bool(meaningful) and all(ln.lstrip().startswith(token) for ln in meaningful)
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        for i in range(start, end + 1):
            block = doc.findBlockByNumber(i)
            text = block.text()
            indent_len = len(text) - len(text.lstrip())
            line_cursor = QTextCursor(block)
            line_cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, indent_len)
            if all_commented:
                stripped = text[indent_len:]
                remove = token + " "
                if stripped.startswith(remove):
                    count = len(remove)
                elif stripped.startswith(token):
                    count = len(token)
                else:
                    continue
                line_cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, count)
                line_cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, count)
                line_cursor.removeSelectedText()
            elif text.strip():
                line_cursor.insertText(token + " ")
        edit.endEditBlock()

    def duplicate_line(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.copyLinesDownAction")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        line = cursor.selectedText()
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.insertText("\n" + line)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def convert_indentation(self, use_tabs: bool) -> int:
        if self.engine_name() == "monaco":
            action = "editor.action.indentationToTabs" if use_tabs else "editor.action.indentationToSpaces"
            self._run_monaco_action(action)
            return 0
        width = max(int(self.tab_width() or 4), 1)
        doc = self.editor.document()
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        changed = 0
        block = doc.begin()
        while block.isValid():
            line = block.text()
            prefix = line[: len(line) - len(line.lstrip(" \t"))]
            if prefix:
                columns = 0
                for char in prefix:
                    if char == "\t":
                        columns += width - (columns % width)
                    else:
                        columns += 1
                if use_tabs:
                    replacement = "\t" * (columns // width) + " " * (columns % width)
                else:
                    replacement = " " * columns
                if replacement != prefix:
                    edit = QTextCursor(doc)
                    edit.setPosition(block.position())
                    edit.setPosition(block.position() + len(prefix), QTextCursor.MoveMode.KeepAnchor)
                    edit.insertText(replacement)
                    changed += 1
            block = block.next()
        cursor.endEditBlock()
        return changed

    def copy_line_up(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.copyLinesUpAction")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.clearSelection()
        block = cursor.block()
        column = cursor.positionInBlock()
        line = block.text()
        start = block.position()
        cursor.beginEditBlock()
        cursor.setPosition(start)
        cursor.insertText(line + "\n")
        cursor.setPosition(start + len(line) + 1 + column)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def delete_line(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.deleteLines")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(QTextCursor.MoveOperation.NextBlock, QTextCursor.MoveMode.KeepAnchor)
        cursor.removeSelectedText()
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def insert_line_below(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.insertLineAfter")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
        cursor.insertText("\n")
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    def insert_line_above(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.insertLineBefore")
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        start = cursor.position()
        cursor.insertText("\n")
        cursor.setPosition(start)
        cursor.endEditBlock()
        self.editor.setTextCursor(cursor)

    @staticmethod
    def _word_bounds(text: str, pos: int) -> tuple[int, int] | None:
        if not text:
            return None
        index = min(max(pos, 0), len(text) - 1)
        if not (text[index].isalnum() or text[index] == "_"):
            if index > 0 and (text[index - 1].isalnum() or text[index - 1] == "_"):
                index -= 1
            else:
                return None
        start = index
        while start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
            start -= 1
        end = index + 1
        while end < len(text) and (text[end].isalnum() or text[end] == "_"):
            end += 1
        return start, end

    @staticmethod
    def _enclosing_bracket_range(text: str, start: int, end: int) -> tuple[int, int] | None:
        pairs = {"(": ")", "[": "]", "{": "}"}
        for index in range(min(start, len(text)) - 1, -1, -1):
            opening = text[index]
            if opening not in pairs:
                continue
            closing = pairs[opening]
            depth = 0
            for cursor in range(index, len(text)):
                char = text[cursor]
                if char == opening:
                    depth += 1
                elif char == closing:
                    depth -= 1
                    if depth == 0:
                        if cursor + 1 >= end:
                            return index, cursor + 1
                        break
        return None

    def expand_selection(self) -> bool:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.smartSelect.expand")
            return True
        text = self.editor.toPlainText()
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            bounds = self._word_bounds(text, cursor.selectionStart())
            if bounds is None:
                block = cursor.block()
                bounds = (block.position(), block.position() + len(block.text()))
            if bounds[0] == bounds[1]:
                return False
            cursor.setPosition(bounds[0])
            cursor.setPosition(bounds[1], QTextCursor.MoveMode.KeepAnchor)
            self.editor.setTextCursor(cursor)
            return True
        current = (cursor.selectionStart(), cursor.selectionEnd())
        candidates = [
            self._enclosing_bracket_range(text, current[0], current[1]),
        ]
        block = self.editor.document().findBlock(current[0])
        last_block = self.editor.document().findBlock(max(current[1] - 1, current[0]))
        line_bounds = (
            block.position(),
            last_block.position() + len(last_block.text()),
        )
        candidates.append(line_bounds)
        candidates.append((0, len(text)))
        chosen = None
        for candidate in candidates:
            if candidate is None:
                continue
            start, end = candidate
            if start <= current[0] and end >= current[1] and (start, end) != current:
                if chosen is None or (end - start) < (chosen[1] - chosen[0]):
                    chosen = (start, end)
        if chosen is None:
            return False
        history = getattr(self, "_selection_history", None)
        if history is None:
            history = []
            self._selection_history = history
        history.append(current)
        cursor.setPosition(chosen[0])
        cursor.setPosition(chosen[1], QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        return True

    def shrink_selection(self) -> bool:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.smartSelect.shrink")
            return True
        history = getattr(self, "_selection_history", None)
        if not history:
            return False
        start, end = history.pop()
        cursor = self.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        return True

    def join_lines(self) -> bool:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.joinLines")
            return True
        doc = self.editor.document()
        first, last = self._selected_block_range()
        if not first.isValid():
            return False
        if first == last:
            last = first.next()
            if not last.isValid():
                return False
        cursor = QTextCursor(doc)
        cursor.setPosition(first.position())
        cursor.setPosition(last.position() + last.length() - 1, QTextCursor.MoveMode.KeepAnchor)
        lines = cursor.selectedText().split("\u2029")
        joined = " ".join(piece for piece in (line.strip() for line in lines) if piece)
        joined = re.sub(r"\s+([)\]},.;:])", r"\1", joined)
        joined = re.sub(r"([(\[.{])\s+", r"\1", joined)
        cursor.insertText(joined)
        self.editor.setTextCursor(cursor)
        return True

    def _selected_block_range(self):
        doc = self.editor.document()
        cursor = self.editor.textCursor()
        start_pos = cursor.selectionStart()
        end_pos = cursor.selectionEnd()
        if not cursor.hasSelection():
            end_pos = start_pos
        else:
            end_pos = max(start_pos, end_pos - 1)
        return doc.findBlock(start_pos), doc.findBlock(end_pos)

    def indent_lines(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.indentLines")
            return
        unit = "\t" if self.editor.uses_tabs() else " " * self.tab_width()
        doc = self.editor.document()
        first, last = self._selected_block_range()
        if not first.isValid():
            return
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        block = first
        while block.isValid():
            line_cursor = QTextCursor(block)
            line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            line_cursor.insertText(unit)
            if block == last:
                break
            block = block.next()
        edit.endEditBlock()

    def outdent_lines(self) -> None:
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.outdentLines")
            return
        width = self.tab_width()
        doc = self.editor.document()
        first, last = self._selected_block_range()
        if not first.isValid():
            return
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        block = first
        while block.isValid():
            text = block.text()
            if text.startswith("\t"):
                remove = 1
            else:
                remove = min(width, len(text) - len(text.lstrip(" ")))
            if remove:
                line_cursor = QTextCursor(block)
                line_cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                line_cursor.movePosition(
                    QTextCursor.MoveOperation.Right,
                    QTextCursor.MoveMode.KeepAnchor,
                    remove,
                )
                line_cursor.removeSelectedText()
            if block == last:
                break
            block = block.next()
        edit.endEditBlock()

    _OPEN_BRACKETS = {"(": ")", "[": "]", "{": "}"}
    _CLOSE_BRACKETS = {")": "(", "]": "[", "}": "{"}

    def select_to_bracket(self) -> bool:
        """Select from the bracket under the cursor to its matching pair."""
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.selectToBracket")
            return True
        self.editor.setFocus()
        positions = self.editor.bracket_match_positions()
        if not positions:
            return False
        cursor = self.editor.textCursor()
        cursor.setPosition(positions[0])
        cursor.setPosition(positions[1] + 1, QTextCursor.MoveMode.KeepAnchor)
        self.editor.setTextCursor(cursor)
        return True

    def goto_bracket(self) -> bool:
        """Jump to the bracket matching the one at the cursor (VS Code parity)."""
        if self.engine_name() == "monaco":
            self._run_monaco_action("editor.action.jumpToBracket")
            return True
        self.editor.setFocus()
        text = self.editor.toPlainText()
        cursor = self.editor.textCursor()
        pos = cursor.position()
        index = -1
        for candidate in (pos, pos - 1):
            if 0 <= candidate < len(text) and (
                text[candidate] in self._OPEN_BRACKETS or text[candidate] in self._CLOSE_BRACKETS
            ):
                index = candidate
                break
        if index < 0:
            return False
        char = text[index]
        if char in self._OPEN_BRACKETS:
            closer = self._OPEN_BRACKETS[char]
            depth = 1
            for i in range(index + 1, len(text)):
                if text[i] == char:
                    depth += 1
                elif text[i] == closer:
                    depth -= 1
                    if depth == 0:
                        return self._place_bracket_cursor(i)
            return False
        opener = self._CLOSE_BRACKETS[char]
        depth = 1
        for i in range(index - 1, -1, -1):
            if text[i] == char:
                depth += 1
            elif text[i] == opener:
                depth -= 1
                if depth == 0:
                    return self._place_bracket_cursor(i)
        return False

    def _place_bracket_cursor(self, index: int) -> bool:
        cursor = self.editor.textCursor()
        cursor.setPosition(max(0, min(index, len(self.editor.toPlainText()))))
        self.editor.setTextCursor(cursor)
        self.editor.centerCursor()
        return True

    def move_line(self, up: bool) -> None:
        if self.engine_name() == "monaco":
            action = "editor.action.moveLinesUpAction" if up else "editor.action.moveLinesDownAction"
            self._run_monaco_action(action)
            return
        self.editor.setFocus()
        cursor = self.editor.textCursor()
        block = cursor.block()
        other = block.previous() if up else block.next()
        if not other.isValid():
            return
        column = cursor.positionInBlock()
        line_text = block.text()
        other_text = other.text()
        edit = QTextCursor(block)
        edit.beginEditBlock()
        swap_first = QTextCursor(block)
        swap_first.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        swap_first.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        swap_first.insertText(other_text)
        swap_second = QTextCursor(other)
        swap_second.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        swap_second.movePosition(QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor)
        swap_second.insertText(line_text)
        edit.endEditBlock()
        target = QTextCursor(other)
        target.setPosition(other.position() + min(column, len(line_text)))
        self.editor.setTextCursor(target)

    def _run_monaco_action(self, action: str) -> None:
        monaco = getattr(self, "_monaco", None)
        if monaco is not None and hasattr(monaco, "run_action"):
            monaco.run_action(action)

    def select_all(self) -> None:
        self.editor.setFocus()
        self.editor.selectAll()

    def undo(self) -> None:
        self.editor.undo()

    def redo(self) -> None:
        self.editor.redo()

    def duplicate_selection(self) -> bool:
        return self.editor.duplicate_selection()

    def transpose_characters(self) -> bool:
        return self.editor.transpose_characters()

    def delete_all_left(self) -> None:
        self.editor.delete_all_left()

    def delete_all_right(self) -> None:
        self.editor.delete_all_right()

    def cut(self) -> None:
        self.editor.cut()

    def copy(self) -> None:
        self.editor.copy()

    def paste(self) -> None:
        self.editor.paste()

    def selected_or_all_text(self) -> str:
        if self.engine_name() == "monaco":
            selection = self.get_selection().get("text") or ""
            return selection or self.text()
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n")
        return self.editor.toPlainText()

    # -- VS Code editor actions -----------------------------------------
    def set_sticky_scroll(self, enabled: bool) -> None:
        self.editor.set_sticky_scroll(enabled)

    def set_line_numbers_visible(self, visible: bool) -> None:
        self.editor.set_line_numbers_visible(visible)

    def line_numbers_visible(self) -> bool:
        return bool(getattr(self.editor, "_line_numbers_visible", True))

    def set_breadcrumbs_visible(self, visible: bool) -> None:
        bar = getattr(self, "breadcrumb", None)
        if bar is not None:
            bar.setVisible(bool(visible))

    def add_next_occurrence(self) -> bool:
        return self.editor.add_next_occurrence()

    def add_cursors_to_line_ends(self) -> int:
        return self.editor.add_cursors_to_line_ends()

    def add_cursor_above(self) -> bool:
        return self.editor.add_cursor_above()

    def add_cursor_below(self) -> bool:
        return self.editor.add_cursor_below()

    def select_all_occurrences(self) -> int:
        return self.editor.select_all_occurrences()

    def rename_symbol(self) -> None:
        cursor = self.editor.textCursor()
        cursor_line = cursor.blockNumber() + 1
        cursor_column = cursor.positionInBlock() + 1
        word = cursor.selectedText().strip()
        if not word:
            cursor.select(QTextCursor.SelectionType.WordUnderCursor)
            word = cursor.selectedText().strip()
        if not word or not word.isidentifier():
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Symbol", f"Rename '{word}' to:", text=word
        )
        if not ok:
            return
        new_name = str(new_name).strip()
        if not new_name or new_name == word or not new_name.isidentifier():
            return
        edit = self.lsp_rename(cursor_line, cursor_column, new_name)
        if edit and self.apply_code_action({"edit": edit}):
            return
        self.rename_symbol_to(word, new_name)
        parent = self.parent()
        if hasattr(parent, "rename_in_open_editors"):
            parent.rename_in_open_editors(word, new_name, exclude=self)

    def rename_symbol_to(self, old_name: str, new_name: str) -> int:
        if not old_name or not new_name or old_name == new_name:
            return 0
        text = self.editor.toPlainText()
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(old_name)}(?![A-Za-z0-9_])")
        matches = list(pattern.finditer(text))
        if not matches:
            return 0
        cursor = QTextCursor(self.editor.document())
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(pattern.sub(new_name, text))
        cursor.endEditBlock()
        return len(matches)

    def _format_text(self, text: str) -> str:
        language = self.language_mode() or (language_id_for_path(self.path) if self.path else "")
        suffix = Path(self.path).suffix.lower() if self.path else ""
        if language == "python" or suffix in {".py", ".pyw"}:
            ruff = shutil.which("ruff")
            if ruff:
                try:
                    proc = subprocess.run(
                        [ruff, "format", "--stdin-filename", str(self.path or "buffer.py"), "-"],
                        input=text,
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    if proc.returncode == 0 and proc.stdout:
                        return proc.stdout
                except Exception:
                    pass
        elif language == "json" or suffix == ".json":
            try:
                return json.dumps(json.loads(text), indent=self.tab_width(), ensure_ascii=False) + "\n"
            except Exception:
                pass
        elif suffix in {".js", ".jsx", ".ts", ".tsx", ".css", ".scss", ".html", ".md"}:
            prettier = shutil.which("prettier")
            if prettier:
                try:
                    proc = subprocess.run(
                        [prettier, "--stdin-filepath", str(self.path or "buffer.js")],
                        input=text,
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    if proc.returncode == 0 and proc.stdout:
                        return proc.stdout
                except Exception:
                    pass
        lines = [line.rstrip() for line in text.split("\n")]
        while lines and not lines[-1].strip():
            lines.pop()
        if not lines:
            return ""
        return "\n".join(lines) + "\n"

    def format_selection(self) -> bool:
        """Format just the selected text, preserving its leading indentation."""
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return False
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        selected = cursor.selectedText().replace("\u2029", "\n")
        if not selected.strip():
            return False
        lines = selected.split("\n")
        first = lines[0]
        indent = first[: len(first) - len(first.lstrip(" \t"))]
        dedented = "\n".join(
            line[len(indent):] if indent and line.startswith(indent) else line for line in lines
        )
        formatted = self._format_text(dedented)
        if formatted.endswith("\n"):
            formatted = formatted[:-1]
        reindented = "\n".join(
            (indent + line if line.strip() else line) for line in formatted.split("\n")
        )
        if reindented == selected:
            return False
        edit = QTextCursor(self.editor.document())
        edit.setPosition(start)
        edit.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        edit.beginEditBlock()
        edit.insertText(reindented)
        edit.endEditBlock()
        return True

    def format_document(self) -> bool:
        text = self.editor.toPlainText()
        formatted = text
        client = self._lsp_client
        if client is not None and self.path:
            try:
                edits = client.formatting(
                    self.path,
                    tab_size=self.tab_width(),
                    insert_spaces=not self.editor.uses_tabs(),
                    timeout=4.0,
                )
            except Exception:
                edits = []
            if edits:
                from aura.core.lsp_edits import apply_text_edits

                formatted = apply_text_edits(text, edits)
            else:
                formatted = self._format_text(text)
        else:
            formatted = self._format_text(text)
        if formatted == text:
            return False
        cursor = QTextCursor(self.editor.document())
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(formatted)
        cursor.endEditBlock()
        return True

    def _emit_ai_action(self, action: str) -> None:
        code = self.selected_or_all_text()
        if not code.strip():
            return
        self.ai_action_requested.emit(action, str(self.path or ""), code)
