"""Agent workspace: task card, streaming conversation and inline approvals."""
from __future__ import annotations

import asyncio
import html as html_lib
import json
import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from aura.agent.oversight import ActionGate, ActionProposal
from aura.agent.pipeline import PipelineResult, PromptContext, default_pipeline
from aura.agent.runtime import AgentRuntime
from aura.agent.task_queue import TaskQueueManager
from aura.ai.providers.ollama import OllamaProvider
from aura.core.change_tracker import AgentChangeTracker
from aura.core.context_budget import budget_summary
from aura.core.permissions import MODE_LABELS
from aura.integrations.kilo_acp import (
    ACPEvent,
    ACPOption,
    ACPUnsupportedOperation,
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    PermissionRequest,
    PlanUpdate,
    RuntimeErrorEvent,
    SessionStatus,
    SessionUpdate,
    TaskCancelled,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
)
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path
from aura.storage.db import KiloSessionRecord, TaskRecord
from aura.ui.qt import (
    QApplication,
    QCheckBox,
    QColor,
    QComboBox,
    QDoubleSpinBox,
    QDragEnterEvent,
    QDropEvent,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QObject,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    Qt,
    QTextEdit,
    QThread,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.chat_markdown import prose_to_html, split_markdown_segments
from aura.ui.widgets.diff_view import DiffView


class KiloWorker(QThread):
    """Runs one Kilo turn without blocking the GUI thread."""

    line = Signal(str)
    event = Signal(object)
    status = Signal(str)
    runtime_info = Signal(object)
    client_ready = Signal(object)
    session_ready = Signal(str, str, object)
    prompt_started = Signal()
    permission_requested = Signal(object)
    permission_decided = Signal(object, str)
    finished_ok = Signal(int, str, str)
    failed = Signal(str)

    def __init__(
        self,
        cli: KiloCLI,
        client: KiloACPClient | None,
        prompt: str,
        model: str,
        cwd: str,
        session_id: str = "",
        replay_history: bool = False,
        auto_approve: bool = False,
        legacy: bool = False,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.cli = cli
        self.client = client
        self.prompt = prompt
        self.model = model
        self.cwd = cwd
        self.session_id = session_id
        self.replay_history = replay_history
        self.auto_approve = auto_approve
        self.legacy = legacy
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        if self.legacy:
            self.cli.cancel_current()
        elif self.client is not None:
            self.client.cancel_prompt()

    def resolve_permission(self, request_id: int | str, option_id: str | None) -> None:
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        self.client.resolve_permission(request_id, option_id)

    def _forward_event(self, event: ACPEvent) -> None:
        if not isinstance(event, PermissionRequest):
            self.event.emit(event)

    def _request_permission(self, request: PermissionRequest) -> None:
        if not self.auto_approve:
            self.permission_requested.emit(request)
            return
        option = next(
            (item for item in request.options if item.kind == "allow_once"),
            None,
        )
        selected = option.option_id if option is not None else None
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        self.client.resolve_permission(request.request_id, selected)
        if option is None:
            self.status.emit(
                f"Auto-approval cancelled: {request.title} offered no allow-once option"
            )
        else:
            self.status.emit(f"Auto-approved once: {request.title}")
        self.permission_decided.emit(request, selected or "")

    def run(self) -> None:
        try:
            if self.legacy:
                code = self.cli.run_stream(
                    self.prompt,
                    model=self.model,
                    cwd=self.cwd or None,
                    auto_approve=self.auto_approve,
                    on_line=self.line.emit,
                    cancelled=lambda: self._cancelled,
                )
                self.finished_ok.emit(code, "", f"legacy CLI exit code {code}")
                return
            client = self.client or KiloACPClient()
            self.client = client
            client.on_event = self._forward_event
            client.on_permission = self._request_permission
            if not client.connected:
                client.connect(self.cwd)
            capabilities = client.get_capabilities() if client.initialized else client.initialize()
            auth_result = client.get_auth_status() if capabilities.auth_status else None
            auth_status = client.auth_status
            if auth_result is not None and auth_status == "unknown":
                auth_status = "status returned"
            self.runtime_info.emit(
                {
                    "version": capabilities.runtime_version,
                    "protocol_version": capabilities.protocol_version,
                    "auth_status": auth_status,
                    "auth_methods": capabilities.auth_methods,
                }
            )
            self.client_ready.emit(client)
            if self._cancelled:
                self.finished_ok.emit(1, self.session_id, "cancelled")
                return
            if self.session_id:
                session = client.load_session(
                    self.session_id,
                    self.cwd,
                    replay_events=self.replay_history,
                )
                active_session_id = self.session_id
            else:
                session = client.create_session(self.cwd)
                active_session_id = str(session.get("sessionId", ""))
            if self.model:
                try:
                    session = client.set_model(active_session_id, self.model)
                except ACPUnsupportedOperation as exc:
                    self.status.emit(str(exc))
            self.session_ready.emit(
                active_session_id,
                capabilities.runtime_version,
                session,
            )
            if self._cancelled:
                self.finished_ok.emit(1, active_session_id, "cancelled")
                return
            self.prompt_started.emit()
            result = client.send_prompt(active_session_id, self.prompt)
            self.finished_ok.emit(result.exit_code, result.session_id, result.stop_reason)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if self.client is not None:
                self.client.on_event = None
                self.client.on_permission = None


class KiloDiscoveryWorker(QThread):
    """Runs Kilo availability/model probes outside the Qt GUI thread."""

    completed = Signal(object, object, object, str)

    def __init__(self, cli: KiloCLI, *, include_all_models: bool = True, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cli = cli
        self.include_all_models = include_all_models
        self.extra_models: list[str] = []

    def run(self) -> None:
        try:
            status = self.cli.status(timeout=5)
            models = self.cli.free_models(timeout=10) if status.available else []
            self.extra_models = []
            if status.available and self.include_all_models:
                try:
                    all_models = self.cli.available_models(timeout=10)
                    known = set(models)
                    self.extra_models = [m for m in all_models if m not in known and not m.startswith("ollama/")]
                except Exception:
                    self.extra_models = []
            ollama_error = ""
            ollama_models: list[str] = []
            try:
                available = asyncio.run(OllamaProvider().list_models())
                ollama_models = [f"ollama/{model.id}" for model in available]
            except Exception as exc:
                ollama_error = f"{type(exc).__name__}: {exc}"
            self.completed.emit(status, models, ollama_models, ollama_error)
        except Exception as exc:
            self.completed.emit(
                KiloStatus(False, error=f"{type(exc).__name__}: {exc}"),
                [],
                [],
                "",
            )


class _PromptEnhanceWorker(QThread):
    """Refines a user draft prompt off the GUI thread."""

    finished_text = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        runtime: AgentRuntime,
        prompt: str,
        workspace_summary: str = "",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.prompt = prompt
        self.workspace_summary = workspace_summary

    def run(self) -> None:
        try:
            improved = asyncio.run(self.runtime.enhance_prompt(self.prompt, self.workspace_summary))
            self.finished_text.emit(improved)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _PromptPipelineWorker(QThread):
    """Runs the prompt automation layer off the GUI thread."""

    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, pipeline, ctx: PromptContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pipeline = pipeline
        self.ctx = ctx

    def run(self) -> None:
        try:
            import asyncio

            result = asyncio.run(self.pipeline.run(self.ctx))
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _ActionGateWorker(QThread):
    """Reviews one agent action with the backend model off the GUI thread."""

    completed = Signal(object, object)  # request, ActionDecision
    failed = Signal(object, str)  # request, error

    def __init__(self, gate: ActionGate, proposal: ActionProposal, request, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.gate = gate
        self.proposal = proposal
        self.request = request

    def run(self) -> None:
        try:
            import asyncio

            decision = asyncio.run(self.gate.review(self.proposal))
            self.completed.emit(self.request, decision)
        except Exception as exc:
            self.failed.emit(self.request, f"{type(exc).__name__}: {exc}")


class _KiloControlWorker(QThread):
    """Executes non-prompt ACP control calls (fork/close/set_mode) off the UI thread."""

    completed = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, action: str, fn, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.action = action
        self.fn = fn

    def run(self) -> None:
        try:
            result = self.fn()
            self.completed.emit(self.action, result)
        except Exception as exc:
            self.failed.emit(self.action, f"{type(exc).__name__}: {exc}")


SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/hybrid", "Toggle Hybrid fallback (Ollama local-first + Kilo CLI fallback)"),
    ("/ollama", "Switch runtime exclusively to KALI Runtime (Ollama)"),
    ("/kilo", "Switch runtime exclusively to Kilo CLI"),
    ("/code", "Switch to Code mode (workspace edits + verification)"),
    ("/plan", "Switch to Plan mode (numbered file-level blueprint)"),
    ("/ask", "Switch to Ask mode (read-only Q&A and explanations)"),
    ("/debug", "Switch to Debug mode (root-cause trace and minimal fix)"),
    ("/review", "Set Code Review role and audit uncommitted Git changes"),
    ("/diff", "Attach uncommitted Git diff to prompt context"),
    ("/context", "Open workspace context inspector"),
    ("/enhance", "Refine the current draft prompt with the fast local model"),
    ("/new", "Start a fresh chat session"),
    ("/fork", "Fork the current chat session"),
    ("/memory", "Show stored project facts (scan + learned)"),
    ("/forget", "Forget learned facts: /forget [keyword]"),
    ("/mcp", "Show MCP server/tool status, /mcp reload reconnects"),
    ("/clear", "Clear messages in the current chat session"),
    ("/help", "Show slash command reference"),
]

_SLASH_TOKEN_RE = re.compile(r"^/[A-Za-z0-9_]*$")
_MENTION_TOKEN_RE = re.compile(r"(?:^|\s)@([^\s]*)\Z")

# Quick context entries offered by the @-mention popup: (id, label).
_MENTION_QUICK_CONTEXTS: list[tuple[str, str]] = [
    ("active_file", "Active Editor File"),
    ("git_diff", "Uncommitted Git Diff"),
    ("workspace", "Workspace Structure"),
    ("kilo_rules", "Kilo Rules & AGENTS.md"),
]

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
_MENTION_MAX_FILES = 3000
_MENTION_CACHE_SECONDS = 5.0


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

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._slash_commands: list[tuple[str, str]] = []
        self._slash_execute: Callable[[str], None] | None = None
        self._file_provider: Callable[[], list[str]] | None = None
        self._slash_popup = self._make_popup()
        self._slash_popup.itemClicked.connect(self._accept_slash_item)
        self._mention_popup = self._make_popup()
        self._mention_popup.itemClicked.connect(self._accept_mention_item)
        self.textChanged.connect(self._update_autocomplete)
        self.setAcceptDrops(True)

    @staticmethod
    def _make_popup() -> QListWidget:
        popup = QListWidget()
        popup.setObjectName("kali-list-3d")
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

    # -- slash popup -----------------------------------------------------
    def _slash_matches(self, token: str) -> list[tuple[str, str]]:
        return [(c, d) for c, d in self._slash_commands if c.startswith(token)]

    def _maybe_update_slash_popup(self) -> bool:
        token = self.toPlainText().strip()
        matches = self._slash_matches(token) if _SLASH_TOKEN_RE.match(token) else []
        self._show_popup(self._slash_popup, [(cmd, f"{cmd}  —  {desc}") for cmd, desc in matches])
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
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not (
            event.modifiers() & Qt.ShiftModifier
        ):
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class _CodeBlock(QFrame):
    insert_requested = Signal(str)

    def __init__(self, title: str, text: str, *, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-code-block-3d")
        self._code_text = text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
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

    def set_code(self, title: str, text: str) -> None:
        self._code_text = text
        self.title.setText(title)
        self.editor.setPlainText(text)
        self._sync_height(text)
        bar = self.editor.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _sync_height(self, text: str) -> None:
        lines = max(3, text.count("\n") + 1)
        height = min(280, max(76, lines * 18 + 20))
        self.editor.setMinimumHeight(height)
        self.editor.setMaximumHeight(280)

    def _copy_code(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._code_text)
        self.copy_btn.setText("Copied")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))


class _ToolCard(QFrame):
    """Collapsible tool invocation card for clean agent trace inspection."""

    def __init__(
        self,
        title: str,
        detail: str = "",
        *,
        state: str = "done",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("kali-tool-card-3d")
        self.setProperty("state", state)
        self._expanded = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        glyph = "✓" if state == "done" else "!" if state == "fail" else "⟳"
        self.badge = QLabel(glyph)
        self.badge.setObjectName("kali-chip-3d")
        self.badge.setProperty("state", state)
        header.addWidget(self.badge)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("kali-text-strong")
        self.title_label.setWordWrap(True)
        header.addWidget(self.title_label, 1)

        one_line = " ".join((detail or "").split())[:72]
        self.preview_label = QLabel(one_line)
        self.preview_label.setObjectName("kali-text-muted")
        self.preview_label.setVisible(bool(one_line))
        header.addWidget(self.preview_label)

        self.toggle_btn = QPushButton("▸")
        self.toggle_btn.setObjectName("kali-btn-ghost-3d")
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

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self.detail_view.setVisible(self._expanded)
        self.toggle_btn.setText("▾" if self._expanded else "▸")


class _ThoughtCard(QFrame):
    """Collapsible reasoning block for Kilo ACP / reasoning model thoughts."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-tool-card-3d")
        self.setProperty("state", "thinking")
        self._expanded = False
        self._text = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        self.title_label = QLabel("Reasoning")
        self.title_label.setObjectName("kali-text-strong")
        header.addWidget(self.title_label, 1)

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

    def append_thought(self, delta: str) -> None:
        self._text += delta
        self.title_label.setText(f"Reasoning ({len(self._text)} chars)")
        self.body.setPlainText(self._text)

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self.body.setVisible(self._expanded)
        self.toggle_btn.setText("Hide" if self._expanded else "Show")


class _PlanCard(QFrame):
    """Live plan checklist updated from Kilo ACP PlanUpdate events."""

    execute_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-card-3d")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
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

    def set_steps(self, steps: tuple[dict[str, object], ...] | list[dict[str, object]]) -> None:
        while self.steps_layout.count():
            item = self.steps_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        done_count = 0
        for step in steps:
            content = str(
                step.get("content") or step.get("title") or step.get("text") or ""
            ).strip()
            if not content:
                continue
            status = str(step.get("status", "pending")).lower()
            if status in {"completed", "done"}:
                glyph = "✓"
                done_count += 1
            elif status in {"in_progress", "running"}:
                glyph = "●"
            else:
                glyph = "○"
            row = QLabel(f"{glyph}  {content}")
            row.setObjectName("planStepRow")
            row.setProperty("state", status)
            row.setWordWrap(True)
            self.steps_layout.addWidget(row)
        total = self.steps_layout.count()
        self.count_label.setText(f"{done_count}/{total}" if total else "")
        self.setVisible(total > 0)


class _TaskQueueCard(QFrame):
    """Background task queue: parallel top-level agent runs with live status."""

    def __init__(self, queue: TaskQueueManager, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._queue = queue
        self.setObjectName("kali-card-3d")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(4)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel("Background Tasks")
        self.title.setObjectName("kali-text-strong")
        head.addWidget(self.title, 1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("kali-text-muted")
        head.addWidget(self.count_label)
        self.clear_btn = QPushButton("Clear done")
        self.clear_btn.setObjectName("kali-btn-secondary-3d")
        self.clear_btn.setProperty("secondary", True)
        self.clear_btn.setToolTip("Remove completed, failed and cancelled tasks from the list")
        self.clear_btn.clicked.connect(self._clear_finished)
        head.addWidget(self.clear_btn)
        layout.addLayout(head)

        self.rows_layout = QVBoxLayout()
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(3)
        layout.addLayout(self.rows_layout)

        self.refresh()

    def _clear_finished(self) -> None:
        self._queue.clear_finished()

    def refresh(self) -> None:
        tasks = self._queue.snapshot()
        counts = self._queue.counts()
        running, queued = counts.get("running", 0), counts.get("queued", 0)
        self.count_label.setText(
            f"{running} running · {queued} queued" if (running or queued) else ""
        )
        while self.rows_layout.count():
            item = self.rows_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for snap in tasks[-8:]:
            status = str(snap.get("status", "queued"))
            glyph = {
                "queued": "○",
                "running": "●",
                "completed": "✓",
                "failed": "✕",
                "cancelled": "◌",
            }.get(status, "○")
            title = str(snap.get("title") or "Untitled task")[:70]
            detail = str(snap.get("detail") or status)[:80]
            row = QWidget()
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(6)
            label = QLabel(f"{glyph}  {title}  —  {detail}")
            label.setObjectName("planStepRow")
            label.setProperty("state", status if status != "running" else "in_progress")
            label.setWordWrap(True)
            row_lay.addWidget(label, 1)
            if status in {"queued", "running"}:
                stop = QPushButton("Cancel")
                stop.setObjectName("kali-btn-secondary-3d")
                stop.setProperty("secondary", True)
                stop.setToolTip("Cancel this background task")
                task_id = str(snap.get("id", ""))
                stop.clicked.connect(lambda _=False, tid=task_id: self._queue.cancel(tid))
                row_lay.addWidget(stop)
            self.rows_layout.addWidget(row)
        self.setVisible(len(tasks) > 0)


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
        self.header.setText("Execution trace (0 events)")
        self.header.setCheckable(True)
        self.header.setChecked(False)
        self.header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header.toggled.connect(self._on_toggle)
        lay.addWidget(self.header)

        self.body_host = QWidget()
        self.body_host.setObjectName("kali-trace-body")
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(6)
        self.body_host.setVisible(False)
        lay.addWidget(self.body_host)
        self._event_count = 0

    def _on_toggle(self, checked: bool) -> None:
        self.body_host.setVisible(checked)

    def add_event(self, widget: QWidget) -> None:
        self._event_count += 1
        self.body.addWidget(widget)
        self.header.setText(f"Execution trace ({self._event_count} event{'s' if self._event_count != 1 else ''})")

    @property
    def event_count(self) -> int:
        return self._event_count


class _MessageBubble(QFrame):
    """Full-width message row with avatar, author, copy action, and markdown segments."""

    code_insert_requested = Signal(str)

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

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 6)
        outer.setSpacing(12)

        is_user = kind == "user"
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        if not is_user:
            glyph = self._AVATAR_GLYPHS.get(kind, "?")
            avatar = QLabel(glyph)
            avatar.setObjectName("kali-chip-3d")
            avatar.setProperty("kind", kind)
            avatar.setFixedSize(28, 28)
            avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            outer.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        if not is_user:
            meta = QHBoxLayout()
            meta.setContentsMargins(0, 0, 0, 0)
            meta.setSpacing(8)
            self.author = QLabel(author)
            self.author.setObjectName("kali-text-strong")
            meta.addWidget(self.author)
            self.header_badge = QLabel("")
            self.header_badge.setObjectName("kali-text-faint")
            self.header_badge.setVisible(False)
            meta.addWidget(self.header_badge)
            self.time_label = QLabel(time.strftime("%H:%M"))
            self.time_label.setObjectName("kali-text-muted")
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
            else:
                self.copy_msg_btn = None
            col.addLayout(meta)

        self.bubble = QFrame()
        self.bubble.setObjectName("kali-message-bubble-inner")
        self.bubble.setProperty("kind", kind)
        self._layout = QVBoxLayout(self.bubble)
        self._layout.setContentsMargins(
            0 if kind == "assistant" else 12,
            0 if kind == "assistant" else 8,
            0 if kind == "assistant" else 12,
            0 if kind == "assistant" else 8,
        )
        self._layout.setSpacing(6)

        self.body = QLabel(body)
        self.body.setObjectName("kali-message-body")
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.setTextFormat(Qt.TextFormat.PlainText)
        self.body.setVisible(False)
        self._layout.addWidget(self.body)

        if is_user:
            # D5/G6: compact right-aligned turn; timestamp lives in the
            # bubble footer, no avatar column.
            self.time_label = QLabel(time.strftime("%H:%M"))
            self.time_label.setObjectName("kali-text-faint")
            self.time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
            self._layout.addWidget(self.time_label)
            self.bubble.setMaximumWidth(560)
            self.usage_label = QLabel("")
            self.usage_label.setObjectName("kali-text-muted")
            self.usage_label.setVisible(False)
            self.header_badge = QLabel("")
            self.header_badge.setVisible(False)
            self.copy_msg_btn = None
            self.author = QLabel(author)
            outer.addStretch(1)
            outer.addLayout(col, 0)
        else:
            outer.addLayout(col, 1)

        col.addWidget(self.bubble)

        if body:
            self.set_text(body)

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

    def _copy_message(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.raw_text)
        if self.copy_msg_btn is not None:
            self.copy_msg_btn.setText("Copied")
            QTimer.singleShot(1400, lambda: self.copy_msg_btn.setText("Copy"))

    def set_text(self, text: str) -> None:
        self.raw_text = text
        if self.kind != "assistant":
            self.body.setTextFormat(Qt.TextFormat.PlainText)
            self.body.setText(text)
            self.body.setVisible(bool(text))
            return

        segments = split_markdown_segments(text)
        if not segments:
            for _, widget in self._segment_widgets:
                widget.deleteLater()
            self._segment_widgets.clear()
            self.body.setText("")
            self.body.setVisible(False)
            return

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
                    widget.set_code(lang, content)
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
                block.insert_requested.connect(self.code_insert_requested.emit)
                self._layout.addWidget(block)
                self._segment_widgets.append(("code", block))
            else:
                lbl = QLabel(prose_to_html(content, self._tokens))
                lbl.setObjectName("messageBody")
                lbl.setWordWrap(True)
                lbl.setTextFormat(Qt.TextFormat.RichText)
                lbl.setOpenExternalLinks(False)
                lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                self._layout.addWidget(lbl)
                self._segment_widgets.append(("prose", lbl))

    def append_text(self, text: str) -> None:
        self.set_text(self.raw_text + text)

    def add_widget(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


def _format_token_count(count: int) -> str:
    if count >= 1000:
        return f"{count / 1000:.1f}k".replace(".0k", "k")
    return str(count)


class AgentWorker(QObject):
    delta = Signal(str)
    thought = Signal(str)
    usage_reported = Signal(int, int)
    status = Signal(str)
    tool_call = Signal(str, str)
    tool_result = Signal(str, str)
    approval_requested = Signal(str, str, str, str, str)
    finished = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        runtime: AgentRuntime,
        session_id: str,
        text: str,
        *,
        model_override: str | None = None,
        temperature_override: float | None = None,
        options_override: dict | None = None,
        keep_alive: str | None = None,
        tools_enabled: bool = True,
    ) -> None:
        super().__init__()
        self.runtime = runtime
        self.session_id = session_id
        self.text = text
        self.model_override = model_override
        self.temperature_override = temperature_override
        self.options_override = options_override
        self.keep_alive = keep_alive
        self.tools_enabled = tools_enabled

    @Slot()
    def run(self) -> None:
        try:
            result = asyncio.run(self._run())
            self.finished.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")

    async def _run(self) -> str:
        return await self.runtime.run(
            self.session_id,
            self.text,
            on_delta=lambda d: self.delta.emit(d),
            on_thought=lambda t: self.thought.emit(t),
            on_usage=lambda p, e: self.usage_reported.emit(p, e),
            on_status=lambda s: self.status.emit(s),
            on_tool=lambda n, a: self.tool_call.emit(n, json.dumps(a, default=str)[:4000]),
            on_tool_result=lambda n, r: self.tool_result.emit(n, str(r)[:4000]),
            on_approval=(
                lambda aid, n, a, old, new: self.approval_requested.emit(
                    aid, n, str(a)[:1200], old, new
                )
            ),
            model_override=self.model_override,
            temperature_override=self.temperature_override,
            options_override=self.options_override,
            keep_alive=self.keep_alive,
            tools_enabled=self.tools_enabled,
        )


class ChatPanel(QWidget):
    # Emitted after a run completes so the shell can refresh token/cost totals.
    run_finished = Signal()
    agent_changes_updated = Signal()
    agent_files_changed = Signal(object)
    # Real agent events for the execution timeline: (phase, title, detail).
    activity = Signal(str, str, str)
    # Short status text for the header.
    status_changed = Signal(str)
    # Editor integration signals wired by MainWindow.
    code_insert_requested = Signal(str)
    context_requested = Signal(str)
    model_selected = Signal(str)
    # Emitted when the user picks a permission mode in the chat top bar.
    permission_mode_changed = Signal(str)
    # Emitted from the "Run checks" follow-up chip after a completed turn.
    run_checks_requested = Signal()
    # Emitted by the graph pill in the selector row (Kilo-style right icons).
    spatial_map_requested = Signal()

    def __init__(self, runtime: AgentRuntime, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.runtime = runtime
        self.session = self.runtime.create_session()
        self.task_queue = TaskQueueManager(self.runtime, self)
        self._thread: QThread | None = None
        self._worker: AgentWorker | None = None
        self._enhance_worker: _PromptEnhanceWorker | None = None
        self._kilo_control_worker: _KiloControlWorker | None = None
        self._tokens = DEFAULT_TOKENS
        self._task_started: float | None = None
        self._pending_approval: str | None = None
        self._last_verification_ok: bool | None = None
        self._pending_kilo_permission: PermissionRequest | None = None
        self._cancel_requested = False
        self._kilo = KiloCLI()
        self._kilo_discovery_worker: KiloDiscoveryWorker | None = None
        self._kilo_discovery_status: KiloStatus | None = None
        # Ollama model names observed at discovery time; lets the Kilo send
        # path skip its GUI-thread /api/tags probe for known models.
        self._kilo_ollama_model_names: set[str] = set()
        self._kilo_pending_prompt = ""
        self._kilo_worker: KiloWorker | None = None
        self._kilo_acp_client: KiloACPClient | None = None
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_task_cwd = ""
        self._kilo_task_title = ""
        self._kilo_project_id = ""
        self._kilo_session_root = ""
        self._kilo_runtime_version = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        self._kilo_tool_titles: dict[str, str] = {}
        self._kilo_models_loaded = False
        self._kilo_saved_actions: list[object] = []
        self._attached_contexts: list[tuple[str, str]] = []
        self._mention_files_cache: list[str] | None = None
        self._mention_files_ts = 0.0
        self._active_thought: _ThoughtCard | None = None
        self._change_tracker = AgentChangeTracker(
            runtime.storage,
        )
        self._kilo_task_id = ""
        self._last_submitted_raw = ""
        self._last_submitted_full = ""
        self._hybrid_fallback_attempted = False
        self._pipeline = default_pipeline(
            context_fn=self._pipeline_context_fn,
            enhance_fn=self._pipeline_enhance_fn,
        )
        self._pipeline_worker: _PromptPipelineWorker | None = None
        self._pipeline_pending: tuple[str, str] | None = None
        self._action_gate = ActionGate(review_fn=self._action_gate_review_fn)
        self._action_gate_worker: _ActionGateWorker | None = None
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_kilo_client)

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        # The sessions section lives inside the chat (agent) panel as its
        # left rail, so the whole agent experience stays in one widget.
        from aura.ui.widgets.sessions_sidebar import SessionsSidebar

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sessions_sidebar = SessionsSidebar()
        self.sessions_sidebar.setFixedWidth(236)
        outer.addWidget(self.sessions_sidebar)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        outer.addWidget(body, 1)

        # ── Slim status strip: one-line routing summary ────────────────
        # Kilo-style: the top of the chat is a muted single line
        # (route · model · Kilo CLI state · transient status). All
        # selectors live in the row under the composer.
        top_bar = QFrame()
        top_bar.setObjectName("kali-status-strip")
        top_bar.setFixedHeight(28)
        strip_lay = QHBoxLayout(top_bar)
        strip_lay.setContentsMargins(14, 0, 14, 0)
        strip_lay.setSpacing(10)

        self.strip_label = QLabel("")
        self.strip_label.setObjectName("kali-strip-label")
        strip_lay.addWidget(self.strip_label, 1)
        strip_lay.addStretch(1)

        self.strip_help_btn = QToolButton()
        self.strip_help_btn.setObjectName("kali-strip-btn")
        self.strip_help_btn.setText("/help")
        self.strip_help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.strip_help_btn.setToolTip("Show slash command reference")
        self.strip_help_btn.clicked.connect(lambda: self._handle_slash_command("/help"))
        strip_lay.addWidget(self.strip_help_btn)

        self.strip_context_btn = QToolButton()
        self.strip_context_btn.setObjectName("kali-strip-btn")
        self.strip_context_btn.setText("Context (0)")
        self.strip_context_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.strip_context_btn.setToolTip("Attach context (active file, selection, Git diff, workspace)")
        self.strip_context_btn.clicked.connect(lambda: self.context_btn.showMenu())
        strip_lay.addWidget(self.strip_context_btn)

        # ── Selector row: lives under the composer (Kilo-style pills in a
        # later pass). Built now, added to the layout after the composer.
        selector_row = QFrame()
        selector_row.setObjectName("kali-selector-row")
        tbl = QHBoxLayout(selector_row)
        tbl.setContentsMargins(14, 4, 14, 4)
        tbl.setSpacing(8)

        # Agent + model selector as a single popup menu button
        self.agent_btn = QToolButton()
        self.agent_btn.setObjectName("kali-pill-btn")
        self.agent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.agent_btn.setText("● Hybrid Auto  ▾")
        self.agent_btn.setToolTip("Agent, model, and Kilo session options")
        self._agent_menu = QMenu(self.agent_btn)

        # Agent sub-menu
        agent_section = self._agent_menu.addAction("── Agent ──")
        agent_section.setEnabled(False)
        self._action_kilo = self._agent_menu.addAction("Kilo CLI")
        self._action_kilo.setCheckable(True)
        self._action_kilo.setChecked(True)
        self._action_runtime = self._agent_menu.addAction("KALI Runtime")
        self._action_runtime.setCheckable(True)
        from aura.ui.qt import QActionGroup
        ag = QActionGroup(self)
        ag.setExclusive(True)
        ag.addAction(self._action_kilo)
        ag.addAction(self._action_runtime)
        self._action_kilo.triggered.connect(lambda: self._set_agent("kilo"))
        self._action_runtime.triggered.connect(lambda: self._set_agent("runtime"))

        self._agent_menu.addSeparator()

        # Hybrid Auto-Fallback toggle (Ollama <-> Kilo CLI)
        self._action_hybrid_fallback = self._agent_menu.addAction("Hybrid Auto-Fallback (Ollama ↔ Kilo)")
        self._action_hybrid_fallback.setCheckable(True)
        self._action_hybrid_fallback.setChecked(True)
        self._action_hybrid_fallback.setToolTip(
            "Automatically fall back between Local Ollama (KALI Runtime) and Kilo CLI "
            "if the active engine cannot respond."
        )
        self._action_hybrid_fallback.toggled.connect(lambda *_: self._update_route_chip())

        # Prompt automation layer (runs between the user prompt and the engines)
        self._action_prompt_pipeline = self._agent_menu.addAction("Prompt Automation Layer")
        self._action_prompt_pipeline.setCheckable(True)
        self._action_prompt_pipeline.setChecked(True)
        self._action_prompt_pipeline.setToolTip(
            "Run automation stages before each prompt reaches Kilo/Ollama: "
            "intent routing, project context injection, prompt enhancement, plan scaffold."
        )

        # AI action oversight (per-action review during the agent loop)
        self._action_oversight = self._agent_menu.addAction("AI Action Oversight (model reviews every action)")
        self._action_oversight.setCheckable(True)
        self._action_oversight.setChecked(True)
        self._action_oversight.setToolTip(
            "Every action the agent takes (planning, edits, commands) is reviewed by the "
            "local model before it runs. High-risk actions always ask you; the model's "
            "reason is shown in plain language."
        )
        self._action_gate_preapprove = self._agent_menu.addAction("AI Pre-approve Safe Actions (Oversight)")
        self._action_gate_preapprove.setCheckable(True)
        self._action_gate_preapprove.setChecked(False)
        self._action_gate_preapprove.setToolTip(
            "When AI oversight approves a low/medium-risk Kilo action, approve it without "
            "showing the dialog. High-risk actions always ask you."
        )

        # Auto-approve toggle
        self._action_auto_approve = self._agent_menu.addAction("Auto-approve permissions")
        self._action_auto_approve.setCheckable(True)
        self._action_auto_approve.setToolTip(
            "Automatically approve Kilo ACP permission requests. "
            "Kilo runs tools with its own OS permissions; KALI rules do not govern them."
        )

        # Kilo session section
        self._agent_menu.addSeparator()
        self._kilo_session_header = self._agent_menu.addAction("── Kilo Sessions ──")
        self._kilo_session_header.setEnabled(False)
        self._kilo_new_session_action = self._agent_menu.addAction("New Kilo session")
        self._kilo_new_session_action.setCheckable(True)
        self._kilo_new_session_action.setChecked(True)
        self._kilo_new_session_action.triggered.connect(
            lambda: self.kilo_session_combo.setCurrentIndex(0)
        )
        self._kilo_sessions_anchor = self._agent_menu.addSeparator()
        self._kilo_fork_action = self._agent_menu.addAction("Fork current Kilo session")
        self._kilo_fork_action.setEnabled(False)
        self._kilo_fork_action.triggered.connect(self.fork_kilo_session)
        self._kilo_close_action = self._agent_menu.addAction("Close current Kilo session")
        self._kilo_close_action.setEnabled(False)
        self._kilo_close_action.triggered.connect(self.close_kilo_session)

        self._agent_menu.addSeparator()
        session_hdr = self._agent_menu.addAction("── Session Utilities ──")
        session_hdr.setEnabled(False)
        self._fork_local_action = self._agent_menu.addAction("Fork KALI session")
        self._fork_local_action.triggered.connect(self.fork_local_session)
        self._export_md_action = self._agent_menu.addAction("Export conversation (.md)…")
        self._export_md_action.triggered.connect(self.export_markdown)

        self.agent_btn.setMenu(self._agent_menu)
        tbl.addWidget(self.agent_btn)

        # Kilo model selector — compact, shown only when in Kilo mode
        self.kilo_model = QComboBox()
        self.kilo_model.setObjectName("kali-pill-combo")
        self.kilo_model.setToolTip("Kilo / Ollama model")
        self.kilo_model.setVisible(False)
        self.kilo_model.setMinimumWidth(110)
        self.kilo_model.setMaximumWidth(175)
        self.kilo_model.currentIndexChanged.connect(lambda _i: self._update_placeholder())
        tbl.addWidget(self.kilo_model)

        # Dynamic Kilo ACP mode selector (populated once ACP session_ready fires)
        self.kilo_mode_combo = QComboBox()
        self.kilo_mode_combo.setObjectName("kali-pill-combo")
        self.kilo_mode_combo.setToolTip("Kilo ACP mode")
        self.kilo_mode_combo.setVisible(False)
        self.kilo_mode_combo.currentIndexChanged.connect(self._on_kilo_mode_changed)
        tbl.addWidget(self.kilo_mode_combo)

        # KALI Runtime quick Ollama/active model selector
        self.runtime_model_combo = QComboBox()
        self.runtime_model_combo.setObjectName("kali-pill-combo")
        self.runtime_model_combo.setToolTip("Active KALI runtime model")
        self.runtime_model_combo.setMinimumWidth(110)
        self.runtime_model_combo.setMaximumWidth(170)
        self.runtime_model_combo.currentIndexChanged.connect(self._on_runtime_model_changed)
        tbl.addWidget(self.runtime_model_combo)

        # Route badge — active backend and locality. Hidden: the agent pill
        # (first in the row) carries the route dot and label.
        self.route_chip = QLabel("")
        self.route_chip.setObjectName("kali-chip-3d")
        self.route_chip.setToolTip("Active backend and locality")
        self.route_chip.setVisible(False)
        tbl.addWidget(self.route_chip)

        # Context meter — prompt tokens of the last request (web kali-ctx-*)
        self.ctx_chip = QLabel("ctx —")
        self.ctx_chip.setObjectName("kali-chip-3d")
        self.ctx_chip.setToolTip("Prompt tokens sent in the most recent request")
        self.ctx_chip.setVisible(False)
        tbl.addWidget(self.ctx_chip)

        # Role selector (KALI Runtime)
        self.role_combo = QComboBox()
        self.role_combo.setObjectName("kali-pill-combo")
        self.role_combo.setToolTip("Specialized AI role preset")
        self.role_combo.addItem("Coding Agent", "")
        self.role_combo.addItem("Architect", "architect")
        self.role_combo.addItem("Orchestrator", "orchestrator")
        self.role_combo.addItem("Code Review", "review")
        self.role_combo.addItem("Docs Writer", "docs")
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        tbl.addWidget(self.role_combo)

        # Mode selector (KALI Runtime)
        self.mode_combo = QComboBox()
        self.mode_combo.setObjectName("kali-pill-combo")
        self.mode_combo.addItems(["Code", "Plan", "Ask", "Debug"])
        self.mode_combo.setCurrentText(self.session.mode.label)
        self.mode_combo.currentTextChanged.connect(self._on_mode_changed)
        self.mode_combo.setToolTip("Agent mode")
        tbl.addWidget(self.mode_combo)

        # Permission mode selector (web parity: execution mode in chat header)
        self.permission_combo = QComboBox()
        self.permission_combo.setObjectName("kali-pill-combo")
        for mode_key, mode_label in MODE_LABELS.items():
            self.permission_combo.addItem(mode_label, mode_key)
        self.permission_combo.setToolTip(
            "Execution approval mode for agent tool calls (same setting as the app header)"
        )
        self.permission_combo.currentIndexChanged.connect(self._on_permission_mode_changed)
        tbl.addWidget(self.permission_combo)

        # Right side of the pill row: workspace graph, export, params.
        tbl.addStretch(1)

        self.spatial_btn = QToolButton()
        self.spatial_btn.setObjectName("kali-pill-btn")
        self.spatial_btn.setText("❖")
        self.spatial_btn.setToolTip("Open the 3D workspace architecture map")
        self.spatial_btn.clicked.connect(self.spatial_map_requested.emit)
        tbl.addWidget(self.spatial_btn)

        self.export_btn = QToolButton()
        self.export_btn.setObjectName("kali-pill-btn")
        self.export_btn.setText("⬇")
        self.export_btn.setToolTip("Export this conversation as Markdown")
        self.export_btn.clicked.connect(self.export_markdown)
        tbl.addWidget(self.export_btn)

        # Runtime parameters toggle button
        self.params_btn = QToolButton()
        self.params_btn.setObjectName("kali-pill-btn")
        self.params_btn.setText("⚙ Params")
        self.params_btn.setCheckable(True)
        self.params_btn.setToolTip("Ollama runtime parameters (temperature, context, keep-alive, tools)")
        self.params_btn.toggled.connect(lambda checked: self._params_bar.setVisible(checked))
        tbl.addWidget(self.params_btn)

        self.setup_kilo_ollama_btn = QPushButton("Setup Kilo+Ollama")
        self.setup_kilo_ollama_btn.setProperty("secondary", True)
        self.setup_kilo_ollama_btn.setObjectName("kali-btn-secondary-3d")
        self.setup_kilo_ollama_btn.setToolTip("Write/update project Kilo config for the selected local Ollama model")
        self.setup_kilo_ollama_btn.clicked.connect(self._setup_kilo_ollama_from_chat)
        self.setup_kilo_ollama_btn.setVisible(False)
        tbl.addWidget(self.setup_kilo_ollama_btn)

        self.test_kilo_ollama_btn = QPushButton("Test Kilo+Ollama")
        self.test_kilo_ollama_btn.setProperty("secondary", True)
        self.test_kilo_ollama_btn.setObjectName("kali-btn-secondary-3d")
        self.test_kilo_ollama_btn.setToolTip("Test local Ollama and Kilo ACP wiring (no prompt)")
        self.test_kilo_ollama_btn.clicked.connect(self._test_kilo_ollama_from_chat)
        self.test_kilo_ollama_btn.setVisible(False)
        tbl.addWidget(self.test_kilo_ollama_btn)

        # Status chip (kept as the canonical status text store; the strip
        # label mirrors it, so the chip itself stays hidden).
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("kali-chip-3d")
        self.status_label.setProperty("state", "idle")
        self.status_label.setToolTip(self._active_model_tooltip())
        self.status_label.setVisible(False)
        tbl.addWidget(self.status_label)

        layout.addWidget(top_bar)

        # Collapsible runtime parameter tuning bar (toggled from the
        # selector row under the composer; added to the layout there).
        self._params_bar = QFrame()
        self._params_bar.setObjectName("kali-panel-3d")
        self._params_bar.setVisible(False)
        p_lay = QHBoxLayout(self._params_bar)
        p_lay.setContentsMargins(14, 6, 14, 6)
        p_lay.setSpacing(10)

        p_lay.addWidget(QLabel("Temp"))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setDecimals(1)
        self.temp_spin.setFixedWidth(64)
        self.temp_spin.setObjectName("kali-input-3d")
        p_lay.addWidget(self.temp_spin)

        p_lay.addWidget(QLabel("Ctx"))
        self.ctx_combo = QComboBox()
        self.ctx_combo.setObjectName("kali-input-3d")
        for ctx in (8192, 16384, 32768, 65536, 131072):
            self.ctx_combo.addItem(f"{ctx // 1024}k", ctx)
        self.ctx_combo.setCurrentIndex(2)
        p_lay.addWidget(self.ctx_combo)

        p_lay.addWidget(QLabel("Keep"))
        self.keep_alive_combo = QComboBox()
        self.keep_alive_combo.setObjectName("kali-input-3d")
        for label, val in (("5m", "5m"), ("10m", "10m"), ("30m", "30m"), ("1h", "1h"), ("Always", "-1")):
            self.keep_alive_combo.addItem(label, val)
        self.keep_alive_combo.setCurrentIndex(1)
        p_lay.addWidget(self.keep_alive_combo)

        self.tools_enabled_chk = QCheckBox("Tools")
        self.tools_enabled_chk.setChecked(True)
        self.tools_enabled_chk.setToolTip("Enable workspace & Git tool calling for KALI Runtime")
        p_lay.addWidget(self.tools_enabled_chk)
        p_lay.addStretch(1)

        # Hidden combo widgets kept for API/test compatibility & popup menu sync
        self.kilo_session_combo = QComboBox()
        self.kilo_session_combo.setVisible(False)
        self.kilo_session_combo.addItem("New Kilo session", "")
        self.kilo_session_combo.currentIndexChanged.connect(self._on_kilo_session_selected)

        self.kilo_auto_approve = QCheckBox()
        self.kilo_auto_approve.setVisible(False)
        self._action_auto_approve.toggled.connect(self.kilo_auto_approve.setChecked)
        self.kilo_auto_approve.toggled.connect(self._action_auto_approve.setChecked)

        self.agent_combo = QComboBox()
        self.agent_combo.addItem("Kilo CLI", "kilo")
        self.agent_combo.addItem("KALI Runtime", "runtime")
        self.agent_combo.setVisible(False)
        default_agent = "runtime" if self._configured_local_runtime() else "kilo"
        default_index = self.agent_combo.findData(default_agent)
        if default_index >= 0:
            self.agent_combo.setCurrentIndex(default_index)
        self.agent_combo.currentIndexChanged.connect(self._on_agent_changed)

        self.refresh_runtime_state()
        self.kilo_model.currentTextChanged.connect(lambda *_: self._update_strip())
        self.runtime_model_combo.currentTextChanged.connect(lambda *_: self._update_strip())
        self._on_agent_changed(self.agent_combo.currentIndex())

        # ── Task card + Live Plan card ────────────────────────────────
        self.task_card = self._build_task_card()
        self.task_card.setVisible(False)
        layout.addWidget(self.task_card)

        self.plan_card = _PlanCard()
        self.plan_card.setVisible(False)
        self.plan_card.execute_requested.connect(self._execute_active_plan)
        layout.addWidget(self.plan_card)

        self.task_queue_card = _TaskQueueCard(self.task_queue)
        self.task_queue.queue_changed.connect(self.task_queue_card.refresh)
        self.task_queue.task_updated.connect(lambda _tid: self.task_queue_card.refresh())
        layout.addWidget(self.task_queue_card)

        # ── Message feed ──────────────────────────────────────────────
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setMinimumHeight(220)
        self.chat_scroll.setObjectName("kali-well-3d")
        self.chat_body = QWidget()
        self.chat_body.setObjectName("kali-chat-canvas")
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(20, 18, 20, 18)
        self.chat_layout.setSpacing(14)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)
        layout.addWidget(self.chat_scroll, 1)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setVisible(False)
        self._current_response_start = ""
        self._stream_buffer = ""
        self._active_assistant: _MessageBubble | None = None
        self._active_trace: _ExecutionTrace | None = None
        self._streaming_label: QLabel | None = None

        self._insert_empty_card()

        # ── Approval card (supports both KALI Runtime and Kilo ACP) ──
        self.approval_card = self._build_approval_card()
        self.approval_card.setVisible(False)
        layout.addWidget(self.approval_card)

        # ── Composer ─────────────────────────────────────────────────
        # Follow-up suggestion chips (web parity: kali-followups footer).
        self.followup_bar = QWidget()
        followup_layout = QHBoxLayout(self.followup_bar)
        followup_layout.setContentsMargins(12, 6, 12, 0)
        followup_layout.setSpacing(6)
        followup_layout.addStretch(1)
        for label, prompt in (
            ("Review for edge cases", "Review the solution above for bugs, edge cases, and regressions."),
            ("Add unit tests", "Write clean unit tests covering the changes or logic discussed above."),
        ):
            chip = QPushButton(label)
            chip.setObjectName("kali-btn-secondary-3d")
            chip.setProperty("secondary", True)
            chip.setToolTip(prompt)
            chip.clicked.connect(lambda _checked=False, p=prompt: self.set_prefilled_prompt(p))
            followup_layout.addWidget(chip)
        checks_chip = QPushButton("Run checks")
        checks_chip.setObjectName("kali-btn-secondary-3d")
        checks_chip.setProperty("secondary", True)
        checks_chip.setToolTip("Run the TypeScript check preset in the Checks panel")
        checks_chip.clicked.connect(self.run_checks_requested.emit)
        followup_layout.addWidget(checks_chip)
        self._fix_verification_btn = QPushButton("Fix verification failures")
        self._fix_verification_btn.setObjectName("kali-btn-secondary-3d")
        self._fix_verification_btn.setProperty("secondary", True)
        self._fix_verification_btn.setToolTip(
            "The verification gate reported failing tests/lint. Ask the agent to fix them."
        )
        self._fix_verification_btn.clicked.connect(
            lambda: self.set_prefilled_prompt(
                "The verification gate reported failures. Fix the failing tests/lint "
                "issues above, then run the checks again."
            )
        )
        self._fix_verification_btn.setVisible(False)
        followup_layout.addWidget(self._fix_verification_btn)
        self.followup_bar.setVisible(False)
        layout.addWidget(self.followup_bar)

        composer_wrapper = QWidget()
        composer_wrapper.setObjectName("kali-well-3d")
        wrapper_layout = QVBoxLayout(composer_wrapper)
        wrapper_layout.setContentsMargins(12, 6, 12, 12)
        wrapper_layout.setSpacing(0)

        composer = QFrame()
        composer.setObjectName("kali-panel-3d")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(14, 10, 14, 10)
        composer_layout.setSpacing(8)

        # Attached context chip strip
        self._context_bar = QWidget()
        self._context_layout = QHBoxLayout(self._context_bar)
        self._context_layout.setContentsMargins(0, 0, 0, 0)
        self._context_layout.setSpacing(6)
        self._context_layout.addStretch(1)
        self._context_bar.setVisible(False)
        composer_layout.addWidget(self._context_bar)

        self.input = _TaskInput()
        self.input.setObjectName("kali-input-3d")
        self._update_placeholder()
        self.input.setMaximumHeight(120)
        self.input.setMinimumHeight(56)
        self.input.submit_requested.connect(self.send_message)
        self.input.attach_slash_commands(SLASH_COMMANDS, self._handle_slash_command)
        self.input.set_file_provider(self._mention_file_candidates)
        self.input.quick_context_requested.connect(self.context_requested.emit)
        self.input.mention_file_requested.connect(self._attach_mentioned_file)
        self.input.files_dropped.connect(self._attach_dropped_files)
        composer_layout.addWidget(self.input)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(6)

        self.context_btn = QToolButton()
        self.context_btn.setObjectName("kali-btn-ghost-3d")
        self.context_btn.setText("@ Context")
        self.context_btn.setToolTip("Attach active file, selection, Git diff, or workspace context")
        self.context_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ctx_menu = QMenu(self.context_btn)
        ctx_menu.addAction("Attach active file", lambda: self.context_requested.emit("active_file"))
        ctx_menu.addAction("Attach editor selection", lambda: self.context_requested.emit("selection"))
        ctx_menu.addAction("Attach Git diff", lambda: self.context_requested.emit("git_diff"))
        ctx_menu.addAction("Attach workspace overview", lambda: self.context_requested.emit("workspace"))
        ctx_menu.addAction("Attach Kilo rules / AGENTS.md", lambda: self.context_requested.emit("kilo_rules"))
        self.context_btn.setMenu(ctx_menu)
        bottom_row.addWidget(self.context_btn)

        self.enhance_btn = QPushButton("Enhance Prompt")
        self.enhance_btn.setProperty("secondary", True)
        self.enhance_btn.setObjectName("kali-btn-secondary-3d")
        self.enhance_btn.setToolTip("Refine your draft prompt using the configured Prompt Enhancement model")
        self.enhance_btn.clicked.connect(self._enhance_current_prompt)
        bottom_row.addWidget(self.enhance_btn)

        # Approval chip (screenshot parity: "Standard" + lock inside the
        # composer toolbar). A view over permission_combo: clicking opens
        # the mode menu; combo changes re-sync the label.
        self.approval_chip = QToolButton()
        self.approval_chip.setObjectName("kali-pill-btn")
        self.approval_chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.approval_chip.setToolTip("Execution approval mode for agent tool calls")
        approval_menu = QMenu(self.approval_chip)
        for mode_key, mode_label in MODE_LABELS.items():
            approval_menu.addAction(mode_label, lambda mk=str(mode_key): self.set_permission_mode(mk))
        self.approval_chip.setMenu(approval_menu)
        self.permission_combo.currentIndexChanged.connect(lambda _i: self._sync_approval_chip())
        self._sync_approval_chip()
        bottom_row.addWidget(self.approval_chip)

        bottom_row.addStretch(1)

        # Context-window budget chip (web parity: ContextInspectorPane budget card)
        self.budget_chip = QLabel("")
        self.budget_chip.setObjectName("kali-chip-3d")
        self.budget_chip.setToolTip("Context window budget for the next prompt")
        bottom_row.addWidget(self.budget_chip)
        self.input.textChanged.connect(self._update_budget_chip)
        self.input.textChanged.connect(self._sync_enhance_enabled)
        self.ctx_combo.currentIndexChanged.connect(self._update_budget_chip)
        self.run_finished.connect(self._update_budget_chip)
        self._update_budget_chip()
        self._sync_enhance_enabled()

        self.clear_btn = QPushButton("New chat")
        self.clear_btn.setProperty("secondary", True)
        self.clear_btn.setObjectName("kali-btn-secondary-3d")
        self.clear_btn.clicked.connect(self.clear_chat)
        bottom_row.addWidget(self.clear_btn)

        self.background_btn = QPushButton("Background")
        self.background_btn.setProperty("secondary", True)
        self.background_btn.setObjectName("kali-btn-secondary-3d")
        self.background_btn.setCheckable(True)
        self.background_btn.setToolTip(
            "Queue the next message as a parallel background agent task "
            "instead of the main conversation"
        )
        bottom_row.addWidget(self.background_btn)

        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setProperty("secondary", True)
        self.cancel_btn.setObjectName("kali-btn-stop")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        bottom_row.addWidget(self.cancel_btn)

        self.send_btn = QPushButton("Send  ↵")
        self.send_btn.setProperty("primary", True)
        self.send_btn.setObjectName("kali-btn-primary-3d")
        self.send_btn.clicked.connect(self.send_message)
        bottom_row.addWidget(self.send_btn)

        composer_layout.addLayout(bottom_row)
        wrapper_layout.addWidget(composer)
        layout.addWidget(composer_wrapper)

        # Selector row + params bar sit directly under the composer.
        layout.addWidget(self._params_bar)
        layout.addWidget(selector_row)

        self.result_card = self._build_result_card()
        self.result_card.setVisible(False)
        layout.addWidget(self.result_card)

    @Slot(int)
    def _on_permission_mode_changed(self, index: int) -> None:
        self._sync_approval_chip()
        mode = self.permission_combo.currentData()
        if mode:
            self.permission_mode_changed.emit(str(mode))

    def _sync_approval_chip(self) -> None:
        """Mirror the permission combo's current mode onto the composer chip."""
        chip = getattr(self, "approval_chip", None)
        if chip is None:
            return
        mode = self.permission_combo.currentData()
        chip.setText(str(MODE_LABELS.get(mode, mode or next(iter(MODE_LABELS)))))

    def set_permission_mode(self, mode: str) -> None:
        """Sync the chat permission selector without re-emitting the signal."""
        idx = self.permission_combo.findData(mode)
        if idx >= 0 and idx != self.permission_combo.currentIndex():
            self.permission_combo.blockSignals(True)
            self.permission_combo.setCurrentIndex(idx)
            self.permission_combo.blockSignals(False)

    def _set_agent(self, key: str) -> None:
        """Switch agent via the popup menu, keeping the hidden combo in sync."""
        idx = self.agent_combo.findData(key)
        if idx >= 0:
            self.agent_combo.setCurrentIndex(idx)
        self.kilo_model.setVisible(key == "kilo")

    def _insert_empty_card(self) -> None:
        """Add the welcome card centered as a column inside the chat feed."""
        self.empty_card = self._build_empty_state_card()
        self.empty_card.setObjectName("kali-empty-card")
        self.empty_card.setMaximumWidth(720)
        empty_row = QHBoxLayout()
        empty_row.setContentsMargins(0, 0, 0, 0)
        empty_row.addStretch(1)
        empty_row.addWidget(self.empty_card, 1)
        empty_row.addStretch(1)
        self.chat_layout.insertLayout(0, empty_row)

    def _build_empty_state_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 22, 20, 20)
        layout.setSpacing(12)

        hero = QLabel("KALI Code Agent")
        hero.setObjectName("kali-text-hero")
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hero)

        self.empty_state = QLabel(
            "Build, debug, and review with local Ollama models or Kilo Code ACP.\n"
            "Attach files with @ Context or select a quick workflow below."
        )
        self.empty_state.setObjectName("kali-text-muted")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_state)

        starters_row1 = QHBoxLayout()
        starters_row1.setSpacing(8)
        starters_row2 = QHBoxLayout()
        starters_row2.setSpacing(8)
        starter_specs = [
            ("Explain active file", "explain_file", starters_row1),
            ("Review Git diff", "review_diff", starters_row1),
            ("Find bugs & run tests", "run_tests", starters_row2),
            ("Refactor & document", "refactor_docs", starters_row2),
        ]
        for label, kind, target_row in starter_specs:
            btn = QPushButton(label)
            btn.setObjectName("kali-btn-secondary-3d")
            btn.clicked.connect(lambda _=False, k=kind: self._trigger_starter(k))
            target_row.addWidget(btn)
        layout.addLayout(starters_row1)
        layout.addLayout(starters_row2)

        hints = QHBoxLayout()
        hints.setSpacing(8)
        hints.addStretch(1)
        for text in ("Enter  Send", "Shift+Enter  Newline", "Ctrl+K  Commands"):
            chip = QLabel(text)
            chip.setObjectName("kali-chip-3d")
            chip.setProperty("state", "idle")
            hints.addWidget(chip)
        hints.addStretch(1)
        layout.addLayout(hints)
        return card

    def _trigger_starter(self, kind: str) -> None:
        prompts = {
            "explain_file": (
                "active_file", "Explain how the attached file works, its key abstractions, and any edge cases."
            ),
            "review_diff": (
                "git_diff", "Review the current uncommitted Git diff for bugs, regressions, and missing tests."
            ),
            "run_tests": (
                "workspace", "Inspect the project structure, run the relevant test suite, and diagnose any failures."
            ),
            "refactor_docs": ("active_file", "Suggest clean refactors and add clear docstrings for the attached file."),
        }
        ctx_kind, text = prompts.get(kind, ("", ""))
        if ctx_kind:
            self.context_requested.emit(ctx_kind)
        if text:
            self.input.setPlainText(text)
            self.input.setFocus()

    def _mention_file_candidates(self) -> list[str]:
        """Workspace-relative file paths for the @-mention popup (cached)."""
        root = self.runtime.workspace.root
        if root is None:
            return []
        now = time.monotonic()
        if self._mention_files_cache is not None and now - self._mention_files_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_files_cache
        files: list[str] = []
        root = Path(root)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in _MENTION_SKIP_DIRS]
            for name in filenames:
                rel = (Path(dirpath) / name).relative_to(root).as_posix()
                files.append(rel)
                if len(files) >= _MENTION_MAX_FILES:
                    break
            if len(files) >= _MENTION_MAX_FILES:
                break
        files.sort()
        self._mention_files_cache = files
        self._mention_files_ts = now
        return files

    def _attach_mentioned_file(self, rel_path: str) -> None:
        """Attach the content of an @-mentioned workspace file to the prompt."""
        root = self.runtime.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        path = Path(root) / rel_path
        try:
            raw = path.read_bytes()
        except OSError as exc:
            self._set_status(f"Cannot read {rel_path}: {exc}")
            return
        if b"\0" in raw[:8192]:
            self._set_status(f"Skipped binary file: {rel_path}")
            return
        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            self._set_status(f"Skipped empty file: {rel_path}")
            return
        self.attach_context(f"File: {rel_path}", text[:24000])

    def attach_context(self, label: str, content: str) -> None:
        clean_label = label.strip() or "Context"
        clean_body = content.strip()
        if not clean_body:
            self._set_status(f"Nothing to attach for {clean_label}")
            return
        # Deduplicate by label so clicking twice refreshes the attachment.
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != clean_label
        ]
        self._attached_contexts.append((clean_label, clean_body[:16000]))
        self._rebuild_context_bar()
        self._set_status(f"Attached: {clean_label}")

    def remove_context(self, label: str) -> None:
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != label
        ]
        self._rebuild_context_bar()

    def set_prefilled_prompt(self, text: str, *, auto_send: bool = False) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()
        if auto_send and text.strip() and not self.is_running():
            self.send_message()

    def clear_contexts(self) -> None:
        if not self._attached_contexts:
            return
        self._attached_contexts.clear()
        self._rebuild_context_bar()

    def _rebuild_context_bar(self) -> None:
        while self._context_layout.count() > 1:
            item = self._context_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        total_chars = 0
        for label, body in self._attached_contexts:
            total_chars += len(body)
            chip = QPushButton(f"{label}  ×")
            chip.setObjectName("kali-chip-3d")
            chip.setToolTip(f"{len(body)} chars attached — click to remove")
            chip.clicked.connect(lambda _=False, lbl=label: self.remove_context(lbl))
            self._context_layout.insertWidget(self._context_layout.count() - 1, chip)
        count = len(self._attached_contexts)
        if count > 1:
            clear_btn = QPushButton("Clear")
            clear_btn.setObjectName("kali-chip-3d")
            clear_btn.setToolTip("Clear all attached prompt context")
            clear_btn.clicked.connect(self.clear_contexts)
            self._context_layout.insertWidget(self._context_layout.count() - 1, clear_btn)
        if count > 0:
            est_tok = max(1, (total_chars + 3) // 4)
            self.context_btn.setText(f"@ Context ({count})")
            self.context_btn.setToolTip(
                f"{count} context item(s) attached (~{est_tok} tokens). Click to add more."
            )
        else:
            self.context_btn.setText("@ Context")
            self.context_btn.setToolTip(
                "Attach active file, selection, Git diff, or workspace context"
            )
        strip_ctx = getattr(self, "strip_context_btn", None)
        if strip_ctx is not None:
            strip_ctx.setText(f"Context ({count})" if count else "Context")
        self._context_bar.setVisible(bool(self._attached_contexts))
        self._update_budget_chip()

    def _update_budget_chip(self) -> None:
        """Refresh the context-window budget chip from live session state."""
        if not hasattr(self, "budget_chip"):
            return
        num_ctx = self.ctx_combo.currentData()
        if not isinstance(num_ctx, int) or num_ctx <= 0:
            num_ctx = 32768
        budget = budget_summary(
            attachments=[body for _, body in self._attached_contexts],
            history=[
                m.content
                for m in self.session.messages
                if m.role in ("user", "assistant") and m.content
            ],
            draft=self.input.toPlainText(),
            num_ctx=num_ctx,
        )
        self.budget_chip.setText(
            f"~{_format_token_count(budget.total_tokens)} tok ({budget.pct}%)"
        )
        self.budget_chip.setProperty(
            "state", {"ok": "", "warn": "warn", "crit": "fail"}[budget.level]
        )
        self.budget_chip.setToolTip(
            f"Context window budget\n"
            f"Attachments: ~{budget.attachment_tokens:,} tok\n"
            f"History: ~{budget.history_tokens:,} tok\n"
            f"Draft: ~{budget.draft_tokens:,} tok\n"
            f"Window: {budget.num_ctx:,} tokens — amber at 65%, red at 85%"
        )
        self.budget_chip.style().unpolish(self.budget_chip)
        self.budget_chip.style().polish(self.budget_chip)

    def _enhance_current_prompt(self) -> None:
        raw = self.input.toPlainText().strip()
        if not raw or self._enhance_worker is not None or self.is_running():
            return
        ws_root = self.runtime.workspace.root
        ws_summary = f"Project root: {ws_root}" if ws_root else ""
        if self._attached_contexts:
            ws_summary += "\nAttached: " + ", ".join(lbl for lbl, _ in self._attached_contexts)
        self.enhance_btn.setEnabled(False)
        self.enhance_btn.setText("Refining…")
        self._set_status("Refining prompt…")
        worker = _PromptEnhanceWorker(self.runtime, raw, ws_summary, self)
        worker.finished_text.connect(self._on_prompt_enhanced)
        worker.failed.connect(self._on_prompt_enhance_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_enhance_worker)
        self._enhance_worker = worker
        worker.start()

    @Slot(str)
    def _on_prompt_enhanced(self, improved: str) -> None:
        if improved.strip():
            self.input.setPlainText(improved.strip())
        self._set_status("Prompt enhanced")

    @Slot(str)
    def _on_prompt_enhance_failed(self, err: str) -> None:
        self._set_status("Prompt enhancement unavailable")
        self.activity.emit("fail", "Enhance prompt failed", err[:160])

    @Slot()
    def _cleanup_enhance_worker(self) -> None:
        self._enhance_worker = None
        self.enhance_btn.setEnabled(self.input.toPlainText().strip() != "")
        self.enhance_btn.setText("Enhance Prompt")

    def _sync_enhance_enabled(self) -> None:
        """Keep Enhance Prompt greyed out while the draft is empty."""
        if getattr(self, "_enhance_worker", None) is not None:
            return
        self.enhance_btn.setEnabled(self.input.toPlainText().strip() != "")

    def _build_task_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        dot = QLabel("●")
        dot.setObjectName("kali-chip-3d")
        top.addWidget(dot)
        self.task_title = QLabel()
        self.task_title.setObjectName("kali-text-strong")
        self.task_title.setWordWrap(True)
        top.addWidget(self.task_title, 1)
        self.task_state = QLabel("Running")
        self.task_state.setObjectName("kali-chip-3d")
        self.task_state.setProperty("state", "busy")
        top.addWidget(self.task_state)
        layout.addLayout(top)
        self.task_meta = QLabel("0s")
        self.task_meta.setObjectName("kali-text-muted")
        layout.addWidget(self.task_meta)
        return card

    def _build_result_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        check = QLabel("✓")
        check.setObjectName("kali-chip-3d")
        check.setProperty("state", "done")
        top.addWidget(check)
        self.result_title = QLabel("Task complete")
        self.result_title.setObjectName("kali-text-strong")
        top.addWidget(self.result_title, 1)
        layout.addLayout(top)
        self.result_detail = QLabel("")
        self.result_detail.setWordWrap(True)
        self.result_detail.setObjectName("kali-text-muted")
        layout.addWidget(self.result_detail)
        self.result_files = QLabel("")
        self.result_files.setObjectName("kali-text-muted")
        self.result_files.setWordWrap(True)
        layout.addWidget(self.result_files)
        self.restore_btn = QPushButton("Restore backups")
        self.restore_btn.setProperty("secondary", True)
        self.restore_btn.setObjectName("kali-btn-secondary-3d")
        self.restore_btn.setToolTip("Restore the files this task changed from its backups")
        self.restore_btn.clicked.connect(self._restore_changes)
        layout.addWidget(self.restore_btn)
        return card

    def _build_approval_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        card.setProperty("state", "warning")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        warn = QLabel("⚠")
        warn.setObjectName("kali-chip-3d")
        warn.setProperty("state", "warn")
        top.addWidget(warn)
        self.approval_heading = QLabel("Approval required")
        self.approval_heading.setObjectName("kali-text-strong")
        top.addWidget(self.approval_heading, 1)
        layout.addLayout(top)
        self.approval_detail = QLabel()
        self.approval_detail.setWordWrap(True)
        self.approval_detail.setObjectName("kali-text-muted")
        layout.addWidget(self.approval_detail)
        self.approval_diff = DiffView()
        layout.addWidget(self.approval_diff)

        # KALI Runtime fixed buttons
        self._kali_approval_bar = QWidget()
        kali_buttons = QHBoxLayout(self._kali_approval_bar)
        kali_buttons.setContentsMargins(0, 0, 0, 0)
        kali_buttons.setSpacing(8)
        approve = QPushButton("Approve")
        approve.setProperty("primary", True)
        approve.setObjectName("kali-btn-primary-3d")
        approve.clicked.connect(lambda: self._resolve_approval(True))
        deny = QPushButton("Deny")
        deny.setProperty("danger", True)
        deny.setObjectName("kali-btn-danger-3d")
        deny.clicked.connect(lambda: self._resolve_approval(False))
        kali_buttons.addWidget(approve)
        kali_buttons.addWidget(deny)
        kali_buttons.addStretch()
        layout.addWidget(self._kali_approval_bar)

        # Dynamic Kilo ACP option buttons
        self._kilo_approval_bar = QWidget()
        self._kilo_approval_layout = QHBoxLayout(self._kilo_approval_bar)
        self._kilo_approval_layout.setContentsMargins(0, 0, 0, 0)
        self._kilo_approval_layout.setSpacing(8)
        self._kilo_approval_layout.addStretch(1)
        self._kilo_approval_bar.setVisible(False)
        layout.addWidget(self._kilo_approval_bar)
        return card

    # -- theme ---------------------------------------------------------
    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        self.approval_diff.apply_theme(tokens)
        for view in self.findChildren(DiffView):
            view.apply_theme(tokens)
        for bubble in self.findChildren(_MessageBubble):
            bubble._tokens = tokens
            if bubble.kind == "assistant" and bubble.raw_text:
                bubble.set_text(bubble.raw_text)

    # -- task lifecycle ------------------------------------------------
    def _on_mode_changed(self, label: str) -> None:
        self.runtime.set_mode(self.session.id, label.lower())
        self._update_placeholder()
        if hasattr(self, "role_combo") and self.role_combo.currentData():
            self.role_combo.blockSignals(True)
            self.role_combo.setCurrentIndex(0)
            self.role_combo.blockSignals(False)

    @Slot(int)
    def _on_role_changed(self, index: int) -> None:
        role_key = str(self.role_combo.itemData(index) or "")
        self.runtime.set_role(self.session.id, role_key)
        self._set_status(f"Role: {self.role_combo.currentText()}")

    @Slot(int)
    def _on_runtime_model_changed(self, index: int) -> None:
        if index < 0:
            return
        model_id = str(self.runtime_model_combo.itemData(index) or "").strip()
        if not model_id:
            return
        cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is not None and str(getattr(ai, "model_name", "") or "") != model_id:
            ai.model_name = model_id
            ai.model_path = model_id
            self.model_selected.emit(model_id)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._update_placeholder()

    def set_runtime_models(self, models: list[str]) -> None:
        """Populate the quick runtime model switcher without dropping active config."""
        if not hasattr(self, "runtime_model_combo"):
            return
        cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(cfg, "ai", None)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.runtime_model_combo.blockSignals(True)
        self.runtime_model_combo.clear()
        seen: set[str] = set()
        if active:
            self.runtime_model_combo.addItem(active, active)
            seen.add(active)
        for m in models:
            clean = str(m).removeprefix("ollama/").strip()
            if clean and clean not in seen:
                seen.add(clean)
                self.runtime_model_combo.addItem(clean, clean)
        if not seen:
            self.runtime_model_combo.addItem("default model", "")
        if active:
            idx = self.runtime_model_combo.findData(active)
            if idx >= 0:
                self.runtime_model_combo.setCurrentIndex(idx)
        self.runtime_model_combo.blockSignals(False)

    def fork_local_session(self) -> None:
        if self.is_running():
            return
        forked = self.runtime.fork_session(self.session.id)
        if forked is None:
            self._set_status("Nothing to fork")
            return
        self.session = forked
        self._set_status(f"Forked session {forked.id[:8]}")
        self.activity.emit("info", "Session forked", forked.id[:8])

    def export_markdown(self) -> None:
        md = self.runtime.export_session_markdown(self.session.id)
        if not md.strip():
            self._set_status("Nothing to export")
            return
        start = str((self.runtime.workspace.root or Path.home()) / f"kali-session-{self.session.id[:8]}.md")
        path, _ = QFileDialog.getSaveFileName(self, "Export Conversation", start, "Markdown (*.md);;All Files (*)")
        if not path:
            return
        try:
            Path(path).write_text(md, encoding="utf-8")
            self._set_status(f"Exported {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def _configured_local_runtime(self) -> bool:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        provider = str(getattr(ai, "provider", "") or "").lower()
        return provider in {"ollama", "ollama_v1", "llamacpp"}

    def _is_local_only(self) -> bool:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        return bool(getattr(ai, "local_only", False))

    def _active_model_tooltip(self) -> str:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        if ai is None:
            return "No model configured"
        provider = str(getattr(ai, "provider", "") or "")
        model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "")
        local_only = bool(getattr(ai, "local_only", False))
        role = str(getattr(ai, "role_coding_agent", "") or "").strip()
        parts = [f"Provider: {provider or 'unknown'}", f"Model: {model or 'none'}"]
        if role:
            parts.append(f"Coding role: {role}")
        if local_only:
            parts.append("Local-only")
        return " | ".join(parts)

    def refresh_runtime_state(self) -> None:
        cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is not None:
            if hasattr(self, "temp_spin"):
                self.temp_spin.setValue(float(getattr(ai, "temperature", 0.2) or 0.2))
            if hasattr(self, "ctx_combo"):
                ctx_val = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
                idx = self.ctx_combo.findData(ctx_val)
                if idx >= 0:
                    self.ctx_combo.setCurrentIndex(idx)
            if hasattr(self, "runtime_model_combo"):
                existing = [
                    str(self.runtime_model_combo.itemData(i) or "")
                    for i in range(self.runtime_model_combo.count())
                    if self.runtime_model_combo.itemData(i)
                ]
                self.set_runtime_models(existing)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._set_status("Ready")

    def _on_agent_changed(self, _index: int) -> None:
        kilo = self.agent_combo.currentData() == "kilo"
        self._action_kilo.setChecked(kilo)
        self._action_runtime.setChecked(not kilo)
        self.kilo_model.setVisible(kilo)
        self.kilo_mode_combo.setVisible(kilo and self.kilo_mode_combo.count() > 0)
        self.kilo_session_combo.setVisible(kilo)
        self.kilo_auto_approve.setVisible(kilo)
        if hasattr(self, "setup_kilo_ollama_btn"):
            self.setup_kilo_ollama_btn.setVisible(kilo)
        if hasattr(self, "test_kilo_ollama_btn"):
            self.test_kilo_ollama_btn.setVisible(kilo)
        if hasattr(self, "runtime_model_combo"):
            self.runtime_model_combo.setVisible(not kilo)
        if hasattr(self, "role_combo"):
            self.role_combo.setVisible(not kilo)
        if hasattr(self, "params_btn"):
            self.params_btn.setVisible(not kilo)
            if kilo:
                self._params_bar.setVisible(False)
        self.mode_combo.setEnabled(not kilo)
        self.mode_combo.setVisible(not kilo)
        self._update_route_chip()
        self._update_placeholder()
        if kilo:
            self._refresh_kilo_session_choices()
            self._start_kilo_discovery()

    def _start_kilo_discovery(self) -> None:
        if self._kilo_discovery_status is not None or self._kilo_discovery_worker is not None:
            return
        self._set_status("Checking Kilo installation...")
        worker = KiloDiscoveryWorker(
            self._kilo,
            include_all_models=not self._is_local_only(),
            parent=self,
        )
        worker.completed.connect(self._on_kilo_discovery_complete)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_discovery)
        self._kilo_discovery_worker = worker
        worker.start()

    @Slot(object, object, object, str)
    def _on_kilo_discovery_complete(
        self,
        status: KiloStatus,
        models: list[str],
        ollama_models: list[str],
        ollama_error: str,
    ) -> None:
        self._kilo_discovery_status = status
        self._kilo_models_loaded = True
        self._kilo_ollama_model_names = {
            m.removeprefix("ollama/").strip().lower() for m in ollama_models if isinstance(m, str)
        }
        if self.kilo_model.count() == 0:
            self.kilo_model.addItem("Kilo auto free", "kilo/kilo-auto/free")
        present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
        for name in models:
            if name not in present and name != "kilo/kilo-auto/free":
                present.add(name)
                self.kilo_model.addItem(name, name)
        for model_id in ollama_models:
            if model_id not in present:
                present.add(model_id)
                model_name = model_id.removeprefix("ollama/")
                self.kilo_model.addItem(f"Local Ollama · {model_name}", model_id)
        if ollama_models:
            self.set_runtime_models(ollama_models)
        extra_models = getattr(self._kilo_discovery_worker, "extra_models", []) or []
        if not self._is_local_only():
            for name in extra_models:
                if name not in present:
                    present.add(name)
                    self.kilo_model.addItem(name, name)

        # Prefer the configured local coding model when present.
        preferred = ""
        try:
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
            if model:
                preferred = model if model.startswith("ollama/") else f"ollama/{model}"
        except Exception:
            preferred = ""
        if preferred:
            idx = self.kilo_model.findData(preferred)
            if idx >= 0:
                self.kilo_model.setCurrentIndex(idx)
        elif ollama_models and self.kilo_model.currentData() == "kilo/kilo-auto/free":
            local_index = self.kilo_model.findData(ollama_models[0])
            if local_index >= 0:
                self.kilo_model.setCurrentIndex(local_index)
        prompt = self._kilo_pending_prompt
        self._kilo_pending_prompt = ""
        if prompt:
            self.send_btn.setEnabled(True)
            self._start_kilo_task(prompt, status)
        elif status.available:
            self._set_status(
                "Kilo ready"
                if not ollama_error
                else f"Kilo ready; local Ollama unavailable: {ollama_error}"
            )
        else:
            self._set_status(
                "Kilo unavailable"
                if not ollama_error
                else f"Kilo unavailable; local Ollama unavailable: {ollama_error}"
            )

    @Slot()
    def _cleanup_kilo_discovery(self) -> None:
        self._kilo_discovery_worker = None

    def _kilo_model_id(self) -> str:
        data = self.kilo_model.currentData()
        return str(data) if data else "kilo/kilo-auto/free"

    def _ollama_base_url(self) -> str:
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        base = str(getattr(ai, "base_url", "") or "").strip() or "http://127.0.0.1:11434"
        base = base.rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        return base or "http://127.0.0.1:11434"

    def _ollama_v1_base_url(self) -> str:
        return self._ollama_base_url().rstrip("/") + "/v1"

    def _setup_kilo_ollama_from_chat(self) -> None:
        root = self.runtime.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "qwen2.5-coder:3b").strip()
            model_id = model if model.startswith("ollama/") else f"ollama/{model}"
        try:
            note = self._write_kilo_ollama_config(root, str(model_id))
            config_path = default_project_config_path(root)
            msg = note or f"Kilo Ollama config already up to date ({config_path.name})."
            self._set_status("Kilo+Ollama configured")
            self._append_html(f"<i style='color:{self._tokens['text_muted']}'>{_esc(msg)}</i><br>")
        except Exception as exc:
            self._record_kilo_error(f"Kilo config failed: {exc}")
            self._set_status("Kilo config failed")
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"{_esc(f'Kilo config failed: {type(exc).__name__}: {exc}')}</pre>"
            )

    def _test_kilo_ollama_from_chat(self) -> None:
        root = self.runtime.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "qwen2.5-coder:3b").strip()
            model_id = model if model.startswith("ollama/") else f"ollama/{model}"
        model_name = str(model_id).removeprefix("ollama/")
        self._set_status("Testing Kilo+Ollama...")
        self.setup_kilo_ollama_btn.setEnabled(False)
        self.test_kilo_ollama_btn.setEnabled(False)
        try:
            import httpx

            with httpx.Client(base_url=self._ollama_base_url(), timeout=3.0) as client:
                resp = client.get("/api/tags")
                resp.raise_for_status()
                names = {
                    m.get("name")
                    for m in (resp.json() or {}).get("models", [])
                    if isinstance(m, dict)
                }
            if model_name not in names:
                raise RuntimeError(f"Model '{model_name}' is not installed. Run `ollama pull {model_name}`.")

            config_note = self._write_kilo_ollama_config(root, str(model_id))
            config_path = default_project_config_path(root)
            acp = KiloACPClient()
            try:
                acp.connect(str(root))
                caps = acp.initialize()
                session = acp.create_session(str(root))
                sid = session.get("sessionId")
                model_set = "ok"
                try:
                    acp.set_model(str(sid), str(model_id))
                except Exception as exc:
                    model_set = f"{type(exc).__name__}: {exc}"
            finally:
                try:
                    acp.close()
                except Exception:
                    pass
            msg = (
                f"Kilo+Ollama OK. ACP v{caps.runtime_version} (protocol {caps.protocol_version}), "
                f"session {sid}, model set: {model_set}. Config: {config_path.name}."
            )
            if config_note:
                msg += f" {config_note}"
            self._set_status("Kilo+Ollama OK")
            self._append_html(f"<i style='color:{self._tokens['success']}'>{_esc(msg)}</i><br>")
        except Exception as exc:
            self._record_kilo_error(f"Kilo+Ollama test failed: {exc}")
            self._set_status("Kilo+Ollama failed")
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"{_esc(f'Kilo+Ollama test failed: {type(exc).__name__}: {exc}')}</pre>"
            )
        finally:
            self.setup_kilo_ollama_btn.setEnabled(True)
            self.test_kilo_ollama_btn.setEnabled(True)

    def _write_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Write/update project Kilo config for a local Ollama model."""
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        allow_sidecar = config_path.suffix.lower() == ".jsonc"
        config = getattr(getattr(self.runtime, "model_manager", None), "config", None)
        ai = getattr(config, "ai", None)
        context = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
        output = int(getattr(ai, "ollama_output_tokens", 8192) or 8192)
        change = manager.ensure_local_ollama(
            model=model_name,
            base_url=self._ollama_v1_base_url(),
            context=context,
            output=output,
            tool_call=True,
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        if change.changed:
            note = f"Configured Kilo Ollama model in {change.path.name}"
            if change.warnings:
                note += " (" + "; ".join(change.warnings) + ")"
            return note
        return ""

    def _ensure_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Check project Kilo config for the selected local Ollama model.

        Safety: does not write config automatically. User must apply changes from
        Local Models / Model Settings.
        """
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        try:
            state = manager.inspect_local_ollama()
        except Exception:
            state = {}
        expected_model = f"ollama/{model_name}"
        expected_base = self._ollama_v1_base_url().rstrip("/")
        actual_model = str(state.get("model") or "")
        actual_base = str(state.get("base_url") or "").rstrip("/")
        if actual_model == expected_model and actual_base == expected_base:
            return ""
        return (
            f"Local Ollama model selected ({expected_model}) but Kilo config is not configured for it. "
            f"Use Local Models > Apply to Kilo config (target: {config_path.name})."
        )

    def _rebuild_kilo_session_menu_items(self, records: list[KiloSessionRecord], selected_id: str) -> None:
        for act in self._kilo_saved_actions:
            self._agent_menu.removeAction(act)
        self._kilo_saved_actions.clear()
        self._kilo_new_session_action.setChecked(not selected_id)
        from aura.ui.qt import QAction
        for record in records[:10]:
            title = (record.title or "Untitled Kilo session")[:42]
            act = QAction(title, self._agent_menu)
            act.setCheckable(True)
            act.setChecked(record.session_id == selected_id)
            sid = record.session_id
            act.triggered.connect(lambda _=False, target=sid: self._select_kilo_session_by_id(target))
            self._agent_menu.insertAction(self._kilo_sessions_anchor, act)
            self._kilo_saved_actions.append(act)

    def _select_kilo_session_by_id(self, session_id: str) -> None:
        idx = self.kilo_session_combo.findData(session_id)
        if idx >= 0:
            self.kilo_session_combo.setCurrentIndex(idx)

    def _sync_kilo_session_actions(self) -> None:
        can_control = bool(
            self._kilo_session_id
            and self._kilo_acp_client is not None
            and self._kilo_acp_client.initialized
            and not self.is_running()
        )
        caps = self._kilo_acp_client.capabilities if self._kilo_acp_client else None
        self._kilo_fork_action.setEnabled(bool(can_control and caps and caps.fork_session))
        self._kilo_close_action.setEnabled(bool(can_control and caps and caps.close_session))

    def fork_kilo_session(self) -> None:
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        root = self.runtime.workspace.root
        if not client or not sid or root is None or self._kilo_control_worker is not None:
            return
        self._set_status("Forking Kilo session…")
        worker = _KiloControlWorker("fork", lambda: client.fork_session(sid, str(root)), self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    def close_kilo_session(self) -> None:
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        if not client or not sid or self._kilo_control_worker is not None:
            return
        self._set_status("Closing Kilo session…")
        worker = _KiloControlWorker("close", lambda: (client.close_session(sid), sid)[1], self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    @Slot(int)
    def _on_kilo_mode_changed(self, index: int) -> None:
        if index < 0:
            return
        mode_id = str(self.kilo_mode_combo.itemData(index) or "")
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        if not mode_id or not client or not sid or self.is_running() or self._kilo_control_worker is not None:
            return
        worker = _KiloControlWorker("set_mode", lambda: client.set_mode(sid, mode_id), self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    @Slot(str, object)
    def _on_kilo_control_ok(self, action: str, result: object) -> None:
        if action == "fork" and isinstance(result, dict):
            new_sid = str(result.get("sessionId") or "")
            if new_sid:
                self._kilo_session_id = new_sid
                self._kilo_resume_selected = False
                if self.runtime.storage is not None and self._kilo_project_id:
                    self.runtime.storage.save_kilo_session(
                        KiloSessionRecord(
                            session_id=new_sid,
                            project_id=self._kilo_project_id,
                            project_root=str(self.runtime.workspace.root or ""),
                            protocol_version=1,
                            runtime_version=self._kilo_runtime_version,
                            title=f"Fork · {self._kilo_task_title[:60] or new_sid[:8]}",
                            selected_model=self._kilo_model_id(),
                            status="active",
                        )
                    )
                self._refresh_kilo_session_choices(new_sid)
                self._set_status(f"Forked Kilo session {new_sid[:8]}")
        elif action == "close":
            closed_id = str(result or "")
            if closed_id and self.runtime.storage is not None:
                self.runtime.storage.update_kilo_session_status(closed_id, "closed")
            self._kilo_session_id = ""
            self._kilo_resume_selected = False
            self._refresh_kilo_session_choices("")
            self._set_status("Closed Kilo session")
        elif action == "set_mode":
            self._set_status(f"Kilo mode: {self.kilo_mode_combo.currentText()}")
        self._sync_kilo_session_actions()

    @Slot(str, str)
    def _on_kilo_control_failed(self, action: str, err: str) -> None:
        self._set_status(f"Kilo {action} failed")
        self.activity.emit("fail", f"Kilo {action} failed", err[:160])

    @Slot()
    def _cleanup_kilo_control(self) -> None:
        self._kilo_control_worker = None

    def _refresh_kilo_session_choices(self, selected_id: str = "") -> None:
        storage = self.runtime.storage
        root = self.runtime.workspace.root
        self.kilo_session_combo.blockSignals(True)
        self.kilo_session_combo.clear()
        self.kilo_session_combo.addItem("New Kilo session", "")
        self._kilo_project_id = ""
        if storage is None or root is None:
            self._kilo_session_root = str(root) if root is not None else ""
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            self._rebuild_kilo_session_menu_items([], "")
            self._sync_kilo_session_actions()
            return
        try:
            self._kilo_session_root = str(root)
            self._kilo_project_id = storage.get_or_create_project_id(str(root))
            records = storage.list_kilo_sessions(self._kilo_project_id)
        except (OSError, sqlite3.Error) as exc:
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )
            return
        self.kilo_session_combo.setEnabled(True)
        for record in records:
            title = record.title or "Untitled Kilo session"
            self.kilo_session_combo.addItem(title, record.session_id)
        index = self.kilo_session_combo.findData(selected_id) if selected_id else 0
        self.kilo_session_combo.setCurrentIndex(max(index, 0))
        self.kilo_session_combo.blockSignals(False)
        self._rebuild_kilo_session_menu_items(records, selected_id)
        self._sync_kilo_session_actions()

    @Slot(int)
    def _on_kilo_session_selected(self, index: int) -> None:
        if index < 0:
            return
        session_id = str(self.kilo_session_combo.itemData(index) or "")
        root = self.runtime.workspace.root
        if not session_id or root is None:
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self._sync_kilo_session_actions()
            return
        self._kilo_session_id = session_id
        self._kilo_session_cwd = str(root)
        self._kilo_resume_selected = True
        self._sync_kilo_session_actions()
        self._set_status("Kilo session selected")

    @Slot(object)
    def _on_kilo_client_ready(self, client: KiloACPClient) -> None:
        self._kilo_acp_client = client
        self._sync_kilo_session_actions()

    @Slot(object)
    def _on_kilo_runtime_info(self, info: dict) -> None:
        version = str(info.get("version", ""))
        self._kilo_runtime_version = version
        auth_status = str(info.get("auth_status", "unknown"))
        auth_methods = info.get("auth_methods", ())
        hint = ""
        terminal_auth = any(
            getattr(method, "kind", "").lower() == "terminal" for method in auth_methods
        )
        if auth_status == "unauthenticated":
            hint = "Run `kilo auth login` in a terminal, then retry."
        elif auth_status == "unknown" and terminal_auth:
            hint = "Use `kilo auth login` in a terminal if Kilo reports that authentication is required."
        label = f"Kilo {version or 'connected'} · ACP v1 · Auth: {auth_status}"
        self._set_status(label)
        self.status_label.setToolTip(hint or "Authentication is only reported when Kilo exposes its status.")

    @Slot(str)
    def _on_kilo_status(self, status: str) -> None:
        self._append_html(f"<pre>[Kilo] {_esc(status)}</pre>")

    @Slot()
    def _on_kilo_prompt_started(self) -> None:
        self._render_kilo_prompt()

    def _render_kilo_prompt(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
        self._append_html("<b>Kilo</b><br>")
        self._kilo_replay_agent_open = True
        self._kilo_prompt_rendered = True

    def _render_kilo_prompt_without_agent(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
        self._kilo_prompt_rendered = True

    def _compose_prompt_with_attachments(self, raw_text: str) -> str:
        if not self._attached_contexts:
            return raw_text
        blocks = [
            f"[Attached context: {label}]\n```\n{body}\n```"
            for label, body in self._attached_contexts
        ]
        return "\n\n".join(blocks) + "\n\n" + raw_text

    def _send_kilo(self, text: str, *, full_prompt: str | None = None) -> None:
        payload = full_prompt if full_prompt is not None else text
        status = self._kilo_discovery_status
        if status is None:
            if self._kilo_pending_prompt:
                return
            self._kilo_pending_prompt = payload
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._start_kilo_discovery()
            return
        self._start_kilo_task(payload, status, display_title=text)

    def _start_kilo_task(self, text: str, status: KiloStatus, *, display_title: str | None = None) -> None:
        shown_title = (display_title or text).strip()
        if not status.available:
            self._set_status("Kilo unavailable")
            self._append_html(
                f"<b>Kilo</b><br><pre>{_esc(status.error or 'Kilo CLI could not start.')}"
                "\nInstall or repair Kilo, then retry. KALI does not install or sign in to Kilo.</pre>"
            )
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            return

        selected_model = self._kilo_model_id()
        if selected_model.startswith("ollama/"):
            wanted = selected_model.removeprefix("ollama/")
            known = {n.strip().lower() for n in self._kilo_ollama_model_names}
            if known and wanted.strip().lower() in known:
                # Model seen at discovery time: skip the HTTP probe entirely.
                pass
            else:
                try:
                    import httpx
                    with httpx.Client(base_url=self._ollama_base_url(), timeout=2.0) as client:
                        resp = client.get("/api/tags")
                        resp.raise_for_status()
                        names = {m.get("name") for m in (resp.json() or {}).get("models", []) if isinstance(m, dict)}
                    self._kilo_ollama_model_names = {str(n).strip().lower() for n in names if n}
                    if wanted not in names:
                        self._append_html(
                            f"<pre style='color:{self._tokens['error']}'>"
                            f"Local Ollama model '{_esc(wanted)}' is not installed. "
                            f"Run `ollama pull {_esc(wanted)}` or pick an installed model.</pre>"
                        )
                        self._record_kilo_error(f"Ollama model not installed: {wanted}")
                        self._set_status("Ollama model missing")
                        self.input.setPlainText(shown_title)
                        self.send_btn.setEnabled(True)
                        return
                except Exception as exc:
                    self._append_html(
                        f"<pre style='color:{self._tokens['error']}'>"
                        f"Cannot reach local Ollama at {_esc(self._ollama_base_url())}. "
                        f"Start Ollama (`ollama serve`) before using a local Kilo model. {_esc(str(exc))}</pre>"
                    )
                    self._record_kilo_error(f"Ollama unreachable: {exc}")
                    self._set_status("Ollama unavailable")
                    self.input.setPlainText(shown_title)
                    self.send_btn.setEnabled(True)
                    return
        root = self.runtime.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        project_id = ""
        if self.runtime.storage is not None:
            try:
                project_id = self.runtime.storage.get_or_create_project_id(str(root))
            except (OSError, sqlite3.Error):
                project_id = ""
        self._kilo_project_id = project_id
        use_legacy = not status.acp_supported
        if use_legacy:
            answer = QMessageBox.warning(
                self,
                "ACP is unavailable",
                f"Kilo {status.version} does not expose ACP. Continue with the legacy text runner?\n\n"
                "Legacy mode cannot show structured tool events or route per-action ACP permission "
                "requests through KALI. Kilo still runs with its own process permissions.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.input.setPlainText(shown_title)
                return
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self.kilo_session_combo.setCurrentIndex(0)
        if self.kilo_auto_approve.isChecked():
            answer = QMessageBox.warning(
                self,
                "Run Kilo with automatic tool approval?",
                "Kilo will run file and command tools without asking for each action.\n\n"
                f"Working directory: {root}\n\n"
                "The selected model provider may receive the prompt and project context. "
                "KALI's workspace checks, approval rules, and file backups do not cover "
                "Kilo's own tools or commands. Continue only if you trust this task and project.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.input.setPlainText(shown_title)
                return
        self._kilo_task_id = uuid.uuid4().hex[:12]
        if self.runtime.storage is not None:
            now = time.time()
            self.runtime.storage.save_task(
                TaskRecord(
                    id=self._kilo_task_id,
                    session_id=self.session.id,
                    workspace_root=str(root),
                    title=shown_title[:200],
                    description=text,
                    state="running",
                    mode="kilo",
                    started_at=now,
                    updated_at=now,
                )
            )
        self._change_tracker.start_task(
            root,
            task_id=self._kilo_task_id,
            kilo_session_id=self._kilo_session_id,
            project_id=project_id,
        )
        if self._kilo_session_root != str(root):
            self._refresh_kilo_session_choices()
        self.input.clear()
        self.plan_card.setVisible(False)
        self._active_thought = None
        self._active_assistant = None
        self._active_trace = None
        self._hide_streaming_indicator()
        self.task_card.setVisible(True)
        self.result_card.setVisible(False)
        self._cancel_requested = False
        self.task_title.setText(shown_title)
        self.task_state.setText("Running")
        self.task_state.setProperty("state", "busy")
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        self._task_started = time.monotonic()
        self.task_meta.setText("0s")
        self._timer.start()
        self._kilo_tool_titles.clear()
        self._kilo_task_cwd = str(root)
        self._kilo_task_title = shown_title
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        if use_legacy:
            self._append_html(
                f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(shown_title)}</pre>"
            )
            self._kilo_prompt_rendered = True
        interface = "Kilo CLI (legacy text)" if use_legacy else "Kilo ACP"
        self._append_html(
            f"<b>{interface}</b> v{_esc(status.version)} — {_esc(self._kilo_model_id())}<br>"
        )
        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._set_status("Kilo CLI running..." if use_legacy else "Kilo ACP running...")
        self.activity.emit("start", "Kilo task started", self._kilo_model_id())

        session_id = (
            self._kilo_session_id
            if self._kilo_session_cwd == self._kilo_task_cwd
            else ""
        )
        replay_history = bool(session_id and self._kilo_resume_selected and not use_legacy)
        if replay_history:
            self.transcript.clear()
            self._kilo_replay_agent_open = False
            self._kilo_replay_user_open = False
        selected_model = self._kilo_model_id()
        try:
            config_note = self._ensure_kilo_ollama_config(root, selected_model)
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>"
                f"{_esc(f'Kilo config check failed: {type(exc).__name__}: {exc}')}</i><br>"
            )
            config_note = ""
        if config_note:
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>{_esc(config_note)}</i><br>"
            )

        worker = KiloWorker(
            self._kilo,
            self._kilo_acp_client,
            text,
            selected_model,
            str(root),
            session_id=session_id,
            replay_history=replay_history,
            auto_approve=self.kilo_auto_approve.isChecked(),
            legacy=use_legacy,
            parent=self,
        )
        worker.line.connect(self._on_kilo_line)
        worker.event.connect(self._on_kilo_event)
        worker.session_ready.connect(self._on_kilo_session_ready)
        worker.runtime_info.connect(self._on_kilo_runtime_info)
        worker.client_ready.connect(self._on_kilo_client_ready)
        worker.prompt_started.connect(self._on_kilo_prompt_started)
        worker.status.connect(self._on_kilo_status)
        worker.permission_requested.connect(self._on_kilo_permission)
        worker.permission_decided.connect(self._on_kilo_permission_decided)
        worker.finished_ok.connect(self._on_kilo_done)
        worker.failed.connect(self._on_kilo_failed)
        worker.finished.connect(self._cleanup_kilo_worker)
        worker.finished.connect(worker.deleteLater)
        self._kilo_worker = worker
        worker.start()

    @Slot(str)
    def _on_kilo_line(self, line: str) -> None:
        self._append_html(
            f"<pre style='white-space:pre-wrap;color:{self._tokens['text']}'>{_esc(line)}</pre>"
        )

    @Slot(object)
    def _on_kilo_event(self, event: ACPEvent) -> None:
        if isinstance(event, AgentThoughtDelta):
            self.empty_card.setVisible(False)
            if self._active_thought is None:
                card = _ThoughtCard(parent=self.chat_body)
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
                self._active_thought = card
            self._active_thought.append_thought(event.text)
            self._scroll_chat_to_bottom()
            return
        if isinstance(event, AgentMessageDelta):
            if event.replayed and self._kilo_replay_user_open:
                self._kilo_replay_user_open = False
            if event.replayed and not self._kilo_replay_agent_open:
                self._kilo_replay_agent_open = True
            if self._active_assistant is None or getattr(self._active_assistant, "kind", "") != "assistant":
                self._active_assistant = self._add_bubble("Kilo", "", kind="assistant")
            if event.text:
                self._hide_streaming_indicator()
            self._active_assistant.append_text(event.text)
            self._stream_buffer += event.text
            cursor = self.transcript.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(event.text)
            self.transcript.setTextCursor(cursor)
            self._scroll_chat_to_bottom()
            return
        if isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            tool_id = event.tool_call_id
            title = event.title or self._kilo_tool_titles.get(tool_id) or "Kilo tool"
            if tool_id:
                self._kilo_tool_titles[tool_id] = title
            if isinstance(event, ToolCallStart):
                status = "started"
                detail = event.raw_input
            elif isinstance(event, ToolCallUpdate):
                status = event.status
                detail = event.raw_output if event.raw_output is not None else event.raw_input
            elif isinstance(event, ToolCallComplete):
                status = "completed"
                detail = event.raw_output
            else:
                status = "failed"
                detail = event.message

            # Render file edits/diffs directly in chat when payload includes them.
            self._ensure_trace()
            payload = detail if isinstance(detail, dict) else None
            if payload is None and isinstance(getattr(event, "raw_input", None), dict):
                payload = event.raw_input
            rendered = False
            if isinstance(payload, dict):
                path = str(payload.get("path") or payload.get("file") or payload.get("filePath") or "")
                old = payload.get("old_text")
                new = payload.get("new_text")
                if old is None and isinstance(payload.get("diff"), dict):
                    old = payload["diff"].get("before")
                    new = payload["diff"].get("after")
                if isinstance(old, str) and isinstance(new, str):
                    label = path or title
                    self._add_diff_card(f"{label} · {status}", old, new)
                    rendered = True
                elif isinstance(payload.get("content"), str) and path and status in {"started", "completed"}:
                    self._add_code_card(f"{path} · {status}", str(payload.get("content")))
                    rendered = True

            summary = (
                json.dumps(detail, ensure_ascii=False, default=str)[:500]
                if detail is not None
                else ""
            )
            if not rendered:
                self._add_tool_row(f"{title} · {status}", summary, ok=status not in {"failed", "error"})
            else:
                self.transcript.append(f"{title} · {status}\n{summary}")
            phase = "done" if status == "completed" else "fail" if status == "failed" else "run"
            self.activity.emit(phase, title, summary[:160])
            self._set_status(f"Kilo: {title}")
            return
        if isinstance(event, PlanUpdate):
            self.plan_card.set_steps(event.steps)
            plan = "; ".join(
                str(item.get("content", ""))
                for item in event.steps
                if item.get("content")
            )
            if plan:
                self.activity.emit("run", "Kilo plan", plan[:200])
                self.transcript.append(f"[plan] {plan[:800]}")
            return
        if isinstance(event, SessionUpdate):
            if event.replayed and event.update_kind == "user_message_chunk":
                content = event.data.get("content")
                text = self._content_text(content)
                if text:
                    if self._kilo_replay_agent_open:
                        self._append_html("<br><hr>")
                        self._kilo_replay_agent_open = False
                    if not self._kilo_replay_user_open:
                        self._append_html("<b>You</b><br>")
                        self._kilo_replay_user_open = True
                    cursor = self.transcript.textCursor()
                    cursor.movePosition(cursor.MoveOperation.End)
                    cursor.insertText(text)
                    self.transcript.setTextCursor(cursor)
                    self.transcript.ensureCursorVisible()
            return
        if isinstance(event, SessionStatus):
            self._set_status(f"Kilo session: {event.status}")
            return
        if isinstance(event, RuntimeErrorEvent):
            self._append_html(
                f"<pre>[Kilo ACP error] {_esc(event.error.message)}</pre>"
            )
            return
        if isinstance(event, TaskCancelled):
            self._set_status("Kilo cancellation received")

    @staticmethod
    def _content_text(content: object) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, dict):
            text = content.get("text")
            return text if isinstance(text, str) else ""
        if isinstance(content, list):
            return "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        return ""

    @Slot(str, str, object)
    def _on_kilo_session_ready(
        self, session_id: str, runtime_version: str, session_data: dict
    ) -> None:
        self._kilo_session_id = session_id
        self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False

        # Populate dynamic ACP mode & model options advertised by Kilo.
        modes, current_mode, acp_models, _current_model = KiloACPClient.extract_session_options(
            session_data if isinstance(session_data, dict) else {}
        )
        self.kilo_mode_combo.blockSignals(True)
        self.kilo_mode_combo.clear()
        for mode_id, mode_label in modes:
            self.kilo_mode_combo.addItem(mode_label, mode_id)
        if current_mode:
            midx = self.kilo_mode_combo.findData(current_mode)
            if midx >= 0:
                self.kilo_mode_combo.setCurrentIndex(midx)
        self.kilo_mode_combo.blockSignals(False)
        is_kilo = self.agent_combo.currentData() == "kilo"
        self.kilo_mode_combo.setVisible(is_kilo and self.kilo_mode_combo.count() > 0)

        if acp_models and not self._is_local_only():
            present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
            for model_id, model_label in acp_models:
                if model_id not in present:
                    present.add(model_id)
                    self.kilo_model.addItem(model_label, model_id)

        storage = self.runtime.storage
        if storage is None or not self._kilo_project_id:
            self._sync_kilo_session_actions()
            return
        try:
            existing = storage.get_kilo_session(session_id)
            selected_mode = current_mode
            selected_model = ""
            options = session_data.get("configOptions", [])
            if isinstance(options, list):
                for option in options:
                    if not isinstance(option, dict):
                        continue
                    if option.get("id") == "mode" and not selected_mode:
                        selected_mode = str(option.get("currentValue", ""))
                    elif option.get("id") == "model":
                        selected_model = str(option.get("currentValue", ""))
            storage.save_kilo_session(
                KiloSessionRecord(
                    session_id=session_id,
                    project_id=self._kilo_project_id,
                    project_root=self._kilo_task_cwd,
                    protocol_version=1,
                    runtime_version=runtime_version,
                    title=(
                        existing.title
                        if existing is not None and existing.title
                        else self._kilo_task_title[:100]
                    ),
                    created_at=existing.created_at if existing is not None else 0.0,
                    selected_mode=selected_mode or (
                        existing.selected_mode if existing is not None else ""
                    ),
                    selected_model=self._kilo_model_id() or selected_model,
                    status="active",
                )
            )
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    @Slot(object)
    # -- AI action oversight (Kilo permission flow) -----------------------
    def _action_gate_review_fn(self, prompt: str):
        return self.runtime.run_role_helper(
            "fast_assistant",
            "You review coding-agent actions for safety and correctness in the context of "
            "the task goal. Answer in plain English only; never use JSON.",
            prompt,
        )

    def _run_kilo_gate_review(self, request: PermissionRequest) -> None:
        if self._action_gate_worker is not None:
            return
        call = request.tool_call if isinstance(request.tool_call, dict) else {}
        kind = str(call.get("kind", "") or "")
        detail = call.get("rawInput", call.get("content", ""))
        self._action_gate.enabled = self._action_oversight.isChecked()
        proposal = ActionProposal(
            tool=str(call.get("title", "") or request.title),
            args_summary=ActionGate.summarize_args(detail),
            goal=self._kilo_task_title,
            backend="kilo",
            risk=ActionGate.classify_risk(backend="kilo", kind=kind),
        )
        self._set_status("AI oversight reviewing action...")
        worker = _ActionGateWorker(self._action_gate, proposal, request, self)
        worker.completed.connect(self._on_kilo_gate_done)
        worker.failed.connect(self._on_kilo_gate_failed)
        worker.finished.connect(self._cleanup_action_gate_worker)
        worker.finished.connect(worker.deleteLater)
        self._action_gate_worker = worker
        worker.start()

    @Slot(object, object)
    def _on_kilo_gate_done(self, request: PermissionRequest, decision) -> None:
        if self._pending_kilo_permission is None:
            return
        if request.request_id != self._pending_kilo_permission.request_id:
            return
        self._set_status(f"AI oversight: {decision.verdict}")
        high_risk = ActionGate.classify_risk(
            backend="kilo",
            kind=str(
                (request.tool_call or {}).get("kind", "")
                if isinstance(request.tool_call, dict)
                else ""
            ),
        ) == "high"
        if (
            decision.verdict == "approve"
            and not high_risk
            and self._action_gate_preapprove.isChecked()
        ):
            allow = next(
                (o for o in request.options if o.kind == "allow_once"), None
            )
            if allow is not None:
                self._append_html(
                    f"<i style='color:{self._tokens['text_muted']}'>"
                    f"{_esc(f'AI oversight auto-approved: {decision.reason}')}</i><br>"
                )
                self._resolve_kilo_permission_inline(allow)
                return
        prefix = f"AI oversight ({decision.verdict}): {decision.reason}\n\n"
        self.approval_detail.setText(prefix + self.approval_detail.text())

    @Slot(object, str)
    def _on_kilo_gate_failed(self, request: PermissionRequest, error: str) -> None:
        if self._pending_kilo_permission is None:
            return
        if request.request_id != self._pending_kilo_permission.request_id:
            return
        prefix = f"AI oversight unavailable ({error}); your approval decides.\n\n"
        self.approval_detail.setText(prefix + self.approval_detail.text())

    def _cleanup_action_gate_worker(self) -> None:
        self._action_gate_worker = None

    def _on_kilo_permission(self, request: PermissionRequest) -> None:
        """Render Kilo ACP permission options inline without blocking the UI thread."""
        self.activity.emit("wait", "Kilo requests permission", request.title)
        self._pending_kilo_permission = request
        call = request.tool_call
        detail = call.get("rawInput", call.get("content", ""))
        detail_text = json.dumps(detail, indent=2, ensure_ascii=False, default=str) if detail else ""

        self.approval_heading.setText(f"Kilo permission · {request.title}")
        self.approval_detail.setText(
            "Kilo is asking to perform an operation (handled under Kilo's process permissions)."
            + (f"\n{detail_text[:800]}" if detail_text else "")
        )

        # Show diff when Kilo provides old/new text in rawInput.
        if (
            isinstance(detail, dict)
            and isinstance(detail.get("old_text"), str)
            and isinstance(detail.get("new_text"), str)
        ):
            self.approval_diff.set_diff(detail["old_text"], detail["new_text"])
            self.approval_diff.setVisible(True)
        else:
            self.approval_diff.setVisible(False)

        while self._kilo_approval_layout.count() > 1:
            item = self._kilo_approval_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if request.options:
            for option in request.options:
                btn = QPushButton(option.name or option.kind or "Choose")
                btn.setObjectName("kali-btn-secondary-3d")
                if option.kind in {"allow_once", "allow_always"}:
                    btn.setProperty("primary", True)
                    btn.setObjectName("kali-btn-primary-3d")
                else:
                    btn.setProperty("danger", True)
                    btn.setObjectName("kali-btn-danger-3d")
                btn.clicked.connect(
                    lambda _=False, opt=option: self._resolve_kilo_permission_inline(opt)
                )
                self._kilo_approval_layout.insertWidget(self._kilo_approval_layout.count() - 1, btn)
        else:
            cancel_btn = QPushButton("Dismiss")
            cancel_btn.setProperty("danger", True)
            cancel_btn.setObjectName("kali-btn-danger-3d")
            cancel_btn.clicked.connect(lambda: self._resolve_kilo_permission_inline(None))
            self._kilo_approval_layout.insertWidget(0, cancel_btn)

        self._kali_approval_bar.setVisible(False)
        self._kilo_approval_bar.setVisible(True)
        self.approval_card.setVisible(True)
        self._set_status(f"Kilo awaiting permission: {request.title}")
        if getattr(self, "_action_oversight", None) is not None and self._action_oversight.isChecked():
            self._run_kilo_gate_review(request)

    def _resolve_kilo_permission_inline(self, selected_option: ACPOption | None) -> None:
        request = self._pending_kilo_permission
        if request is None:
            return
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self._kilo_approval_bar.setVisible(False)
        self._kali_approval_bar.setVisible(True)

        selected_id = selected_option.option_id if selected_option is not None else None
        worker = self._kilo_worker
        if worker is not None:
            try:
                worker.resolve_permission(request.request_id, selected_id)
            except RuntimeError as exc:
                self._append_html(f"<pre>[permission response error] {_esc(str(exc))}</pre>")
        self._audit_kilo_permission(request, selected_option)
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        self.activity.emit(
            "run" if approved else "fail",
            "Kilo permission answered",
            "Approved" if approved else "Denied",
        )
        self._set_status("Kilo running..." if approved else "Kilo permission denied")

    def _audit_kilo_permission(
        self, request: PermissionRequest, selected_option: ACPOption | None
    ) -> None:
        storage = self.runtime.storage
        if storage is None:
            self._append_html("<pre>[audit] No local storage is configured for this decision.</pre>")
            return
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        args = {
            "operation": request.operation,
            "tool_call_id": str(request.tool_call.get("toolCallId", "")),
        }
        result = {
            "decision": "approved" if approved else "denied",
            "option_id": selected_option.option_id if selected_option is not None else None,
        }
        try:
            storage.log_audit(self.session.id, "kilo_permission", args, result, approved)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(f"<pre>[audit error] {_esc(str(exc))}</pre>")

    @Slot(object, str)
    def _on_kilo_permission_decided(
        self, request: PermissionRequest, option_id: str
    ) -> None:
        selected = next(
            (option for option in request.options if option.option_id == option_id),
            None,
        )
        self._audit_kilo_permission(request, selected)

    @Slot(int, str, str)
    def _on_kilo_done(self, code: int, session_id: str, stop_reason: str) -> None:
        self._render_kilo_prompt_without_agent()
        if session_id:
            self._kilo_session_id = session_id
            self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        stopped = self._cancel_requested or stop_reason == "cancelled"
        state = "cancelled" if stopped else "completed" if code == 0 else "failed"
        failure_reason = (
            "Kilo ACP turn cancelled"
            if stopped
            else ""
            if state == "completed"
            else f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'})."
        )
        self._finalize_kilo_changes(state, failure_reason)
        self._set_saved_kilo_session_status(session_id, state)
        if stopped:
            self._set_status("Stopped")
            self._finish_task("Stopped", "Kilo ACP turn cancelled")
        elif code == 0:
            self._set_status("Ready")
            self._finish_task("Completed", f"Kilo stop reason: {stop_reason}")
        else:
            self._set_status("Kilo failed")
            self._finish_task(
                "Failed",
                f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'}).",
            )
        self._sync_kilo_session_actions()
        self.run_finished.emit()

    @Slot(str)
    def _on_kilo_failed(self, err: str) -> None:
        self._render_kilo_prompt_without_agent()
        self._set_saved_kilo_session_status(self._kilo_session_id, "failed")
        self._finalize_kilo_changes("failed", err[:200])
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        if (
            self._action_hybrid_fallback.isChecked()
            and not self._hybrid_fallback_attempted
            and not self._cancel_requested
            and not self._stream_buffer.strip()
            and self._configured_local_runtime()
            and self._last_submitted_raw
        ):
            self._hybrid_fallback_attempted = True
            self._kilo_worker = None
            self._set_agent("runtime")
            self._set_status("Hybrid fallback → Ollama")
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>"
                f"Kilo failed ({_esc(err[:140])}); falling back to KALI Runtime (Ollama)...</i><br>"
            )
            self._start_runtime_task(self._last_submitted_raw, self._last_submitted_full or self._last_submitted_raw)
            return
        self._set_status("Kilo error")
        self._append_html(f"<pre>[error] {_esc(err)}</pre>")
        self._finish_task("Failed", err[:200])
        self._sync_kilo_session_actions()
        self.run_finished.emit()

    @Slot()
    def _cleanup_kilo_worker(self) -> None:
        if self._kilo_worker is not None and not self._kilo_worker.isRunning():
            self._kilo_worker = None
            self._sync_kilo_session_actions()

    def _set_saved_kilo_session_status(self, session_id: str, status: str) -> None:
        storage = self.runtime.storage
        if storage is None or not session_id:
            return
        try:
            storage.update_kilo_session_status(session_id, status)
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    def _finalize_kilo_changes(
        self, task_state: str = "completed", failure_reason: str = ""
    ) -> None:
        if not self._kilo_task_id or self.runtime.workspace.root is None:
            return
        try:
            records = self._change_tracker.finalize_task(
                self._kilo_task_id,
                self.runtime.workspace.root,
                kilo_session_id=self._kilo_session_id,
                project_id=self._kilo_project_id,
            )
            storage = self.runtime.storage
            if storage is not None:
                task = storage.load_task(self._kilo_task_id)
                if task is not None:
                    now = time.time()
                    task.state = task_state
                    task.updated_at = now
                    task.completed_at = now
                    task.failure_reason = failure_reason
                    if task_state == "completed":
                        task.completion_summary = (
                            f"Detected {len(records)} changed file(s)."
                            if records
                            else "No filesystem changes detected."
                        )
                    elif task_state == "cancelled":
                        task.completion_summary = (
                            f"Cancelled after detecting {len(records)} changed file(s)."
                        )
                    else:
                        task.completion_summary = (
                            f"Failed after detecting {len(records)} changed file(s)."
                        )
                    storage.save_task(task)
            self.agent_changes_updated.emit()
            if records:
                self._append_html(
                    "<pre>[change review] "
                    f"Detected {len(records)} changed file(s). Open Changes to review.</pre>"
                )
                self.agent_files_changed.emit(records)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[change tracking error] {_esc(str(exc))}</pre>"
            )

    def _shutdown_kilo_client(self) -> None:
        discovery = self._kilo_discovery_worker
        if discovery is not None and discovery.isRunning():
            discovery.wait(22000)
        self._kilo_discovery_worker = None
        for extra_worker in (self._enhance_worker, self._kilo_control_worker):
            if extra_worker is not None and extra_worker.isRunning():
                extra_worker.wait(5000)
        worker = self._kilo_worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            if not worker.wait(10000):
                if worker.client is not None:
                    worker.client.shutdown()
                self._kilo.cancel_current()
                worker.wait()
        client = self._kilo_acp_client
        self._kilo_acp_client = None
        if client is not None:
            client.shutdown()

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._shutdown_kilo_client()
        super().closeEvent(event)

    def _execute_active_plan(self) -> None:
        if self.is_running():
            return
        self.mode_combo.setCurrentText("Code")
        self.set_prefilled_prompt(
            "Implement the plan above step by step and verify your edits.",
            auto_send=True,
        )

    def _handle_slash_command(self, raw_text: str) -> bool:
        parts = raw_text.strip().split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        if cmd in {"/kilo"}:
            self.input.clear()
            self._set_agent("kilo")
            self._set_status("Switched to Kilo CLI")
            return True
        if cmd in {"/ollama", "/runtime"}:
            self.input.clear()
            self._set_agent("runtime")
            self._set_status("Switched to KALI Runtime (Ollama)")
            return True
        if cmd == "/hybrid":
            self.input.clear()
            new_state = not self._action_hybrid_fallback.isChecked()
            self._action_hybrid_fallback.setChecked(new_state)
            self._set_status(f"Hybrid fallback {'enabled' if new_state else 'disabled'}")
            return True
        if cmd in {"/code", "/plan", "/ask", "/debug"}:
            label = cmd[1:].capitalize()
            self.mode_combo.setCurrentText(label)
            if arg:
                self.input.setPlainText(arg)
                return False
            self.input.clear()
            self._set_status(f"Mode: {label}")
            return True
        if cmd == "/review":
            idx = self.role_combo.findData("review")
            if idx >= 0:
                self.role_combo.setCurrentIndex(idx)
            self.mode_combo.setCurrentText("Ask")
            self.context_requested.emit("git_diff")
            self.input.setPlainText(arg or "Review the current uncommitted Git diff by severity.")
            return False
        if cmd == "/diff":
            self.input.clear()
            self.context_requested.emit("git_diff")
            return True
        if cmd == "/context":
            self.input.clear()
            self.context_requested.emit("workspace")
            return True
        if cmd == "/enhance":
            if arg:
                self.input.setPlainText(arg)
            self._enhance_current_prompt()
            return True
        if cmd in {"/new", "/clear"}:
            self.input.clear()
            self.clear_chat()
            return True
        if cmd == "/fork":
            self.input.clear()
            self.fork_local_session()
            return True
        if cmd == "/memory":
            self.input.clear()
            self._show_project_memory()
            return True
        if cmd == "/forget":
            self.input.clear()
            self._forget_project_memory(arg)
            return True
        if cmd == "/mcp":
            self.input.clear()
            self._show_mcp_status(arg)
            return True
        if cmd == "/help":
            self.input.clear()
            self._add_bubble(
                "System",
                "Slash commands: /kilo, /ollama, /hybrid, /code, /plan, /ask, /debug, /review, /diff, "
                "/context, /enhance, /memory, /forget, /mcp, /new, /fork, /clear. "
                "Type / in the composer for autocomplete.",
                kind="tool",
            )
            return True
        return False

    def _show_mcp_status(self, arg: str) -> None:
        manager = getattr(self.runtime, "mcp_manager", None)
        if manager is None:
            self._add_bubble("System", "No MCP manager configured.", kind="tool")
            return
        if arg.strip() == "reload":
            statuses = manager.connect_all()
            self._add_bubble("System", "MCP reconnect:\n" + "\n".join(statuses), kind="tool")
            return
        cfgs = manager.servers()
        if not cfgs:
            self._add_bubble(
                "System",
                f"No MCP servers configured. Edit {manager.config_path} and run /mcp reload.",
                kind="tool",
            )
            return
        status = manager.status()
        lines = ["MCP servers:"]
        for cfg in cfgs:
            flags = []
            if not cfg.enabled:
                flags.append("disabled")
            if cfg.trusted:
                flags.append("trusted")
            suffix = f" ({', '.join(flags)})" if flags else ""
            lines.append(f"- {cfg.name}: {status.get(cfg.name, 'disconnected')}{suffix}")
        tools = manager.tools()
        lines.append(f"Tools available: {len(tools)}")
        for tool in tools[:15]:
            lines.append(f"  - {tool.qualified_name}")
        if len(tools) > 15:
            lines.append(f"  ... and {len(tools) - 15} more")
        self._add_bubble("System", "\n".join(lines), kind="tool")

    def _project_memory_root(self) -> str:
        root = getattr(getattr(self.runtime, "workspace", None), "root", None)
        return str(root) if root else ""

    def _show_project_memory(self) -> None:
        storage = self.runtime.storage
        root = self._project_memory_root()
        if storage is None or not root:
            self._add_bubble(
                "System", "Project memory needs a workspace and local storage.", kind="tool"
            )
            return
        rows = storage.project_memory(root)
        if not rows:
            self._add_bubble(
                "System", "No project facts stored yet. Run a scan or teach me a convention.", kind="tool"
            )
            return
        lines = []
        for rec in rows[:20]:
            tag = "learned" if rec.source == "learned" else rec.kind
            lines.append(f"[{tag}] {rec.content}")
        if len(rows) > 20:
            lines.append(f"... and {len(rows) - 20} more")
        self._add_bubble("System", "\n".join(lines), kind="tool")

    def _forget_project_memory(self, keyword: str) -> None:
        storage = self.runtime.storage
        root = self._project_memory_root()
        if storage is None or not root:
            self._add_bubble(
                "System", "Project memory needs a workspace and local storage.", kind="tool"
            )
            return
        removed = storage.forget_learned_facts(root, keyword.strip())
        self._add_bubble(
            "System",
            f"Forget {removed} learned fact(s)" + (f" matching '{keyword.strip()}'" if keyword.strip() else "") + ".",
            kind="tool",
        )

    def send_message(self) -> None:
        raw_text = self.input.toPlainText().strip()
        if (
            not raw_text
            or self._thread is not None
            or self._kilo_worker is not None
            or self._pipeline_worker is not None
        ):
            return
        if raw_text.startswith("/"):
            if self._handle_slash_command(raw_text):
                return
            raw_text = self.input.toPlainText().strip()
            if not raw_text:
                return
        self.followup_bar.setVisible(False)
        self._last_submitted_raw = raw_text
        self._hybrid_fallback_attempted = False
        pipeline_on = getattr(self, "_action_prompt_pipeline", None) is not None and (
            self._action_prompt_pipeline.isChecked()
        )
        attachments = list(self._attached_contexts)
        full_prompt = raw_text if pipeline_on else self._compose_prompt_with_attachments(raw_text)
        self._last_submitted_full = full_prompt
        self._attached_contexts.clear()
        self._rebuild_context_bar()

        if pipeline_on:
            self._run_prompt_pipeline(raw_text, full_prompt, attachments)
            return
        self._route_prompt(raw_text, full_prompt)

    def _route_prompt(self, raw_text: str, full_prompt: str) -> None:
        if self.background_btn.isChecked() and self.agent_combo.currentData() != "kilo":
            self.input.clear()
            self.background_btn.setChecked(False)
            title = raw_text.splitlines()[0][:80]
            self.task_queue.enqueue(full_prompt, title=title)
            self._add_bubble("You", raw_text)
            self._add_bubble(
                "System",
                f"Queued as a background task: {title}",
                kind="tool",
            )
            return

        if self.agent_combo.currentData() == "kilo":
            self._send_kilo(raw_text, full_prompt=full_prompt)
            return
        self._start_runtime_task(raw_text, full_prompt)

    # -- prompt automation layer -----------------------------------------
    def _pipeline_context_fn(self, root: str, query: str) -> str:
        storage = self.runtime.storage
        if storage is None or not root:
            return ""
        from aura.core.project_index import ProjectMemoryService

        return ProjectMemoryService(storage).context_for(root, query)

    def _pipeline_enhance_fn(self, prompt: str, workspace_summary: str):
        return self.runtime.enhance_prompt(prompt, workspace_summary)

    def _run_prompt_pipeline(
        self, raw_text: str, full_prompt: str, attachments: list[tuple[str, str]]
    ) -> None:
        root = self.runtime.workspace.root
        if self.agent_combo.currentData() == "kilo":
            current_mode = str(self.kilo_mode_combo.currentData() or "") or "code"
        else:
            current_mode = self.mode_combo.currentText().lower() or "code"
        ctx = PromptContext(
            raw_prompt=raw_text,
            attachments=attachments,
            workspace_root=str(root) if root else "",
            current_mode=current_mode,
            model=self._kilo_model_id() if self.agent_combo.currentData() == "kilo" else "",
            backend="kilo" if self.agent_combo.currentData() == "kilo" else "runtime",
        )
        self._pipeline_pending = (raw_text, full_prompt, attachments)
        self.input.clear()
        self._set_status("Prompt automation running...")
        worker = _PromptPipelineWorker(self._pipeline, ctx, self)
        worker.completed.connect(self._on_pipeline_done)
        worker.failed.connect(self._on_pipeline_failed)
        worker.finished.connect(self._cleanup_pipeline_worker)
        worker.finished.connect(worker.deleteLater)
        self._pipeline_worker = worker
        worker.start()

    @Slot(object)
    def _on_pipeline_done(self, result: PipelineResult) -> None:
        self._pipeline_pending = None
        self._last_submitted_full = result.final_prompt
        line = result.summary_line()
        if line != "Pipeline: no changes":
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>{_esc(line)}</i><br>"
            )
        if result.suggested_mode:
            self._apply_suggested_mode(result.suggested_mode)
        self._route_prompt(result.context.raw_prompt, result.final_prompt)

    @Slot(str)
    def _on_pipeline_failed(self, error: str) -> None:
        pending = self._pipeline_pending
        self._pipeline_pending = None
        self._set_status("Prompt automation skipped")
        if pending:
            self._route_prompt(pending[0], pending[1])

    def _cleanup_pipeline_worker(self) -> None:
        self._pipeline_worker = None

    def _apply_suggested_mode(self, mode: str) -> None:
        if self.agent_combo.currentData() == "kilo":
            idx = self.kilo_mode_combo.findData(mode)
            if idx >= 0 and idx != self.kilo_mode_combo.currentIndex():
                self.kilo_mode_combo.setCurrentIndex(idx)
            return
        label = mode.capitalize()
        if self.mode_combo.currentText() != label:
            self.mode_combo.setCurrentText(label)

    def _start_runtime_task(self, raw_text: str, full_prompt: str) -> None:
        # Soft warning for local models not validated for tool calling.
        try:
            cfg = getattr(getattr(self.runtime, "model_manager", None), "config", None)
            ai = getattr(cfg, "ai", None)
            provider = str(getattr(ai, "provider", "") or "").lower()
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
            if provider in {"ollama", "ollama_v1"} and model:
                from aura.ai.model_capabilities import ModelCapabilityStore
                cap = ModelCapabilityStore().get(model, "ollama")
                if cap.tool_call_ok is False:
                    warning = f"Warning: {model} failed local tool-call validation; agent actions may be unreliable."
                    self._append_html(f"<i style='color:{self._tokens['warning']}'>{_esc(warning)}</i><br>")
                elif cap.tool_call_ok is None:
                    warning = f"Warning: {model} has no local tool-call validation result yet."
                    self._append_html(f"<i style='color:{self._tokens['warning']}'>{_esc(warning)}</i><br>")
        except Exception:
            pass
        self.input.clear()
        self.plan_card.setVisible(False)
        self._active_thought = None
        self._active_trace = None
        self._hide_streaming_indicator()
        self.task_card.setVisible(True)
        self.result_card.setVisible(False)
        self._cancel_requested = False
        self._last_verification_ok = None
        if hasattr(self, "_fix_verification_btn"):
            self._fix_verification_btn.setVisible(False)
        self.task_title.setText(raw_text)
        self.task_state.setText("Running")
        self.task_state.setProperty("state", "busy")
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        self._task_started = time.monotonic()
        self.task_meta.setText("0s")
        self._timer.start()
        self._add_bubble("You", raw_text, kind="user")
        self._stream_buffer = ""
        self._active_assistant = self._add_bubble("KALI", "", kind="assistant")
        self._active_assistant.set_header(*self._assistant_header_info())
        self._show_streaming_indicator()

        self.send_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.approval_card.setVisible(False)
        self._pending_approval = None
        self._set_status("Starting...")
        self.activity.emit("start", "Task submitted", raw_text[:160])

        model_override = ""
        if hasattr(self, "runtime_model_combo"):
            model_override = str(self.runtime_model_combo.currentData() or "").strip()
        temp_override = float(self.temp_spin.value()) if hasattr(self, "temp_spin") else None
        ctx_val = self.ctx_combo.currentData() if hasattr(self, "ctx_combo") else None
        opts_override = {"num_ctx": int(ctx_val)} if isinstance(ctx_val, int) and ctx_val > 0 else None
        keep_alive = str(self.keep_alive_combo.currentData() or "10m") if hasattr(self, "keep_alive_combo") else None
        tools_enabled = self.tools_enabled_chk.isChecked() if hasattr(self, "tools_enabled_chk") else True

        thread = QThread(self)
        worker = AgentWorker(
            self.runtime,
            self.session.id,
            full_prompt,
            model_override=model_override or None,
            temperature_override=temp_override,
            options_override=opts_override,
            keep_alive=keep_alive,
            tools_enabled=tools_enabled,
        )
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.delta.connect(self._on_delta)
        worker.thought.connect(self._on_thought)
        worker.usage_reported.connect(self._on_usage_reported)
        worker.status.connect(self._on_status)
        worker.tool_call.connect(self._on_tool)
        worker.tool_result.connect(self._on_tool_result)
        worker.approval_requested.connect(self._on_approval)
        worker.finished.connect(self._on_finished)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._cleanup_thread)
        self._thread = thread
        self._worker = worker
        thread.start()

    def is_running(self) -> bool:
        return self._thread is not None or self._kilo_worker is not None

    def cancel(self) -> None:
        self._cancel_requested = True
        if self._kilo_worker is not None:
            self._kilo_worker.cancel()
        else:
            self.runtime.cancel(self.session.id)
        self._set_status("Cancelling...")
        self.activity.emit("wait", "Cancel requested", "Waiting for the agent to stop")

    def load_session(self, session_id: str) -> bool:
        """Show a stored session in the transcript and continue it."""
        if self.is_running():
            return False
        session = self.runtime.restore_session(session_id)
        if session is None:
            return False
        self.session = session
        self.mode_combo.blockSignals(True)
        self.mode_combo.setCurrentText(session.mode.label)
        self.mode_combo.blockSignals(False)
        self.clear_chat()
        # clear_chat() creates a fresh session; restore the selected one.
        self.session = session
        for message in session.messages:
            if message.role == "user":
                self._active_trace = None
                self._add_bubble("You", message.content, kind="user")
            elif message.role == "assistant":
                if message.content:
                    self._add_bubble("KALI", message.content, kind="assistant")
                if message.tool_calls:
                    self._ensure_trace()
                    for call in message.tool_calls or []:
                        name = (call.get("function") or {}).get("name", "tool")
                        self._add_tool_row(str(name), "", ok=True)
            elif message.role == "tool":
                body = (message.content or "")[:500]
                self._ensure_trace()
                self._add_tool_row("result", body, ok=not body.lower().startswith("error"))
        self._active_trace = None
        self._set_status("Ready")
        self._update_budget_chip()
        return True

    def clear_chat(self) -> None:
        if self._thread is not None or self._kilo_worker is not None:
            return
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    child = sub.takeAt(0)
                    child_widget = child.widget()
                    if child_widget is not None:
                        child_widget.deleteLater()
        self._insert_empty_card()
        self.transcript.clear()
        self._stream_buffer = ""
        self._active_assistant = None
        self._active_thought = None
        self._active_trace = None
        self._streaming_label = None
        self.plan_card.setVisible(False)
        self.task_card.setVisible(False)
        self.result_card.setVisible(False)
        self.approval_card.setVisible(False)
        self.followup_bar.setVisible(False)
        self._attached_contexts.clear()
        self._rebuild_context_bar()
        self.session = self.runtime.create_session()
        self._update_budget_chip()
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self.kilo_session_combo.setCurrentIndex(0)
        self._sync_kilo_session_actions()
        self._set_status("Ready")

    def _set_status(self, text: str) -> None:
        tip = self._active_model_tooltip()
        shown = text
        if text.lower() == "ready" and tip:
            shown = f"Ready · {tip}"
        self._status_text = text
        self.status_label.setText(shown)
        self.status_label.setToolTip(tip)
        self.status_changed.emit(text)
        self._update_strip()

    def _update_strip(self) -> None:
        """Compose the slim status strip: route · model · Kilo state · status."""
        label = getattr(self, "strip_label", None)
        if label is None:
            return
        agent = str(self.agent_combo.currentData() or "").strip()
        hybrid = self._action_hybrid_fallback.isChecked()
        if agent == "kilo":
            parts = ["Kilo CLI"]
            model = self.kilo_model.currentText().strip()
        else:
            parts = ["Hybrid Auto" if hybrid else "Ollama Local"]
            model = str(self.runtime_model_combo.currentData() or "").strip()
        if model:
            parts.append(model)
        if agent != "kilo" and hybrid:
            status = self._kilo_discovery_status
            if status is not None:
                parts.append("Kilo CLI ready" if status.available else "Kilo CLI missing")
        text = str(getattr(self, "_status_text", "") or "")
        low = text.lower()
        if text and low != "ready" and not low.startswith("kilo ") and not low.startswith("checking kilo"):
            parts.append(text)
        label.setText("  ·  ".join(parts))

    def _update_elapsed(self) -> None:
        if self._task_started is None:
            return
        self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")

    def _finish_task(self, state: str, detail: str = "") -> None:
        self._timer.stop()
        self._cancel_requested = False
        if self._task_started is not None:
            self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")
        self.task_state.setText(state)
        chip_state = {"Completed": "done", "Stopped": "warn"}.get(state, "fail")
        self.task_state.setProperty("state", chip_state)
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        activity_state = {"Completed": "done", "Stopped": "wait", "Failed": "fail"}.get(state, "info")
        self.activity.emit(activity_state, state, detail)
        self.followup_bar.setVisible(state == "Completed")

    # -- worker slots --------------------------------------------------
    @Slot(str)
    def _on_thought(self, thought_delta: str) -> None:
        if not thought_delta:
            return
        self.empty_card.setVisible(False)
        if self._active_thought is None:
            card = _ThoughtCard(parent=self.chat_body)
            if self._active_trace is not None:
                # D5/G8: reasoning belongs to the turn's execution trace.
                self._active_trace.add_event(card)
            else:
                idx = max(0, self.chat_layout.count() - 1)
                if self._active_assistant is not None:
                    bubble_idx = self.chat_layout.indexOf(self._active_assistant)
                    if bubble_idx >= 0:
                        idx = bubble_idx
                self.chat_layout.insertWidget(idx, card)
            self._active_thought = card
        self._active_thought.append_thought(thought_delta)
        self._scroll_chat_to_bottom()

    @Slot(int, int)
    def _on_usage_reported(self, prompt_tokens: int, eval_tokens: int) -> None:
        if self._active_assistant is not None:
            self._active_assistant.set_usage(prompt_tokens, eval_tokens, self._active_model_label())
        self._update_ctx_meter(prompt_tokens)

    def _active_model_label(self) -> str:
        """Visible runtime model name for the message footer (web parity)."""
        combo = getattr(self, "runtime_model_combo", None)
        if combo is None or not combo.isVisible():
            return ""
        text = str(combo.currentText() or "").strip()
        return "" if text == "default model" else text

    def _update_ctx_meter(self, prompt_tokens: int) -> None:
        """Composer context meter: prompt tokens of the last request."""
        chip = getattr(self, "ctx_chip", None)
        if chip is None:
            return
        if prompt_tokens > 0:
            chip.setText(f"ctx {_format_token_count(prompt_tokens)} tok")
            chip.setVisible(True)

    # -- per-turn execution trace (D5/G8) --------------------------------
    def _ensure_trace(self) -> _ExecutionTrace:
        """The active turn's execution trace, created lazily after the bubble."""
        if self._active_trace is not None:
            return self._active_trace
        self.empty_card.setVisible(False)
        trace = _ExecutionTrace(parent=self.chat_body)
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, trace)
        self._active_trace = trace
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return trace

    def _route_to_trace(self, widget: QWidget) -> None:
        """Move an already-inserted feed card into the active trace, if any."""
        if self._active_trace is None:
            return
        self.chat_layout.removeWidget(widget)
        self._active_trace.add_event(widget)

    # -- streaming indicator (D5/G9) --------------------------------------
    def _show_streaming_indicator(self) -> None:
        self._hide_streaming_indicator()
        if self._active_assistant is None:
            return
        label = QLabel("Generating response…")
        label.setObjectName("kali-streaming-label")
        idx = self.chat_layout.indexOf(self._active_assistant)
        if idx >= 0:
            self.chat_layout.insertWidget(idx + 1, label)
        else:
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, label)
        self._streaming_label = label
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _hide_streaming_indicator(self) -> None:
        label = getattr(self, "_streaming_label", None)
        if label is not None:
            self.chat_layout.removeWidget(label)
            label.deleteLater()
        self._streaming_label = None

    def _assistant_header_info(self) -> tuple[str, str, str, bool, str]:
        """Live routing/model info for the assistant header badge (D5/G7)."""
        agent = str(self.agent_combo.currentData() or "").strip()
        hybrid = self._action_hybrid_fallback.isChecked()
        if agent == "kilo":
            routing = "Kilo CLI"
            model = str(self.kilo_model.currentText() or "").strip()
            is_local = False
        else:
            routing = "Hybrid → Ollama" if hybrid else "Ollama"
            model = self._active_model_label()
            is_local = True
        return agent, routing, model, is_local, time.strftime("%I:%M %p").lstrip("0")

    def _update_route_chip(self) -> None:
        """Agent pill: active backend, locality dot, and the hidden chip."""
        chip = getattr(self, "route_chip", None)
        agent_btn = getattr(self, "agent_btn", None)
        hybrid = getattr(self, "_action_hybrid_fallback", None)
        if str(self.agent_combo.currentData() or "").strip() == "kilo":
            text, state, pill = "KILO · remote", "warn", "● Kilo CLI  ▾"
        elif hybrid is not None and hybrid.isChecked():
            text, state, pill = "HYBRID · local+remote", "busy", "● Hybrid Auto  ▾"
        else:
            text, state, pill = "OLLAMA · local", "done", "● Ollama Local  ▾"
        if chip is not None:
            chip.setText(text)
            chip.setProperty("state", state)
            style = chip.style()
            style.unpolish(chip)
            style.polish(chip)
        if agent_btn is not None:
            agent_btn.setText(pill)
            agent_btn.setProperty("state", state)
            style = agent_btn.style()
            style.unpolish(agent_btn)
            style.polish(agent_btn)
        self._update_strip()

    def _update_placeholder(self) -> None:
        """Dynamic composer placeholder: model, agent and mode (Kilo parity)."""
        if not hasattr(self, "input"):
            return
        is_kilo = str(self.agent_combo.currentData() or "").strip() == "kilo"
        model_combo = self.kilo_model if is_kilo else getattr(self, "runtime_model_combo", None)
        model = ""
        if model_combo is not None and model_combo.isVisible():
            model = str(model_combo.currentText() or "").strip()
        if not model or model == "default model":
            model = "KALI"
        agent = "Kilo CLI" if is_kilo else "KALI Runtime"
        mode = self.mode_combo.currentText() if self.mode_combo.isVisible() else "Code"
        self.input.setPlaceholderText(
            f"Ask {model} ({agent} · {mode}) — '/' commands, '@' files, drop files, Enter to send"
        )

    def _attach_dropped_files(self, paths: list) -> None:
        """Attach files dropped onto the composer (D4 drag-and-drop)."""
        for path in paths:
            self._attach_mentioned_file(str(path))
        self._update_strip()

    @Slot(str)
    def _on_delta(self, delta: str) -> None:
        self._stream_buffer += delta
        self._render_stream()

    @Slot(str)
    def _on_status(self, status: str) -> None:
        self._set_status(status)
        if status and status != "Ready":
            self.activity.emit("run", status, "")

    @Slot(str, str)
    def _on_tool(self, name: str, args: str) -> None:
        self._ensure_trace()
        # Show real edit/write actions directly in chat.
        try:
            parsed = json.loads(args)
        except Exception:
            parsed = None
        # Some local models emit tool calls as plain JSON text instead of using
        # native tool calling. The runtime parses and dispatches them, but the
        # raw JSON already streamed into the live bubble — strip it so the user
        # sees the resulting card, not the payload.
        self._strip_text_tool_json_from_stream(parsed if isinstance(parsed, dict) else None)
        if name == "update_plan" and isinstance(parsed, dict) and parsed.get("steps"):
            self.plan_card.set_steps(parsed["steps"])
            self._add_tool_row("plan", f"{len(parsed['steps'])} steps updated", ok=True)
        elif name == "edit_file" and isinstance(parsed, dict):
            path = str(parsed.get("path", "file"))
            old = str(parsed.get("old_text", ""))
            new = str(parsed.get("new_text", ""))
            self._add_diff_card(f"Editing {path}", old, new)
        elif name == "write_file" and isinstance(parsed, dict):
            path = str(parsed.get("path", "file"))
            content = str(parsed.get("content", ""))
            self._add_code_card(f"Writing {path}", content)
        elif name == "run_command" and isinstance(parsed, dict):
            cmd = str(parsed.get("command", ""))
            self._add_tool_row("run_command", cmd[:300], ok=True)
        else:
            self._add_tool_row(name, args[:220], ok=True)
        self.activity.emit("run", f"Tool: {name}", args[:160])

    @Slot(str, str)
    def _on_tool_result(self, name: str, result: str) -> None:
        self._ensure_trace()
        try:
            parsed = json.loads(result)
        except Exception:
            parsed = None
        if name == "loop_guard" and isinstance(parsed, dict):
            repeat = int(parsed.get("repeat", 0))
            aborted = bool(parsed.get("aborted"))
            warning = str(parsed.get("warning", "")).replace("\n", " ").strip()
            self._add_tool_row("Loop guard", warning[:280], ok=False)
            self.activity.emit(
                "error" if aborted else "wait",
                "Loop detected" if aborted else "Loop — changing approach",
                f"repeat {repeat}/5",
            )
            return
        if name == "verification" and isinstance(parsed, dict):
            ok = bool(parsed.get("ok"))
            summary = str(parsed.get("summary", "")).replace("\n", " ").strip()
            self._last_verification_ok = ok
            self._add_tool_row("Verification", summary[:280], ok=ok)
            self.activity.emit(
                "done" if ok else "error", "Verification", summary[:160]
            )
            self._fix_verification_btn.setVisible(not ok)
            return
        if name in ("run_tests", "run_lint") and isinstance(parsed, dict):
            if name == "run_tests":
                detail = (
                    f"passed {parsed.get('passed', 0)}, failed {parsed.get('failed', 0)}"
                    f", errors {parsed.get('errors', 0)}"
                )
                ok = not parsed.get("failed") and not parsed.get("errors")
            else:
                detail = f"{parsed.get('issue_count', 0)} issues ({parsed.get('runner', 'lint')})"
                ok = not parsed.get("issue_count")
            self._add_tool_row(f"{name} result", detail, ok=ok)
            self.activity.emit("done", f"Finished: {name}", detail)
            return
        if name == "git_commit" and isinstance(parsed, dict) and parsed.get("ok"):
            detail = f"{parsed.get('commit', '')} on {parsed.get('branch', '')}: {parsed.get('message', '')}"
            self._add_tool_row("git_commit result", detail[:280], ok=True)
            self.activity.emit("done", "Committed", detail[:160])
            return
        if name == "update_plan" and isinstance(parsed, dict) and parsed.get("ok"):
            done = parsed.get("done", 0)
            total = parsed.get("steps", 0)
            self._add_tool_row("plan result", f"{done}/{total} steps done", ok=True)
            self.activity.emit("done", "Plan updated", f"{done}/{total}")
            return
        summary = result[:280].replace("\n", " ").strip()
        is_err = summary.lower().startswith("{\"error\"") or summary.lower().startswith("error")
        self._add_tool_row(f"{name} result", summary, ok=not is_err)
        self.activity.emit("done", f"Finished: {name}", result[:160])

    def _on_approval(
        self, approval_id: str, name: str, args: str, old_text: str, new_text: str
    ) -> None:
        """Show an inline approval card; never block the UI thread with a modal."""
        self._pending_approval = approval_id
        self._pending_kilo_permission = None
        self.approval_heading.setText("Approval required")
        self._kilo_approval_bar.setVisible(False)
        self._kali_approval_bar.setVisible(True)
        self.approval_detail.setText(f"{name} needs approval.\n{args[:300]}")
        if old_text or new_text:
            self.approval_diff.set_diff(old_text, new_text)
            self.approval_diff.setVisible(True)
        else:
            self.approval_diff.setVisible(False)
        self.approval_card.setVisible(True)
        self.activity.emit("wait", "Waiting for approval", name)
        self._set_status("Waiting for approval")

    def _resolve_approval(self, approved: bool) -> None:
        if self._pending_approval is None:
            return
        self.runtime.resolve_approval(self._pending_approval, approved)
        self._pending_approval = None
        self.approval_card.setVisible(False)
        self.activity.emit("run", "Approval answered", "Approved" if approved else "Denied")
        self._set_status("Resuming..." if approved else "Denied")

    @Slot(str)
    def _on_finished(self, _result: str) -> None:
        self._hide_streaming_indicator()
        if self._cancel_requested:
            self._set_status("Stopped")
            self._finish_task("Stopped", "Stopped by the user")
        else:
            self._set_status("Ready")
            self._finish_task("Completed")
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._show_changes_summary()
        self._append_html("<hr>")
        self.run_finished.emit()

    @Slot(str)
    def _on_failed(self, err: str) -> None:
        self._hide_streaming_indicator()
        if (
            self._action_hybrid_fallback.isChecked()
            and not self._hybrid_fallback_attempted
            and not self._cancel_requested
            and not self._stream_buffer.strip()
            and self._last_submitted_raw
        ):
            self._hybrid_fallback_attempted = True
            self._thread = None
            self._worker = None
            self.send_btn.setEnabled(True)
            self.cancel_btn.setEnabled(False)
            self._set_agent("kilo")
            self._set_status("Hybrid fallback → Kilo CLI")
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>"
                f"Ollama runtime unavailable ({_esc(err[:140])}); falling back to Kilo CLI...</i><br>"
            )
            self._send_kilo(
                self._last_submitted_raw,
                full_prompt=self._last_submitted_full or self._last_submitted_raw,
            )
            return
        self._stream_buffer += f"\n[error] {err}\n"
        self._render_stream()
        self._set_status("Error")
        self.send_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._finish_task("Failed", err[:200])
        self._show_changes_summary()
        self.run_finished.emit()

    def _show_changes_summary(self) -> None:
        """Show file changes reported by the runtime for the last run."""
        changes = self.runtime.run_changes(self.session.id)
        if not changes:
            self.result_card.setVisible(False)
            return
        counts = {"created": 0, "modified": 0, "deleted": 0}
        for meta in changes.values():
            status = str(meta.get("status", "modified"))
            counts[status] = counts.get(status, 0) + 1
        parts = [f"{len(changes)} file{'s' if len(changes) != 1 else ''} changed"]
        for key, label in (("created", "created"), ("modified", "modified"), ("deleted", "deleted")):
            if counts[key]:
                parts.append(f"{counts[key]} {label}")
        self.result_title.setText("Task changes")
        self.result_detail.setText(" · ".join(parts))
        shown = list(changes)[:8]
        more = len(changes) - len(shown)
        self.result_files.setText("\n".join(shown) + (f"\n… {more} more" if more else ""))
        self.restore_btn.setEnabled(True)
        self.restore_btn.setText("Restore backups")
        self.result_card.setVisible(True)

    def _restore_changes(self) -> None:
        changes = self.runtime.run_changes(self.session.id)
        if not changes:
            return
        answer = QMessageBox.question(
            self,
            "Restore backups",
            f"Restore {len(changes)} file(s) to their state before this task?\n"
            "Files the task created are removed.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        restored, errors = self.runtime.restore_files(self.session.id)
        if errors:
            self.result_detail.setText(f"Restored {restored}. Errors: {errors[0]}")
            self._set_status("Restore failed")
        else:
            self.result_detail.setText(f"Restored {restored} file(s) from backups.")
            self.result_files.setText("")
            self.restore_btn.setEnabled(False)
            self.restore_btn.setText("Restored")
            self._set_status("Restored")
            self.activity.emit("done", "Files restored", f"{restored} file(s)")

    def _cleanup_thread(self) -> None:
        self._thread = None
        self._worker = None

    # -- transcript ----------------------------------------------------
    def _scroll_chat_to_bottom(self) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _add_bubble(self, author: str, body: str, *, kind: str = "assistant") -> _MessageBubble:
        self.empty_card.setVisible(False)
        bubble = _MessageBubble(
            author,
            body,
            kind=kind,
            tokens=self._tokens,
            parent=self.chat_body,
        )
        bubble.code_insert_requested.connect(self.code_insert_requested.emit)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        if body:
            prefix = f"{author}: " if author else ""
            self.transcript.insertPlainText(f"{prefix}{body}\n")
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return bubble

    def _add_tool_row(self, title: str, detail: str = "", *, ok: bool = True) -> _ToolCard:
        self.empty_card.setVisible(False)
        state = "done" if ok else "fail"
        card = _ToolCard(title, detail, state=state, parent=self.chat_body)
        if self._active_trace is not None:
            self._active_trace.add_event(card)
        else:
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        self.transcript.insertPlainText(f"{title}\n{detail}\n" if detail else f"{title}\n")
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return card

    def _add_diff_card(self, title: str, old_text: str, new_text: str) -> _MessageBubble:
        bubble = self._add_bubble("Edit", title, kind="assistant")
        view = DiffView()
        view.apply_theme(self._tokens)
        view.set_diff(old_text, new_text)
        view.setMaximumHeight(260)
        bubble.add_widget(view)
        self._route_to_trace(bubble)
        return bubble

    def _add_code_card(self, title: str, text: str) -> _MessageBubble:
        bubble = self._add_bubble("Code", title, kind="assistant")
        block = _CodeBlock(title, text[:12000], parent=bubble)
        block.insert_requested.connect(self.code_insert_requested.emit)
        bubble.add_widget(block)
        self._route_to_trace(bubble)
        return bubble

    def _strip_text_tool_json_from_stream(self, parsed: dict | None) -> None:
        """Remove a text-emitted tool-call JSON from the live stream buffer.

        Small local models often answer with the tool call as plain text. The
        runtime parses and dispatches it (and clears its own transcript copy),
        but the raw JSON already arrived here via on_delta and would keep
        rendering in the assistant bubble. Strip exactly that payload — matched
        by parsed content when available — while preserving any real prose.
        """
        if not self._stream_buffer:
            return
        candidates: list[str] = []
        stripped = _strip_tool_json(self._stream_buffer)
        if stripped != self._stream_buffer:
            candidates.append(stripped)
        if parsed is not None:
            try:
                blob = json.dumps(parsed, ensure_ascii=False)
            except Exception:
                blob = ""
            if blob:
                compact = blob.replace(", ", ",").replace(": ", ":")
                for variant in (blob, compact):
                    idx = self._stream_buffer.find(variant)
                    if idx != -1:
                        candidates.append(
                            self._stream_buffer[:idx] + self._stream_buffer[idx + len(variant) :]
                        )
                        break
        if not candidates:
            return
        # Prefer the parsed-content match (exact), else the heuristic strip.
        self._stream_buffer = candidates[-1]
        self._render_stream()

    def _render_stream(self) -> None:
        if self._stream_buffer:
            self._hide_streaming_indicator()
        if self._active_assistant is None:
            self._active_assistant = self._add_bubble("KALI", self._stream_buffer or "…")
        else:
            self._active_assistant.set_text(self._stream_buffer or "…")
        # Keep plain-text compatibility for any code reading transcript.
        self.transcript.setPlainText(self._stream_buffer)
        self._scroll_chat_to_bottom()

    def _append_html(self, html: str) -> None:
        # Compatibility path for Kilo/legacy rich fragments: render as plain text bubble.
        text = re.sub(r"<br\s*/?>", "\n", html)
        text = re.sub(r"<[^>]+>", "", text)
        text = html_lib.unescape(text).strip()
        if not text:
            return
        kind = "assistant"
        author = "System"
        lower = text.lower()
        if lower.startswith("you\n"):
            kind, author, text = "user", "You", text[4:].lstrip()
        elif lower.startswith("kali\n"):
            kind, author, text = "assistant", "KALI", text[5:].lstrip()
        elif lower.startswith("kilo\n"):
            kind, author, text = "assistant", "Kilo", text[5:].lstrip()
        elif lower.startswith("[error]") or lower.startswith("[kilo acp error]"):
            kind, author = "error", "Error"
        elif lower.startswith("[") or lower.startswith("→"):
            kind, author = "tool", "Activity"
        self._add_bubble(author, text, kind=kind)
        self.transcript.append(text)


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _strip_tool_json(text: str) -> str:
    """Best-effort removal of a text-emitted tool-call payload from stream text.

    Models with weak tool-calling emit ``{"name": ..., "arguments": {...}}`` or
    ``{"function": {...}}`` (often fenced in ```json) as chat text. Removes the
    JSON-looking tail block while preserving everything before it.
    """
    # Prefer a fenced block: ```json ... ```
    fence = re.search(r"```(?:json)?\s*\n(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        try:
            obj = json.loads(fence.group(1))
        except Exception:
            obj = None
        if isinstance(obj, dict) and _looks_like_tool_call(obj):
            return (text[: fence.start()] + text[fence.end() :]).strip("\n")
    # Bare objects: use raw_decode so nested braces parse exactly.
    decoder = json.JSONDecoder()
    idx = text.find("{")
    while idx != -1:
        try:
            obj, end = decoder.raw_decode(text, idx)
        except ValueError:
            idx = text.find("{", idx + 1)
            continue
        if isinstance(obj, dict) and _looks_like_tool_call(obj):
            return (text[:idx] + text[end:]).strip("\n")
        idx = text.find("{", idx + 1)
    return text


def _looks_like_tool_call(obj: dict) -> bool:
    keys = set(obj.keys())
    return (
        {"name", "arguments"} <= keys
        or "function" in keys
        or ({"tool", "tool_name", "tool_calls"} & keys)
    )
