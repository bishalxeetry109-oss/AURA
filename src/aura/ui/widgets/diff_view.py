"""Inline diff view used by agent approvals and change review."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from aura.ui.qt import (
    QColor,
    QEvent,
    QFont,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPainter,
    QPlainTextEdit,
    QSplitter,
    QSyntaxHighlighter,
    Qt,
    QTextCharFormat,
    QTextCursor,
    QTextEdit,
    QToolTip,
    QVBoxLayout,
    QWidget,
    Signal,
)


def _word_segments(old: str, new: str) -> list[tuple[str, bool]]:
    """Split ``new`` into chunks against ``old`` and mark the changed ones."""
    matcher = difflib.SequenceMatcher(None, old, new)
    segments: list[tuple[str, bool]] = []
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if j1 == j2:
            continue
        segments.append((new[j1:j2], tag != "equal"))
    return segments or [(new, False)]


def _paired_indices(entries: list[tuple[str, str]]) -> dict[int, int]:
    """Pair each removed line with the added line that replaced it."""
    pairs: dict[int, int] = {}
    index = 0
    total = len(entries)
    while index < total:
        if entries[index][0] != "del":
            index += 1
            continue
        dels: list[int] = []
        while index < total and entries[index][0] == "del":
            dels.append(index)
            index += 1
        adds: list[int] = []
        while index < total and entries[index][0] == "add":
            adds.append(index)
            index += 1
        for removed, added in zip(dels, adds, strict=False):
            pairs[removed] = added
            pairs[added] = removed
    return pairs


_OVERVIEW_RAIL_DEFAULT = True


def set_overview_rail_default(visible: bool) -> None:
    """Set the default visibility for newly created diff overview rails."""
    global _OVERVIEW_RAIL_DEFAULT
    _OVERVIEW_RAIL_DEFAULT = bool(visible)


class UnifiedDiffHighlighter(QSyntaxHighlighter):
    """Colors unified diff headers, hunk markers, additions, and deletions."""

    def __init__(self, document, tokens: dict) -> None:
        super().__init__(document)
        self._tokens = tokens

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt API)
        if not text:
            return
        fmt = QTextCharFormat()
        if text.startswith(("diff --git", "index ", "--- ", "+++ ")):
            fmt.setForeground(QColor(self._tokens["text_muted"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("@@"):
            fmt.setForeground(QColor(self._tokens["accent_soft"]))
            fmt.setFontWeight(QFont.Weight.Bold)
            bg = QColor(self._tokens["accent"])
            bg.setAlpha(28)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("+"):
            fmt.setForeground(QColor(self._tokens["success"]))
            bg = QColor(self._tokens["success"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)
        elif text.startswith("-"):
            fmt.setForeground(QColor(self._tokens["error"]))
            bg = QColor(self._tokens["error"])
            bg.setAlpha(24)
            fmt.setBackground(bg)
            self.setFormat(0, len(text), fmt)


def diff_lines(old: str, new: str, context: int = 3, max_lines: int = 200) -> list[tuple[str, str]]:
    """Return (kind, text) pairs. Kind is add, del, hunk, same or note."""
    old_lines = old.splitlines()
    new_lines = new.splitlines()
    raw = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=context))
    out: list[tuple[str, str]] = []
    for line in raw[2:]:  # skip --- and +++ headers
        if line.startswith("@@"):
            out.append(("hunk", line))
        elif line.startswith("+"):
            out.append(("add", line[1:]))
        elif line.startswith("-"):
            out.append(("del", line[1:]))
        elif line.startswith(" "):
            out.append(("same", line[1:]))
        else:
            out.append(("same", line))
    if len(out) > max_lines:
        hidden = len(out) - max_lines
        out = out[:max_lines]
        out.append(("note", f"… {hidden} more diff lines not shown"))
    if not out and old != new:
        out = [("note", "No line diff available for this change.")]
    if not out:
        out = [("note", "This change leaves the text the same.")]
    return out


@dataclass(frozen=True)
class Hunk:
    """One diff hunk with its header and (kind, text) lines."""

    header: str
    lines: list[tuple[str, str]]
    start_old: int
    start_new: int
    count_old: int
    count_new: int


_HUNK_HEADER_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")


def diff_hunks(old: str, new: str, context: int = 3, max_lines: int = 200) -> list[Hunk]:
    """Parse a unified diff into a list of :class:`Hunk` objects.

    Returns an empty list when there are no changes.
    """
    pairs = diff_lines(old, new, context=context, max_lines=max_lines)
    hunks: list[Hunk] = []
    current: list[tuple[str, str]] | None = None
    header = ""
    start_old = start_new = count_old = count_new = 0
    for kind, text in pairs:
        if kind == "hunk":
            if current is not None:
                hunks.append(Hunk(header, current, start_old, start_new, count_old, count_new))
            m = _HUNK_HEADER_RE.match(text)
            if m:
                start_old = int(m.group(1))
                count_old = int(m.group(2) or 1)
                start_new = int(m.group(3))
                count_new = int(m.group(4) or 1)
            else:
                start_old = start_new = count_old = count_new = 0
            header = text
            current = []
        elif kind == "note":
            if current is not None:
                hunks.append(Hunk(header, current, start_old, start_new, count_old, count_new))
                current = None
            hunks.append(Hunk(text, [], 0, 0, 0, 0))
        else:
            if current is None:
                current = []
            current.append((kind, text))
    if current is not None:
        hunks.append(Hunk(header, current, start_old, start_new, count_old, count_new))
    return hunks


def apply_hunks(old: str, hunks: list[Hunk], accept: set[int]) -> str:
    """Reconstruct ``old`` applying only the hunks whose index is in ``accept``.

    Added lines from accepted hunks are inserted; deleted lines from accepted
    hunks are removed. Context lines are always preserved. Hunks not in
    ``accept`` are left as in ``old``.
    """
    had_trailing_newline = old.endswith("\n")
    old_lines = old.splitlines()
    accepted = sorted(
        ((i, h) for i, h in enumerate(hunks) if i in accept and h.lines),
        key=lambda t: t[1].start_old,
    )
    result: list[str] = []
    old_idx = 0
    for _idx, hunk in accepted:
        start = max(0, hunk.start_old - 1)
        while old_idx < start and old_idx < len(old_lines):
            result.append(old_lines[old_idx])
            old_idx += 1
        old_idx = start
        old_ptr = start
        new_lines: list[str] = []
        for kind, text in hunk.lines:
            if kind == "same":
                if old_ptr < len(old_lines):
                    new_lines.append(old_lines[old_ptr])
                old_ptr += 1
            elif kind == "del":
                old_ptr += 1
            elif kind == "add":
                new_lines.append(text)
        old_idx = old_ptr
        result.extend(new_lines)
    while old_idx < len(old_lines):
        result.append(old_lines[old_idx])
        old_idx += 1
    text = "\n".join(result)
    if had_trailing_newline and text and not text.endswith("\n"):
        text += "\n"
    return text


class _DiffOverviewRail(QWidget):
    """Thin change-density rail pinned to the right edge of a unified diff."""

    jump_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diffOverviewRail")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self._hover_line: int | None = None
        self._marks: list[tuple[float, str, int]] = []
        self._line_texts: dict[int, str] = {}
        self._tokens: dict = {}

    def set_marks(
        self,
        marks: list[tuple[float, str, int]],
        tokens: dict | None = None,
        line_texts: dict[int, str] | None = None,
    ) -> None:
        self._marks = list(marks)
        if tokens is not None:
            self._tokens = tokens
        if line_texts is not None:
            self._line_texts = dict(line_texts)
        self.update()

    def _kind_at(self, line: int) -> str:
        for _fraction, kind, mark_line in self._marks:
            if mark_line == line:
                return kind
        return "add"

    def event(self, event) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.ToolTip:
            line = self.line_at(event.pos().y())
            if line is None:
                QToolTip.hideText()
                return True
            text = self._line_texts.get(line, "").strip()
            sign = "+" if self._kind_at(line) == "add" else "\u2212"
            QToolTip.showText(event.globalPos(), f"{sign} line {line + 1}: {text}", self)
            return True
        return super().event(event)

    def line_at(self, y: float) -> int | None:
        """Nearest change line for a click at ``y`` (None when off the mark)."""
        if not self._marks:
            return None
        height = max(1.0, float(self.height()))
        target = min(1.0, max(0.0, float(y) / height))
        best = min(self._marks, key=lambda mark: abs(mark[0] - target))
        if abs(best[0] - target) > 0.08:
            return None
        return int(best[2])

    def jump_at(self, y: float) -> int | None:
        line = self.line_at(y)
        if line is not None:
            self.jump_requested.emit(line)
        return line

    def hover_line(self) -> int | None:
        return self._hover_line

    def _update_hover(self, y: float) -> None:
        line = self.line_at(y)
        if line != self._hover_line:
            self._hover_line = line
            self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._update_hover(event.position().y())
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._hover_line is not None:
            self._hover_line = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self.jump_at(event.position().y())
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if not self._marks:
            return
        height = float(self.height())
        width = float(self.width())
        if height <= 4.0 or width <= 2.0:
            return
        tokens = self._tokens or {}
        colors = {
            "add": str(tokens.get("success") or "#36a37a"),
            "del": str(tokens.get("error") or "#df556b"),
        }
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        step = 2.0 if len(self._marks) < height / 2.0 else 1.0
        painter.setPen(Qt.PenStyle.NoPen)
        for fraction, kind, mark_line in self._marks:
            color = QColor(colors.get(kind, colors["add"]))
            hovered = self._hover_line is not None and mark_line == self._hover_line
            color.setAlpha(255 if hovered else 200)
            mark_h = step + 1.0 if hovered else step
            y = min(height - mark_h, max(0.0, fraction * (height - mark_h)))
            inset = 0.5 if hovered else 1.0
            painter.fillRect(inset, y, width - inset * 2.0, mark_h, color)
        painter.end()


class DiffView(QTextEdit):
    """Read-only, colour-coded unified diff. Hidden when there is no diff."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diffView")
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setMaximumHeight(190)
        self.setVisible(False)
        self._tokens: dict = {}
        self._marks: list[tuple[float, str, int]] = []
        self._line_texts: dict[int, str] = {}
        self._collapsed_hunks: set[int] = set()
        self._overview_visible = _OVERVIEW_RAIL_DEFAULT
        self._rail: _DiffOverviewRail | None = None

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        edge = QColor(str(tokens.get("border") or "#26272d"))
        spec_scale = max(0.45, float(tokens.get("specular_weight") or 0.88) / 0.88)
        edge.setAlphaF(min(1.0, 0.55 * spec_scale))
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        focus_sheet = (
            f"QTextEdit:focus {{ border: 1px solid "
            f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 0.60); "
            f"border-left: 2px solid rgba({accent.red()}, {accent.green()}, {accent.blue()}, 0.80); }}"
        )
        self.setStyleSheet(
            f"QTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-left:2px solid "
            f"rgba({edge.red()}, {edge.green()}, {edge.blue()}, {edge.alphaF():.2f}); "
            f"border-radius:8px; padding:10px; "
            f"selection-background-color:{tokens.get('selection', tokens.get('accent', '#26314b'))}; "
            f"selection-color:{tokens.get('text', '#ffffff')}; }}\n{focus_sheet}"
        )
        if self._rail is not None:
            self._rail.set_marks(self._marks, tokens)
        if getattr(self, "_last", None) is not None:
            self._paint(self._last)

    def set_diff(self, old: str, new: str) -> None:
        self._last = (old, new)
        self.clear()
        self._paint(self._last)
        self.setVisible(True)

    def _paint(self, pair: tuple[str, str]) -> None:
        old, new = pair
        cursor = self.textCursor()
        marks: list[tuple[int, str]] = []
        line_texts: dict[int, str] = {}
        line_index = 0
        entries = list(diff_lines(old, new))
        partners = _paired_indices(entries)
        for position, (kind, text) in enumerate(entries):
            fmt = QTextCharFormat()
            if self._tokens:
                color = {
                    "add": self._tokens.get("success", "#27C978"),
                    "del": self._tokens.get("error", "#F06464"),
                    "hunk": self._tokens.get("accent_soft", "#5798FF"),
                    "same": self._tokens.get("text_muted", "#A3ADBD"),
                    "note": self._tokens.get("text_faint", "#687487"),
                }.get(kind, self._tokens.get("text", "#F4F6FA"))
                fmt.setForeground(QColor(color))
                if kind in ("add", "del"):
                    tint = QColor(
                        str(
                            self._tokens.get(
                                "success" if kind == "add" else "error", "#2ea043"
                            )
                        )
                    )
                    tint.setAlpha(24)
                    fmt.setBackground(tint)
                if kind == "hunk":
                    accent = QColor(str(self._tokens.get("accent") or "#6c94f5"))
                    accent.setAlpha(40)
                    fmt.setBackground(accent)
                    fmt.setFontWeight(QFont.Weight.DemiBold)
            if kind in ("add", "del"):
                marks.append((line_index, kind))
            line_texts[line_index] = text
            prefix = self._prefix(kind)
            if kind == "hunk":
                prefix = "\u25be " + prefix
            if prefix:
                cursor.insertText(prefix, fmt)
            partner = partners.get(position)
            segments = (
                _word_segments(entries[partner][1], text)
                if partner is not None and self._tokens
                else [(text, False)]
            )
            for chunk, changed in segments:
                if changed:
                    strong = QTextCharFormat(fmt)
                    highlight = QColor(
                        str(
                            self._tokens.get(
                                "success" if kind == "add" else "error", "#6c94f5"
                            )
                        )
                    )
                    highlight.setAlpha(74)
                    strong.setBackground(highlight)
                    strong.setFontWeight(QFont.Weight.Bold)
                    cursor.insertText(chunk, strong)
                else:
                    cursor.insertText(chunk, fmt)
            cursor.insertText("\n", fmt)
            line_index += 1
        total = max(1, line_index)
        self._marks = [(index / total, kind, index) for index, kind in marks]
        self._line_texts = line_texts
        self._collapsed_hunks.clear()
        self._sync_rail()
        self.moveCursor(QTextCursor.MoveOperation.Start)
        self.setVisible(True)

    def _jump_to_line(self, line: int) -> None:
        block = self.document().findBlockByNumber(int(line))
        if not block.isValid():
            return
        self.setTextCursor(QTextCursor(block))
        self.ensureCursorVisible()

    def _step_change(self, step: int) -> None:
        """Move the cursor to the next/previous changed line (wrapping)."""
        lines = sorted(line for _fraction, _kind, line in self._marks)
        if not lines:
            return
        current = self.textCursor().blockNumber()
        if step > 0:
            target = next((line for line in lines if line > current), lines[0])
        else:
            earlier = [line for line in lines if line < current]
            target = earlier[-1] if earlier else lines[-1]
        self._jump_to_line(target)

    def _hunk_ranges(self) -> list[tuple[int, int]]:
        document = self.document()
        starts = [
            number
            for number in range(document.blockCount())
            if document.findBlockByNumber(number).text().startswith(("\u25be", "\u25b8"))
        ]
        ranges: list[tuple[int, int]] = []
        for index, start in enumerate(starts):
            end = starts[index + 1] if index + 1 < len(starts) else document.blockCount()
            ranges.append((start, end))
        return ranges

    def _toggle_hunk(self, start: int, end: int) -> None:
        collapsing = start not in self._collapsed_hunks
        if collapsing:
            self._collapsed_hunks.add(start)
        else:
            self._collapsed_hunks.discard(start)
        block = self.document().findBlockByNumber(start)
        if block.isValid():
            raw = self._line_texts.get(start, "").strip()
            folded = max(0, end - start - 1)
            if collapsing:
                replacement = f"\u25b8 {raw}  \u00b7  {folded} lines folded"
            else:
                replacement = f"\u25be {raw}"
            cursor = QTextCursor(block)
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
            cursor.movePosition(
                QTextCursor.MoveOperation.EndOfBlock,
                QTextCursor.MoveMode.KeepAnchor,
            )
            cursor.insertText(replacement)
        for number in range(start + 1, end):
            line = self.document().findBlockByNumber(number)
            if line.isValid():
                line.setVisible(not collapsing)
        self._announce_hunk(f"Hunk folded \u00b7 {folded} lines" if collapsing else "Hunk expanded")

    def _announce_hunk(self, message: str) -> None:
        """Report a fold/unfold on the host window's status bar when present."""
        window = self.window()
        status_fn = getattr(window, "statusBar", None)
        if not callable(status_fn):
            return
        try:
            bar = status_fn()
        except RuntimeError:
            return
        if bar is not None:
            bar.showMessage(message, 2200)

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            block = self.cursorForPosition(event.position().toPoint()).block()
            if block.text().startswith(("\u25be ", "\u25b8 ")):
                number = block.blockNumber()
                for start, end in self._hunk_ranges():
                    if start == number:
                        self._toggle_hunk(start, end)
                        event.accept()
                        return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if (
            event.modifiers() & Qt.KeyboardModifier.AltModifier
            and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up)
        ):
            self._step_change(1 if event.key() == Qt.Key.Key_Down else -1)
            event.accept()
            return
        if event.key() in (
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        ) and not (
            event.modifiers()
            & (
                Qt.KeyboardModifier.ControlModifier
                | Qt.KeyboardModifier.ShiftModifier
                | Qt.KeyboardModifier.AltModifier
            )
        ):
            block = self.textCursor().block()
            if block.text().startswith(("\u25be", "\u25b8")):
                number = block.blockNumber()
                for start, end in self._hunk_ranges():
                    if start == number:
                        self._toggle_hunk(start, end)
                        event.accept()
                        return
        super().keyPressEvent(event)

    def _sync_rail(self) -> None:
        viewport = self.viewport()
        rail = self._rail
        if rail is None:
            rail = self._rail = _DiffOverviewRail(viewport)
            rail.jump_requested.connect(self._jump_to_line)
        rail.setGeometry(max(0, viewport.width() - 9), 0, 8, viewport.height())
        rail.set_marks(self._marks, self._tokens, getattr(self, "_line_texts", None))
        rail.setVisible(self._overview_visible)
        rail.raise_()

    def set_overview_rail_visible(self, visible: bool) -> None:
        self._overview_visible = bool(visible)
        if self._rail is not None:
            self._rail.setVisible(self._overview_visible)

    def overview_rail_visible(self) -> bool:
        return self._overview_visible

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        if self._rail is not None:
            self._sync_rail()

    def _prefix(self, kind: str) -> str:
        return {"add": "+", "del": "-", "hunk": "", "same": " ", "note": ""}.get(kind, " ")

    def text_lines(self) -> list[str]:
        return self.toPlainText().splitlines()


class SideBySideDiffView(QWidget):
    """Two-column diff reconstructed from unified diff text.

    Every diff row emits exactly one line per pane so the columns stay
    line-aligned: additions leave the left side blank, deletions leave the
    right side blank, context appears on both.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tokens: dict = {}
        self.setObjectName("sideBySideDiff")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._left = self._make_pane(font)
        self._right = self._make_pane(font)
        self._change_rows: list[int] = []
        self._hover_row: int | None = None
        self._rows: list[tuple[tuple[str, str] | None, tuple[str, str] | None]] = []
        self._collapsed_rows: set[int] = set()
        self._left.installEventFilter(self)
        self._right.installEventFilter(self)
        self._splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self._splitter.setObjectName("diffSplitter")
        self._splitter.setChildrenCollapsible(False)
        self._splitter.setHandleWidth(6)
        self._splitter.addWidget(self._left)
        self._splitter.addWidget(self._right)

        self._column_bar = QFrame(self)
        self._column_bar.setObjectName("diffColumnBar")
        column_lay = QHBoxLayout(self._column_bar)
        column_lay.setContentsMargins(0, 0, 0, 0)
        column_lay.setSpacing(6)
        self._left_header = QLabel("Original", self._column_bar)
        self._left_header.setObjectName("diffColumnHeader")
        self._right_header = QLabel("Modified", self._column_bar)
        self._right_header.setObjectName("diffColumnHeader")
        column_lay.addWidget(self._left_header, 1)
        column_lay.addWidget(self._right_header, 1)
        layout.addWidget(self._column_bar)
        layout.addWidget(self._splitter, 1)
        self._left.verticalScrollBar().valueChanged.connect(
            self._right.verticalScrollBar().setValue
        )
        self._right.verticalScrollBar().valueChanged.connect(
            self._left.verticalScrollBar().setValue
        )
        self._syncing_selection = False
        self._left.selectionChanged.connect(
            lambda: self._sync_selection(self._left, self._right)
        )
        self._right.selectionChanged.connect(
            lambda: self._sync_selection(self._right, self._left)
        )

    @staticmethod
    def _make_pane(font: QFont) -> QPlainTextEdit:
        pane = QPlainTextEdit()
        pane.setReadOnly(True)
        pane.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        pane.setFont(font)
        pane.setMouseTracking(True)
        return pane

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        bg = tokens.get("editor_bg", "#1e1e1e")
        fg = tokens.get("text", "#ddd")
        border = tokens.get("border", "#333")
        edge = QColor(str(border))
        spec_scale = max(0.45, float(tokens.get("specular_weight") or 0.88) / 0.88)
        edge.setAlphaF(min(1.0, 0.55 * spec_scale))
        edge_css = f"rgba({edge.red()}, {edge.green()}, {edge.blue()}, {edge.alphaF():.2f})"
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        focus_css = (
            f"\nQPlainTextEdit:focus {{ border: 1px solid "
            f"rgba({accent.red()}, {accent.green()}, {accent.blue()}, 0.60); "
            f"border-left: 2px solid rgba({accent.red()}, {accent.green()}, {accent.blue()}, 0.80); }}"
        )
        sheet = (
            f"QPlainTextEdit {{ background:{bg}; color:{fg}; border:none; "
            f"border-left:2px solid {edge_css}; padding:8px 10px; "
            f"selection-background-color:{tokens.get('selection', tokens.get('accent', '#26314b'))}; "
            f"selection-color:{tokens.get('text', '#ffffff')}; }}{focus_css}"
        )
        self._left.setStyleSheet(sheet)
        self._right.setStyleSheet(sheet)
        if getattr(self, "_last_text", None) is not None:
            self.set_diff_text(self._last_text)

    def set_files(self, old_name: str, new_name: str) -> None:
        """Label the two columns with the compared file names."""
        left = old_name or "Original"
        right = new_name or "Modified"
        self._left_header.setText(left)
        self._right_header.setText(right)

    def column_labels(self) -> tuple[str, str]:
        return self._left_header.text(), self._right_header.text()

    def set_diff_text(self, diff_text: str) -> None:
        self._last_text = diff_text
        rows = self._parse(diff_text)
        self._rows = rows
        self._collapsed_rows.clear()
        self._change_rows = [
            index
            for index, pair in enumerate(rows)
            if any(
                cell is not None and cell[0] in ("add", "del")
                for cell in pair
            )
        ]
        self._paint(self._left, [r[0] for r in rows])
        self._paint(self._right, [r[1] for r in rows])

    def _hunk_rows(self) -> list[tuple[int, int]]:
        starts = [
            index
            for index, pair in enumerate(self._rows)
            if any(cell is not None and cell[0] == "hunk" for cell in pair)
        ]
        ranges: list[tuple[int, int]] = []
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(self._rows)
            ranges.append((start, end))
        return ranges

    def _toggle_hunk_row(self, start: int, end: int) -> None:
        collapsing = start not in self._collapsed_rows
        if collapsing:
            self._collapsed_rows.add(start)
        else:
            self._collapsed_rows.discard(start)
        pair = self._rows[start]
        folded = max(0, end - start - 1)
        for pane, cell in ((self._left, pair[0]), (self._right, pair[1])):
            block = pane.document().findBlockByNumber(start)
            if block.isValid():
                raw = cell[1] if cell else ""
                if collapsing:
                    text = f"\u25b8 {raw}  \u00b7  {folded} rows folded"
                else:
                    text = f"\u25be {raw}".rstrip()
                cursor = QTextCursor(block)
                cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
                cursor.movePosition(
                    QTextCursor.MoveOperation.EndOfBlock,
                    QTextCursor.MoveMode.KeepAnchor,
                )
                cursor.insertText(text)
            for number in range(start + 1, end):
                line = pane.document().findBlockByNumber(number)
                if line.isValid():
                    line.setVisible(not collapsing)

    def _step_change(self, step: int, pane: QPlainTextEdit | None = None) -> None:
        """Move the cursor between changed rows (wrapping) in a pane."""
        pane = pane or self._left
        rows = self._change_rows
        if not rows:
            return
        current = pane.textCursor().blockNumber()
        if step > 0:
            target = next((row for row in rows if row > current), rows[0])
        else:
            earlier = [row for row in rows if row < current]
            target = earlier[-1] if earlier else rows[-1]
        block = pane.document().findBlockByNumber(target)
        if block.isValid():
            pane.setTextCursor(QTextCursor(block))
            pane.ensureCursorVisible()

    def _set_hover_row(self, row: int | None) -> None:
        """Highlight the same row in both panes under the pointer."""
        if row == self._hover_row:
            return
        self._hover_row = row
        tokens = self._tokens or {}
        hover = QColor(str(tokens.get("accent") or "#6c94f5"))
        hover.setAlpha(30)
        for pane in (self._left, self._right):
            selections = []
            if row is not None:
                block = pane.document().findBlockByNumber(row)
                if block.isValid():
                    cursor = QTextCursor(block)
                    cursor.movePosition(
                        QTextCursor.MoveOperation.EndOfBlock,
                        QTextCursor.MoveMode.KeepAnchor,
                    )
                    selection = QTextEdit.ExtraSelection()
                    selection.cursor = cursor
                    selection.format.setBackground(hover)
                    selections.append(selection)
            pane.setExtraSelections(selections)

    def _sync_selection(self, source: QPlainTextEdit, target: QPlainTextEdit) -> None:
        """Mirror a text selection across the two diff panes."""
        if self._syncing_selection:
            return
        cursor = source.textCursor()
        if not cursor.hasSelection():
            return
        self._syncing_selection = True
        try:
            mirror = QTextCursor(target.document())
            mirror.setPosition(cursor.anchor())
            mirror.setPosition(cursor.position(), QTextCursor.MoveMode.KeepAnchor)
            target.setTextCursor(mirror)
        finally:
            self._syncing_selection = False

    def eventFilter(self, obj, event) -> bool:  # noqa: N802 (Qt API)
        if obj in (self._left, self._right):
            if event.type() == QEvent.Type.MouseMove:
                row = obj.cursorForPosition(event.position().toPoint()).block().blockNumber()
                if row >= 0:
                    self._set_hover_row(row)
                return False
            if event.type() == QEvent.Type.Leave:
                self._set_hover_row(None)
                return False
            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                block = obj.cursorForPosition(event.position().toPoint()).block()
                if block.text().startswith(("\u25be", "\u25b8")):
                    number = block.blockNumber()
                    for start, end in self._hunk_rows():
                        if start == number:
                            self._toggle_hunk_row(start, end)
                            return True
            if (
                event.type() == QEvent.Type.KeyPress
                and event.modifiers() & Qt.KeyboardModifier.AltModifier
                and event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up)
            ):
                self._step_change(1 if event.key() == Qt.Key.Key_Down else -1, obj)
                return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _parse(diff_text: str) -> list[tuple[tuple[str, str] | None, tuple[str, str] | None]]:
        """Return (left, right) rows; each entry is (kind, text) or None."""
        rows: list[tuple[tuple[str, str] | None, tuple[str, str] | None]] = []
        in_hunk = False
        for raw in diff_text.splitlines():
            if raw.startswith("@@"):
                in_hunk = True
                rows.append((("hunk", raw), None))
                continue
            if not in_hunk:
                # File headers are carried by the column bar, not the panes.
                continue
            if raw.startswith("\\"):
                continue
            if raw.startswith("+"):
                rows.append((None, ("add", raw[1:])))
            elif raw.startswith("-"):
                rows.append((("del", raw[1:]), None))
            elif raw.startswith(" ") or raw == "":
                text = raw[1:] if raw.startswith(" ") else ""
                rows.append((("same", text), ("same", text)))
            else:
                rows.append((("same", raw), ("same", raw)))
        return rows

    def _paint(self, pane: QPlainTextEdit, cells: list) -> None:
        pane.clear()
        cursor = QTextCursor(pane.document())
        tokens = self._tokens
        for cell in cells:
            if cell is None:
                cursor.insertText("\n")
                continue
            kind, text = cell
            fmt = QTextCharFormat()
            if tokens:
                if kind == "add":
                    color = tokens.get("success", "#27C978")
                elif kind == "del":
                    color = tokens.get("error", "#F06464")
                elif kind == "hunk":
                    color = tokens.get("accent_soft", "#5798FF")
                elif kind == "meta":
                    color = tokens.get("text_muted", "#A3ADBD")
                else:
                    color = tokens.get("text", "#F4F6FA")
                fmt.setForeground(QColor(color))
                if kind in {"add", "del"}:
                    bg = QColor(tokens.get("success" if kind == "add" else "error", "#888"))
                    bg.setAlpha(24)
                    fmt.setBackground(bg)
                elif kind == "hunk":
                    bg = QColor(tokens.get("accent", "#5798FF"))
                    bg.setAlpha(28)
                    fmt.setBackground(bg)
                    fmt.setFontWeight(QFont.Weight.Bold)
            display = f"\u25be {text}" if kind == "hunk" else text
            cursor.insertText(display + "\n", fmt)
        pane.moveCursor(QTextCursor.MoveOperation.Start)
