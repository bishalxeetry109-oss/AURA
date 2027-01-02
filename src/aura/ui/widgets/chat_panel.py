"""Chat workspace: task card, streaming conversation and inline approvals."""
from __future__ import annotations

import asyncio
import html as html_lib
import json
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from aura.ai.providers.ollama import OllamaProvider
from aura.core.change_tracker import AgentChangeTracker
from aura.core.context_budget import budget_summary
from aura.core.permissions import MODE_LABELS, decide_kilo_permission, is_blocked, kilo_command_text
from aura.core.state import AppState
from aura.core.stream_batcher import FLUSH_INTERVAL_MS, StreamBatcher
from aura.core.targeted_tests import derive_targeted_tests, targeted_pytest_command
from aura.core.verify_loop import compact_failures, failure_signature, git_changed_paths, next_verify_action
from aura.core.virtual_file_overlay import VirtualFileOverlay
from aura.integrations.git import GitAdapter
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
from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import KiloSessionRecord, SessionRecord, TaskRecord
from aura.ui.qt import (
    QApplication,
    QCheckBox,
    QColor,
    QComboBox,
    QDesktopServices,
    QDoubleSpinBox,
    QDragEnterEvent,
    QDropEvent,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QObject,
    QPlainTextEdit,
    QPushButton,
    QRunnable,
    QScrollArea,
    QSize,
    Qt,
    QTextEdit,
    QThread,
    QThreadPool,
    QTimer,
    QToolButton,
    QUrl,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.chat_markdown import prose_to_html, split_markdown_segments
from aura.ui.widgets.diff_view import DiffView
from aura.ui.widgets.file_icons import ui_icon


class _VerifyWorker(QThread):
    """Runs auto-verify targeted tests off the GUI thread.

    Uses the warm test daemon when available (reuses a persistent pytest
    worker) and falls back to a cold subprocess otherwise.
    """

    finished_with_result = Signal(int, str, str)  # exit code, command, output tail

    def __init__(
        self,
        command: str,
        cwd: str,
        targets: list[str] | None = None,
        use_daemon: bool = True,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._command = command
        self._cwd = cwd
        self._targets = targets or []
        self._use_daemon = use_daemon
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:  # noqa: D102 (QThread API)
        code, output = -1, ""
        if self._targets and self._use_daemon:
            try:
                from aura.core.test_daemon import get_daemon

                code, output = get_daemon().run(self._targets, self._cwd)
            except Exception:
                code, output = -1, ""
        if (code == -1 or not self._targets) and not self._cancelled:
            try:
                argv = shlex.split(self._command, posix=os.name != "nt")
                proc = subprocess.Popen(
                    argv,
                    cwd=self._cwd or None,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                deadline = time.monotonic() + 600
                while proc.poll() is None:
                    if self._cancelled or time.monotonic() > deadline:
                        proc.kill()
                        break
                    time.sleep(0.05)
                out, err = proc.communicate()
                output = (out or "") + (("\n" + err) if err else "")
                code = -999 if self._cancelled else proc.returncode
            except (OSError, ValueError) as exc:
                output, code = f"{type(exc).__name__}: {exc}", -1
        if self._cancelled and code != -999:
            code, output = -999, "[verify cancelled]"
        self.finished_with_result.emit(code, self._command, output[-20000:])


class _BackgroundAgentWorker(QThread):
    """Runs ``kilo run`` in its own process for a parallel background agent.

    Each worker owns a private ``KiloCLI`` instance, so concurrent runs never
    share a subprocess or an ACP session — true parallelism alongside the
    main chat agent.
    """

    line = Signal(str)
    finished_run = Signal(int)
    failed = Signal(str)

    def __init__(
        self,
        prompt: str,
        *,
        model: str,
        cwd: str,
        auto_approve: bool,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cli = KiloCLI()
        self._prompt = prompt
        self._model = model
        self._cwd = cwd
        self._auto_approve = auto_approve
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self._cli.terminate_current()

    def run(self) -> None:  # noqa: D102 (QThread API)
        try:
            code = self._cli.run_stream(
                self._prompt,
                model=self._model,
                cwd=self._cwd or None,
                auto_approve=self._auto_approve,
                on_line=self.line.emit,
                cancelled=lambda: self._cancelled,
            )
            self.finished_run.emit(code)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _SymbolIndexSignals(QObject):
    ready = Signal(object)


class _SymbolIndexWorker(QRunnable):
    """Builds/refreshes the symbol index off the GUI thread."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self.signals = _SymbolIndexSignals()

    def run(self) -> None:
        index = None
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import SymbolIndex

            index = SymbolIndex(data_dir() / "symbols.db")
            index.index_merkle(self._root)
        except Exception:
            index = None
        self.signals.ready.emit(index)


class _EmbeddingIndexSignals(QObject):
    ready = Signal(object)


class _EmbeddingIndexWorker(QRunnable):
    """Builds/refreshes the embedding cache off the GUI thread."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self.signals = _EmbeddingIndexSignals()

    def run(self) -> None:
        cache = None
        try:
            from aura.core.config import AppConfig, data_dir
            from aura.core.embedding_cache import get_embedding_cache

            cfg = AppConfig()
            embed_model = getattr(cfg.ai, "embed_model", "") or ""
            chunk_lines = getattr(cfg.ai, "embed_chunk_lines", 40) or 40
            cache = get_embedding_cache(
                self._root,
                model=embed_model,
                chunk_lines=chunk_lines,
                data_dir=data_dir(),
            )
            cache.index_project(self._root)
        except Exception:
            cache = None
        self.signals.ready.emit(cache)


class KiloWorker(QObject):
    """Runs one Kilo turn without blocking the GUI thread.

    Uses a plain threading.Thread instead of QThread: on Windows, QThread
    + subprocess.Popen hangs on send_prompt (the child's stdout pipe never
    delivers data to the transport's read loop). threading.Thread avoids
    that conflict while still keeping signals QueuedConnection to the GUI.
    """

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
    finished = Signal()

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
        approval_mode: str = "",
        approval_auto_tools: tuple[str, ...] = (),
        approval_deny_patterns: tuple[str, ...] | None = None,
        legacy: bool = False,
        deferred: object | None = None,
        raw_prompt: str = "",
        event_sink: Callable[[ACPEvent], None] | None = None,
        mcp_servers: list[dict] | None = None,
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
        self.approval_mode = approval_mode
        self.approval_auto_tools = tuple(approval_auto_tools or ())
        self.approval_deny_patterns = list(approval_deny_patterns) if approval_deny_patterns else None
        self.legacy = legacy
        self.deferred = deferred
        self.raw_prompt = raw_prompt or prompt
        self.event_sink = event_sink
        self.mcp_servers = list(mcp_servers or [])
        self._cancelled = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Launch the worker on a daemon thread (QThread.start() equivalent).

        Kept for callers/tests that expect the QThread-style API. The thread
        is a plain Python thread because QThread+subprocess hangs on Windows.
        """
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self.run, daemon=True, name="kilo-worker")
        self._thread.start()

    def isRunning(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout: int | None = None) -> bool:
        if self._thread is None:
            return True
        return self._thread.join(timeout) is None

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
        # Per-command policy first (config approval mode), then the legacy
        # all-or-nothing auto-approve checkbox, otherwise ask the user.
        decision = "ask"
        if self.approval_mode:
            decision = decide_kilo_permission(
                self.approval_mode,
                request.tool_call,
                auto_approve_tools=self.approval_auto_tools,
                deny_patterns=self.approval_deny_patterns,
            )
        elif self.auto_approve:
            blocked_text = kilo_command_text(request.tool_call) or request.title
            decision = "deny" if is_blocked(blocked_text, self.approval_deny_patterns) else "allow"

        if decision == "ask":
            self.permission_requested.emit(request)
            return

        preferred = ("allow_once", "allow_always") if decision == "allow" else ("reject_once", "reject_always")
        option = next(
            (item for kind in preferred if (item := next((o for o in request.options if o.kind == kind), None))),
            None,
        )
        selected = option.option_id if option is not None else None
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        if option is None:
            # No suitable option offered: fall back to asking the user.
            self.permission_requested.emit(request)
            return
        self.client.resolve_permission(request.request_id, selected)
        verb = "Auto-approved" if decision == "allow" else "Auto-denied"
        self.status.emit(f"{verb} ({decision}): {request.title}")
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
            client.on_event = self.event_sink or self._forward_event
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
                    mcp_servers=self.mcp_servers,
                )
                active_session_id = self.session_id
            else:
                session = client.create_session(self.cwd, mcp_servers=self.mcp_servers)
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
            if self.deferred is not None:
                # Enhancement overlapped with the session setup above; swap the
                # raw prompt tail for the rewrite before dispatching (bounded
                # wait, falls back to the raw prompt on timeout/failure).
                self.prompt = self.deferred.apply_to(self.prompt, self.raw_prompt)
            self.prompt_started.emit()
            result = client.send_prompt(active_session_id, self.prompt)
            self.finished_ok.emit(result.exit_code, result.session_id, result.stop_reason)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if self.client is not None:
                # on_event stays owned by the panel: control calls such as
                # session replay must stream their events through the same sink.
                self.client.on_permission = None
            self.finished.emit()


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
    ("/kilo", "Kilo CLI is the active agent backend"),
    ("/code", "Switch to Code mode (workspace edits + verification)"),
    ("/plan", "Switch to Plan mode (numbered file-level blueprint)"),
    ("/ask", "Switch to Ask mode (read-only Q&A and explanations)"),
    ("/debug", "Switch to Debug mode (root-cause trace and minimal fix)"),
    ("/review", "Set Code Review role and audit uncommitted Git changes"),
    ("/diff", "Attach uncommitted Git diff to prompt context"),
    ("/context", "Open workspace context inspector"),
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

# Prepended to user prompts when Autonomous run is enabled: mirrors the
# inspect -> implement -> verify loop the auto-verify gate already drives.
_AUTONOMOUS_PREAMBLE = (
    "[Autonomous run — work this task end-to-end without pausing for confirmation]\n"
    "1. Orient first: check `git status`, the project config (e.g. pyproject.toml), "
    "and the relevant source/test layout before editing.\n"
    "2. Read each target file fully before changing it; group related edits.\n"
    "3. After editing, run the targeted tests for the files you touched "
    "(pytest -q on the mapped test files), fix any failures, and re-run until green.\n"
    "4. If blocked after repeated attempts, summarize the root cause, files changed, "
    "and final test results instead of asking questions.\n\n"
)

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
# Kilo custom-agent locations scanned for @-mentions (relative to workspace
# root, plus the global config dir appended at scan time).
_MENTION_AGENT_DIRS = (".kilo/agents", ".kilo/agent", ".kilocode/agents", ".kilocode/agent")
_MENTION_MAX_AGENTS = 24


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
        self._agent_provider: Callable[[], list[tuple[str, str]]] | None = None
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

    def set_agent_provider(self, provider: Callable[[], list[tuple[str, str]]] | None) -> None:
        """Provider of (agent_name, description) pairs for @-mentions."""
        self._agent_provider = provider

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
        if self._agent_provider is not None:
            try:
                agents = self._agent_provider()
            except Exception:
                agents = []
            for name, desc in agents:
                if query in name.lower() or query in desc.lower():
                    suffix = f" — {desc}" if desc else ""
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
        self.editor.setMinimumHeight(height)
        self.editor.setMaximumHeight(280)

    def _copy_code(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self._code_text)
        self.copy_btn.setText("Copied")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))


_PLAN_STEP_ICONS = {
    "completed": ("check", "#3fb950"),
    "done": ("check", "#3fb950"),
    "in_progress": ("activity", "#4daafc"),
    "running": ("activity", "#4daafc"),
}


def _plan_step_icon(status: str):
    name, color = _PLAN_STEP_ICONS.get(status, ("circle", "#8b8e96"))
    return ui_icon(name, color, size=13)


class _ToolCard(QFrame):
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
        super().__init__(parent)
        self.setObjectName("kali-tool-card-3d")
        self.setProperty("state", state)
        self._expanded = False
        self._title = title
        self._detail = detail

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.badge = QLabel("")
        self.badge.setObjectName("kali-chip-3d")
        header.addWidget(self.badge)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("kali-text-strong")
        self.title_label.setWordWrap(True)
        header.addWidget(self.title_label, 1)

        self.preview_label = QLabel("")
        self.preview_label.setObjectName("kali-text-muted")
        header.addWidget(self.preview_label)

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
        self.setProperty("state", state)
        icon_name, icon_color = {
            "done": ("check", "#3fb950"),
            "fail": ("alert", "#f85149"),
            "running": ("activity", "#4daafc"),
            "wait": ("info", "#8b8e96"),
        }.get(state, ("info", "#8b8e96"))
        icon = ui_icon(icon_name, icon_color, size=12)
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
        self.toggle_btn.setVisible(bool((self._detail or "").strip()))
        style = self.style()
        style.unpolish(self)
        style.polish(self)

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
        icon = ui_icon("chevron_down" if expanded else "chevron_right", "#8b8e96", size=12)
        if not icon.isNull():
            self.toggle_btn.setIcon(icon)
            self.toggle_btn.setIconSize(QSize(12, 12))

    def _toggle(self) -> None:
        self._expanded = not self._expanded
        self.detail_view.setVisible(self._expanded)
        self._set_toggle_icon(self._expanded)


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


class _BackgroundAgentCard(QFrame):
    """Live card for a parallel ``kilo run`` background agent."""

    cancel_requested = Signal()
    open_requested = Signal(str)

    def __init__(
        self,
        title: str,
        worktree: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("kali-tool-card-3d")
        self._worktree = worktree

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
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
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Done" if ok else "Ended")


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
                done_count += 1
            row = QWidget()
            row.setProperty("state", status)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            icon_label = QLabel("")
            icon_label.setFixedSize(16, 16)
            step_icon = _plan_step_icon(status)
            if not step_icon.isNull():
                icon_label.setPixmap(step_icon.pixmap(13, 13))
            row_layout.addWidget(icon_label, 0, Qt.AlignmentFlag.AlignTop)
            text_label = QLabel(content)
            text_label.setObjectName("planStepRow")
            text_label.setProperty("state", status)
            text_label.setWordWrap(True)
            row_layout.addWidget(text_label, 1)
            self.steps_layout.addWidget(row)
        total = self.steps_layout.count()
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


class _SubagentFanOutCard(QFrame):
    """Collapsible card showing parallel subagent invocations (fan-out).

    Qoder-style: when Kilo forks multiple subagents, show them as a group
    with individual status indicators and inline results.
    """

    subagent_selected = Signal(str)  # subagent_id

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-fanout-card-3d")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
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
        icon = ui_icon("chevron_down" if expanded else "chevron_right", "#8b8e96", size=12)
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
        details_icon = ui_icon("more", "#8b8e96", size=16)
        if not details_icon.isNull():
            details_btn.setIcon(details_icon)
            details_btn.setIconSize(QSize(16, 16))
        details_btn.setToolTip("View subagent details")
        details_btn.clicked.connect(lambda: self.subagent_selected.emit(subagent_id))
        row_layout.addWidget(details_btn)

        return row

    _SUBAGENT_STATUS_ICONS = {
        "running": ("activity", "#d29922"),
        "completed": ("check", "#3fb950"),
        "failed": ("close", "#f85149"),
    }

    def _set_status_icon(self, label: QLabel, status: str) -> None:
        icon_name, color = self._SUBAGENT_STATUS_ICONS.get(status, ("activity", "#8b8e96"))
        icon = ui_icon(icon_name, color, size=14)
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


class _VerificationGateCard(QFrame):
    """Qoder-style verification gate: shows auto-verify result with one-click re-run.

    Displays pass/fail status, failure summary, and a 'Re-run' button.
    """

    re_run_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("kali-verification-gate-3d")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        self.status_badge = QLabel("")
        self.status_badge.setObjectName("kali-chip-3d")
        self.status_badge.setProperty("state", "pending")
        self.status_badge.setFixedSize(18, 18)
        self._set_badge_icon("info", "#8b8e96")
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

    def _set_badge_icon(self, name: str, color: str) -> None:
        icon = ui_icon(name, color, size=14)
        if not icon.isNull():
            self.status_badge.setPixmap(icon.pixmap(14, 14))

    def set_result(self, passed: bool, exit_code: int, output: str, command: str) -> None:
        self.setVisible(True)
        if passed:
            self._set_badge_icon("check", "#3fb950")
            self.status_badge.setProperty("state", "success")
            self.title.setText("Verification Passed")
            self.detail.setText(f"{command} exited {exit_code}")
            self.rerun_btn.setVisible(False)
        else:
            self._set_badge_icon("alert", "#f85149")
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
        from aura.ui.qt import QHBoxLayout, QLabel, QScrollArea, Qt, QWidget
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
        from aura.ui.qt import QMenu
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
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(10)

        is_user = kind == "user"
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)

        if not is_user:
            glyph = self._AVATAR_GLYPHS.get(kind, "?")
            avatar = QLabel("")
            avatar.setObjectName("msgAvatar")
            avatar.setProperty("kind", kind)
            avatar.setFixedSize(24, 24)
            avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            avatar_icon = {"tool": "settings", "error": "alert"}.get(kind)
            icon = ui_icon(avatar_icon, "#a3adbd", size=14) if avatar_icon else None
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

    def set_text(self, text: str, *, final: bool = False) -> None:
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


class ChatPanel(QWidget):
    # Emitted after a run completes so the shell can refresh token/cost totals.
    run_finished = Signal()
    # Emitted when the chat footer's Git pill is clicked so the shell can
    # open the Git panel for the active workspace.
    open_git_requested = Signal()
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
    # ACP events from the Kilo client, whichever call produced them.
    acp_event = Signal(object)
    # Focus mode: chat asked the shell to hide its chrome (rail, status bar).
    fullscreen_toggled = Signal(bool)
    # Left-rail view changed: "files" | "search" | "git" | "plan".
    sidebar_view_changed = Signal(str)
    # Ask the shell to open a path as the active workspace (worktree sessions).
    open_workspace_requested = Signal(str)
    # Result of the off-thread Ollama /api/tags probe: (model, names | Exception).
    _ollama_probe_done = Signal(str, object)

    def __init__(
        self,
        state: AppState,
        parent: QWidget | None = None,
        explorer_panel: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._explorer_panel = explorer_panel
        self._kilo_control_worker: _KiloControlWorker | None = None
        self._tokens = DEFAULT_TOKENS
        self._task_started: float | None = None
        self._pending_kilo_permission: PermissionRequest | None = None
        self._cancel_requested = False
        self._kilo = KiloCLI()
        self._kilo_discovery_worker: KiloDiscoveryWorker | None = None
        self._kilo_discovery_status: KiloStatus | None = None
        self._kilo_ollama_model_names: set[str] = set()
        self._kilo_ollama_probe_pending = False
        self._kilo_ollama_probe_payload: tuple | None = None
        self._fullscreen = False
        self._pre_fullscreen_sidebar_visible = True
        self._kilo_pending_prompt = ""
        self._kilo_worker: KiloWorker | None = None
        self._kilo_queue: list[dict] = []
        self._kilo_acp_client: KiloACPClient | None = None
        self._kilo_session_id = ""
        self._ide_session_id = ""
        self._ide_session_root = ""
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
        self._mention_files_root: Path | None = None
        self._mention_scan_pending = False
        self._mention_agents_cache: list[tuple[str, str]] | None = None
        self._mention_agents_ts = 0.0
        self._mention_agents_root: Path | None = None
        self._active_thought: _ThoughtCard | None = None
        self._kilo_task_id = ""
        # Parallel background agents: run_id -> state dict (worker, card, cwd,
        # verify retries). Entries persist across self-heal follow-up runs.
        self._bg_agents: dict[str, dict] = {}
        self._change_tracker = AgentChangeTracker(self.state.storage)
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._verify_turns_without_change = 0
        self._verify_max_turns_without_change = 5
        self._role_models: dict[str, str] = {}
        self._active_role: str = ""
        self._build_ui()
        self.state.events.workspace_opened.connect(
            lambda _root: QTimer.singleShot(0, self._refresh_git_strip)
        )
        self.run_finished.connect(self._refresh_git_strip)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)
        self._stream_batcher = StreamBatcher()
        self._thought_batcher = StreamBatcher()
        self._stream_timer = QTimer(self)
        self._stream_timer.setInterval(FLUSH_INTERVAL_MS)
        self._stream_timer.timeout.connect(self._flush_stream_buffer)
        self._symbol_index = None
        self._symbols_indexed_at = 0.0
        self._symbol_index_worker: _SymbolIndexWorker | None = None
        self._embedding_cache = None
        self._embeddings_indexed_at = 0.0
        self._embedding_worker: _EmbeddingIndexWorker | None = None
        self._lsp_diagnostics_provider = None
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_kilo_client)
        self._populate_role_models()

    # -- construction --------------------------------------------------
    def _build_ui(self) -> None:
        self._ui_icon_buttons: list[tuple[QWidget, str, int]] = []
        # The sessions section lives inside the chat (agent) panel as its
        # left rail, so the whole agent experience stays in one widget.
        from aura.ui.widgets.sessions_sidebar import SessionsSidebar

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Left rail (Kilo sidebar): stacked content views only. View
        # switching lives in the shell's nav rail (single VS Code-style
        # activity bar) which drives select_sidebar_view().
        from aura.ui.qt import QStackedWidget

        self.sidebar_stack = QWidget()
        self.sidebar_stack.setObjectName("kiloSidebar")
        sidebar_layout = QVBoxLayout(self.sidebar_stack)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        self._sidebar_view = "files"
        self._pre_plan_view = "files"
        self._explorer_page = None
        if self._explorer_panel is not None:
            self._explorer_panel.setMinimumWidth(240)
            # The shell's activity bar owns view switching; hide the inner
            # tab row inside the explorer panel itself.
            set_inner_tabs = getattr(self._explorer_panel, "set_view_tabs_visible", None)
            if callable(set_inner_tabs):
                set_inner_tabs(False)
            self._explorer_page = self._explorer_panel

        # -- stacked views ---------------------------------------------------
        self.sidebar_pages = QStackedWidget()
        self.sidebar_pages.setObjectName("kiloSidebarPages")
        sidebar_layout.addWidget(self.sidebar_pages, 1)

        # Sessions list has no activity icon (session browsing lives in the
        # History workspace) but stays a stacked page so select_sidebar_view
        # can still reach it programmatically.
        self.sessions_sidebar = SessionsSidebar()
        self.sessions_sidebar.setMinimumWidth(240)
        self.sidebar_pages.addWidget(self.sessions_sidebar)  # chats (no icon)

        if self._explorer_page is not None:
            self.sidebar_pages.addWidget(self._explorer_page)  # files/search/git

        self.plan_sidebar = self._build_plan_sidebar()
        self.plan_sidebar.setMinimumWidth(240)
        self.sidebar_pages.addWidget(self.plan_sidebar)  # plan

        self._select_sidebar_view("files" if self._explorer_page is not None else "plan")

        outer.addWidget(self.sidebar_stack)
        self.acp_event.connect(self._on_kilo_event)
        self._ollama_probe_done.connect(self._on_ollama_probe_done)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        outer.addWidget(body, 1)

        # ── Chat header: sidebar toggle + title left, route/status right ──
        # Qoder-style slim header bar; selectors live in the pill row
        # under the composer.
        top_bar = QFrame()
        top_bar.setObjectName("chatHeaderBar")
        top_bar.setFixedHeight(36)
        strip_lay = QHBoxLayout(top_bar)
        strip_lay.setContentsMargins(8, 0, 12, 0)
        strip_lay.setSpacing(6)

        self.sidebar_toggle = QToolButton()
        self.sidebar_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.sidebar_toggle, "menu")
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle.setToolTip("Toggle sidebar")
        self.sidebar_toggle.toggled.connect(self._toggle_sessions_sidebar)
        self.sidebar_toggle.setChecked(True)
        strip_lay.addWidget(self.sidebar_toggle)

        # Plan sidebar toggle
        self.plan_toggle = QToolButton()
        self.plan_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.plan_toggle, "plan")
        self.plan_toggle.setCheckable(True)
        self.plan_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plan_toggle.setToolTip("Toggle plan sidebar")
        self.plan_toggle.toggled.connect(self._toggle_plan_sidebar)
        strip_lay.addWidget(self.plan_toggle)

        self.header_title = QLabel("New chat")
        self.header_title.setObjectName("chatHeaderTitle")
        self.header_title.setToolTip("Current conversation")
        strip_lay.addWidget(self.header_title)

        strip_lay.addStretch(1)

        self.strip_label = QLabel("")
        self.strip_label.setObjectName("kali-strip-label")
        strip_lay.addWidget(self.strip_label)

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

        self.expand_btn = QToolButton()
        self.expand_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.expand_btn, "expand")
        self.expand_btn.setCheckable(True)
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.setToolTip("Focus mode — hide sidebar, rail and status bar")
        self.expand_btn.toggled.connect(self._set_fullscreen)
        strip_lay.addWidget(self.expand_btn)

        # ── Selector row: lives under the composer (Kilo-style pills in a
        # later pass). Built now, added to the layout after the composer.
        selector_row = QFrame()
        selector_row.setObjectName("kali-selector-row")
        tbl = QHBoxLayout(selector_row)
        tbl.setContentsMargins(14, 2, 14, 4)
        tbl.setSpacing(8)

        # Agent + model selector as a single popup menu button
        self.agent_btn = QToolButton()
        self.agent_btn.setObjectName("kali-pill-btn")
        self.agent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._apply_ui_icon(self.agent_btn, "activity")
        self.agent_btn.setText("Hybrid Auto  ▾")
        self.agent_btn.setToolTip("Agent, model, and Kilo session options")
        self._agent_menu = QMenu(self.agent_btn)

        # Auto-approve toggle
        self._action_auto_approve = self._agent_menu.addAction("Auto-approve permissions")
        self._action_auto_approve.setCheckable(True)
        self._action_auto_approve.setToolTip(
            "Automatically approve Kilo ACP permission requests. "
            "Kilo runs tools with its own OS permissions; KALI rules do not govern them."
        )
        self._action_autonomous = self._agent_menu.addAction("Autonomous run")
        self._action_autonomous.setCheckable(True)
        self._action_autonomous.setToolTip(
            "Wrap prompts with an orient/implement/verify loop and force the "
            "auto-verify gate on. Pair with Auto-approve for fully hands-free runs."
        )
        self._action_worktree_session = self._agent_menu.addAction(
            "New worktree agent session…"
        )
        self._action_worktree_session.setToolTip(
            "Create an isolated git worktree under .worktrees/ and open it as "
            "the workspace, so a second agent run gets its own checkout."
        )
        self._action_worktree_session.triggered.connect(self._new_worktree_agent_session)
        self._action_bg_agent = self._agent_menu.addAction("Run prompt in background agent")
        self._action_bg_agent.setToolTip(
            "Run the composer text as an independent `kilo run` process in "
            "parallel with the main chat agent. Shows a live card you can stop."
        )
        self._action_bg_agent.triggered.connect(self._run_prompt_in_background)
        self._action_bg_worktree = self._agent_menu.addAction(
            "Run prompt in background worktree"
        )
        self._action_bg_worktree.setToolTip(
            "Run the composer text as a parallel background agent inside a "
            "new isolated git worktree branch — no file conflicts with the "
            "main checkout or other agents."
        )
        self._action_bg_worktree.triggered.connect(
            lambda _checked=False: self._run_prompt_in_background(isolated=True)
        )
        self._action_bg_stop_all = self._agent_menu.addAction(
            "Stop all background agents"
        )
        self._action_bg_stop_all.setToolTip(
            "Cancel every running background agent and its verify step."
        )
        self._action_bg_stop_all.triggered.connect(self._stop_all_bg_agents)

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

        # Per-role model routing: select which configured role model Kilo uses.
        self.role_combo = QComboBox()
        self.role_combo.setObjectName("kali-pill-combo")
        self.role_combo.setToolTip("Model role for this conversation")
        self.role_combo.setMinimumWidth(110)
        self.role_combo.setMaximumWidth(170)
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        tbl.addWidget(self.role_combo)
        self._role_models: dict[str, str] = {}  # role label -> model id
        self._active_role: str = ""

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

        # Role and mode selectors belonged to the removed in-house agent runtime.
        # Kilo owns both: its modes arrive with the ACP session and populate
        # kilo_mode_combo above.
        self._mode_label = "Code"

        # Permission mode selector (web parity: execution mode in chat header)
        self.permission_combo = QComboBox()
        self.permission_combo.setObjectName("kali-pill-combo")
        for mode_key, mode_label in MODE_LABELS.items():
            self.permission_combo.addItem(mode_label, mode_key)
        self.permission_combo.setToolTip(
            "Execution approval mode for agent tool calls (same setting as the app header)"
        )
        # The approval chip in the composer toolbar is the visible control;
        # this combo stays as its hidden backing store / test surface.
        self.permission_combo.setVisible(False)
        self.permission_combo.currentIndexChanged.connect(self._on_permission_mode_changed)
        tbl.addWidget(self.permission_combo)

        # Workspace footer — local project and Git state shown below the
        # composer, matching the chat shell's status strip.
        self.workspace_footer = QFrame()
        self.workspace_footer.setObjectName("chatWorkspaceFooter")
        self.workspace_footer.setMinimumHeight(26)
        footer_lay = QHBoxLayout(self.workspace_footer)
        footer_lay.setContentsMargins(4, 2, 4, 2)
        footer_lay.setSpacing(2)

        self.project_pill = QToolButton()
        self.project_pill.setObjectName("chatFooterPill")
        self._apply_ui_icon(self.project_pill, "folder")
        self.project_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_pill.setToolTip("Open the local project folder")
        self.project_pill.clicked.connect(self._open_project_folder)
        footer_lay.addWidget(self.project_pill)

        footer_lay.addStretch(1)

        self.git_pill = QToolButton()
        self.git_pill.setObjectName("chatFooterPill")
        self._apply_ui_icon(self.git_pill, "git_branch")
        self.git_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.git_pill.setToolTip("Git branch and working-tree changes")
        self.git_pill.clicked.connect(lambda: self.open_git_requested.emit())
        footer_lay.addWidget(self.git_pill)

        self._git_refresh_timer = QTimer(self)
        self._git_refresh_timer.setInterval(10000)
        self._git_refresh_timer.timeout.connect(self._refresh_git_strip)
        self._git_refresh_timer.start()
        self._refresh_git_strip()

        # Right side of the pill row: workspace graph, export, params.
        tbl.addStretch(1)

        self.spatial_btn = QToolButton()
        self.spatial_btn.setObjectName("kali-pill-btn")
        self._apply_ui_icon(self.spatial_btn, "activity")
        self.spatial_btn.setToolTip("Open the 3D workspace architecture map")
        self.spatial_btn.clicked.connect(self.spatial_map_requested.emit)
        tbl.addWidget(self.spatial_btn)

        self.export_btn = QToolButton()
        self.export_btn.setObjectName("kali-pill-btn")
        self._apply_ui_icon(self.export_btn, "download")
        self.export_btn.setToolTip("Export this conversation as Markdown")
        self.export_btn.clicked.connect(self.export_markdown)
        tbl.addWidget(self.export_btn)

        # Runtime parameters toggle button
        self.params_btn = QToolButton()
        self.params_btn.setObjectName("kali-pill-btn")
        self._apply_ui_icon(self.params_btn, "settings")
        self.params_btn.setText("Params")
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

        self.kilo_autonomous = QCheckBox()
        self.kilo_autonomous.setVisible(False)
        self._action_autonomous.toggled.connect(self.kilo_autonomous.setChecked)
        self.kilo_autonomous.toggled.connect(self._action_autonomous.setChecked)

        # Restore persisted toggle defaults, then keep config in sync.
        try:
            ai_cfg = self.state.config_service.config.ai
            self.kilo_auto_approve.setChecked(bool(getattr(ai_cfg, "auto_approve_default", False)))
            self.kilo_autonomous.setChecked(bool(getattr(ai_cfg, "autonomous_default", False)))
        except Exception:
            pass
        self.kilo_auto_approve.toggled.connect(
            lambda c: self._persist_composer_toggle("auto_approve_default", c)
        )
        self.kilo_autonomous.toggled.connect(
            lambda c: self._persist_composer_toggle("autonomous_default", c)
        )

        self.refresh_runtime_state()
        self.kilo_model.currentTextChanged.connect(lambda *_: self._update_strip())
        self.runtime_model_combo.currentTextChanged.connect(lambda *_: self._update_strip())
        self._enter_kilo_mode()

        # ── Task card + Live Plan card ────────────────────────────────
        # Result cards span the full chat width so diffs, traces and
        # plans use the whole canvas.
        self.task_card = self._build_task_card()
        self.task_card.setVisible(False)
        layout.addWidget(self.task_card)

        self.plan_card = _PlanCard()
        self.plan_card.setVisible(False)
        self.plan_card.execute_requested.connect(self._execute_active_plan)
        layout.addWidget(self.plan_card)

        # ── Message feed ──────────────────────────────────────────────
        # Full-width: the feed spans the entire chat canvas.
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setMinimumHeight(220)
        self.chat_scroll.setObjectName("kali-well-3d")
        self.chat_body = QWidget()
        self.chat_body.setObjectName("kali-chat-canvas")
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(16, 14, 16, 14)
        self.chat_layout.setSpacing(10)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)
        layout.addWidget(self.chat_scroll, 1)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setVisible(False)
        self._active_assistant: _MessageBubble | None = None
        self._active_trace: _ExecutionTrace | None = None
        self._active_fanout: _SubagentFanOutCard | None = None
        self._verification_gate: _VerificationGateCard | None = None
        self._checkpoint_bar: _CheckpointChipBar | None = None
        self._streaming_label: QLabel | None = None

        self._insert_empty_card()

        # ── Approval card (supports both KALI Runtime and Kilo ACP) ──
        self.approval_card = self._build_approval_card()
        self.approval_card.setVisible(False)
        layout.addWidget(self.approval_card)

        # ── Subagent Fan-Out Card ──────────────────────────────────────
        self._active_fanout = _SubagentFanOutCard(parent=self.chat_body)
        self._active_fanout.setVisible(False)
        self._active_fanout.subagent_selected.connect(self._on_fanout_subagent_selected)
        layout.addWidget(self._active_fanout)

        # ── Verification Gate Card ─────────────────────────────────────
        self._verification_gate = _VerificationGateCard(parent=self.chat_body)
        self._verification_gate.setVisible(False)
        self._verification_gate.re_run_requested.connect(self._on_verification_rerun)
        layout.addWidget(self._verification_gate)

        # ── Checkpoint Chip Bar ────────────────────────────────────────
        self._checkpoint_bar = _CheckpointChipBar(parent=self.chat_body)
        self._checkpoint_bar.setVisible(False)
        self._checkpoint_bar.checkpoint_selected.connect(self._on_checkpoint_diff)
        self._checkpoint_bar.checkpoint_restore.connect(self._on_checkpoint_restore)
        layout.addWidget(self._checkpoint_bar)

        # ── Composer ─────────────────────────────────────────────────
        # Follow-up suggestion chips (web parity: kali-followups footer).
        self.followup_bar = QWidget()
        followup_layout = QHBoxLayout(self.followup_bar)
        followup_layout.setContentsMargins(12, 4, 12, 0)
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
        self.followup_bar.setMaximumWidth(920)
        layout.addWidget(self.followup_bar, 0, Qt.AlignmentFlag.AlignHCenter)

        composer_wrapper = QWidget()
        composer_wrapper.setObjectName("chatComposerWrapper")
        composer_wrapper.setMaximumWidth(920)
        wrapper_layout = QVBoxLayout(composer_wrapper)
        wrapper_layout.setContentsMargins(12, 4, 12, 10)
        wrapper_layout.setSpacing(0)

        composer = QFrame()
        composer.setObjectName("chatComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(10, 8, 10, 8)
        composer_layout.setSpacing(6)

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
        self.input.setMaximumHeight(144)
        self.input.setMinimumHeight(48)
        self.input.submit_requested.connect(self.send_message)
        self.input.attach_slash_commands(SLASH_COMMANDS, self._handle_slash_command)
        self.input.set_file_provider(self._mention_file_candidates)
        self.input.set_agent_provider(self._mention_agent_candidates)
        self.input.quick_context_requested.connect(self.context_requested.emit)
        self.input.mention_file_requested.connect(self._attach_mentioned_file)
        self.input.files_dropped.connect(self._attach_dropped_files)
        composer_layout.addWidget(self.input)

        # Primary composer row: attach, agent/model, approval mode, budget,
        # more options, stop, and send. Secondary controls live in details.
        primary_row = QHBoxLayout()
        primary_row.setContentsMargins(0, 0, 0, 0)
        primary_row.setSpacing(6)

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
        primary_row.addWidget(self.context_btn)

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
        primary_row.addWidget(self.approval_chip)

        primary_row.addWidget(self.agent_btn)

        self.budget_chip = QLabel("")
        self.budget_chip.setObjectName("kali-chip-3d")
        self.budget_chip.setToolTip("Context window budget for the next prompt")
        primary_row.addWidget(self.budget_chip)
        self.input.textChanged.connect(self._update_budget_chip)
        self.ctx_combo.currentIndexChanged.connect(self._update_budget_chip)
        self.run_finished.connect(self._update_budget_chip)
        self._update_budget_chip()

        primary_row.addStretch(1)

        self.details_btn = QToolButton()
        self.details_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.details_btn, "settings")
        self.details_btn.setCheckable(True)
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.setToolTip("More composer options")
        self.details_btn.toggled.connect(self._toggle_composer_details)
        primary_row.addWidget(self.details_btn)

        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setProperty("secondary", True)
        self.cancel_btn.setObjectName("kali-btn-stop")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setVisible(False)
        primary_row.addWidget(self.cancel_btn)

        self.send_btn = QPushButton()
        self.send_btn.setObjectName("kali-btn-send")
        self._apply_ui_icon(self.send_btn, "send", size=18)
        self.send_btn.setFixedSize(32, 32)
        self.send_btn.setToolTip("Send (Enter)")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        primary_row.addWidget(self.send_btn)

        composer_layout.addLayout(primary_row)

        # Secondary composer controls: model/route/role/params/export and
        # conversation actions. Kept behind the details button so the
        # default composer stays calm.
        self.details_panel = QWidget()
        self.details_panel.setObjectName("chatDetailsPanel")
        self.details_panel.setMaximumWidth(920)
        details_layout = QVBoxLayout(self.details_panel)
        details_layout.setContentsMargins(12, 6, 12, 8)
        details_layout.setSpacing(6)

        details_title = QLabel("Composer settings")
        details_title.setObjectName("kali-text-muted")
        details_layout.addWidget(details_title)
        details_layout.addWidget(selector_row)
        details_layout.addWidget(self._params_bar)

        self.clear_btn = QPushButton("New chat")
        self.clear_btn.setProperty("secondary", True)
        self.clear_btn.setObjectName("kali-btn-secondary-3d")
        self.clear_btn.clicked.connect(self.clear_chat)

        self.background_btn = QPushButton("Background")
        self.background_btn.setProperty("secondary", True)
        self.background_btn.setObjectName("kali-btn-secondary-3d")
        self.background_btn.setCheckable(True)
        self.background_btn.setToolTip(
            "Queue the next message as a parallel background agent task "
            "instead of the main conversation"
        )

        details_actions = QVBoxLayout()
        details_actions.setSpacing(6)
        conv_title = QLabel("Conversation")
        conv_title.setObjectName("kali-text-muted")
        details_actions.addWidget(conv_title)
        conv_row = QHBoxLayout()
        conv_row.setSpacing(6)
        conv_row.addWidget(self.clear_btn)
        conv_row.addWidget(self.background_btn)
        conv_row.addStretch(1)
        details_actions.addLayout(conv_row)
        details_layout.addLayout(details_actions)

        self.details_panel.setVisible(False)
        self._toggle_composer_details(False)

        wrapper_layout.addWidget(composer)
        wrapper_layout.addWidget(self.details_panel)
        wrapper_layout.addWidget(self.workspace_footer)

        layout.addWidget(composer_wrapper, 0, Qt.AlignmentFlag.AlignHCenter)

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

    def _toggle_composer_details(self, checked: bool) -> None:
        """Show/hide secondary composer controls and update the trigger."""
        if not hasattr(self, "details_panel"):
            return
        self.details_panel.setVisible(checked)
        self._apply_ui_icon(self.details_btn, "check" if checked else "settings")

    def set_permission_mode(self, mode: str) -> None:
        """Sync the chat permission selector without re-emitting the signal."""
        idx = self.permission_combo.findData(mode)
        if idx >= 0 and idx != self.permission_combo.currentIndex():
            self.permission_combo.blockSignals(True)
            self.permission_combo.setCurrentIndex(idx)
            self.permission_combo.blockSignals(False)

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

        hero = QLabel("What can I help you build?")
        hero.setObjectName("kali-text-hero")
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hero)

        self.empty_state = QLabel(
            "Describe a task and Kilo will plan, edit, and verify it in your workspace.\n"
            "Attach files with @ Context or pick a quick start below."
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
            ("Explain active file", "explain_file", "file", starters_row1),
            ("Review Git diff", "review_diff", "git_branch", starters_row1),
            ("Find bugs & run tests", "run_tests", "check", starters_row2),
            ("Refactor & document", "refactor_docs", "activity", starters_row2),
        ]
        for label, kind, icon_name, target_row in starter_specs:
            btn = QPushButton(label)
            btn.setObjectName("kali-btn-secondary-3d")
            self._apply_ui_icon(btn, icon_name)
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
        """Workspace-relative file paths for the @-mention popup (cached).

        The directory walk runs on a background thread; callers always get
        the last completed scan (or an empty list on first use) so the GUI
        thread never blocks on large workspaces.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_files_root != root:
            self._mention_files_root = root
            self._mention_files_cache = None
            self._mention_files_ts = 0.0
        now = time.monotonic()
        if self._mention_files_cache is not None and now - self._mention_files_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_files_cache
        if not self._mention_scan_pending:
            self._mention_scan_pending = True
            threading.Thread(
                target=self._scan_mention_files,
                args=(root,),
                daemon=True,
                name="mention-file-scan",
            ).start()
        return self._mention_files_cache or []

    def _scan_mention_files(self, root: Path) -> None:
        try:
            files: list[str] = []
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
            # Atomic attribute swaps; the GUI thread only reads these.
            self._mention_files_cache = files
            self._mention_files_ts = time.monotonic()
        finally:
            self._mention_scan_pending = False

    def _mention_agent_candidates(self) -> list[tuple[str, str]]:
        """Kilo subagent (name, description) pairs for the @-mention popup.

        Scans ``.kilo``/``.kilocode`` agent dirs under the workspace root plus
        the global Kilo config dir. Agent dirs are tiny, so this scans
        synchronously with the same short TTL cache as file mentions.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_agents_root != root:
            self._mention_agents_root = root
            self._mention_agents_cache = None
            self._mention_agents_ts = 0.0
        now = time.monotonic()
        if self._mention_agents_cache is not None and now - self._mention_agents_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_agents_cache
        agents = self._scan_mention_agents(root)
        self._mention_agents_cache = agents
        self._mention_agents_ts = now
        return agents

    def _scan_mention_agents(self, root: Path) -> list[tuple[str, str]]:
        agents: list[tuple[str, str]] = []
        seen: set[str] = set()
        dirs = [root / rel for rel in _MENTION_AGENT_DIRS]
        dirs.append(Path.home() / ".config" / "kilo" / "agents")
        for agent_dir in dirs:
            if not agent_dir.is_dir():
                continue
            try:
                paths = sorted(agent_dir.rglob("*.md"))
            except OSError:
                continue
            for md in paths:
                try:
                    name = md.relative_to(agent_dir).with_suffix("").as_posix()
                except (OSError, ValueError):
                    name = md.stem
                if not name or name in seen:
                    continue
                seen.add(name)
                agents.append((name, _agent_file_description(md)))
                if len(agents) >= _MENTION_MAX_AGENTS:
                    return agents
        return agents

    def _attach_mentioned_file(self, rel_path: str) -> None:
        """Attach the content of an @-mentioned workspace file to the prompt."""
        root = self.state.workspace.root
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
                line
                for line in self.transcript.toPlainText().splitlines()
                if line.strip()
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

    def _build_task_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        dot = QLabel("")
        dot.setObjectName("kali-chip-3d")
        dot.setFixedSize(16, 16)
        dot_icon = ui_icon("activity", "#d29922", size=12)
        if not dot_icon.isNull():
            dot.setPixmap(dot_icon.pixmap(12, 12))
        top.addWidget(dot)
        self.task_title = QLabel()
        self.task_title.setObjectName("kali-text-strong")
        self.task_title.setWordWrap(True)
        top.addWidget(self.task_title, 1)
        self.task_state = QLabel("Running")
        self.task_state.setObjectName("kali-chip-3d")
        self.task_state.setProperty("state", "busy")
        top.addWidget(self.task_state)
        self.task_queue_label = QLabel()
        self.task_queue_label.setObjectName("kali-text-muted")
        self.task_queue_label.setVisible(False)
        top.addWidget(self.task_queue_label)
        layout.addLayout(top)
        self.task_meta = QLabel("0s")
        self.task_meta.setObjectName("kali-text-muted")
        layout.addWidget(self.task_meta)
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
        warn = QLabel("")
        warn.setObjectName("kali-chip-3d")
        warn.setProperty("state", "warn")
        warn.setFixedSize(18, 18)
        warn_icon = ui_icon("alert", "#d29922", size=14)
        if not warn_icon.isNull():
            warn.setPixmap(warn_icon.pixmap(14, 14))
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
    def _apply_ui_icon(self, btn: QWidget, name: str, size: int = 16) -> None:
        """Set a themed SVG icon on a header/composer button."""
        tokens = getattr(self, "_tokens", DEFAULT_TOKENS) or DEFAULT_TOKENS
        color = str(tokens.get("text_muted") or "#8b8e96")
        icon = ui_icon(name, color, size=size)
        if icon.isNull():
            return
        btn.setIcon(icon)
        btn.setIconSize(QSize(size, size))
        registry = self._ui_icon_buttons
        for i, (existing, _n, _s) in enumerate(registry):
            if existing is btn:
                registry[i] = (btn, name, size)
                return
        registry.append((btn, name, size))

    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        color = str(tokens.get("text_muted") or "#8b8e96")
        for btn, name, size in getattr(self, "_ui_icon_buttons", []):
            icon = ui_icon(name, color, size=size)
            if not icon.isNull():
                btn.setIcon(icon)
        self.approval_diff.apply_theme(tokens)
        for view in self.findChildren(DiffView):
            view.apply_theme(tokens)
        for bubble in self.findChildren(_MessageBubble):
            bubble._tokens = tokens
            if bubble.kind == "assistant" and bubble.raw_text:
                bubble.set_text(bubble.raw_text)

    # -- task lifecycle ------------------------------------------------
    @Slot(int)
    def _on_runtime_model_changed(self, index: int) -> None:
        if index < 0:
            return
        model_id = str(self.runtime_model_combo.itemData(index) or "").strip()
        if not model_id:
            return
        cfg = getattr(self.state.model_manager, "config", None)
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
        cfg = getattr(self.state.model_manager, "config", None)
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

    def _populate_role_models(self) -> None:
        """Populate the per-role model selector from config role_* settings."""
        if not hasattr(self, "role_combo"):
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is None:
            return
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        self._role_models = {}
        # Default: use the active model (no role override)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.role_combo.addItem("Default model", "")
        self._role_models["Default model"] = ""
        role_map = [
            ("Coding agent", "role_coding_agent"),
            ("Fast assistant", "role_fast_assistant"),
            ("Code review", "role_code_review"),
            ("Prompt enhancement", "role_prompt_enhancement"),
            ("Documentation", "role_documentation"),
        ]
        for label, attr in role_map:
            model = str(getattr(ai, attr, "") or "").strip()
            if not model:
                continue
            self.role_combo.addItem(label, model)
            self._role_models[label] = model
        if active:
            # If active model matches a role, preselect it
            for label, m in self._role_models.items():
                if m and m == active:
                    idx = self.role_combo.findData(m)
                    if idx >= 0:
                        self.role_combo.setCurrentIndex(idx)
                    self._active_role = label
                    break
        self.role_combo.blockSignals(False)
        self.role_combo.setVisible(self.role_combo.count() > 1)

    def _on_role_changed(self, index: int) -> None:
        """Switch the Kilo model to the selected role's model."""
        if index < 0:
            return
        model_id = str(self.role_combo.itemData(index) or "").strip()
        self._active_role = str(self.role_combo.itemText(index) or "").strip()
        if not model_id:
            # Reset to default: restore the previously selected Kilo model
            return
        # Update the Kilo model selector to match the role
        if hasattr(self, "kilo_model"):
            idx = self.kilo_model.findData(model_id)
            if idx >= 0:
                self.kilo_model.blockSignals(True)
                self.kilo_model.setCurrentIndex(idx)
                self.kilo_model.blockSignals(False)
            self._update_placeholder()

    def _refresh_git_strip(self) -> None:
        """Update the workspace footer with project name and Git state."""
        if not hasattr(self, "git_pill"):
            return
        root = self.state.workspace.root
        if root is None:
            self.project_pill.setText("Local project  —")
            self.project_pill.setToolTip("Open a workspace to see its folder.")
            self.git_pill.setText("Git  —")
            self.git_pill.setToolTip("Open a Git repository to see its branch.")
            return
        name = Path(root).name or str(root)
        self.project_pill.setText(f"Local project  {name}")
        self.project_pill.setToolTip(str(root))
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                self.git_pill.setText("Git  no repo")
                self.git_pill.setToolTip(f"{root}\nNot a Git repository")
                return
            status = git.status()
            branch = status.branch or "HEAD"
            if branch.lower().startswith("no commits yet"):
                branch = branch.rsplit(" on ", 1)[-1] or "HEAD"
            dirty = len(status.entries)
            text = f"Git  {branch}"
            if dirty:
                text += f" · {dirty}"
            self.git_pill.setText(text)
            self.git_pill.setToolTip(
                f"Branch: {branch}\nDirty files: {dirty}\nClick to open the Git panel"
            )
        except Exception:
            self.git_pill.setText("Git  unavailable")
            self.git_pill.setToolTip(f"Could not read Git status for {root}")

    def _open_project_folder(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))

    def _commit_agent_changes(self) -> None:
        """Stage and commit all agent change-tracker records."""
        root = self.state.workspace.root
        if root is None:
            self._set_status("No workspace open")
            return
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                self._set_status("Not a git repository")
                return
            # Stage all agent-tracked changes
            records = self._change_tracker.list_changes()
            if not records:
                self._set_status("No agent changes to commit")
                return
            paths = [str(root / r.file_path) for r in records if r.file_path]
            if paths:
                git.stage(paths)
            # Commit with a conventional message
            msg = f"chore: agent changes ({len(records)} file(s))"
            short_hash = git.commit(msg)
            self._set_status(f"Committed agent changes: {short_hash}")
            self._refresh_git_strip()
            self.refresh()
            self.changes_changed.emit()
        except Exception as exc:
            self._set_status(f"Commit failed: {exc}")

    def fork_local_session(self) -> None:
        if self.is_running():
            return
        client = self._kilo_acp_client
        if client is None or not self._kilo_session_id:
            self._set_status("Nothing to fork")
            return
        root = self.state.workspace.root
        cwd = str(root) if root else str(Path.cwd())
        try:
            forked = client.fork_session(self._kilo_session_id, cwd)
        except Exception as exc:
            self._set_status(f"Fork failed: {exc}")
            return
        new_id = str(forked.get("sessionId") or forked.get("id") or "")
        if not new_id:
            self._set_status("Nothing to fork")
            return
        self._kilo_session_id = new_id
        self._set_status(f"Forked session {new_id[:8]}")
        self.activity.emit("info", "Session forked", new_id[:8])

    def export_markdown(self) -> None:
        md = self.transcript.toPlainText().strip()
        if not md:
            self._set_status("Nothing to export")
            return
        root = self.state.workspace.root
        start = str(
            (root or Path.home()) / f"kali-session-{self._kilo_session_id[:8] or 'session'}.md"
        )
        path, _ = QFileDialog.getSaveFileName(self, "Export Conversation", start, "Markdown (*.md);;All Files (*)")
        if not path:
            return
        try:
            Path(path).write_text(md, encoding="utf-8")
            self._set_status(f"Exported {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))

    def _is_local_only(self) -> bool:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        return bool(getattr(ai, "local_only", False))

    def _active_model_tooltip(self) -> str:
        config = getattr(self.state.model_manager, "config", None)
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
        cfg = getattr(self.state.model_manager, "config", None)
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

    def _enter_kilo_mode(self) -> None:
        """Kilo CLI is the only agent backend; reveal its controls once."""
        self.kilo_model.setVisible(True)
        self.kilo_mode_combo.setVisible(self.kilo_mode_combo.count() > 0)
        self.kilo_session_combo.setVisible(True)
        self.kilo_auto_approve.setVisible(True)
        if hasattr(self, "setup_kilo_ollama_btn"):
            self.setup_kilo_ollama_btn.setVisible(True)
        if hasattr(self, "test_kilo_ollama_btn"):
            self.test_kilo_ollama_btn.setVisible(True)
        if hasattr(self, "runtime_model_combo"):
            self.runtime_model_combo.setVisible(False)
        if hasattr(self, "params_btn"):
            self.params_btn.setVisible(False)
            self._params_bar.setVisible(False)
        self._update_route_chip()
        self._update_placeholder()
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
            cfg = getattr(self.state.model_manager, "config", None)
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
            if isinstance(prompt, tuple):
                payload, raw, deferred = prompt
                self._start_kilo_task(payload, status, display_title=raw, deferred=deferred)
            else:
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
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        base = str(getattr(ai, "base_url", "") or "").strip() or "http://127.0.0.1:11434"
        base = base.rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        return base or "http://127.0.0.1:11434"

    def _ollama_v1_base_url(self) -> str:
        return self._ollama_base_url().rstrip("/") + "/v1"

    def _ollama_keep_alive(self, model: str) -> None:
        """Ask Ollama to keep ``model`` resident for an hour. Best-effort."""
        try:
            import httpx

            with httpx.Client(base_url=self._ollama_base_url(), timeout=5.0) as client:
                client.post(
                    "/api/generate",
                    json={"model": model, "prompt": "", "keep_alive": "1h"},
                )
        except Exception:
            pass

    def _probe_ollama_models(self, wanted: str) -> None:
        """Fetch /api/tags off the GUI thread and report via _ollama_probe_done."""
        try:
            import httpx

            with httpx.Client(base_url=self._ollama_base_url(), timeout=3.0) as client:
                resp = client.get("/api/tags")
                resp.raise_for_status()
                names = {
                    str(m.get("name"))
                    for m in (resp.json() or {}).get("models", [])
                    if isinstance(m, dict) and m.get("name")
                }
            self._ollama_probe_done.emit(wanted, names)
        except Exception as exc:
            self._ollama_probe_done.emit(wanted, exc)

    @Slot(str, object)
    def _on_ollama_probe_done(self, wanted: str, result: object) -> None:
        self._kilo_ollama_probe_pending = False
        payload = self._kilo_ollama_probe_payload
        self._kilo_ollama_probe_payload = None
        if payload is None:
            return
        text, status, display_title, deferred = payload
        shown_title = (display_title or text).strip()
        if isinstance(result, Exception):
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"Cannot reach local Ollama at {_esc(self._ollama_base_url())}. "
                f"Start Ollama (`ollama serve`) before using a local Kilo model. {_esc(str(result))}</pre>"
            )
            self._record_kilo_error(f"Ollama unreachable: {result}")
            self._set_status("Ollama unavailable")
            self._finish_kilo_ollama_preflight_failure(shown_title)
            return
        names = {str(n).strip().lower() for n in result}
        self._kilo_ollama_model_names = names
        if wanted.strip().lower() not in names:
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"Local Ollama model '{_esc(wanted)}' is not installed. "
                f"Run `ollama pull {_esc(wanted)}` or pick an installed model.</pre>"
            )
            self._record_kilo_error(f"Ollama model not installed: {wanted}")
            self._set_status("Ollama model missing")
            self._finish_kilo_ollama_preflight_failure(shown_title)
            return
        self._start_kilo_task(text, status, display_title=display_title, deferred=deferred)

    def _finish_kilo_ollama_preflight_failure(self, prompt: str) -> None:
        if self._kilo_queue:
            self._append_html(
                f"<b>Not sent</b><br><pre style='white-space:pre-wrap'>{_esc(prompt)}</pre>"
            )
            self.input.clear()
            self._dequeue_next()
            return
        self.input.setPlainText(prompt)
        self.send_btn.setEnabled(True)

    def _kilo_mcp_specs(self, root: Path | None = None) -> list[dict]:
        """MCP servers for ``session/new``: the IDE context server first, then user servers."""
        specs: list[dict] = []
        workspace = root or self.state.workspace.root
        if workspace is not None:
            specs.append(
                {
                    "name": "kali-ide-context",
                    "command": sys.executable,
                    "args": [
                        "-m",
                        "aura.integrations.ide_context_server",
                        "--root",
                        str(workspace),
                    ],
                    "env": [],
                }
            )
        manager = getattr(self.state, "mcp_manager", None)
        if manager is None:
            return specs
        seen = {"kali-ide-context"}
        try:
            configs = manager.servers()
        except Exception:
            return specs
        for cfg in configs:
            if not getattr(cfg, "enabled", True):
                continue
            try:
                spec = cfg.to_acp_spec()
            except Exception:
                continue
            name = str(spec.get("name") or "")
            if not name or name in seen:
                continue
            seen.add(name)
            specs.append(spec)
        return specs

    def _setup_kilo_ollama_from_chat(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(self.state.model_manager, "config", None)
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
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(self.state.model_manager, "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "qwen2.5-coder:3b").strip()
            model_id = model if model.startswith("ollama/") else f"ollama/{model}"
        model_name = str(model_id).removeprefix("ollama/")
        if self._kilo_control_worker is not None:
            self._set_status("Kilo control task already running")
            return
        self._set_status("Testing Kilo+Ollama...")
        self.setup_kilo_ollama_btn.setEnabled(False)
        self.test_kilo_ollama_btn.setEnabled(False)
        worker = _KiloControlWorker(
            "kilo_ollama_test",
            lambda: self._run_kilo_ollama_test(root, str(model_id), model_name),
            self,
        )
        worker.completed.connect(self._on_kilo_ollama_test_done)
        worker.failed.connect(self._on_kilo_ollama_test_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    def _run_kilo_ollama_test(self, root: Path, model_id: str, model_name: str) -> str:
        """Blocking Ollama probe + ACP handshake; runs on a worker thread."""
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

        config_note = self._write_kilo_ollama_config(root, model_id)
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
                acp.shutdown()
            except Exception:
                pass
        msg = (
            f"Kilo+Ollama OK. ACP v{caps.runtime_version} (protocol {caps.protocol_version}), "
            f"session {sid}, model set: {model_set}. Config: {config_path.name}."
        )
        if config_note:
            msg += f" {config_note}"
        return msg

    @Slot(str, object)
    def _on_kilo_ollama_test_done(self, _action: str, result: object) -> None:
        self.setup_kilo_ollama_btn.setEnabled(True)
        self.test_kilo_ollama_btn.setEnabled(True)
        msg = str(result)
        self._set_status("Kilo+Ollama OK")
        self._append_html(f"<i style='color:{self._tokens['success']}'>{_esc(msg)}</i><br>")

    @Slot(str, str)
    def _on_kilo_ollama_test_failed(self, _action: str, err: str) -> None:
        self.setup_kilo_ollama_btn.setEnabled(True)
        self.test_kilo_ollama_btn.setEnabled(True)
        self._record_kilo_error(f"Kilo+Ollama test failed: {err}")
        self._set_status("Kilo+Ollama failed")
        self._append_html(
            f"<pre style='color:{self._tokens['error']}'>"
            f"{_esc(f'Kilo+Ollama test failed: {err}')}</pre>"
        )

    def _write_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Write/update project Kilo config for a local Ollama model."""
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        allow_sidecar = config_path.suffix.lower() == ".jsonc"
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        context = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
        output = int(getattr(ai, "ollama_output_tokens", 8192) or 8192)
        keep_alive = str(getattr(ai, "ollama_keep_alive", "30m") or "30m")
        change = manager.ensure_local_ollama(
            model=model_name,
            base_url=self._ollama_v1_base_url(),
            context=context,
            output=output,
            tool_call=True,
            keep_alive=keep_alive,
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
        root = self.state.workspace.root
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
                if self.state.storage is not None and self._kilo_project_id:
                    self.state.storage.save_kilo_session(
                        KiloSessionRecord(
                            session_id=new_sid,
                            project_id=self._kilo_project_id,
                            project_root=str(self.state.workspace.root or ""),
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
            if closed_id and self.state.storage is not None:
                self.state.storage.update_kilo_session_status(closed_id, "closed")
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
        storage = self.state.storage
        root = self.state.workspace.root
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
        root = self.state.workspace.root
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
        # Re-bottom the optimistic indicator below the prompt bubbles.
        self._show_streaming_indicator()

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

    def _symbol_store_ready(self, root: str):
        if not root:
            return None
        if self._symbol_index is not None and time.monotonic() - self._symbols_indexed_at <= 30.0:
            return self._symbol_index
        if self._symbol_index_worker is None:
            worker = _SymbolIndexWorker(root)
            worker.signals.ready.connect(self._on_symbol_index_ready)
            self._symbol_index_worker = worker
            QThreadPool.globalInstance().start(worker)
        return self._symbol_index if time.monotonic() - self._symbols_indexed_at <= 30.0 else None

    @Slot(object)
    def _on_symbol_index_ready(self, index) -> None:
        self._symbol_index_worker = None
        if index is not None:
            self._symbol_index = index
            self._symbols_indexed_at = time.monotonic()

    @Slot(object)
    def _on_embedding_index_ready(self, cache) -> None:
        self._embedding_worker = None
        if cache is not None:
            self._embedding_cache = cache
            self._embeddings_indexed_at = time.monotonic()

    def warm_context_indexes(self, root: str) -> None:
        """Pre-build symbol + embedding indexes in the background.

        Called on workspace open so the first agent turn doesn't pay the
        indexing latency inside prompt composition.
        """
        if not root:
            return
        try:
            self._symbol_store_ready(root)
        except Exception:
            pass
        try:
            self._embedding_store_ready(root)
        except Exception:
            pass

    def _embedding_store_ready(self, root: str):
        """Return the embedding cache; refresh it off-thread when stale.

        Never blocks the GUI thread: a stale (or missing) cache is returned
        immediately while a worker rebuilds it in the background.
        """
        if not root:
            return None
        fresh = (
            self._embedding_cache is not None
            and time.monotonic() - self._embeddings_indexed_at <= 30.0
        )
        if fresh:
            return self._embedding_cache
        if self._embedding_worker is None:
            worker = _EmbeddingIndexWorker(root)
            worker.signals.ready.connect(self._on_embedding_index_ready)
            self._embedding_worker = worker
            QThreadPool.globalInstance().start(worker)
        return self._embedding_cache

    def _compose_prompt_with_attachments(self, raw_text: str) -> str:
        from aura.core.prompt_layout import assemble_prompt

        static: list[tuple[str, str]] = []
        dynamic: list[tuple[str, str]] = []
        root = self._project_memory_root()
        store = self._symbol_store_ready(root)
        if store is not None and root:
            try:
                repo_map = store.repo_map(root, raw_text, limit=20)
            except Exception:
                repo_map = ""
            if repo_map:
                static.append(("repo-map", repo_map))
        cache = self._embedding_store_ready(root)
        if cache is not None and root:
            try:
                snippets = cache.repo_map_snippet(root, raw_text, limit=12)
            except Exception:
                snippets = ""
            if snippets:
                static.append(("semantic-chunks", snippets))
        static.extend(
            (label, f"```\n{body}\n```")
            for label, body in sorted(self._attached_contexts, key=lambda kv: kv[0])
        )
        return assemble_prompt(static, dynamic, user_text=raw_text)

    def _send_kilo(
        self,
        text: str,
        *,
        full_prompt: str | None = None,
        deferred: object | None = None,
    ) -> None:
        payload = full_prompt if full_prompt is not None else text
        status = self._kilo_discovery_status
        if status is None:
            if self._kilo_pending_prompt:
                return
            self._kilo_pending_prompt = (payload, text, deferred)
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._start_kilo_discovery()
            return
        self._start_kilo_task(payload, status, display_title=text, deferred=deferred)

    def _start_kilo_task(
        self,
        text: str,
        status: KiloStatus,
        *,
        display_title: str | None = None,
        deferred: object | None = None,
    ) -> None:
        shown_title = (display_title or text).strip()
        self._last_prompt = shown_title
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
            if wanted.strip().lower() not in known:
                # Cache miss: probe /api/tags off the GUI thread, then resume
                # this send from _on_ollama_probe_done.
                if self._kilo_ollama_probe_pending:
                    self.input.setPlainText(shown_title)
                    self._set_status("Checking Ollama models...")
                    return
                self._kilo_ollama_probe_pending = True
                self._kilo_ollama_probe_payload = (text, status, display_title, deferred)
                self.input.clear()
                self.send_btn.setEnabled(False)
                self._set_status("Checking Ollama models...")
                threading.Thread(
                    target=self._probe_ollama_models,
                    args=(wanted,),
                    daemon=True,
                    name="ollama-model-probe",
                ).start()
                return
            # Keep the model resident so mid-task eviction can't force a
            # multi-second reload. Fire-and-forget: never block the send path.
            threading.Thread(
                target=self._ollama_keep_alive,
                args=(wanted,),
                daemon=True,
                name="ollama-keep-alive",
            ).start()
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        project_id = ""
        if self.state.storage is not None:
            try:
                project_id = self.state.storage.get_or_create_project_id(str(root))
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
        if self.kilo_auto_approve.isChecked() and not getattr(self, "_auto_approve_warned", False):
            self._auto_approve_warned = True
            self._append_html(
                "<i style='color:#e0a300'>auto-approve enabled: Kilo will run file and command tools "
                "without per-action approval. Working directory: "
                f"{_esc(str(root))}.</i><br>"
            )
        self._kilo_task_id = uuid.uuid4().hex[:12]
        ide_session_id = self._ensure_ide_session(root, title=shown_title)
        if self.state.storage is not None and ide_session_id:
            now = time.time()
            self.state.storage.save_task(
                TaskRecord(
                    id=self._kilo_task_id,
                    session_id=ide_session_id,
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
        self._active_fanout = None
        self._verification_gate = None
        self._checkpoint_bar = None
        self._tool_cards = {}
        self._tool_terminal = set()
        if use_legacy:
            self._hide_streaming_indicator()
        else:
            # Optimistic placeholder: "Kilo is working…" row on frame 1 while
            # the ACP session spins up, before the first event arrives.
            self._show_streaming_indicator()
        self.task_card.setVisible(True)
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
        self.cancel_btn.setVisible(True)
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

        # Connect and initialize ACP client from the main thread: on Windows
        # subprocess creation from the main thread is required for the ACP
        # transport pipes; initialize() from a non-main thread after a
        # main-thread connect() can deadlock send_prompt. Subsequent
        # messages skip initialization (client is cached and initialized).
        try:
            if self._kilo_acp_client is None:
                self._kilo_acp_client = KiloACPClient()
            if not self._kilo_acp_client.connected:
                self._kilo_acp_client.connect(str(root))
            if not self._kilo_acp_client.initialized:
                self._kilo_acp_client.initialize()
        except Exception as exc:
            self._on_kilo_failed(
                f"Kilo ACP connection failed: {type(exc).__name__}: {exc}"
            )
            self._dequeue_next()
            return

        worker = KiloWorker(
            self._kilo,
            self._kilo_acp_client,
            text,
            selected_model,
            str(root),
            session_id=session_id,
            replay_history=replay_history,
            auto_approve=self.kilo_auto_approve.isChecked(),
            approval_mode=(
                ""
                if self.kilo_auto_approve.isChecked()
                else str(getattr(getattr(self.state.config_service.config, "approval", None), "mode", "") or "")
            ),
            approval_auto_tools=tuple(
                getattr(getattr(self.state.config_service.config, "approval", None), "auto_approve_tools", ()) or ()
            ),
            approval_deny_patterns=tuple(
                getattr(getattr(self.state.config_service.config, "approval", None), "deny_patterns", ()) or ()
            ),
            legacy=use_legacy,
            deferred=deferred,
            raw_prompt=display_title or text,
            event_sink=self._dispatch_acp_event,
            mcp_servers=self._kilo_mcp_specs(root),
            parent=self,
        )
        worker.line.connect(self._on_kilo_line)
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
        self.send_btn.setEnabled(False)
        worker.start()

    @Slot(str)
    def _on_kilo_line(self, line: str) -> None:
        self._append_html(
            f"<pre style='white-space:pre-wrap;color:{self._tokens['text']}'>{_esc(line)}</pre>"
        )

    @Slot(object)
    def _dispatch_acp_event(self, event: ACPEvent) -> None:
        """Route ACP events to the GUI thread.

        The panel owns the client, so control calls (session replay, mode
        changes) stream through the same sink as a prompt turn. Permission
        requests are answered via the client's on_permission hook and never
        reach this sink.
        """
        if isinstance(event, PermissionRequest):
            return
        self.acp_event.emit(event)

    @Slot()
    def _flush_stream_buffer(self, *, final: bool = False) -> None:
        now_ms = time.monotonic() * 1000.0
        thought_text = self._thought_batcher.take(now_ms=now_ms)
        if thought_text and self._active_thought is not None:
            self._active_thought.append_thought(thought_text)
        text = self._stream_batcher.take(now_ms=now_ms)
        if text and self._active_assistant is not None:
            self._active_assistant.append_text(text)
            cursor = self.transcript.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(text)
            self.transcript.setTextCursor(cursor)
        if text or thought_text:
            self._scroll_chat_to_bottom()
        if final:
            self._stream_timer.stop()
            if self._active_assistant is not None and getattr(self._active_assistant, "kind", "") == "assistant":
                self._active_assistant.set_text(self._active_assistant.raw_text, final=True)

    def _on_kilo_event(self, event: ACPEvent) -> None:
        if not isinstance(event, (AgentMessageDelta, AgentThoughtDelta)):
            self._flush_stream_buffer()
        if isinstance(event, AgentThoughtDelta):
            self.empty_card.setVisible(False)
            if self._active_thought is None:
                card = _ThoughtCard(parent=self.chat_body)
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
                self._active_thought = card
            flushed = self._thought_batcher.append(event.text, now_ms=time.monotonic() * 1000.0)
            if flushed:
                self._active_thought.append_thought(flushed)
                self._scroll_chat_to_bottom()
            if not self._stream_timer.isActive():
                self._stream_timer.start()
            return
        if isinstance(event, AgentMessageDelta):
            if event.replayed and self._kilo_replay_user_open:
                self._kilo_replay_user_open = False
            if event.replayed and not self._kilo_replay_agent_open:
                self._kilo_replay_agent_open = True
            # Hide before creating the bubble so it doesn't land below the
            # optimistic indicator.
            self._hide_streaming_indicator()
            if self._active_assistant is None or getattr(self._active_assistant, "kind", "") != "assistant":
                self._active_assistant = self._add_bubble("Kilo", "", kind="assistant")
            flushed = self._stream_batcher.append(event.text, now_ms=time.monotonic() * 1000.0)
            if flushed:
                self._active_assistant.append_text(flushed)
                cursor = self.transcript.textCursor()
                cursor.movePosition(cursor.MoveOperation.End)
                cursor.insertText(flushed)
                self.transcript.setTextCursor(cursor)
                self._scroll_chat_to_bottom()
            if not self._stream_timer.isActive():
                self._stream_timer.start()
            return
        if isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            tool_id = event.tool_call_id
            title = event.title or self._kilo_tool_titles.get(tool_id) or "Kilo tool"
            if tool_id:
                self._kilo_tool_titles[tool_id] = title
            if isinstance(event, ToolCallStart):
                status = "started"
                detail = event.raw_input
                # Track running tools for fan-out detection
                if not hasattr(self, "_kilo_running_tools"):
                    self._kilo_running_tools = {}
                self._kilo_running_tools[tool_id] = {"title": title, "start_time": time.monotonic()}
                # Check for fan-out: multiple concurrent tool calls
                if len(self._kilo_running_tools) >= 2:
                    self._ensure_fanout()
                    self._active_fanout.add_subagent(tool_id, title, "running")
            elif isinstance(event, ToolCallUpdate):
                status = event.status
                detail = event.raw_output if event.raw_output is not None else event.raw_input
            elif isinstance(event, ToolCallComplete):
                status = "completed"
                detail = event.raw_output
                # Remove from running tools
                if hasattr(self, "_kilo_running_tools"):
                    if tool_id in self._kilo_running_tools:
                        del self._kilo_running_tools[tool_id]
                if self._active_fanout:
                    self._active_fanout.add_subagent(tool_id, title, "completed")
            else:
                status = "failed"
                detail = event.message
                if hasattr(self, "_kilo_running_tools"):
                    if tool_id in self._kilo_running_tools:
                        del self._kilo_running_tools[tool_id]
                if self._active_fanout:
                    self._active_fanout.add_subagent(tool_id, title, "failed")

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
                # Optimistic: one card per tool, transitions running -> done/failed.
                if not hasattr(self, "_tool_cards"):
                    self._tool_cards = {}
                key = tool_id or title
                card = self._tool_cards.get(key)
                if card is None:
                    card = self._ensure_tool_card(
                        key,
                        title,
                        summary,
                        state=("failed" if status in {"failed", "error"} else "running"),
                    )
                    if tool_id:
                        self._tool_cards.setdefault(tool_id, card)
                else:
                    if status == "completed":
                        card.set_done(summary)
                    elif status in {"failed", "error"}:
                        card.set_failed(summary)
                    else:
                        card.set_running(summary)
                if status in {"completed", "failed", "error"} and summary:
                    # Surface the tool output in the transcript exactly once.
                    key = tool_id or title
                    if not hasattr(self, "_tool_terminal"):
                        self._tool_terminal = set()
                    if key not in self._tool_terminal:
                        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
                        self.transcript.insertPlainText(f"{summary}\n")
                        self._tool_terminal.add(key)
            else:
                self.transcript.append(f"{title} · {status}\n{summary}")
            phase = "done" if status == "completed" else "fail" if status in {"failed", "error"} else "run"
            self.activity.emit(phase, title, summary[:160])
            self._set_status(f"Kilo: {title}")
            return
        if isinstance(event, PlanUpdate):
            self.plan_card.set_steps(event.steps)
            self.update_plan_sidebar(event.steps)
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
        self.kilo_mode_combo.setVisible(self.kilo_mode_combo.count() > 0)

        if acp_models and not self._is_local_only():
            present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
            for model_id, model_label in acp_models:
                if model_id not in present:
                    present.add(model_id)
                    self.kilo_model.addItem(model_label, model_id)

        storage = self.state.storage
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

        self._kilo_approval_bar.setVisible(True)
        self.approval_card.setVisible(True)
        self._set_status(f"Kilo awaiting permission: {request.title}")

    def _resolve_kilo_permission_inline(self, selected_option: ACPOption | None) -> None:
        request = self._pending_kilo_permission
        if request is None:
            return
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self._kilo_approval_bar.setVisible(False)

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

    def _ensure_ide_session(self, root: Path, title: str = "") -> str:
        """Backing ``sessions`` row that owns Kilo tasks/audit for this workspace."""
        storage = self.state.storage
        if storage is None:
            return ""
        if (
            self._ide_session_id
            and self._ide_session_root == str(root)
            and storage.load_session(self._ide_session_id) is not None
        ):
            return self._ide_session_id
        record = SessionRecord(
            id=f"sess-{uuid.uuid4().hex[:12]}",
            workspace_root=str(root),
            mode="kilo",
            messages=[],
            updated_at=time.time(),
            title=title or "Kilo chat",
        )
        try:
            storage.save_session(record)
        except (OSError, sqlite3.Error):
            return ""
        self._ide_session_id = record.id
        self._ide_session_root = str(root)
        return record.id

    def _audit_kilo_permission(
        self, request: PermissionRequest, selected_option: ACPOption | None
    ) -> None:
        storage = self.state.storage
        root = Path(self._kilo_task_cwd) if self._kilo_task_cwd else self.state.workspace.root
        session_id = self._ide_session_id or (self._ensure_ide_session(root) if root else "")
        if storage is None or not session_id:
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
            storage.log_audit(session_id, "kilo_permission", args, result, approved)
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

    def _autonomous_enabled(self) -> bool:
        chk = getattr(self, "kilo_autonomous", None)
        return bool(chk is not None and chk.isChecked())

    def _persist_composer_toggle(self, key: str, value: bool) -> None:
        """Best-effort: remember composer toggles across launches."""
        try:
            setattr(self.state.config_service.config.ai, key, bool(value))
            self.state.config_service.save()
        except Exception:
            pass

    def _auto_verify_settings(self) -> tuple[bool, int]:
        ai = self.state.config_service.config.ai
        autonomous = self._autonomous_enabled()
        enabled = bool(getattr(ai, "auto_verify", True)) or autonomous
        max_retries = max(0, int(getattr(ai, "auto_verify_max_retries", 3) or 0))
        if autonomous:
            max_retries = max(max_retries, 3)
        return enabled, max_retries

    def _maybe_auto_verify(self, code: int, stopped: bool) -> None:
        """After a completed Kilo turn with changes, run targeted tests.

        Failures trigger one compact auto follow-up (bounded by
        ``ai.auto_verify_max_retries`` and an identical-failure guard);
        see ``aura.core.verify_loop``. Never raises into the done handler.
        """
        try:
            if stopped or code != 0 or getattr(self, "_verify_running", False):
                return
            enabled, max_retries = self._auto_verify_settings()
            if not enabled or max_retries <= 0:
                return
            root = self.state.workspace.root
            if root is None:
                return
            # Scope verification to this task's changes when tracked; git
            # status is only a fallback (it also sees unrelated WIP).
            changed: list[str] = []
            try:
                records = self._change_tracker.list_changes(self._kilo_task_id or None)
                changed = [str(r.file_path) for r in records if getattr(r, "file_path", "")]
            except Exception:
                changed = []
            if not changed:
                changed = git_changed_paths(root)
            if not changed:
                self._verify_turns_without_change += 1
                if self._verify_turns_without_change >= self._verify_max_turns_without_change:
                    self._set_status("Auto-verify stalled: no changes detected")
                    self._verify_turns_without_change = 0
                return
            self._verify_turns_without_change = 0
            targets = derive_targeted_tests(changed, root)
            if not targets:
                # Nothing testable changed; the full-suite fallback would
                # exceed the verify timeout and report a bogus failure.
                self._set_status("Auto-verify: no targeted tests for changed files")
                return
            command = targeted_pytest_command(changed, root)
            self._verify_running = True
            self._set_status("Auto-verify: running targeted tests...")
            use_daemon = bool(
                getattr(self.state.config_service.config.ai, "test_daemon", True)
            )
            worker = _VerifyWorker(
                command, str(root), targets=targets, use_daemon=use_daemon, parent=self
            )
            worker.finished_with_result.connect(self._on_verify_finished)
            worker.finished.connect(worker.deleteLater)
            self._verify_worker = worker
            worker.start()
        except Exception:
            self._verify_running = False

    def set_lsp_diagnostics_provider(self, provider) -> None:
        """Install a callable returning live LSP diagnostics text (or '')."""
        self._lsp_diagnostics_provider = provider

    def _collect_lsp_diagnostics(self) -> str:
        provider = getattr(self, "_lsp_diagnostics_provider", None)
        if not callable(provider):
            return ""
        try:
            return str(provider() or "")
        except Exception:
            return ""

    @Slot(int, str, str)
    def _on_verify_finished(self, exit_code: int, command: str, output: str) -> None:
        self._verify_running = False
        if exit_code == -999:
            return
        try:
            _enabled, max_retries = self._auto_verify_settings()
            signature = failure_signature(output)
            retries_used = int(getattr(self, "_verify_retries", 0) or 0)
            action, reason = next_verify_action(
                exit_code=exit_code,
                retries_used=retries_used,
                max_retries=max_retries,
                signature=signature,
                last_signature=str(getattr(self, "_verify_last_signature", "") or ""),
            )
            if action == "pass":
                self._fix_verification_btn.setVisible(False)
                self._set_status("Auto-verify passed")
                # Update verification gate card
                if self._verification_gate:
                    self._verification_gate.set_result(True, exit_code, output, command)
                return
            compact = compact_failures(output)
            from aura.core.diagnostics import format_diagnostics, parse_diagnostics

            diag_text = format_diagnostics(parse_diagnostics(compact))
            if diag_text:
                compact = compact + "\n\nDiagnostics:\n" + diag_text
            lsp_text = self._collect_lsp_diagnostics()
            if lsp_text:
                compact = compact + "\n\nLSP diagnostics (open editors):\n" + lsp_text
            self._append_html(
                f"<pre>[auto-verify] {command} exited {exit_code}. "
                f"{'Retrying with Kilo...' if action == 'retry' else 'Showing manual fix.'}</pre>"
            )
            busy = self._kilo_worker is not None and self._kilo_worker.isRunning()
            if action == "stop" or busy:
                self._fix_verification_btn.setVisible(True)
                self.followup_bar.setVisible(True)
                self._set_status(reason or "Auto-verify failed")
                # Update verification gate card
                if self._verification_gate:
                    self._verification_gate.set_result(False, exit_code, output, command)
                return
            self._verify_retries = retries_used + 1
            self._verify_last_signature = signature
            # Reflection step: when approaching max retries, ask the model to
            # reason about what is blocked before the next fix attempt.
            reflection = ""
            if self._verify_retries >= max(1, max_retries - 1):
                reflection = (
                    "\n\nReflect on what is blocking progress: are you editing the "
                    "right files? Is the test target correct? Is there a "
                    "configuration or environment issue? State your plan before "
                    "making changes."
                )
            prompt = (
                "The verification gate reported failures. Fix the failing tests/lint "
                "issues below, then run the targeted tests again." + reflection + "\n\n" + compact
            )
            self._route_prompt(prompt, prompt)
        except Exception:
            self._verify_running = False

    @Slot(str, str)
    def _overlay(self) -> VirtualFileOverlay | None:
        """Lazily create the per-workspace virtual file overlay (RAM-first)."""
        root = self.state.workspace.root
        if not root:
            return None
        if getattr(self, "_overlay_root", None) != str(root):
            from aura.core.virtual_file_overlay import VirtualFileOverlay

            self._overlay = VirtualFileOverlay(root)
            self._overlay_root = str(root)
        return self._overlay

    def _on_diff_apply(self, file_path: str, new_content: str) -> None:
        """Apply a diff to a file via the in-memory overlay, then commit.

        Edits are staged in RAM first (instant preview/rollback); they reach
        disk only here on explicit accept. No disk I/O during preview.
        """
        if not file_path:
            return
        overlay = self._overlay()
        if overlay is None:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Cannot apply {_esc(file_path)}: no workspace root</i><br>"
            )
            return
        try:
            overlay.stage_text(file_path, new_content)
            # Commit: the Apply action is explicit accept, so flush to disk.
            if not overlay.flush(file_path):
                self._append_html(
                    f"<i style='color:{self._tokens['error']}'>Failed to apply {_esc(file_path)}</i><br>"
                )
                return
            self._append_html(
                f"<i style='color:{self._tokens['success']}'>Applied changes to {_esc(file_path)}</i><br>"
            )
            # Trigger a checkpoint for rollback
            self.checkpoint_requested.emit()
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Failed to apply {_esc(file_path)}: {_esc(str(exc))}</i><br>"
            )

    @Slot(str)
    def _on_diff_revert(self, file_path: str) -> None:
        """Revert a file to its git state."""
        if not file_path:
            return
        try:
            root = self.state.workspace.root
            if not root:
                return
            path = root / file_path
            if path.exists():
                import subprocess
                subprocess.run(["git", "checkout", "--", file_path], cwd=root, check=True, capture_output=True)
                self._append_html(
                    f"<i style='color:{self._tokens['success']}'>Reverted {_esc(file_path)} to Git state</i><br>"
                )
            else:
                self._append_html(
                    f"<i style='color:{self._tokens['warning']}'>File {_esc(file_path)} does not exist locally</i><br>"
                )
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Failed to revert {_esc(file_path)}: {_esc(str(exc))}</i><br>"
            )

    def _on_kilo_done(self, code: int, session_id: str, stop_reason: str) -> None:
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        if session_id:
            self._kilo_session_id = session_id
            self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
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
        # Create a checkpoint for this turn's changes (for rollback)
        self._create_turn_checkpoint(state)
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
        self._maybe_auto_verify(code, stopped)
        self._maybe_title_session(session_id, shown_title=self._kilo_task_title or self._last_prompt)
        self.run_finished.emit()

    def _maybe_title_session(self, session_id: str, *, shown_title: str = "") -> None:
        """Generate a session title after the turn completes, never mid-stream.

        Title/summary generation competes with the active reply for GPU budget;
        deferring it keeps first-token latency fast and avoids showing a half
        written title on the transcript header.
        """
        session_id = session_id or self._kilo_session_id
        if not session_id:
            return
        from aura.core.title_generation import maybe_generate_title

        maybe_generate_title(
            self.state.storage,
            session_id,
            shown_title,
            parent=self,
            on_done=lambda title: self._apply_session_title(session_id, title),
        )

    def _apply_session_title(self, session_id: str, title: str) -> None:
        if not title:
            return
        try:
            self.state.storage.rename_session(session_id, title)
        except Exception:
            return
        self._refresh_kilo_session_choices()
        if getattr(self, "header_title", None) is not None and self._kilo_session_id == session_id:
            self.header_title.setText(title)

    @Slot(str)
    def _on_kilo_failed(self, err: str) -> None:
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        self._set_saved_kilo_session_status(self._kilo_session_id, "failed")
        self._finalize_kilo_changes("failed", err[:200])
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        self._set_status("Kilo error")
        self._append_html(f"<pre>[error] {_esc(err)}</pre>")
        self._finish_task("Failed", err[:200])
        self._sync_kilo_session_actions()
        self.run_finished.emit()

    @Slot()
    def _cleanup_kilo_worker(self) -> None:
        if self._kilo_worker is not None:
            self._kilo_worker = None
            self._sync_kilo_session_actions()
        self._dequeue_next()

    def _update_queue_label(self) -> None:
        count = len(self._kilo_queue)
        if count > 0:
            self.task_queue_label.setText(f"{count} queued")
            self.task_queue_label.setVisible(True)
        else:
            self.task_queue_label.setVisible(False)

    def _dequeue_next(self) -> None:
        if self._kilo_worker is not None:
            return
        if not self._kilo_queue:
            self._update_queue_label()
            return
        next_task = self._kilo_queue.pop(0)
        self._update_queue_label()
        self._set_status("Running queued task")
        self._route_prompt(
            next_task["text"],
            next_task["full_prompt"],
            deferred=next_task.get("deferred"),
        )

    def _record_kilo_error(self, message: str) -> None:
        """Best-effort audit entry for Kilo-side failures; never raises."""
        storage = self.state.storage
        root = self.state.workspace.root
        session_id = self._ide_session_id or (self._ensure_ide_session(root) if root else "")
        if storage is None or not session_id:
            return
        try:
            storage.log_audit(
                session_id,
                "kilo_error",
                {"error": message[:500]},
            )
        except (OSError, sqlite3.Error):
            pass

    def _set_saved_kilo_session_status(self, session_id: str, status: str) -> None:
        storage = self.state.storage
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
        if not self._kilo_task_id or self.state.workspace.root is None:
            return
        try:
            records = self._change_tracker.finalize_task(
                self._kilo_task_id,
                self.state.workspace.root,
                kilo_session_id=self._kilo_session_id,
                project_id=self._kilo_project_id,
            )
            storage = self.state.storage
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

    def _create_turn_checkpoint(self, task_state: str) -> None:
        """Create a git-based checkpoint for the current turn's changes."""
        if self.state.workspace.root is None:
            return
        try:
            root = Path(self.state.workspace.root)
            # Use git status to get changed files
            import subprocess
            result = subprocess.run(
                ["git", "diff", "--name-only"],
                cwd=root, capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0:
                return
            changed_files = [f.strip() for f in result.stdout.splitlines() if f.strip()]
            if not changed_files:
                return

            # Create checkpoint using CheckpointManager
            data_dir = (
                self.state.storage.data_dir
                if self.state.storage
                else root / ".aura" / "checkpoints"
            )
            manager = CheckpointManager(data_dir)
            label = f"Turn: {self._kilo_task_title[:40]} ({task_state})"
            checkpoint_id = manager.create(label=label, project_root=root, files=changed_files)

            # Save metadata to storage
            if self.state.storage is not None:
                self.state.storage.save_checkpoint_meta(
                    checkpoint_id, str(root), label, len(changed_files)
                )

            # Add to checkpoint bar
            if self._checkpoint_bar:
                self._checkpoint_bar.setVisible(True)
                self._checkpoint_bar.add_checkpoint(
                    checkpoint_id, label, len(changed_files), time.time()
                )

            self._append_html(
                f"<i style='color:{self._tokens['success']}'>Checkpoint created: {_esc(label)}</i><br>"
            )
        except Exception:
            # Silently ignore checkpoint errors - they're non-critical
            pass

    def _shutdown_kilo_client(self) -> None:
        discovery = self._kilo_discovery_worker
        if discovery is not None and discovery.isRunning():
            discovery.wait(22000)
        self._kilo_discovery_worker = None
        for extra_worker in (self._kilo_control_worker,):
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

    def _set_mode_label(self, label: str) -> None:
        """Set the active agent mode, pushing it to Kilo when the mode is known."""
        self._mode_label = label
        combo = getattr(self, "kilo_mode_combo", None)
        if combo is not None and combo.count() > 0:
            for i in range(combo.count()):
                if str(combo.itemText(i) or "").strip().lower() == label.strip().lower():
                    combo.setCurrentIndex(i)
                    break
        self._update_placeholder()

    def _execute_active_plan(self) -> None:
        if self.is_running():
            return
        self._set_mode_label("Code")
        self.set_prefilled_prompt(
            "Implement the plan above step by step and verify your edits.",
            auto_send=True,
        )

    def _handle_slash_command(self, raw_text: str) -> bool:
        parts = raw_text.strip().split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        if cmd == "/kilo":
            self.input.clear()
            self._set_status("Kilo CLI is the active agent")
            return True
        if cmd in {"/code", "/plan", "/ask", "/debug"}:
            label = cmd[1:].capitalize()
            self._set_mode_label(label)
            if arg:
                self.input.setPlainText(arg)
                return False
            self.input.clear()
            self._set_status(f"Mode: {label}")
            return True
        if cmd == "/review":
            self._set_mode_label("Ask")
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
                "Slash commands: /kilo, /code, /plan, /ask, /debug, /review, /diff, "
                "/context, /memory, /forget, /mcp, /new, /fork, /clear. "
                "Type / in the composer for autocomplete.",
                kind="tool",
            )
            return True
        return False

    def _show_mcp_status(self, arg: str) -> None:
        manager = getattr(self.state, "mcp_manager", None)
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
        root = getattr(self.state.workspace, "root", None)
        return str(root) if root else ""

    def _show_project_memory(self) -> None:
        storage = self.state.storage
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
        storage = self.state.storage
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
        if not raw_text:
            return
        # A user-initiated send starts a fresh auto-verify budget.
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._verify_turns_without_change = 0
        if raw_text.startswith("/"):
            if self._handle_slash_command(raw_text):
                return
            raw_text = self.input.toPlainText().strip()
            if not raw_text:
                return
        self.followup_bar.setVisible(False)
        full_prompt = self._compose_prompt_with_attachments(raw_text)
        if self._autonomous_enabled():
            full_prompt = _AUTONOMOUS_PREAMBLE + full_prompt
        self._attached_contexts.clear()
        self._rebuild_context_bar()
        if (
            self._kilo_worker is not None
            or self._kilo_pending_prompt
            or self._kilo_ollama_probe_pending
        ):
            # Queue the message; it will run after the current task finishes.
            self._kilo_queue.append(
                {"text": raw_text, "full_prompt": full_prompt, "deferred": None}
            )
            self._update_queue_label()
            self.input.clear()
            self._set_status("Queued")
            return
        self._route_prompt(raw_text, full_prompt)

    def _route_prompt(
        self,
        raw_text: str,
        full_prompt: str,
        deferred: object | None = None,
        tools_enabled: bool | None = None,
    ) -> None:
        self._send_kilo(raw_text, full_prompt=full_prompt, deferred=deferred)

    @property
    def session(self) -> SimpleNamespace:
        """Shell-facing view of the active chat session.

        The in-house agent session was removed with the runtime; expose the
        active Kilo session id and the current permission mode label under
        the shape the context sidebar still expects (``.id``, ``.mode.label``).
        """
        combo = getattr(self, "permission_combo", None)
        mode = combo.currentData() if combo is not None else ""
        label = str(MODE_LABELS.get(mode, mode or ""))
        return SimpleNamespace(
            id=str(getattr(self, "_kilo_session_id", "") or ""),
            mode=SimpleNamespace(label=label),
        )

    def is_running(self) -> bool:
        return self._kilo_worker is not None

    def cancel(self) -> None:
        self._cancel_requested = True
        if self._kilo_worker is not None:
            self._kilo_worker.cancel()
        self._set_status("Cancelling...")
        self.activity.emit("wait", "Cancel requested", "Waiting for Kilo to stop")

    def load_session(self, session_id: str) -> bool:
        """Stored agent sessions were removed with the in-house runtime.

        Kilo sessions are resumed through the Kilo session selector instead.
        """
        return False

    def clear_chat(self) -> None:
        if self._kilo_worker is not None:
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
        self._active_assistant = None
        self._active_thought = None
        self._active_trace = None
        self._streaming_label = None
        self.plan_card.setVisible(False)
        self.task_card.setVisible(False)
        self.approval_card.setVisible(False)
        self.followup_bar.setVisible(False)
        self._attached_contexts.clear()
        self._rebuild_context_bar()
        self._update_budget_chip()
        self._kilo_session_id = ""
        self._ide_session_id = ""
        self._ide_session_root = ""
        self._kilo_session_cwd = ""
        self._kilo_task_title = ""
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

    def _toggle_sessions_sidebar(self, checked: bool) -> None:
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(checked and not getattr(self, "_fullscreen", False))
            return
        sidebar = getattr(self, "sessions_sidebar", None)
        if sidebar is not None:
            sidebar.setVisible(checked and not getattr(self, "_fullscreen", False))

    def _toggle_plan_sidebar(self, checked: bool) -> None:
        if not hasattr(self, "plan_sidebar"):
            return
        if checked:
            self._select_sidebar_view("plan")
        else:
            self._select_sidebar_view(getattr(self, "_pre_plan_view", "files"))

    def _new_worktree_agent_session(self) -> None:
        """Create an isolated git worktree and ask the shell to open it.

        Kilo sessions are cwd-scoped, so the worktree gets its own agent
        context, rules, and change tracking — the building block for
        parallel agent runs.
        """
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                raise RuntimeError("workspace is not a git repository")
        except Exception as exc:
            self._set_status(f"Worktree unavailable: {exc}")
            return
        name, ok = QInputDialog.getText(
            self,
            "New worktree agent session",
            "Session / branch name:",
            text="agent-task",
        )
        if not ok or not name.strip():
            return
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-") or "agent-task"
        target = Path(root) / ".worktrees" / slug
        try:
            git.add_worktree(target, branch=name.strip())
        except Exception as exc:
            self._set_status(f"Worktree failed: {exc}")
            return
        self._ensure_worktrees_ignored(Path(root))
        self._set_status(f"Worktree ready: .worktrees/{slug}")
        self.open_workspace_requested.emit(str(target))

    def _create_background_worktree(self, root: Path, title: str, run_id: str) -> Path | None:
        """Create an isolated ``.worktrees/bg-*`` checkout for a bg agent."""
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                raise RuntimeError("workspace is not a git repository")
        except Exception as exc:
            self._set_status(f"Worktree unavailable: {exc}")
            return None
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", title.lower()).strip("-")[:32] or "task"
        branch = f"bg-{slug}-{run_id[:6]}"
        target = Path(root) / ".worktrees" / branch
        try:
            git.add_worktree(target, branch=branch)
        except Exception as exc:
            self._set_status(f"Worktree failed: {exc}")
            return None
        self._ensure_worktrees_ignored(Path(root))
        return target

    def _run_prompt_in_background(self, isolated: bool = False) -> None:
        """Spawn an independent ``kilo run`` process for the composer text.

        Unlike queued chat prompts this does not touch the ACP session: each
        run gets its own Kilo CLI process, so several background agents can
        work in parallel with the main chat agent. With ``isolated=True`` the
        agent runs inside a fresh git worktree branch instead of the main
        checkout.
        """
        raw_text = self.input.toPlainText().strip()
        if not raw_text:
            self._set_status("Nothing to run in background")
            return
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        run_id = uuid.uuid4().hex[:8]
        title = raw_text.splitlines()[0][:48]
        full_prompt = self._compose_prompt_with_attachments(raw_text)
        if self._autonomous_enabled():
            full_prompt = _AUTONOMOUS_PREAMBLE + full_prompt

        cwd = str(root)
        worktree: Path | None = None
        if isolated:
            worktree = self._create_background_worktree(Path(root), title, run_id)
            if worktree is None:
                return
            cwd = str(worktree)

        card = _BackgroundAgentCard(
            title,
            worktree=str(worktree) if worktree is not None else "",
            parent=self.chat_body,
        )
        card.open_requested.connect(self.open_workspace_requested.emit)
        if worktree is not None:
            card.append_line(f"[worktree] {worktree}")
        self._bg_agents[run_id] = {
            "worker": None,
            "verify_worker": None,
            "card": card,
            "cwd": cwd,
            "worktree": str(worktree) if worktree is not None else "",
            "retries": 0,
            "last_sig": "",
            "title": title,
            "prompt": full_prompt[:500],
        }
        card.cancel_requested.connect(lambda cid=run_id: self._cancel_bg_agent(cid))
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._spawn_bg_worker(run_id, full_prompt)
        self._set_status(
            f"Background agent {run_id} started"
            + (f" in worktree {worktree.name}" if worktree is not None else "")
        )
        self._scroll_chat_to_bottom()

    def _spawn_bg_worker(self, run_id: str, prompt: str) -> None:
        """(Re)start the kilo-run worker for a background agent entry."""
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        card = entry["card"]
        worker = _BackgroundAgentWorker(
            prompt,
            model=self._kilo_model_id(),
            cwd=entry["cwd"],
            auto_approve=self.kilo_auto_approve.isChecked(),
            parent=self,
        )
        worker.line.connect(card.append_line)
        worker.finished_run.connect(
            lambda code, cid=run_id: self._on_bg_agent_done(cid, code)
        )
        worker.failed.connect(
            lambda msg, cid=run_id: self._on_bg_agent_failed(cid, msg)
        )
        worker.finished.connect(worker.deleteLater)
        entry["worker"] = worker
        worker.start()
        self._update_strip()

    def _stop_all_bg_agents(self) -> None:
        """Cancel every running background agent (worker + verify step)."""
        running = [
            rid
            for rid, entry in self._bg_agents.items()
            if self._bg_agent_running(entry)
        ]
        if not running:
            self._set_status("No background agents running")
            return
        for rid in running:
            self._cancel_bg_agent(rid)
        self._set_status(f"Stopping {len(running)} background agent(s)")

    @staticmethod
    def _bg_agent_running(entry: dict) -> bool:
        for key in ("worker", "verify_worker"):
            w = entry.get(key)
            running = getattr(w, "isRunning", None)
            if callable(running) and running():
                return True
        return False

    def _cancel_bg_agent(self, run_id: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        worker = entry.get("worker")
        if worker is not None:
            worker.cancel()
        verify_worker = entry.get("verify_worker")
        if verify_worker is not None:
            verify_worker.cancel()
        entry["card"].set_status("cancelling…")

    def _on_bg_agent_done(self, run_id: str, code: int) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["worker"] = None
        if code != 0:
            self._finish_bg_run(run_id, False, f"exit {code}")
            return
        self._maybe_verify_bg_run(run_id)

    def _on_bg_agent_failed(self, run_id: str, message: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["worker"] = None
        entry["card"].append_line(f"[error] {message}")
        self._finish_bg_run(run_id, False, "failed")

    def _maybe_verify_bg_run(self, run_id: str) -> None:
        """Run the targeted-test gate after a background agent finishes."""
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        card = entry["card"]
        enabled, max_retries = self._auto_verify_settings()
        if not enabled or max_retries <= 0:
            self._finish_bg_run(run_id, True, "done")
            return
        cwd = entry["cwd"]
        changed = git_changed_paths(cwd)
        if not changed:
            self._finish_bg_run(run_id, True, "done (no changes to verify)")
            return
        targets = derive_targeted_tests(changed, cwd)
        if not targets:
            self._finish_bg_run(run_id, True, "done (no targeted tests)")
            return
        command = targeted_pytest_command(changed, cwd)
        card.set_status("verifying…")
        use_daemon = bool(
            getattr(self.state.config_service.config.ai, "test_daemon", True)
        )
        worker = _VerifyWorker(command, cwd, targets=targets, use_daemon=use_daemon, parent=self)
        worker.finished_with_result.connect(
            lambda code, cmd, out, rid=run_id: self._on_bg_verify_done(rid, code, cmd, out)
        )
        worker.finished.connect(worker.deleteLater)
        entry["verify_worker"] = worker
        worker.start()
        self._update_strip()

    def _on_bg_verify_done(self, run_id: str, exit_code: int, command: str, output: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["verify_worker"] = None
        self._update_strip()
        card = entry["card"]
        if exit_code == -999:
            self._finish_bg_run(run_id, False, "stopped")
            return
        if exit_code == 0:
            self._finish_bg_run(run_id, True, "done — tests pass")
            return
        _enabled, max_retries = self._auto_verify_settings()
        signature = failure_signature(output)
        action, reason = next_verify_action(
            exit_code=exit_code,
            retries_used=int(entry["retries"]),
            max_retries=max_retries,
            signature=signature,
            last_signature=str(entry["last_sig"] or ""),
        )
        if action == "stop":
            card.append_line(f"[verify] {command} failed — {reason}")
            self._finish_bg_run(run_id, False, reason or "verification failed")
            return
        entry["retries"] = int(entry["retries"]) + 1
        entry["last_sig"] = signature
        card.set_status(f"self-heal {entry['retries']}/{max_retries}…")
        prompt = (
            "A previous agent run changed files but the verification gate "
            "reported failures. Fix the failing tests, then re-run the "
            "targeted tests.\n\n" + compact_failures(output)
        )
        if self._autonomous_enabled():
            prompt = _AUTONOMOUS_PREAMBLE + prompt
        self._spawn_bg_worker(run_id, prompt)

    def _finish_bg_run(self, run_id: str, ok: bool, detail: str) -> None:
        entry = self._bg_agents.pop(run_id, None)
        if entry is None:
            return
        card = entry["card"]
        card.set_status(detail)
        card.finish(ok, detail)
        self._set_status(f"Background agent {run_id} {detail}")
        self.activity.emit(
            "done" if ok else "fail", f"Background agent {run_id}", detail[:160]
        )
        self._audit_bg_run(run_id, entry, ok, detail)
        self._update_strip()
        self._scroll_chat_to_bottom()

    def _audit_bg_run(self, run_id: str, entry: dict, ok: bool, detail: str) -> None:
        """Record a finished background agent run in the session audit log."""
        storage = self.state.storage
        cwd = str(entry.get("cwd") or "")
        if storage is None or not cwd:
            return
        session_id = self._ide_session_id
        if not session_id or self._ide_session_root != cwd:
            session_id = self._ensure_ide_session(Path(cwd))
        if not session_id:
            return
        try:
            storage.log_audit(
                session_id,
                "background_agent",
                {
                    "run_id": run_id,
                    "title": str(entry.get("title") or ""),
                    "prompt": str(entry.get("prompt") or ""),
                    "cwd": cwd,
                    "worktree": str(entry.get("worktree") or ""),
                    "retries": int(entry.get("retries") or 0),
                    "autonomous": self._autonomous_enabled(),
                },
                {"ok": ok, "detail": detail},
                approved=ok,
            )
        except (OSError, sqlite3.Error):
            pass

    @staticmethod
    def _ensure_worktrees_ignored(root: Path) -> None:
        ignore = root / ".gitignore"
        try:
            text = ignore.read_text(encoding="utf-8", errors="replace") if ignore.is_file() else ""
            if ".worktrees/" not in text.splitlines():
                with ignore.open("a", encoding="utf-8") as handle:
                    if text and not text.endswith("\n"):
                        handle.write("\n")
                    handle.write(".worktrees/\n")
        except OSError:
            pass

    # -- sidebar views (VS Code activity-bar style) ------------------------
    def _select_sidebar_view(self, view: str) -> None:
        """Switch the left-rail view: chats | files | search | git | plan."""
        if view in ("files", "search", "git") and self._explorer_page is None:
            view = "plan"
        if view == "chats":
            self.sidebar_pages.setCurrentWidget(self.sessions_sidebar)
            self._sidebar_view = "chats"
        elif view in ("files", "search", "git"):
            switch = getattr(self._explorer_page, "switch_tab", None)
            if callable(switch):
                switch(view)
            self.sidebar_pages.setCurrentWidget(self._explorer_page)
            self._sidebar_view = view
        elif view == "plan" and hasattr(self, "plan_sidebar"):
            if self._sidebar_view != "plan":
                self._pre_plan_view = self._sidebar_view
            self.sidebar_pages.setCurrentWidget(self.plan_sidebar)
            self._sidebar_view = "plan"
        else:
            # Unknown/legacy views (e.g. "chats") fall back to the default.
            fallback = "files" if self._explorer_page is not None else "plan"
            if fallback != view or view != self._sidebar_view:
                self._select_sidebar_view(fallback)
                return

        plan_toggle = getattr(self, "plan_toggle", None)
        if plan_toggle is not None:
            plan_toggle.blockSignals(True)
            plan_toggle.setChecked(self._sidebar_view == "plan")
            plan_toggle.blockSignals(False)

        # Choosing a view implies the rail should be visible.
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None and not stack.isVisible():
            stack.setVisible(True)
            sidebar_toggle = getattr(self, "sidebar_toggle", None)
            if sidebar_toggle is not None and not sidebar_toggle.isChecked():
                sidebar_toggle.blockSignals(True)
                sidebar_toggle.setChecked(True)
                sidebar_toggle.blockSignals(False)

        self.sidebar_view_changed.emit(self._sidebar_view)

    def select_sidebar_view(self, view: str) -> None:
        """Public entry point used by the shell (palette, rail, shortcuts)."""
        self._select_sidebar_view(view)

    def current_sidebar_view(self) -> str:
        return getattr(self, "_sidebar_view", "files")

    def _build_plan_sidebar(self) -> QWidget:
        """Build the plan sidebar widget (Qoder-style plan panel)."""
        from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, Qt, QVBoxLayout, QWidget

        container = QWidget()
        container.setObjectName("planSidebar")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        # Header
        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel("Plan")
        title.setObjectName("kali-text-strong")
        header.addWidget(title)
        header.addStretch(1)
        layout.addLayout(header)

        # Steps area (scrollable)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.plan_steps_widget = QWidget()
        self.plan_steps_layout = QVBoxLayout(self.plan_steps_widget)
        self.plan_steps_layout.setContentsMargins(0, 0, 0, 0)
        self.plan_steps_layout.setSpacing(4)
        self.plan_steps_layout.addStretch(1)

        scroll.setWidget(self.plan_steps_widget)
        layout.addWidget(scroll, 1)

        # Execute plan button
        self.plan_execute_btn = QPushButton("Execute Plan")
        self.plan_execute_btn.setObjectName("kali-btn-primary-3d")
        self.plan_execute_btn.setToolTip("Switch to Code mode and execute this plan step by step")
        self.plan_execute_btn.clicked.connect(self._execute_active_plan)
        self.plan_execute_btn.setVisible(False)
        layout.addWidget(self.plan_execute_btn)

        return container

    def update_plan_sidebar(self, steps: list[dict]) -> None:
        """Update the plan sidebar with new steps from PlanUpdate event."""
        if not hasattr(self, "plan_steps_layout"):
            return
        while self.plan_steps_layout.count():
            item = self.plan_steps_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        done_count = 0
        for i, step in enumerate(steps):
            content = str(step.get("content") or step.get("title") or step.get("text") or "").strip()
            if not content:
                continue
            status = str(step.get("status", "pending")).lower()
            if status in {"completed", "done"}:
                done_count += 1

            row = QFrame()
            row.setObjectName("planStepRow")
            row.setProperty("state", status)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 4, 6, 4)
            row_layout.setSpacing(6)

            num_label = QLabel(f"{i+1}.")
            num_label.setObjectName("kali-text-muted")
            num_label.setFixedWidth(20)
            row_layout.addWidget(num_label)

            glyph_label = QLabel("")
            glyph_label.setObjectName("kali-chip-3d")
            glyph_label.setProperty("state", status)
            glyph_label.setFixedSize(18, 18)
            step_icon = _plan_step_icon(status)
            if not step_icon.isNull():
                glyph_label.setPixmap(step_icon.pixmap(14, 14))
            row_layout.addWidget(glyph_label)

            content_label = QLabel(content)
            content_label.setWordWrap(True)
            content_label.setObjectName("kali-text")
            row_layout.addWidget(content_label, 1)

            self.plan_steps_layout.addWidget(row)

        total = self.plan_steps_layout.count() - 1  # -1 for stretch
        if total > 0:
            self.plan_execute_btn.setVisible(True)
        else:
            self.plan_execute_btn.setVisible(False)

    def _set_fullscreen(self, on: bool) -> None:
        """Focus mode: the conversation takes the whole window.

        Hides the sessions/plan rail inside the panel and asks the shell to hide
        the navigation rail and status bar via ``fullscreen_toggled``.
        """
        self._fullscreen = bool(on)
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            if on:
                self._pre_fullscreen_sidebar_visible = stack.isVisible()
                stack.setVisible(False)
            else:
                stack.setVisible(
                    getattr(self, "_pre_fullscreen_sidebar_visible", True)
                    and self.sidebar_toggle.isChecked()
                )
        self.fullscreen_toggled.emit(self._fullscreen)

    def _update_strip(self) -> None:
        """Compose the chat header: title left, route · model · status right."""
        title = getattr(self, "header_title", None)
        if title is not None:
            task_title = str(getattr(self, "_kilo_task_title", "") or "").strip()
            title.setText((task_title or "New chat")[:60])
        label = getattr(self, "strip_label", None)
        if label is None:
            return
        parts = ["Kilo CLI"]
        model = self.kilo_model.currentText().strip()
        if model:
            parts.append(model)
        bg = sum(
            1
            for s in getattr(self, "_bg_agents", {}).values()
            if self._bg_agent_running(s)
        )
        if bg:
            parts.append(f"{bg} agent{'s' if bg > 1 else ''} running")
        status = self._kilo_discovery_status
        if status is not None and not status.available:
            parts.append("Kilo CLI missing")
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
        self._hide_streaming_indicator()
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

    def _ensure_fanout(self) -> _SubagentFanOutCard:
        """Ensure the subagent fan-out card exists and is visible."""
        if self._active_fanout is not None:
            return self._active_fanout
        self.empty_card.setVisible(False)
        fanout = _SubagentFanOutCard(parent=self.chat_body)
        # Insert after the active assistant bubble
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, fanout)
        self._active_fanout = fanout
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return fanout

    def _on_fanout_subagent_selected(self, subagent_id: str) -> None:
        """Handle subagent selection from fan-out card."""
        self._set_status(f"Subagent selected: {subagent_id}")
        # Could expand subagent details in a modal or side panel

    def _on_verification_rerun(self) -> None:
        """Handle verification re-run request."""
        self._fix_verification_btn.click()

    def _on_checkpoint_diff(self, checkpoint_id: str) -> None:
        """Show diff for selected checkpoint."""
        self._set_status(f"Showing diff for checkpoint {checkpoint_id}")
        # Could open a diff view modal

    def _on_checkpoint_restore(self, checkpoint_id: str) -> None:
        """Restore selected checkpoint."""
        self._set_status(f"Restoring checkpoint {checkpoint_id}...")
        # Trigger checkpoint restore
        # This would need integration with the checkpoint manager

    # -- streaming indicator (D5/G9) --------------------------------------
    def _show_streaming_indicator(self) -> None:
        self._hide_streaming_indicator()
        label = QLabel("Kilo is working…")
        label.setObjectName("kali-streaming-label")
        idx = -1
        if self._active_assistant is not None:
            idx = self.chat_layout.indexOf(self._active_assistant)
        pos = idx + 1 if idx >= 0 else max(0, self.chat_layout.count() - 1)
        self.chat_layout.insertWidget(pos, label)
        self._streaming_label = label
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _hide_streaming_indicator(self) -> None:
        label = getattr(self, "_streaming_label", None)
        if label is not None:
            self.chat_layout.removeWidget(label)
            label.deleteLater()
        self._streaming_label = None

    def _update_route_chip(self) -> None:
        """Agent pill: active backend, locality dot, and the hidden chip."""
        chip = getattr(self, "route_chip", None)
        agent_btn = getattr(self, "agent_btn", None)
        text, state, pill = "KILO · agent", "warn", "Kilo CLI  ▾"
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
        model = str(self.kilo_model.currentText() or "").strip()
        if not model or model == "default model":
            model = "KALI"
        agent = "Kilo CLI"
        mode = self._mode_label
        self.input.setPlaceholderText(
            f"Ask {model} ({agent} · {mode}) — @ files, / commands, Enter to send"
        )

    def _attach_dropped_files(self, paths: list) -> None:
        """Attach files dropped onto the composer (D4 drag-and-drop)."""
        for path in paths:
            self._attach_mentioned_file(str(path))
        self._update_strip()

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
        bubble.diff_apply_requested.connect(self._on_diff_apply)
        bubble.diff_revert_requested.connect(self._on_diff_revert)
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

    def _ensure_tool_card(
        self,
        tool_id: str,
        title: str,
        detail: str = "",
        *,
        state: str = "running",
    ) -> _ToolCard:
        """Return the card for ``tool_id``, creating it (running, optimistic).

        Start shows a running badge in place; completion calls set_done/
        set_failed to update the same card so multi-step turns don't pile up
        duplicate rows and the UI reacts on the first frame, not the last.
        """
        if not hasattr(self, "_tool_cards"):
            self._tool_cards = {}
        card = self._tool_cards.get(tool_id)
        if card is None:
            label = f"{title} · {state}"
            card = _ToolCard(label, detail, state=state, parent=self.chat_body)
            if self._active_trace is not None:
                self._active_trace.add_event(card)
            else:
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
            self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
            self.transcript.insertPlainText(f"{title}\n")
            self._tool_cards[tool_id] = card
            QTimer.singleShot(0, self._scroll_chat_to_bottom)
        else:
            if state == "running":
                card.set_running(detail)
            elif state == "failed":
                card.set_failed(detail)
            else:
                card.set_done(detail)
        return card

    def _add_diff_card(
        self, title: str, old_text: str, new_text: str, *, file_path: str | None = None,
        on_apply: callable | None = None, on_revert: callable | None = None,
    ) -> _MessageBubble:
        bubble = self._add_bubble("Edit", title, kind="assistant")
        view = DiffView()
        view.apply_theme(self._tokens)
        view.set_diff(old_text, new_text)
        view.setMaximumHeight(260)
        bubble.add_widget(view)

        # Apply/Revert buttons row
        if file_path or on_apply or on_revert:
            from aura.ui.qt import QHBoxLayout, QPushButton, QWidget
            btn_row = QWidget()
            btn_layout = QHBoxLayout(btn_row)
            btn_layout.setContentsMargins(0, 8, 0, 0)
            btn_layout.setSpacing(8)

            if on_apply:
                apply_btn = QPushButton("Apply")
                apply_btn.setObjectName("kali-btn-primary-3d")
                apply_btn.clicked.connect(lambda: on_apply(file_path, new_text))
                btn_layout.addWidget(apply_btn)

            if on_revert:
                revert_btn = QPushButton("Revert")
                revert_btn.setObjectName("kali-btn-ghost-3d")
                revert_btn.clicked.connect(lambda: on_revert(file_path))
                btn_layout.addWidget(revert_btn)

            btn_layout.addStretch(1)
            bubble.add_widget(btn_row)

        self._route_to_trace(bubble)
        return bubble

    def _add_code_card(self, title: str, text: str) -> _MessageBubble:
        bubble = self._add_bubble("Code", title, kind="assistant")
        block = _CodeBlock(title, text[:12000], parent=bubble)
        block.insert_requested.connect(self.code_insert_requested.emit)
        bubble.add_widget(block)
        self._route_to_trace(bubble)
        return bubble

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


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
