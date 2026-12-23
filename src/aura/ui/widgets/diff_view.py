"""Inline diff view used by agent approvals and change review."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from aura.ui.qt import (
    QColor,
    QFont,
    QHBoxLayout,
    QPlainTextEdit,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextEdit,
    QWidget,
)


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

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.setStyleSheet(
            f"QTextEdit {{ background:{tokens['editor_bg']}; color:{tokens['text']}; "
            f"border:1px solid {tokens['border']}; border-radius:8px; padding:10px; }}"
        )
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
        for kind, text in diff_lines(old, new):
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
            cursor.insertText(self._prefix(kind) + text + "\n", fmt)
        self.moveCursor(QTextCursor.MoveOperation.Start)
        self.setVisible(True)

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
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        font = QFont("JetBrains Mono", 9)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._left = self._make_pane(font)
        self._right = self._make_pane(font)
        layout.addWidget(self._left, 1)
        layout.addWidget(self._right, 1)
        self._left.verticalScrollBar().valueChanged.connect(
            self._right.verticalScrollBar().setValue
        )
        self._right.verticalScrollBar().valueChanged.connect(
            self._left.verticalScrollBar().setValue
        )

    @staticmethod
    def _make_pane(font: QFont) -> QPlainTextEdit:
        pane = QPlainTextEdit()
        pane.setReadOnly(True)
        pane.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        pane.setFont(font)
        return pane

    def set_tokens(self, tokens: dict) -> None:
        self._tokens = tokens
        bg = tokens.get("editor_bg", "#1e1e1e")
        fg = tokens.get("text", "#ddd")
        border = tokens.get("border", "#333")
        sheet = (
            f"QPlainTextEdit {{ background:{bg}; color:{fg}; border:none; "
            f"padding:8px 10px; }}"
        )
        self._left.setStyleSheet(sheet)
        self._right.setStyleSheet(
            sheet + f"border-left:1px solid {border};"
        )
        if getattr(self, "_last_text", None) is not None:
            self.set_diff_text(self._last_text)

    def set_diff_text(self, diff_text: str) -> None:
        self._last_text = diff_text
        rows = self._parse(diff_text)
        self._paint(self._left, [r[0] for r in rows])
        self._paint(self._right, [r[1] for r in rows])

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
                meta_prefixes = (
                    "diff --git", "index ", "--- ", "+++ ",
                    "new file", "deleted file", "similarity", "rename",
                )
                if raw.startswith(meta_prefixes):
                    rows.append((("meta", raw), None))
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
            cursor.insertText(text + "\n", fmt)
        pane.moveCursor(QTextCursor.MoveOperation.Start)
