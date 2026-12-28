"""Task composer widget: slash-command and @mention autocomplete.

Split out of ``chat_panel.py`` (which re-exports these names for backwards
compatibility). Pure input-widget code: no agent, session or storage logic.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from aura.ui.qt import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGraphicsDropShadowEffect,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSizePolicy,
    Qt,
    QWidget,
    Signal,
)

_MENTION_AGENT_DIRS = (".kilo/agents", ".kilo/agent", ".kilocode/agents", ".kilocode/agent")
_MENTION_QUICK_CONTEXTS: list[tuple[str, str]] = [
    ("active_file", "Active Editor File"),
    ("git_diff", "Uncommitted Git Diff"),
    ("workspace", "Workspace Structure"),
    ("kilo_rules", "Kilo Rules & AGENTS.md"),
]
class _TaskInput(QPlainTextEdit):
    """Task composer. Enter sends; Shift+Enter inserts a newline.

    While the text is a single ``/``-token a slash-command autocomplete
    popup is shown above the composer; while the text ends with an
    ``@``-token a file/context mention popup is shown instead. Both use
    Up/Down to select, Tab/Enter to accept, Escape to dismiss, and accept
    mouse clicks.
    """

    submit_requested = Signal()
    quick_context_requested = Signal(str)
    mention_file_requested = Signal(str)
    files_dropped = Signal(list)
    focus_changed = Signal(bool)
    history_navigate_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slash_commands: list[tuple[str, str]] = []
        self._slash_execute: Callable[[str], None] | None = None
        self._file_provider: Callable[[], list[str]] | None = None
        self._agent_provider: Callable[[], list[tuple[str, str]]] | None = None
        self._slash_popup = self._make_popup()
        self._slash_popup.itemClicked.connect(self._accept_slash_item)
        self._mention_popup = self._make_popup()
        self._mention_popup.itemClicked.connect(self._accept_mention_item)
        self.textChanged.connect(self._update_autocomplete)
        self.textChanged.connect(self._sync_height)
        self.setAcceptDrops(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._sync_height()

    def _sync_height(self) -> None:
        lines = max(1, self.document().blockCount())
        self.setFixedHeight(min(200, max(44, lines * 20 + 24)))

    def focusInEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.focus_changed.emit(True)

    def focusOutEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        self.focus_changed.emit(False)

    @staticmethod
    def _make_popup() -> QListWidget:
        from aura.ui.widgets.sidebar_3d import CompactRowDelegate

        popup = QListWidget()
        popup.setObjectName("kali-list-3d")
        popup.setMouseTracking(True)
        popup.setItemDelegate(CompactRowDelegate(popup, radius=10.0))
        popup.setWindowFlags(Qt.WindowType.Popup)
        popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        popup.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        popup.setFixedWidth(430)
        # Web depth-md shadow: floating surfaces cast a soft occlusion shadow.
        shadow = QGraphicsDropShadowEffect(popup)
        shadow.setBlurRadius(24)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 70))
        popup.setGraphicsEffect(shadow)
        return popup

    # -- drag & drop (composer accepts file drops) ------------------------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt API)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        if not event.mimeData().hasUrls():
            super().dropEvent(event)
            return
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile() and url.toLocalFile()
        ]
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)
        else:
            super().dropEvent(event)

    def attach_slash_commands(
        self, commands: list[tuple[str, str]], execute: Callable[[str], None]
    ) -> None:
        self._slash_commands = commands
        self._slash_execute = execute

    def set_file_provider(self, provider: Callable[[], list[str]] | None) -> None:
        self._file_provider = provider

    def set_agent_provider(self, provider: Callable[[], list[tuple[str, str]]] | None) -> None:
        """Provider of (agent_name, description) pairs for @-mentions."""
        self._agent_provider = provider

    # -- slash popup -----------------------------------------------------
    def _slash_matches(self, token: str) -> list[tuple[str, str]]:
        return [(c, d) for c, d in self._slash_commands if c.startswith(token)]

    def _maybe_update_slash_popup(self) -> bool:
        token = self.toPlainText().strip()
        matches = self._slash_matches(token) if _SLASH_TOKEN_RE.match(token) else []
        self._show_popup(self._slash_popup, [(cmd, f"{cmd}  â€”  {desc}") for cmd, desc in matches])
        return bool(matches)

    def _accept_slash_item(self, item: QListWidgetItem) -> None:
        self._slash_popup.hide()
        cmd = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not cmd:
            return
        if cmd == "/enhance":
            self.setPlainText(f"{cmd} ")
            cursor = self.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.setTextCursor(cursor)
            return
        if self._slash_execute is not None:
            self._slash_execute(cmd)

    # -- mention popup ----------------------------------------------------
    def _maybe_update_mention_popup(self) -> None:
        if self._file_provider is None:
            self._mention_popup.hide()
            return
        match = _MENTION_TOKEN_RE.search(self.toPlainText())
        if match is None:
            self._mention_popup.hide()
            return
        query = match.group(1).lower()
        entries: list[tuple[tuple[str, str], str]] = []
        for kind_id, label in _MENTION_QUICK_CONTEXTS:
            if query in label.lower() or query in kind_id:
                entries.append((("quick", kind_id), f"@ {label}"))
        if self._agent_provider is not None:
            try:
                agents = self._agent_provider()
            except Exception:
                agents = []
            for name, desc in agents:
                if query in name.lower() or query in desc.lower():
                    suffix = f" â€” {desc}" if desc else ""
                    entries.append((("agent", name), f"@{name}{suffix}"))
        for path in self._file_provider():
            if query in path.lower():
                entries.append((("file", path), f"@{path}"))
            if len(entries) >= 12:
                break
        self._show_popup(
            self._mention_popup,
            [(data, text) for data, text in entries],
        )

    def _accept_mention_item(self, item: QListWidgetItem) -> None:
        self._mention_popup.hide()
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, tuple):
            return
        kind, value = str(data[0]), str(data[1])
        match = _MENTION_TOKEN_RE.search(self.toPlainText())
        prefix = self.toPlainText()[: match.start()].rstrip() if match else ""
        if kind == "quick":
            self.setPlainText(prefix)
            self.quick_context_requested.emit(value)
        elif kind == "agent":
            # Agent mentions stay in the prompt text for Kilo to resolve;
            # unlike files they are not attached as context.
            self.setPlainText(f"{prefix} @{value} " if prefix else f"@{value} ")
            cursor = self.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.setTextCursor(cursor)
        else:
            self.setPlainText(f"{prefix} @{value} " if prefix else f"@{value} ")
            cursor = self.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            self.setTextCursor(cursor)
            self.mention_file_requested.emit(value)
        self.setFocus()

    # -- shared popup plumbing --------------------------------------------
    def _update_autocomplete(self) -> None:
        if self._maybe_update_slash_popup():
            self._mention_popup.hide()
            return
        self._maybe_update_mention_popup()

    def _show_popup(self, popup: QListWidget, entries: list[tuple[object, str]]) -> None:
        if not entries:
            popup.hide()
            return
        popup.clear()
        for data, text in entries:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, data)
            popup.addItem(item)
        popup.setCurrentRow(0)
        popup.adjustSize()
        origin = self.viewport().mapToGlobal(self.viewport().rect().topLeft())
        popup.move(origin.x(), max(origin.y() - popup.height() - 6, 0))
        popup.show()

    def _popup_navigate(self, popup: QListWidget, event) -> bool:
        """Handle popup navigation keys; return True when consumed."""
        if not popup.isVisible() or popup.count() == 0:
            return False
        key = event.key()
        row = max(popup.currentRow(), 0)
        count = popup.count()
        if key == Qt.Key.Key_Down:
            popup.setCurrentRow((row + 1) % count)
            return True
        if key == Qt.Key.Key_Up:
            popup.setCurrentRow((row - 1 + count) % count)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            item = popup.currentItem()
            if item is not None:
                if popup is self._slash_popup:
                    self._accept_slash_item(item)
                else:
                    self._accept_mention_item(item)
            return True
        if key == Qt.Key.Key_Escape:
            popup.hide()
            return True
        return False

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._popup_navigate(self._slash_popup, event):
            return
        if self._popup_navigate(self._mention_popup, event):
            return
        cursor = self.textCursor()
        if not cursor.hasSelection() and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            if event.key() == Qt.Key.Key_Up and (cursor.atStart() or self.document().blockCount() == 1):
                self.history_navigate_requested.emit(-1)
                return
            if event.key() == Qt.Key.Key_Down and (cursor.atEnd() or self.document().blockCount() == 1):
                self.history_navigate_requested.emit(1)
                return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)
_MENTION_MAX_FILES = 3000
_MENTION_MAX_AGENTS = 24
_MENTION_SKIP_DIRS = {
    ".git",
    ".hg",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    ".vscode",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
}
_MENTION_TOKEN_RE = re.compile(r"(?:^|\s)@([^\s]*)\Z")
_AUTONOMOUS_PREAMBLE = (
    "[Autonomous run â€” work this task end-to-end without pausing for confirmation]\n"
    "1. Orient first: check `git status`, the project config (e.g. pyproject.toml), "
    "and the relevant source/test layout before editing.\n"
    "2. Read each target file fully before changing it; group related edits.\n"
    "3. After editing, run the targeted tests for the files you touched "
    "(pytest -q on the mapped test files), fix any failures, and re-run until green.\n"
    "4. If blocked after repeated attempts, summarize the root cause, files changed, "
    "and final test results instead of asking questions.\n\n"
)
_SLASH_TOKEN_RE = re.compile(r"^/[A-Za-z0-9_]*$")
def _agent_file_description(path: Path) -> str:
    """Best-effort ``description`` from an agent markdown file's frontmatter."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[:40]
    except OSError:
        return ""
    if lines and lines[0].strip() == "---":
        for ln in lines[1:]:
            stripped = ln.strip()
            if stripped == "---":
                break
            if stripped.startswith("description:"):
                return stripped.split(":", 1)[1].strip().strip("\"'")[:120]
    for ln in lines:
        stripped = ln.strip()
        if stripped and not stripped.startswith(("---", "#")):
            return stripped[:120]
    return ""
_MENTION_CACHE_SECONDS = 5.0
