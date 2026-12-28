"""Chat card widgets: tool / thought / plan / trace cards, checkpoint chips, message bubbles.

Split out of ``chat_panel.py`` (which re-exports these names for backwards
compatibility). Pure widget code: no agent, session or storage logic.
"""
from __future__ import annotations

import time
from typing import Any

from aura.ui.motion import single_shot
from aura.ui.qt import (
    QApplication,
    QCheckBox,
    QDesktopServices,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSize,
    QSizePolicy,
    Qt,
    QTextDocument,
    QTextEdit,
    QTimer,
    QToolButton,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.chat_3d import SLAB_PAD, ChatSlab
from aura.ui.widgets.chat_markdown import prose_to_html, split_markdown_segments
from aura.ui.widgets.file_icons import ui_icon

_ACTIVE_TOKENS: dict = DEFAULT_TOKENS


def set_active_tokens(tokens: dict | None) -> None:
    """Point card status icon colours at the active theme palette."""
    global _ACTIVE_TOKENS
    _ACTIVE_TOKENS = tokens or DEFAULT_TOKENS


def _set_widget_search_state(widget: QWidget, state: str) -> None:
    state = state or ""
    if widget.property("search") == state:
        return
    widget.setProperty("search", state)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def _tone(tone: str) -> str:
    palette = _ACTIVE_TOKENS
    return str(palette.get(tone) or DEFAULT_TOKENS.get(tone) or "#96989f")


class _CodeBlock(ChatSlab):
    insert_requested = Signal(str)

    def __init__(self, title: str, text: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent, kind="card")
        self.setObjectName("kali-code-block-3d")
        self._code_text = text
        layout = QVBoxLayout(self)
        pad = int(SLAB_PAD)
        layout.setContentsMargins(pad, pad, pad, pad)
        layout.setSpacing(0)

        title_bar = QFrame()
        title_bar.setObjectName("kali-code-block-titlebar")
        title_row = QHBoxLayout(title_bar)
        title_row.setContentsMargins(12, 6, 10, 6)
        title_row.setSpacing(6)
        self.title = QLabel(title)
        self.title.setObjectName("kali-code-block-title")
        title_row.addWidget(self.title)
        title_row.addStretch(1)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("kali-btn-ghost-3d")
        self.copy_btn.clicked.connect(self._copy_code)
        title_row.addWidget(self.copy_btn)

        self.insert_btn = QPushButton("Insert")
        self.insert_btn.setObjectName("kali-btn-ghost-3d")
        self.insert_btn.setToolTip("Insert into active editor")
        self.insert_btn.clicked.connect(lambda: self.insert_requested.emit(self._code_text))
        title_row.addWidget(self.insert_btn)
        layout.addWidget(title_bar)

        self.editor = QTextEdit()
        self.editor.setReadOnly(True)
        self.editor.setPlainText(text)
        self.editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.editor.setObjectName("kali-code-block-editor")
        self._sync_height(text)
        layout.addWidget(self.editor)

    def set_code(self, title: str, text: str, *, final: bool = False) -> None:
        self._code_text = text
        self.title.setText(title)
        self.editor.setPlainText(text)
        self._sync_height(text)
        bar = self.editor.verticalScrollBar()
        bar.setValue(bar.maximum())
        if final and not getattr(self, "_highlighted", False):
            self._highlighted = True
            try:
                from aura.ui.widgets.highlighter import PygmentsHighlighter

                lang = (title or "").strip().lower()
                pseudo = f"snippet.{lang}" if lang and lang != "code" else None
                self._highlighter = PygmentsHighlighter(self.editor.document(), pseudo)
            except Exception:
                self._highlighter = None

    def _sync_height(self, text: str) -> None:
        lines = max(3, text.count("\n") + 1)
        height = min(280, max(76, lines * 18 + 20))
        self.editor.setFixedHeight(height)

    def _copy_code(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._code_text)
        self.copy_btn.setText("Copied")
        single_shot(self, 1400, lambda: self.copy_btn.setText("Copy"))

    def search_text(self) -> str:
        return f"{self.title.text()} {self._code_text}"

    def set_search_state(self, state: str) -> None:
        _set_widget_search_state(self, state)
_PLAN_STEP_ICONS = {
    "completed": ("check", "success"),
    "done": ("check", "success"),
    "in_progress": ("activity", "accent"),
    "running": ("activity", "accent"),
}


def _plan_step_icon(status: str):
    name, tone = _PLAN_STEP_ICONS.get(status, ("circle", "text_muted"))
    return ui_icon(name, _tone(tone), size=13)
class _ToolCard(ChatSlab):
    """Collapsible tool invocation card for clean agent trace inspection.

    Optimistic rendering: a card is shown on tool start with a running
    badge, then updated in place to completed/failed (never duplicated).
    """

    def __init__(
        self,
        title: str,
        detail: str = "",
        *,
        state: str = "done",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, kind="tool", state=state)
        self.setObjectName("kali-tool-card-3d")
        self.setProperty("state", state)
        self._expanded = False
        self._title = title
        self._detail = detail

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            10 + int(SLAB_PAD), 5 + int(SLAB_PAD), 8 + int(SLAB_PAD), 5 + int(SLAB_PAD)
        )
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.badge = QLabel("")
        self.badge.setObjectName("kali-chip-3d")
        header.addWidget(self.badge)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("chatToolTitle")
        self.title_label.setWordWrap(True)
        header.addWidget(self.title_label, 1)

        self.preview_label = QLabel("")
        self.preview_label.setObjectName("kali-text-muted")
        header.addWidget(self.preview_label)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("kali-btn-ghost-3d")
        self.copy_btn.setToolTip("Copy tool details")
        self.copy_btn.setVisible(bool(detail.strip()))
        self.copy_btn.clicked.connect(self._copy_detail)
        header.addWidget(self.copy_btn)

        self.toggle_btn = QPushButton("")
        self.toggle_btn.setObjectName("kali-btn-ghost-3d")
        self._set_toggle_icon(False)
        self.toggle_btn.setVisible(bool(detail.strip()))
        self.toggle_btn.clicked.connect(self._toggle)
        header.addWidget(self.toggle_btn)
        layout.addLayout(header)

        self.detail_view = QPlainTextEdit(detail)
        self.detail_view.setObjectName("kali-tool-card-body")
        self.detail_view.setReadOnly(True)
        self.detail_view.setMaximumHeight(160)
        self.detail_view.setVisible(False)
        layout.addWidget(self.detail_view)
        self.apply_state(state, detail)

    def apply_state(self, state: str, detail: str = "") -> None:
        """Refresh badge/glyph/preview without rebuilding the card."""
        self._state = state
        self.setProperty("state", state)
        self.set_state(state)
        icon_name, tone = {
            "done": ("check", "success"),
            "fail": ("alert", "error"),
            "running": ("activity", "accent"),
            "wait": ("info", "text_muted"),
        }.get(state, ("info", "text_muted"))
        icon = ui_icon(icon_name, _tone(tone), size=12)
        self.badge.setText("")
        self.badge.setFixedSize(16, 16)
        if not icon.isNull():
            self.badge.setPixmap(icon.pixmap(12, 12))
        self.badge.setProperty("state", state)
        self.title_label.setText(self._title)
        if detail:
            self._detail = detail
            self.detail_view.setPlainText(detail)
            self.detail_view.setMaximumHeight(160)
        one_line = " ".join((self._detail or "").split())[:72]
        self.preview_label.setText(one_line)
        self.preview_label.setVisible(bool(one_line))
        has_detail = bool((self._detail or "").strip())
        self.toggle_btn.setVisible(has_detail)
        self.copy_btn.setVisible(has_detail)
        style = self.style()
        style.unpolish(self)
        style.polish(self)
        parent = self.parentWidget()
        while parent is not None and not hasattr(parent, "_refresh_header"):
            parent = parent.parentWidget()
        if parent is not None:
            parent._refresh_header()

    def state(self) -> str:
        return getattr(self, "_state", "done")

    def search_text(self) -> str:
        return f"{self._title} {self._detail}"

    def set_search_state(self, state: str) -> None:
        _set_widget_search_state(self, state)

    def set_running(self, detail: str = "") -> None:
        self._title = self._title.split(" · started")[0]
        self.apply_state("running", detail)

    def set_done(self, detail: str = "") -> None:
        self._title = self._title.split(" · ")[0]
        self.apply_state("done", detail)

    def set_failed(self, detail: str = "") -> None:
        self._title = self._title.split(" · ")[0]
        self.apply_state("fail", detail)

    def _set_toggle_icon(self, expanded: bool) -> None:
        icon = ui_icon("chevron_down" if expanded else "chevron_right", _tone("text_muted"), size=12)
        if not icon.isNull():
            self.toggle_btn.setIcon(icon)
            self.toggle_btn.setIconSize(QSize(12, 12))

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self.detail_view.setVisible(self._expanded)
        self._set_toggle_icon(self._expanded)

    def _copy_detail(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._detail or self._title)
        self.copy_btn.setText("Copied")
        single_shot(self, 1400, lambda: self.copy_btn.setText("Copy"))


class _ToolActivityGroup(QFrame):
    """Collapsible wrapper grouping consecutive tool rows of one turn."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("toolActivityGroup")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.header = QToolButton(self)
        self.header.setObjectName("toolActivityHeader")
        self.header.setCheckable(True)
        self.header.setChecked(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.clicked.connect(self._on_header_clicked)
        layout.addWidget(self.header)

        self.body = QWidget(self)
        self.body.setObjectName("toolActivityBody")
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(6)
        layout.addWidget(self.body)

        self._cards: list[_ToolCard] = []
        self._refresh_header()

    def add_card(self, card: _ToolCard) -> None:
        self._cards.append(card)
        self.body_layout.addWidget(card)
        self._refresh_header()

    def cards(self) -> list[_ToolCard]:
        return list(self._cards)

    def is_expanded(self) -> bool:
        return self.header.isChecked()

    def collapse(self) -> None:
        if self.header.isChecked():
            self.header.setChecked(False)
            self.body.setVisible(False)
            self._refresh_header()

    def _on_header_clicked(self, checked: bool) -> None:
        self.body.setVisible(bool(checked))
        self._refresh_header()

    def _refresh_header(self) -> None:
        n = len(self._cards)
        chevron = "▾" if self.header.isChecked() else "▸"
        noun = "step" if n == 1 else "steps"
        running = sum(1 for card in self._cards if card.state() == "running")
        failed = sum(1 for card in self._cards if card.state() == "fail")
        summary = ""
        if running:
            summary = f" · {running} running"
        elif failed:
            summary = f" · {failed} failed"
        self.header.setText(f"{chevron}  Activity · {n} {noun}{summary}")
        self.header.setToolTip(
            "Collapse tool activity" if self.header.isChecked() else "Expand tool activity"
        )


class _ThoughtCard(ChatSlab):
    """Collapsible reasoning block for Kilo ACP / reasoning model thoughts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, kind="card")
        self.setObjectName("kali-thought-3d")
        self.setProperty("state", "thinking")
        self._expanded = False
        self._text = ""

        layout = QVBoxLayout(self)
        pad = int(SLAB_PAD)
        layout.setContentsMargins(12 + pad, 4 + pad, 4 + pad, 4 + pad)
        layout.setSpacing(4)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.title_label = QLabel("Thinking…")
        self.title_label.setObjectName("chatThoughtTitle")
        header.addWidget(self.title_label, 1)

        self.copy_btn = QPushButton("Copy")
        self.copy_btn.setObjectName("kali-btn-ghost-3d")
        self.copy_btn.setToolTip("Copy reasoning text")
        self.copy_btn.clicked.connect(self._copy_thought)
        header.addWidget(self.copy_btn)

        self.toggle_btn = QPushButton("Show")
        self.toggle_btn.setObjectName("kali-btn-ghost-3d")
        self.toggle_btn.clicked.connect(self._toggle)
        header.addWidget(self.toggle_btn)
        layout.addLayout(header)

        self.body = QPlainTextEdit()
        self.body.setObjectName("kali-tool-card-body")
        self.body.setReadOnly(True)
        self.body.setMaximumHeight(160)
        self.body.setVisible(False)
        layout.addWidget(self.body)

        self._shimmer_timer = QTimer(self)
        self._shimmer_timer.setInterval(420)
        self._shimmer_timer.timeout.connect(self._tick_shimmer)
        self._shimmer_step = 0

    def _tick_shimmer(self) -> None:
        if not self.isVisible():
            self._shimmer_timer.stop()
            return
        self._shimmer_step = (self._shimmer_step + 1) % 3
        self.title_label.setText("Thinking" + "." * (self._shimmer_step + 1))

    def append_thought(self, delta: str) -> None:
        self._text += delta
        self.body.setPlainText(self._text)
        lines = sum(max(1, (len(line) + 71) // 72) for line in self._text.splitlines()) or 1
        self.body.setFixedHeight(min(160, max(42, lines * 18 + 14)))
        if not self._shimmer_timer.isActive():
            self.title_label.setText("Thinking…")
            self._shimmer_timer.start()

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self.body.setVisible(self._expanded)
        self.toggle_btn.setText("Hide" if self._expanded else "Show")

    def search_text(self) -> str:
        return self._text

    def set_search_state(self, state: str) -> None:
        _set_widget_search_state(self, state)

    def _copy_thought(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._text)
        self.copy_btn.setText("Copied")
        single_shot(self, 1400, lambda: self.copy_btn.setText("Copy"))


class _BackgroundAgentCard(ChatSlab):
    """Live card for a parallel ``kilo run`` background agent."""

    cancel_requested = Signal()
    open_requested = Signal(str)

    def __init__(
        self,
        title: str,
        worktree: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, kind="tool", state="run")
        self.setObjectName("kali-tool-card-3d")
        self._worktree = worktree

        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            10 + int(SLAB_PAD), 7 + int(SLAB_PAD), 10 + int(SLAB_PAD), 7 + int(SLAB_PAD)
        )
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.title_label = QLabel(f"Background agent — {title}")
        self.title_label.setObjectName("kali-text-strong")
        header.addWidget(self.title_label, 1)
        self.status_label = QLabel("running")
        self.status_label.setObjectName("kali-text-muted")
        header.addWidget(self.status_label)
        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setObjectName("kali-btn-ghost-3d")
        self.cancel_btn.clicked.connect(self.cancel_requested.emit)
        header.addWidget(self.cancel_btn)
        self.open_btn = QPushButton("Open")
        self.open_btn.setObjectName("kali-btn-ghost-3d")
        self.open_btn.setToolTip("Open this agent's worktree as the workspace")
        self.open_btn.setVisible(bool(worktree))
        self.open_btn.clicked.connect(lambda: self.open_requested.emit(worktree))
        header.addWidget(self.open_btn)
        layout.addLayout(header)

        self.body = QPlainTextEdit()
        self.body.setObjectName("kali-tool-card-body")
        self.body.setReadOnly(True)
        self.body.setMaximumHeight(180)
        layout.addWidget(self.body)

        self._text = ""

    def append_line(self, line: str) -> None:
        self._text += line + "\n"
        if len(self._text) > 60000:
            self._text = self._text[-60000:]
        self.body.setPlainText(self._text)
        cursor = self.body.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.body.setTextCursor(cursor)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def finish(self, ok: bool, detail: str = "") -> None:
        self.status_label.setText(detail or ("done" if ok else "failed"))
        self.set_state("done" if ok else "fail")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Done" if ok else "Ended")
class _PlanCard(ChatSlab):
    """Live plan checklist updated from Kilo ACP PlanUpdate events."""

    execute_requested = Signal()
    steps_edited = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, kind="card")
        self.setObjectName("kali-card-3d")
        self._steps: list[dict] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            12 + int(SLAB_PAD), 8 + int(SLAB_PAD), 12 + int(SLAB_PAD), 8 + int(SLAB_PAD)
        )
        layout.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel("Execution Plan")
        self.title.setObjectName("kali-text-strong")
        head.addWidget(self.title, 1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("kali-text-muted")
        head.addWidget(self.count_label)
        self.exec_btn = QPushButton("Execute Plan")
        self.exec_btn.setObjectName("kali-btn-primary-3d")
        self.exec_btn.setToolTip("Switch to Code mode and execute this plan step by step")
        self.exec_btn.clicked.connect(self.execute_requested.emit)
        head.addWidget(self.exec_btn)
        layout.addLayout(head)

        self.steps_layout = QVBoxLayout()
        self.steps_layout.setContentsMargins(0, 0, 0, 0)
        self.steps_layout.setSpacing(3)
        layout.addLayout(self.steps_layout)

    def steps(self) -> list[dict]:
        return [dict(step) for step in self._steps]

    def _toggle_step(self, index: int) -> None:
        if not (0 <= index < len(self._steps)):
            return
        status = str(self._steps[index].get("status", "pending")).lower()
        self._steps[index]["status"] = (
            "pending" if status in {"completed", "done"} else "completed"
        )
        updated = [dict(step) for step in self._steps]
        self.set_steps(updated)
        self.steps_edited.emit(updated)

    def set_steps(self, steps: tuple[dict[str, object], ...] | list[dict[str, object]]) -> None:
        while self.steps_layout.count():
            item = self.steps_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        normalized: list[dict] = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            content = str(
                step.get("content") or step.get("title") or step.get("text") or ""
            ).strip()
            if not content:
                continue
            normalized.append({"content": content, "status": str(step.get("status", "pending")).lower()})
        self._steps = normalized
        done_count = 0
        for index, step in enumerate(normalized):
            content = step["content"]
            status = step["status"]
            if status in {"completed", "done"}:
                done_count += 1
            row = QWidget()
            row.setProperty("state", status)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            toggle = QToolButton(row)
            toggle.setObjectName("planStepToggle")
            toggle.setFixedSize(18, 18)
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setToolTip("Mark step complete or pending")
            step_icon = _plan_step_icon(status)
            if not step_icon.isNull():
                toggle.setIcon(step_icon)
                toggle.setIconSize(QSize(13, 13))
            toggle.clicked.connect(lambda _=False, i=index: self._toggle_step(i))
            row_layout.addWidget(toggle, 0, Qt.AlignmentFlag.AlignTop)
            text_label = QLabel(content)
            text_label.setObjectName("planStepRow")
            text_label.setProperty("state", status)
            text_label.setWordWrap(True)
            row_layout.addWidget(text_label, 1)
            self.steps_layout.addWidget(row)
        total = len(normalized)
        self.count_label.setText(f"{done_count}/{total}" if total else "")
        self.setVisible(total > 0)


class _ExecutionTrace(QFrame):
    """One collapsible execution trace per assistant turn (D5/G8).

    Groups a turn's tool calls, diffs, code writes and results under a
    single collapsed header instead of streaming loose cards into the feed.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-trace-3d")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)

        self.header = QToolButton()
        self.header.setObjectName("kali-trace-header")
        self.header.setText("▸  Execution trace")
        self.header.setCheckable(True)
        self.header.setChecked(False)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.toggled.connect(self._on_toggle)
        lay.addWidget(self.header)

        self.body_host = QWidget()
        self.body_host.setObjectName("kali-trace-body")
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(10, 0, 0, 0)
        self.body.setSpacing(6)
        self.body_host.setVisible(False)
        lay.addWidget(self.body_host)
        self._event_count = 0
        self._started_at = 0.0

    def _refresh_header(self) -> None:
        marker = "▾" if self.header.isChecked() else "▸"
        if self._event_count == 0:
            self.header.setText(f"{marker}  Execution trace")
            return
        elapsed = max(0.0, time.monotonic() - self._started_at)
        steps = "step" if self._event_count == 1 else "steps"
        self.header.setText(f"{marker}  {self._event_count} {steps} · {elapsed:.1f}s")

    def _on_toggle(self, checked: bool) -> None:
        self.body_host.setVisible(checked)
        self._refresh_header()

    def add_event(self, widget: QWidget) -> None:
        self._event_count += 1
        if not self._started_at:
            self._started_at = time.monotonic()
        self.body.addWidget(widget)
        self._refresh_header()

    @property
    def event_count(self) -> int:
        return self._event_count
class _SubagentFanOutCard(ChatSlab):
    """Collapsible card showing parallel subagent invocations (fan-out).

    Qoder-style: when Kilo forks multiple subagents, show them as a group
    with individual status indicators and inline results.
    """

    subagent_selected = Signal(str)  # subagent_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, kind="card")
        self.setObjectName("kali-fanout-card-3d")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(
            10 + int(SLAB_PAD), 8 + int(SLAB_PAD), 10 + int(SLAB_PAD), 8 + int(SLAB_PAD)
        )
        lay.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.title = QLabel("Subagent Fan-Out")
        self.title.setObjectName("kali-text-strong")
        header.addWidget(self.title, 1)

        self.count_label = QLabel("0 subagents")
        self.count_label.setObjectName("kali-text-muted")
        header.addWidget(self.count_label)

        self.toggle_btn = QToolButton()
        self.toggle_btn.setObjectName("kali-trace-header")
        self._set_toggle_icon(False)
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(False)
        self.toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_btn.toggled.connect(self._on_toggle)
        header.addWidget(self.toggle_btn)

        lay.addLayout(header)

        self.body_host = QWidget()
        self.body_host.setObjectName("kali-fanout-body")
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(0, 8, 0, 0)
        self.body.setSpacing(4)
        self.body_host.setVisible(False)
        lay.addWidget(self.body_host)

        self._subagents: dict[str, dict] = {}

    def _set_toggle_icon(self, expanded: bool) -> None:
        icon = ui_icon("chevron_down" if expanded else "chevron_right", _tone("text_muted"), size=12)
        if not icon.isNull():
            self.toggle_btn.setIcon(icon)
            self.toggle_btn.setIconSize(QSize(12, 12))

    def _on_toggle(self, checked: bool) -> None:
        self.body_host.setVisible(checked)
        self._set_toggle_icon(checked)

    def add_subagent(self, subagent_id: str, title: str, status: str = "running") -> None:
        """Add or update a subagent in the fan-out."""
        if subagent_id in self._subagents:
            # Update existing
            row = self._subagents[subagent_id]["widget"]
            self._update_subagent_row(row, title, status)
        else:
            # Create new row
            row = self._create_subagent_row(subagent_id, title, status)
            self._subagents[subagent_id] = {"widget": row, "title": title, "status": status}
            self.body.addWidget(row)

        self.count_label.setText(f"{len(self._subagents)} subagent{'s' if len(self._subagents) != 1 else ''}")

    def subagent_info(self, subagent_id: str) -> dict | None:
        entry = self._subagents.get(subagent_id)
        if entry is None:
            return None
        return {
            "id": subagent_id,
            "title": str(entry.get("title") or ""),
            "status": str(entry.get("status") or "running"),
        }

    def clear(self) -> None:
        """Drop all rows so the card can be reused for the next task."""
        while self.body.count():
            item = self.body.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._subagents.clear()
        self.count_label.setText("0 subagents")
        self.toggle_btn.setChecked(False)
        self.body_host.setVisible(False)

    def _create_subagent_row(self, subagent_id: str, title: str, status: str) -> QWidget:
        from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QToolButton

        row = QFrame()
        row.setObjectName("fanoutRow")
        row.setProperty("state", status)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(8, 6, 8, 6)
        row_layout.setSpacing(8)

        status_label = QLabel("")
        status_label.setObjectName("kali-chip-3d")
        status_label.setProperty("state", status)
        status_label.setFixedSize(16, 16)
        self._set_status_icon(status_label, status)
        row_layout.addWidget(status_label)

        title_label = QLabel(title)
        title_label.setObjectName("kali-text")
        title_label.setWordWrap(True)
        row_layout.addWidget(title_label, 1)

        details_btn = QToolButton()
        details_btn.setObjectName("kali-strip-btn")
        details_icon = ui_icon("more", _tone("text_muted"), size=16)
        if not details_icon.isNull():
            details_btn.setIcon(details_icon)
            details_btn.setIconSize(QSize(16, 16))
        details_btn.setToolTip("View subagent details")
        details_btn.clicked.connect(lambda: self.subagent_selected.emit(subagent_id))
        row_layout.addWidget(details_btn)

        return row

    _SUBAGENT_STATUS_ICONS = {
        "running": ("activity", "warning"),
        "completed": ("check", "success"),
        "failed": ("close", "error"),
    }

    def _set_status_icon(self, label: QLabel, status: str) -> None:
        icon_name, tone = self._SUBAGENT_STATUS_ICONS.get(status, ("activity", "text_muted"))
        icon = ui_icon(icon_name, _tone(tone), size=14)
        if not icon.isNull():
            label.setPixmap(icon.pixmap(14, 14))

    def _update_subagent_row(self, row: QWidget, title: str, status: str) -> None:
        row.setProperty("state", status)
        status_label = row.findChild(QLabel, "")
        if status_label:
            self._set_status_icon(status_label, status)
            status_label.setProperty("state", status)
            status_label.style().unpolish(status_label)
            status_label.style().polish(status_label)
        title_label = row.findChild(QLabel, "", Qt.FindChildrenRecursively)
        if title_label and title_label.objectName() == "kali-text":
            title_label.setText(title)
        row.style().unpolish(row)
        row.style().polish(row)
class _VerificationGateCard(ChatSlab):
    """Qoder-style verification gate: shows auto-verify result with one-click re-run.

    Displays pass/fail status, failure summary, and a 'Re-run' button.
    """

    re_run_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, kind="tool")
        self.setObjectName("kali-verification-gate-3d")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(
            12 + int(SLAB_PAD), 10 + int(SLAB_PAD), 12 + int(SLAB_PAD), 10 + int(SLAB_PAD)
        )
        lay.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.status_badge = QLabel("")
        self.status_badge.setObjectName("kali-chip-3d")
        self.status_badge.setProperty("state", "pending")
        self.status_badge.setFixedSize(18, 18)
        self._set_badge_icon("info", "text_muted")
        header.addWidget(self.status_badge)

        self.title = QLabel("Verification")
        self.title.setObjectName("kali-text-strong")
        header.addWidget(self.title, 1)

        self.detail = QLabel("")
        self.detail.setObjectName("kali-text-muted")
        self.detail.setWordWrap(True)
        header.addWidget(self.detail, 1)

        self.rerun_btn = QPushButton("Re-run")
        self.rerun_btn.setObjectName("kali-btn-secondary-3d")
        self.rerun_btn.setVisible(False)
        self.rerun_btn.clicked.connect(self.re_run_requested.emit)
        header.addWidget(self.rerun_btn)

        lay.addLayout(header)

        self.output_area = QTextEdit()
        self.output_area.setObjectName("verificationOutput")
        self.output_area.setReadOnly(True)
        self.output_area.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.output_area.setMaximumHeight(120)
        self.output_area.setVisible(False)
        lay.addWidget(self.output_area)

        self.setVisible(False)

    def _set_badge_icon(self, name: str, tone: str) -> None:
        icon = ui_icon(name, _tone(tone), size=14)
        if not icon.isNull():
            self.status_badge.setPixmap(icon.pixmap(14, 14))

    def set_result(self, passed: bool, exit_code: int, output: str, command: str) -> None:
        self.setVisible(True)
        self.set_state("done" if passed else "fail")
        if passed:
            self._set_badge_icon("check", "success")
            self.status_badge.setProperty("state", "success")
            self.title.setText("Verification Passed")
            self.detail.setText(f"{command} exited {exit_code}")
            self.rerun_btn.setVisible(False)
        else:
            self._set_badge_icon("alert", "error")
            self.status_badge.setProperty("state", "error")
            self.title.setText("Verification Failed")
            self.detail.setText(f"{command} exited {exit_code}")
            self.rerun_btn.setVisible(True)
            self.output_area.setPlainText(output[:3000])
            self.output_area.setVisible(True)
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
class _CheckpointChipBar(QFrame):
    """Qoder-style checkpoint chips: per-turn git checkpoints with one-click rollback.

    Shows a horizontal scroll of checkpoint chips; click to diff, right-click to restore.
    """

    checkpoint_selected = Signal(str)  # checkpoint_id
    checkpoint_restore = Signal(str)   # checkpoint_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-checkpoint-bar-3d")
        from aura.ui.qt import QHBoxLayout, QLabel, Qt, QWidget
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)

        label = QLabel("Checkpoints")
        label.setObjectName("kali-text-muted")
        lay.addWidget(label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFixedHeight(44)

        self.chips_host = QWidget()
        self.chips_layout = QHBoxLayout(self.chips_host)
        self.chips_layout.setContentsMargins(0, 0, 0, 0)
        self.chips_layout.setSpacing(6)
        self.chips_layout.addStretch(1)

        self.scroll.setWidget(self.chips_host)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._scroll_shade = ScrollEdgeShade(self.scroll, axis="horizontal")
        lay.addWidget(self.scroll, 1)

        self._checkpoints: list[dict] = []

    def add_checkpoint(self, checkpoint_id: str, label: str, file_count: int, timestamp: float) -> None:
        from datetime import datetime

        from aura.ui.qt import QPushButton

        # Remove stretch
        while self.chips_layout.count() and self.chips_layout.itemAt(self.chips_layout.count() - 1).spacerItem():
            self.chips_layout.takeAt(self.chips_layout.count() - 1)

        time_str = datetime.fromtimestamp(timestamp).strftime("%H:%M:%S")
        chip = QPushButton(f"{label} ({file_count} files, {time_str})")
        chip.setObjectName("kali-checkpoint-chip")
        chip.setProperty("checkpoint_id", checkpoint_id)
        chip.setToolTip(f"Checkpoint: {label}\n{file_count} files\n{time_str}\nClick to diff, right-click to restore")
        chip.clicked.connect(lambda: self.checkpoint_selected.emit(checkpoint_id))
        chip.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        chip.customContextMenuRequested.connect(lambda pos: self._show_restore_menu(chip, pos))
        self.chips_layout.addWidget(chip)

        self._checkpoints.append({
            "id": checkpoint_id,
            "label": label,
            "file_count": file_count,
            "timestamp": timestamp,
        })

        # Re-add stretch
        self.chips_layout.addStretch(1)

    def _show_restore_menu(self, chip: QPushButton, pos) -> None:
        menu = QMenu(chip)
        restore_action = menu.addAction("Restore this checkpoint")
        restore_action.triggered.connect(
            lambda: self.checkpoint_restore.emit(chip.property("checkpoint_id"))
        )
        menu.exec(chip.mapToGlobal(pos))

    def clear(self) -> None:
        while self.chips_layout.count():
            item = self.chips_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self.chips_layout.addStretch(1)
        self._checkpoints.clear()
class _MessageBubble(QFrame):
    """Full-width message row with avatar, author, copy action, and markdown segments."""

    code_insert_requested = Signal(str)
    diff_apply_requested = Signal(str, str)  # file_path, new_content
    diff_revert_requested = Signal(str)      # file_path
    selection_toggled = Signal(bool)
    select_all_requested = Signal()
    selection_clicked = Signal(bool)
    select_kind_requested = Signal(str)
    edit_requested = Signal(str)
    retry_requested = Signal()
    delete_requested = Signal()

    _AVATAR_GLYPHS = {
        "user": "U",
        "assistant": "K",
        "tool": "⚙",
        "error": "!",
    }

    def __init__(
        self,
        author: str,
        body: str,
        *,
        kind: str = "assistant",
        tokens: dict[str, str] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("kali-message-bubble-3d")
        self.kind = kind
        self.raw_text = body
        self._tokens = tokens or DEFAULT_TOKENS
        self._segment_widgets: list[tuple[str, QWidget]] = []
        self._selectable = False
        self._selected = False

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 5, 0, 5)
        outer.setSpacing(12)

        self.select_check = QCheckBox()
        self.select_check.setObjectName("messageSelectCheck")
        self.select_check.setToolTip("Select message")
        self.select_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select_check.setAccessibleName(f"Select message from {author}")
        self.select_check.setVisible(False)
        self.select_check.toggled.connect(self._on_select_toggled)
        outer.addWidget(self.select_check, 0, Qt.AlignmentFlag.AlignTop)

        is_user = kind == "user"
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        if not is_user:
            glyph = self._AVATAR_GLYPHS.get(kind, "?")
            avatar = QLabel("")
            avatar.setObjectName("msgAvatar")
            avatar.setProperty("kind", kind)
            avatar.setFixedSize(28, 28)
            avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            avatar_icon = {"tool": "settings", "error": "alert"}.get(kind)
            icon = ui_icon(avatar_icon, _tone("text_muted"), size=14) if avatar_icon else None
            if icon is not None and not icon.isNull():
                avatar.setPixmap(icon.pixmap(14, 14))
            else:
                avatar.setText(glyph)
            outer.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        if not is_user:
            meta = QHBoxLayout()
            meta.setContentsMargins(0, 0, 0, 0)
            meta.setSpacing(8)
            self.author = QLabel(author)
            self.author.setObjectName("chatEyebrow")
            meta.addWidget(self.author)
            self.time_label = QLabel(time.strftime("%H:%M"))
            self.time_label.setObjectName("chatTime")
            meta.addWidget(self.time_label)
            meta.addStretch(1)

            self.usage_label = QLabel("")
            self.usage_label.setObjectName("kali-text-muted")
            self.usage_label.setVisible(False)
            meta.addWidget(self.usage_label)

            if kind == "assistant":
                self.copy_msg_btn = QPushButton("Copy")
                self.copy_msg_btn.setObjectName("kali-btn-ghost-3d")
                self.copy_msg_btn.clicked.connect(self._copy_message)
                meta.addWidget(self.copy_msg_btn)
                self.retry_msg_btn = QPushButton("Retry")
                self.retry_msg_btn.setObjectName("kali-btn-ghost-3d")
                self.retry_msg_btn.setToolTip("Re-send the previous prompt")
                self.retry_msg_btn.clicked.connect(self.retry_requested.emit)
                meta.addWidget(self.retry_msg_btn)
            else:
                self.copy_msg_btn = None
                self.retry_msg_btn = None
            col.addLayout(meta)

            # The routing/model badge gets its own wrapping row so a long
            # "ASSISTANT · routing · model · locality · time" string never
            # forces the turn wider than the dock column.
            self.header_badge = QLabel("")
            self.header_badge.setObjectName("chatHeaderBadge")
            self.header_badge.setVisible(False)
            self.header_badge.setWordWrap(True)
            self.header_badge.setSizePolicy(
                QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
            )
            badge_row = QHBoxLayout()
            badge_row.setContentsMargins(0, 0, 0, 0)
            badge_row.addWidget(self.header_badge, 1)
            col.addLayout(badge_row)

        self.bubble = ChatSlab(kind=kind, tokens=self._tokens)
        self.bubble.setObjectName("kali-message-bubble-inner")
        self.bubble.setProperty("kind", kind)
        self._layout = QVBoxLayout(self.bubble)
        pad = int(SLAB_PAD)
        self._layout.setContentsMargins(
            0 if kind == "assistant" else 14 + pad,
            0 if kind == "assistant" else 10 + pad,
            0 if kind == "assistant" else 14 + pad,
            0 if kind == "assistant" else 10 + pad,
        )
        self._layout.setSpacing(6)

        self.body = QLabel(body)
        self.body.setObjectName("kali-message-body")
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        self.body.linkActivated.connect(self._open_link)
        self.body.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setVisible(False)
        self._layout.addWidget(self.body)

        if is_user:
            # D5/G6: compact right-aligned turn; timestamp lives in the
            # bubble footer, no avatar column.
            self.time_label = QLabel(time.strftime("%H:%M"))
            self.time_label.setObjectName("chatUserTime")
            self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
            footer = QHBoxLayout()
            footer.setContentsMargins(0, 0, 0, 0)
            footer.setSpacing(6)
            footer.addStretch(1)
            self.edit_msg_btn = QPushButton("Edit")
            self.edit_msg_btn.setObjectName("kali-btn-ghost-3d")
            self.edit_msg_btn.setToolTip("Load this message back into the composer")
            self.edit_msg_btn.clicked.connect(lambda: self.edit_requested.emit(self.raw_text))
            footer.addWidget(self.edit_msg_btn)
            self.copy_msg_btn = QPushButton("Copy")
            self.copy_msg_btn.setObjectName("kali-btn-ghost-3d")
            self.copy_msg_btn.clicked.connect(self._copy_message)
            footer.addWidget(self.copy_msg_btn)
            footer.addWidget(self.time_label)
            self._layout.addLayout(footer)
            self.bubble.setMaximumWidth(560)
            self.usage_label = QLabel("")
            self.usage_label.setObjectName("kali-text-muted")
            self.usage_label.setVisible(False)
            self.header_badge = QLabel("")
            self.header_badge.setVisible(False)
            self.author = QLabel(author)
            outer.addStretch(1)
            outer.addLayout(col, 0)
        else:
            outer.addLayout(col, 1)

        col.addWidget(self.bubble)

        if body:
            self.set_text(body)

    def set_tokens(self, tokens: dict[str, Any] | None) -> None:
        """Re-point the turn's palette and its painted 3D slab."""
        self._tokens = tokens or DEFAULT_TOKENS
        slab = getattr(self, "bubble", None)
        if isinstance(slab, ChatSlab):
            slab.set_tokens(self._tokens)

    def set_header(self, agent: str, routing: str, model: str, is_local: bool, when: str = "") -> None:
        """Assistant header badges: `ASSISTANT · routing · model · locality · time` (D5/G7)."""
        if getattr(self, "kind", "") != "assistant":
            return
        parts = ["ASSISTANT"]
        if routing:
            parts.append(routing)
        if model:
            parts.append(model)
        parts.append("Local" if is_local else "Remote")
        if when:
            parts.append(when)
        self.header_badge.setText(" · ".join(parts))
        self.header_badge.setVisible(True)

    def set_usage(self, prompt_tokens: int, eval_tokens: int, model: str = "") -> None:
        if prompt_tokens > 0 or eval_tokens > 0:
            parts = []
            if model:
                parts.append(model)
            parts.append(f"{prompt_tokens} in · {eval_tokens} out tok")
            self.usage_label.setText(" · ".join(parts))
            self.usage_label.setVisible(True)

    def set_context_usage(self, used: int, size: int) -> None:
        """Show the Kilo-reported context window usage for this turn."""
        if used <= 0 or size <= 0:
            return
        self.usage_label.setText(f"ctx {used / 1000:.1f}k / {size / 1000:.0f}k")
        self.usage_label.setVisible(True)

    def _open_link(self, url: str) -> None:
        target = str(url or "").strip()
        if target.startswith(("http://", "https://", "mailto:")):
            QDesktopServices.openUrl(QUrl(target))

    def _copy_message(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.raw_text)
        if self.copy_msg_btn is not None:
            self.copy_msg_btn.setText("Copied")
            single_shot(self, 1400, lambda: self.copy_msg_btn.setText("Copy"))

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._sync_user_bubble_width()

    def _sync_user_bubble_width(self) -> None:
        """Size user bubbles to their content, capped at 74% of the column."""
        if getattr(self, "kind", "") != "user":
            return
        bubble = getattr(self, "bubble", None)
        if bubble is None:
            return
        text = str(getattr(self, "raw_text", "") or "")
        metrics = self.body.fontMetrics()
        natural = max((metrics.horizontalAdvance(line) for line in text.splitlines()), default=0) + 30
        cap = min(560, max(140, int(self.width() * 0.74)))
        bubble.setMinimumWidth(max(48, min(cap, natural)))

    def set_text(self, text: str, *, final: bool = False, streaming: bool = False) -> None:
        self.raw_text = text
        if self.kind != "assistant":
            self.body.setTextFormat(Qt.TextFormat.PlainText)
            self.body.setText(text)
            self.body.setVisible(bool(text))
            self._sync_user_bubble_width()
            return

        segments = split_markdown_segments(text)
        if not segments:
            for _, widget in self._segment_widgets:
                widget.deleteLater()
            self._segment_widgets.clear()
            self.body.setText("")
            self.body.setVisible(False)
            return

        if streaming and not final and segments and segments[-1][0] == "prose":
            last_kind, last_lang, last_text = segments[-1]
            segments[-1] = (last_kind, last_lang, last_text + " ▍")

        # Fast-path pure single prose turn into self.body to avoid churn while streaming.
        if len(segments) == 1 and segments[0][0] == "prose" and not self._segment_widgets:
            self.body.setTextFormat(Qt.TextFormat.RichText)
            self.body.setOpenExternalLinks(False)
            self.body.setText(prose_to_html(segments[0][2], self._tokens))
            self.body.setVisible(True)
            return

        self.body.setVisible(False)
        # Update matching leading widgets in place, then replace/append only tail changes.
        reuse = 0
        for idx, (seg_kind, lang, content) in enumerate(segments):
            if idx < len(self._segment_widgets) and self._segment_widgets[idx][0] == seg_kind:
                widget = self._segment_widgets[idx][1]
                if seg_kind == "prose" and isinstance(widget, QLabel):
                    widget.setText(prose_to_html(content, self._tokens))
                    reuse += 1
                    continue
                if seg_kind == "code" and isinstance(widget, _CodeBlock):
                    widget.set_code(lang, content, final=final)
                    reuse += 1
                    continue
            break

        while len(self._segment_widgets) > reuse:
            _, stale = self._segment_widgets.pop()
            self._layout.removeWidget(stale)
            stale.deleteLater()

        for seg_kind, lang, content in segments[reuse:]:
            if seg_kind == "code":
                block = _CodeBlock(lang, content, parent=self.bubble)
                if final:
                    block.set_code(lang, content, final=True)
                block.insert_requested.connect(self.code_insert_requested.emit)
                self._layout.addWidget(block)
                self._segment_widgets.append(("code", block))
            else:
                lbl = QLabel(prose_to_html(content, self._tokens))
                lbl.setObjectName("messageBody")
                lbl.setWordWrap(True)
                lbl.setTextFormat(Qt.TextFormat.RichText)
                lbl.setOpenExternalLinks(False)
                lbl.setTextInteractionFlags(
                    Qt.TextInteractionFlag.TextSelectableByMouse
                    | Qt.TextInteractionFlag.LinksAccessibleByMouse
                )
                lbl.linkActivated.connect(self._open_link)
                lbl.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
                self._layout.addWidget(lbl)
                self._segment_widgets.append(("prose", lbl))

    def set_selectable(self, selectable: bool) -> None:
        self._selectable = bool(selectable)
        self.select_check.setVisible(self._selectable)
        if not self._selectable and self._selected:
            self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if self.select_check.isChecked() != selected:
            self.select_check.blockSignals(True)
            self.select_check.setChecked(selected)
            self.select_check.blockSignals(False)
        if self._selected == selected:
            return
        self._selected = selected
        self.setProperty("selected", "true" if selected else "false")
        style = self.style()
        if style is not None:
            style.unpolish(self)
            style.polish(self)
        self.update()

    def is_selected(self) -> bool:
        return self._selected

    def _on_select_toggled(self, checked: bool) -> None:
        self.set_selected(checked)
        self.selection_toggled.emit(bool(checked))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._selectable and event.button() == Qt.MouseButton.LeftButton:
            shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self.selection_clicked.emit(shift)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt API)
        menu = QMenu(self)
        if self.kind == "user" and self.raw_text:
            menu.addAction(
                "Edit in composer",
                lambda: self.edit_requested.emit(self.raw_text),
            )
            menu.addSeparator()
        menu.addAction(
            "Unselect message" if self._selected else "Select message",
            lambda: self.select_check.setChecked(not self._selected),
        )
        menu.addAction("Select all messages", self.select_all_requested.emit)
        menu.addAction(
            "Select all assistant messages",
            lambda: self.select_kind_requested.emit("assistant"),
        )
        menu.addAction(
            "Select all user messages",
            lambda: self.select_kind_requested.emit("user"),
        )
        if self.raw_text:
            menu.addSeparator()
            menu.addAction("Copy message", self._copy_message)
        if self.kind == "assistant":
            menu.addAction("Retry response", self.retry_requested.emit)
        menu.addAction("Delete message", self.delete_requested.emit)
        menu.exec(event.globalPos())

    def select_all_text(self) -> None:
        """Select all text rendered in this message."""
        labels: list[QLabel] = []
        if not self.body.isHidden() and self.body.text():
            labels.append(self.body)
        for seg_kind, widget in self._segment_widgets:
            if seg_kind == "prose" and isinstance(widget, QLabel):
                labels.append(widget)
            elif seg_kind == "code" and isinstance(widget, _CodeBlock):
                widget.editor.selectAll()
        for label in labels:
            if label.textFormat() == Qt.TextFormat.RichText:
                document = QTextDocument()
                document.setHtml(label.text())
                length = len(document.toPlainText())
            else:
                length = len(label.text())
            if length > 0:
                label.setSelection(0, length)

    def search_text(self) -> str:
        return self.raw_text or ""

    def set_search_state(self, state: str) -> None:
        """Tint this turn when it matches the in-conversation find bar."""
        _set_widget_search_state(self, state)

    def append_text(self, text: str) -> None:
        self.set_text(self.raw_text + text, streaming=True)

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


class _FilesInspectedCard(ChatSlab):
    """Collapsible list of files the agent actually inspected (read-only)."""

    open_requested = Signal(str)
    copy_requested = Signal(str)

    def __init__(
        self,
        paths: list[str],
        *,
        max_rows: int = 50,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, kind="card")
        self.setObjectName("kali-tool-card-3d")
        self._paths = [str(p) for p in paths if str(p).strip()]
        self._max_rows = max(1, int(max_rows))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            10 + int(SLAB_PAD), 6 + int(SLAB_PAD), 8 + int(SLAB_PAD), 6 + int(SLAB_PAD)
        )
        layout.setSpacing(4)

        self.header = QToolButton(self)
        self.header.setObjectName("kali-trace-header")
        self.header.setCheckable(True)
        self.header.setChecked(True)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        count = len(self._paths)
        self.header.setText(f"▾  Files inspected · {count}")
        self.header.toggled.connect(self._toggle)
        layout.addWidget(self.header)

        self.body_host = QWidget(self)
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(2)
        layout.addWidget(self.body_host)

        for path in self._paths[: self._max_rows]:
            row = QWidget(self.body_host)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(4)
            open_btn = QPushButton(path)
            open_btn.setObjectName("kali-btn-ghost-3d")
            open_btn.setToolTip(f"Open {path}")
            open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            open_btn.clicked.connect(lambda _checked=False, p=path: self.open_requested.emit(p))
            row_layout.addWidget(open_btn, 1)
            copy_btn = QToolButton(row)
            copy_btn.setObjectName("kali-strip-btn")
            copy_btn.setText("Copy")
            copy_btn.setToolTip(f"Copy path: {path}")
            copy_btn.clicked.connect(lambda _checked=False, p=path: self._copy(p))
            row_layout.addWidget(copy_btn)
            self.body.addWidget(row)
        remaining = count - self._max_rows
        if remaining > 0:
            more = QLabel(f"+{remaining} more", self.body_host)
            more.setObjectName("kali-text-muted")
            self.body.addWidget(more)

    def _toggle(self, checked: bool) -> None:
        self.body_host.setVisible(checked)
        marker = "▾" if checked else "▸"
        self.header.setText(f"{marker}  Files inspected · {len(self._paths)}")

    def _copy(self, path: str) -> None:
        try:
            QApplication.clipboard().setText(path)
        except Exception:
            pass
        self.copy_requested.emit(path)

    def paths(self) -> list[str]:
        return list(self._paths)
