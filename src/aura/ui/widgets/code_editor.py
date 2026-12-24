"""Code editor: QPlainTextEdit with line numbers, Pygments highlighting, and find/replace."""
from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from aura.core.inline_completion import (
    DEFAULT_COMPLETION_BASE_URL,
    DEFAULT_COMPLETION_MODEL,
    CompletionRequest,
    InlineCompletionController,
    make_ollama_fim_poster,
)
from aura.core.lsp_client import (
    LSPClient,
    _uri_to_path,
    language_id_for_path,
    language_server_command,
)
from aura.ui.qt import (
    QAction,
    QColor,
    QFont,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPainter,
    QPlainTextEdit,
    QPixmap,
    QPushButton,
    QRectF,
    QSize,
    Qt,
    QTextCursor,
    QTextDocument,
    QThread,
    QTimer,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.diff_view import UnifiedDiffHighlighter
from aura.ui.widgets.file_icons import file_icon, ui_icon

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


class CodeMinimap(QWidget):
    """Cursor/VS Code-style minimap: cached document preview + viewport.

    Renders the document as thin density bars on a cached pixmap, draws the
    visible-viewport rectangle, and supports click-to-jump and drag-to-scroll.
    """

    CHAR_W = 1
    LINE_H = 3

    def __init__(self, editor: QPlainTextEdit, tokens: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("codeMinimap")
        self._editor = editor
        self._tokens = tokens
        self._pixmap: QPixmap | None = None
        self._cache_key: tuple | None = None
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

    def _invalidate(self) -> None:
        self._cache_key = None
        self.update()

    def _layout_metrics(self) -> tuple[int, int, int]:
        """(line_h, content_h, scroll_offset) for the current state."""
        lines = max(self._editor.document().blockCount(), 1)
        h = max(self.height(), 1)
        line_h = self.LINE_H
        if lines * line_h > h:
            line_h = 1
        content_h = lines * line_h
        sb = self._editor.verticalScrollBar()
        mx = sb.maximum()
        offset = 0
        if content_h > h and mx > 0:
            offset = int(sb.value() / mx * (content_h - h))
        return line_h, content_h, offset

    def _render(self, line_h: int) -> QPixmap:
        doc = self._editor.document()
        w = max(self.width() - 8, 10)
        pm = QPixmap(w, max(doc.blockCount() * line_h, 1))
        pm.fill(QColor(str(self._tokens.get("editor_bg", "#0f1115"))))
        painter = QPainter(pm)
        color = QColor(str(self._tokens.get("text_muted", "#8b8e96")))
        color.setAlpha(110)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        y = 0
        block = doc.begin()
        while block.isValid():
            text = block.text()
            if text.strip():
                width = max(min(len(text.rstrip()), 120) * self.CHAR_W, 2)
                top = y + (1 if line_h >= 3 else 0)
                height = max(line_h - 1, 1)
                painter.drawRect(0, top, width, height)
            y += line_h
            if y > pm.height():
                break
            block = block.next()
        painter.end()
        return pm

    def _viewport_rect(self, content_h: int, offset: int) -> QRectF:
        sb = self._editor.verticalScrollBar()
        total = sb.maximum() + sb.pageStep()
        if total <= 0:
            return QRectF(2, 0, max(self.width() - 4, 1), content_h)
        top_frac = sb.value() / total
        vis_frac = sb.pageStep() / total
        vp_top = top_frac * content_h - offset
        vp_h = max(vis_frac * content_h, 2)
        return QRectF(2, vp_top, max(self.width() - 4, 1), vp_h)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(str(self._tokens.get("editor_bg", "#0f1115"))))
        line_h, content_h, offset = self._layout_metrics()
        key = (self._editor.document().revision(), self.width(), line_h)
        if self._cache_key != key or self._pixmap is None or self._pixmap.isNull():
            try:
                self._pixmap = self._render(line_h)
                self._cache_key = key
            except Exception:
                self._pixmap = None
        if self._pixmap is not None:
            painter.drawPixmap(4, -offset, self._pixmap)
        vp = self._viewport_rect(content_h, offset)
        overlay = QColor(str(self._tokens.get("accent", "#3b82f6")))
        overlay.setAlpha(30)
        painter.fillRect(vp, overlay)
        border = QColor(str(self._tokens.get("border_strong", "#363a41")))
        painter.setPen(border)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(vp.adjusted(-0.5, -0.5, 0.5, 0.5))

    def _jump_to(self, y: float) -> None:
        line_h, content_h, offset = self._layout_metrics()
        if line_h <= 0:
            return
        sb = self._editor.verticalScrollBar()
        doc_lines = max(self._editor.document().blockCount(), 1)
        target_vp_h = self._viewport_rect(content_h, offset).height()
        target_line = (y + offset - target_vp_h / 2) / line_h
        frac = max(min(target_line / doc_lines, 1.0), 0.0)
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
        line_h, _content_h, _offset = self._layout_metrics()
        if line_h <= 0:
            return
        sb = self._editor.verticalScrollBar()
        doc_lines = max(self._editor.document().blockCount(), 1)
        delta_lines = (y - self._drag_start_y) / line_h
        target = self._drag_start_value + delta_lines / doc_lines * sb.maximum()
        sb.setValue(int(max(min(target, sb.maximum()), 0)))
        event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._dragging = False
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt API)
        sb = self._editor.verticalScrollBar()
        steps = event.angleDelta().y() // 120
        sb.setValue(sb.value() - steps * 40)
        event.accept()


class _CompletionWorker(QThread):
    """Runs one FIM request off the GUI thread (poster failures yield '')."""

    finished_with_result = Signal(int, str)  # request id, raw completion

    def __init__(
        self, controller: InlineCompletionController, request: CompletionRequest, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._request = request

    def run(self) -> None:  # noqa: D102 (QThread API)
        self.finished_with_result.emit(self._request.request_id, self._controller.fetch(self._request))


class _LineNumberArea(QWidget):
    def __init__(self, editor: CodeEditorWidget) -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self):  # noqa: N802
        return self._editor.line_number_area_size()

    def paintEvent(self, event):  # noqa: N802
        self._editor.paint_line_numbers(event)


class CodeEditorWidget(QPlainTextEdit):
    """The raw text widget; use :class:`CodeEditor` from the UI layer."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._gutter = _LineNumberArea(self)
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

        self._update_gutter_width(0)
        self._highlight_current_line()

        # Inline ghost-text completion (Phase 5): debounced Ollama FIM.
        self._ghost_text = ""
        self._ghost_color = QColor(DEFAULT_TOKENS["editor_fg"])
        self._ghost_color.setAlpha(125)
        self._completion_enabled = True
        self._completion_suppressed: Callable[[], bool] | None = None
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

        digits = max(3, len(str(max(1, self.blockCount()))))
        return QSize(14 + self.fontMetrics().horizontalAdvance("9") * digits, 0)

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
        # Paint the current-line band first, then let Qt draw the text on top.
        painter = QPainter(self.viewport())
        block = self.textCursor().block()
        if block.isValid():
            top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
            height = round(self.blockBoundingRect(block).height())
            painter.fillRect(0, top, self.viewport().width(), height, self._current_line_bg)
        painter.end()
        super().paintEvent(event)
        self._paint_ghost()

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
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), self._gutter_bg)
        painter.setFont(self.font())

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current = self.textCursor().blockNumber()
        width = self._gutter.width() - 8

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.setPen(self._gutter_fg if block_number != current else self._gutter_current)
                painter.drawText(0, top, width, self.fontMetrics().height(),
                                 int(Qt.AlignmentFlag.AlignRight), number)
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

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
    ) -> None:
        self._completion_enabled = bool(enabled)
        self._completion_suppressed = suppressed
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
        self._completion_anchor = (request.request_id, self.textCursor().position())
        worker = _CompletionWorker(self._completion_controller, request, self)
        worker.finished_with_result.connect(self._on_completion_finished)
        worker.finished.connect(worker.deleteLater)
        self._completion_worker = worker
        worker.start()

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

        # Auto-indent: keep the current indentation, add one level after a block opener
        if key in (int(Qt.Key.Key_Return), int(Qt.Key.Key_Enter)):
            cursor = self.textCursor()
            line = cursor.block().text()[: cursor.positionInBlock()]
            indent = line[: len(line) - len(line.lstrip())]
            if line.rstrip().endswith(":"):
                indent += " " * self.tab_width()
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return

        if text and text in PAIRS:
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

        # Tab inserts spaces instead of a tab character
        if key == int(Qt.Key.Key_Tab) and not event.modifiers():
            self.insertPlainText(" " * self.tabStopDistance())
            return

        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        # Ctrl+click: go to definition via LSP.
        if event.button() == int(Qt.MouseButton.LeftButton) and \
                event.modifiers() & int(Qt.KeyboardModifier.ControlModifier):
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
            ai_menu = menu.addMenu("Agent Actions")
            actions = [
                ("Explain with Agent", "explain"),
                ("Review for Bugs", "review"),
                ("Refactor Code", "refactor"),
                ("Generate Docstrings", "docs"),
            ]
            for label, action_id in actions:
                act = QAction(label, menu)
                act.triggered.connect(
                    lambda _checked=False, aid=action_id, ed=parent_editor: ed._emit_ai_action(aid)
                )
                ai_menu.addAction(act)
        menu.exec(event.globalPos())


class _BreadcrumbBar(QWidget):
    """VS Code-style path breadcrumb shown above the editor surface."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("breadcrumbBar")
        self.setVisible(False)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(12, 2, 12, 2)
        self._row.setSpacing(4)
        self._row.addStretch(1)

    def set_path(self, path: str, root: str = "") -> None:
        while self._row.count() > 1:
            item = self._row.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.setVisible(bool(path))
        if not path:
            return
        segments = self._segments(path, root)
        for index, segment in enumerate(segments):
            if index:
                sep = QLabel("")
                sep.setFixedSize(10, 10)
                sep_icon = ui_icon("chevron_right", "#8b8e96", size=10)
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
            label = QLabel(segment)
            label.setObjectName("breadcrumbFile" if is_file else "breadcrumbSegment")
            label.setToolTip(path if is_file else str(Path(path).parent))
            self._row.insertWidget(self._row.count() - 1, label)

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
    ai_action_requested = Signal(str, str, str)  # action, file_path, code
    definition_reached = Signal(str, int, int)  # file_path, line, column

    def __init__(
        self,
        path: str | None = None,
        parent: QWidget | None = None,
        tokens: dict | None = None,
        workspace_root: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.path = path
        self._workspace_root = workspace_root or ""
        self._dirty = False
        self._tokens = tokens or DEFAULT_TOKENS
        self._highlighter: PygmentsHighlighter | None = None
        self._lsp_client: LSPClient | None = None
        self._lsp_change_timer = QTimer(self)
        self._lsp_change_timer.setSingleShot(True)
        self._lsp_change_timer.setInterval(800)
        self._lsp_change_timer.timeout.connect(self._send_lsp_change)
        self._build_ui()
        self.apply_theme(self._tokens)
        if path:
            self.load(path)

    inline_edit_requested = Signal(str, str)

    # -- AI inline edit (Cursor Ctrl+K) -----------------------------------
    def _ensure_inline_widgets(self) -> None:
        if getattr(self, "_inline_prompt", None) is None:
            self._inline_prompt = _InlinePromptBar(self)
            self._inline_prompt.submitted.connect(self._on_inline_submit)
        if getattr(self, "_inline_preview", None) is None:
            self._inline_preview = _InlineDiffPreview(self._tokens, self)
            self._inline_preview.accepted.connect(self._accept_inline_edit)
            self._inline_preview.rejected.connect(self._dismiss_inline)
        if getattr(self, "_inline_shortcut", None) is None and QShortcut is not None:
            self._inline_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
            self._inline_shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            self._inline_shortcut.activated.connect(self.show_inline_prompt)

    def show_inline_prompt(self) -> None:
        """Open the inline prompt anchored to the current selection."""
        self._ensure_inline_widgets()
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
        start, end = getattr(self, "_inline_anchor", (0, 0))
        cursor = self.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(self._inline_new or "")
        self._dismiss_inline()

    def _dismiss_inline(self) -> None:
        self._inline_preview.hide()
        self._inline_prompt.hide()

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

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.breadcrumb = _BreadcrumbBar(self)
        layout.addWidget(self.breadcrumb)

        self.find_bar = self._build_find_bar()
        self.find_bar.setVisible(False)
        layout.addWidget(self.find_bar)

        self.editor = CodeEditorWidget(self)
        self.editor.textChanged.connect(self._on_changed)
        self.editor.cursorPositionChanged.connect(self._emit_cursor)
        self.minimap = CodeMinimap(self.editor, self._tokens, self)
        editor_row = QWidget(self)
        editor_h = QHBoxLayout(editor_row)
        editor_h.setContentsMargins(0, 0, 0, 0)
        editor_h.setSpacing(0)
        editor_h.addWidget(self.editor, 1)
        editor_h.addWidget(self.minimap)
        layout.addWidget(editor_row, 1)

        if HAVE_PYGMENTS:
            self._highlighter = PygmentsHighlighter(self.editor.document(), self.path)

    def _build_find_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("find_bar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(8, 4, 8, 4)
        row.setSpacing(6)

        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("Find in file…")
        self.find_edit.setMaximumWidth(260)
        self.find_edit.returnPressed.connect(self.find_next)
        self.find_edit.textChanged.connect(self._refresh_match_count)

        self.replace_edit = QLineEdit()
        self.replace_edit.setPlaceholderText("Replace with…")
        self.replace_edit.setMaximumWidth(260)
        self.replace_edit.returnPressed.connect(self.replace_current)

        self.match_label = QLabel("")
        self.match_label.setObjectName("mutedLabel")

        prev_btn = QPushButton("")
        prev_btn.setObjectName("compactButton")
        prev_btn.setProperty("secondary", True)
        prev_btn.setFixedWidth(28)
        prev_icon = ui_icon("arrow_up", "#8b8e96", size=14)
        if not prev_icon.isNull():
            prev_btn.setIcon(prev_icon)
            prev_btn.setIconSize(QSize(14, 14))
        prev_btn.clicked.connect(self.find_prev)
        next_btn = QPushButton("")
        next_btn.setObjectName("compactButton")
        next_btn.setProperty("secondary", True)
        next_btn.setFixedWidth(28)
        next_icon = ui_icon("arrow_down", "#8b8e96", size=14)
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
        close_icon = ui_icon("close", "#8b8e96", size=14)
        if not close_icon.isNull():
            close_btn.setIcon(close_icon)
            close_btn.setIconSize(QSize(14, 14))
        close_btn.clicked.connect(lambda: self.find_bar.setVisible(False))

        for w in (self.find_edit, prev_btn, next_btn, self.match_label, self.replace_edit,
                  replace_btn, replace_all_btn, close_btn):
            row.addWidget(w)
        row.addStretch()
        return bar

    # -- public API ----------------------------------------------------
    def toggle_find(self) -> None:
        visible = not self.find_bar.isVisible()
        self.find_bar.setVisible(visible)
        if visible:
            cursor = self.editor.textCursor()
            if cursor.hasSelection():
                self.find_edit.setText(cursor.selectedText())
            self.find_edit.setFocus()
            self.find_edit.selectAll()

    def find_next(self) -> None:
        self._do_find(backwards=False)

    def find_prev(self) -> None:
        self._do_find(backwards=True)

    def _do_find(self, backwards: bool) -> None:
        needle = self.find_edit.text()
        if not needle:
            return
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if not self.editor.find(needle, flags):
            # wrap around
            cursor = self.editor.textCursor()
            cursor.movePosition(
                QTextCursor.MoveOperation.End if backwards else QTextCursor.MoveOperation.Start
            )
            self.editor.setTextCursor(cursor)
            self.editor.find(needle, flags)

    def _refresh_match_count(self) -> None:
        needle = self.find_edit.text()
        if not needle:
            self.match_label.setText("")
            return
        count = self.editor.toPlainText().count(needle)
        self.match_label.setText(f"{count} match{'es' if count != 1 else ''}")

    def replace_current(self) -> None:
        cursor = self.editor.textCursor()
        if cursor.hasSelection() and cursor.selectedText() == self.find_edit.text():
            cursor.insertText(self.replace_edit.text())
        self.find_next()

    def replace_all(self) -> None:
        needle, replacement = self.find_edit.text(), self.replace_edit.text()
        if not needle:
            return
        text = self.editor.toPlainText()
        self.editor.setPlainText(text.replace(needle, replacement))
        self._refresh_match_count()

    # -- file IO -------------------------------------------------------
    def load(self, path: str) -> None:
        self.path = path
        self._update_breadcrumb()
        try:
            size = Path(path).stat().st_size
        except OSError:
            size = 0
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        self.editor.setPlainText(text)
        if self._highlighter is not None:
            self._highlighter.set_path(path if size <= MAX_HIGHLIGHT_BYTES else None)
        self._dirty = False
        self.editor.document().setModified(False)
        self._start_lsp(path, text)

    def set_workspace_root(self, root: str) -> None:
        self._workspace_root = root or ""
        self._update_breadcrumb()

    def _update_breadcrumb(self) -> None:
        bar = getattr(self, "breadcrumb", None)
        if bar is not None:
            bar.set_path(self.path or "", self._workspace_root)

    # -- LSP -------------------------------------------------------------

    def _start_lsp(self, path: str, text: str) -> None:
        """Start the language server for this file and sync the open document."""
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
            self._lsp_client = client
        except Exception:
            # LSP is a best-effort enhancement; never block editing on it.
            self._lsp_client = None

    def _stop_lsp(self) -> None:
        if self._lsp_client is not None:
            try:
                self._lsp_client.close_document(self.path or "")
            except Exception:
                pass
            try:
                self._lsp_client.shutdown(timeout=2.0)
            except Exception:
                pass
            self._lsp_client = None

    def _send_lsp_change(self) -> None:
        if self._lsp_client is None or not self.path:
            return
        try:
            self._lsp_client.change_document(self.path, self.editor.toPlainText())
        except Exception:
            pass

    def lsp_diagnostics(self) -> list[dict]:
        """Latest LSP diagnostics for this file, lines/columns made 1-based."""
        if self._lsp_client is None or not self.path:
            return []
        try:
            raw = self._lsp_client.diagnostics_for(self.path)
        except Exception:
            return []
        out: list[dict] = []
        for diag in raw:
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
            out.append(
                {
                    "line": line,
                    "column": column,
                    "severity": severity,
                    "message": str(diag.get("message", ""))[:300],
                    "source": str(diag.get("source", "") or "lsp"),
                }
            )
        return out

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
        Path(target).write_text(self.editor.toPlainText(), encoding="utf-8")
        if self.path != target:
            self.path = target
            if self._highlighter is not None:
                self._highlighter.set_path(target)
        self._dirty = False
        self.editor.document().setModified(False)
        return target

    def reload_from_disk(self) -> bool:
        if not self.path or self._dirty:
            return False
        pos = self.editor.textCursor().position()
        self.load(self.path)
        cursor = self.editor.textCursor()
        cursor.setPosition(min(pos, len(self.editor.toPlainText())))
        self.editor.setTextCursor(cursor)
        return True

    def text(self) -> str:
        return self.editor.toPlainText()

    def set_text(self, text: str) -> None:
        self.editor.setPlainText(text)
        self._dirty = False
        self.editor.document().setModified(False)

    def is_dirty(self) -> bool:
        return self._dirty

    def goto_line(self, line: int, column: int = 1) -> None:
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

    def set_tab_width(self, width: int) -> None:
        self.editor.setTabStopDistance(width * self.editor.fontMetrics().horizontalAdvance(" "))

    def tab_width(self) -> int:
        space = max(1, self.editor.fontMetrics().horizontalAdvance(" "))
        return max(1, round(self.editor.tabStopDistance() / space))

    def set_word_wrap(self, enabled: bool) -> None:
        self.editor.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled else QPlainTextEdit.LineWrapMode.NoWrap
        )

    def configure_completion(self, enabled: bool, model: str, base_url: str, suppressed=None) -> None:
        self.editor.configure_completion(enabled, model, base_url, suppressed)

    # -- signals -------------------------------------------------------
    def _on_changed(self) -> None:
        if not self.editor.document().isModified():
            return
        self._dirty = True
        self.text_changed.emit()
        self._lsp_change_timer.start()

    def _emit_cursor(self) -> None:
        cursor = self.editor.textCursor()
        self.cursor_position_changed.emit(cursor.blockNumber() + 1, cursor.positionInBlock() + 1)

    def selected_or_all_text(self) -> str:
        cursor = self.editor.textCursor()
        if cursor.hasSelection():
            return cursor.selectedText().replace("\u2029", "\n")
        return self.editor.toPlainText()

    def _emit_ai_action(self, action: str) -> None:
        code = self.selected_or_all_text()
        if not code.strip():
            return
        self.ai_action_requested.emit(action, str(self.path or ""), code)
