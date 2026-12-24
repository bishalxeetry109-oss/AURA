"""Main application window."""
from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aura.ai.model_capabilities import ModelCapabilityStore
from aura.branding import APP_DISPLAY_NAME, APP_TAGLINE
from aura.core.config import AppConfig
from aura.core.context_budget import MAX_INDEX_FILES, WorkspaceIndex, format_bytes, workspace_index_stats
from aura.core.lsp_client import language_id_for_path
from aura.core.permissions import MODE_LABELS, normalize_mode
from aura.core.state import AppState
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.dialogs.model_dialog import ModelDialog
from aura.ui.qt import (
    QAction,
    QActionGroup,
    QApplication,
    QByteArray,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFileSystemWatcher,
    QFrame,
    QHBoxLayout,
    QIcon,
    QImage,
    QInputDialog,
    QKeySequence,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QObject,
    QPainter,
    QPixmap,
    QRectF,
    QRunnable,
    QStackedWidget,
    Qt,
    QTabWidget,
    QThread,
    QThreadPool,
    QTimer,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.widgets.activity_panel import ActivityPanel
from aura.ui.widgets.automation_panel import AutomationPanel
from aura.ui.widgets.changes_panel import ChangesPanel
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.checks_panel import ChecksPanel
from aura.ui.widgets.command_palette import CommandPalette, QuickOpenDialog
from aura.ui.widgets.context_sidebar import ContextSidebar
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT, TAB_SEARCH, ExplorerPanel
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.git_panel import GitPanel
from aura.ui.widgets.local_models_panel import LocalModelsPanel
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.preview_panel import PreviewPanel
from aura.ui.widgets.project_explorer import ProjectExplorer
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.session_history import SessionHistoryPage
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.spatial_map import SpatialArchitectureWidget
from aura.ui.widgets.terminal_panel import TerminalPanel

try:
    from PySide6.QtSvg import QSvgRenderer  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtSvg import QSvgRenderer  # type: ignore
    except Exception:
        QSvgRenderer = None  # type: ignore

try:
    from PySide6.QtGui import QShortcut  # type: ignore
    from PySide6.QtWidgets import QSplitter  # type: ignore
except Exception:  # pragma: no cover - PyQt6 fallback
    try:
        from PyQt6.QtGui import QShortcut  # type: ignore
        from PyQt6.QtWidgets import QSplitter  # type: ignore
    except Exception:
        QSplitter = None  # type: ignore
        QShortcut = None  # type: ignore
from aura.ui.theme.tokens import LAYOUT, PANEL, build_qss, resolve_theme, tokens_for


class _CommitMsgWorkerSignals(QObject):
    done = Signal(str)
    failed = Signal(str)


class _CommitMsgWorker(QRunnable):
    """One-shot LLM call that turns a git diff into a commit message."""

    def __init__(self, base_url: str, model: str, api_key: str, diff_text: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.diff_text = diff_text
        self.signals = _CommitMsgWorkerSignals()

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            import httpx

            prompt = (
                "Write one concise git commit message for this diff. "
                "Imperative mood, max 72 characters, no quotes. "
                "Reply with the message only.\n\n"
                + self.diff_text[:12000]
            )
            url = self.base_url.rstrip("/")
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            if url.endswith("/v1") or "/v1/" in url or "api.openai.com" in url:
                response = httpx.post(
                    f"{url}/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 60,
                    },
                    headers=headers,
                    timeout=90,
                )
                message = response.json()["choices"][0]["message"]["content"]
            else:
                response = httpx.post(
                    f"{url}/api/generate",
                    json={"model": self.model, "prompt": prompt, "stream": False},
                    timeout=120,
                )
                message = response.json().get("response", "")
            self.signals.done.emit(message)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")



class _InlineEditWorker(QRunnable):
    """One-shot LLM call that applies an instruction to a code selection."""

    def __init__(self, base_url: str, model: str, api_key: str, instruction: str, code: str) -> None:
        super().__init__()
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.instruction = instruction
        self.code = code
        self.signals = _CommitMsgWorkerSignals()

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            import httpx

            prompt = (
                "Apply this instruction to the code. Return ONLY the full "
                "replacement code with no explanations and no markdown fences."
                f"\n\nInstruction: {self.instruction}\n\nCurrent code:\n{self.code[:8000]}"
            )
            url = self.base_url.rstrip("/")
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            if url.endswith("/v1") or "/v1/" in url or "api.openai.com" in url:
                response = httpx.post(
                    f"{url}/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 1200,
                    },
                    headers=headers,
                    timeout=120,
                )
                result = response.json()["choices"][0]["message"]["content"]
            else:
                response = httpx.post(
                    f"{url}/api/generate",
                    json={"model": self.model, "prompt": prompt, "stream": False},
                    timeout=180,
                )
                result = response.json().get("response", "")
            cleaned = result.strip()
            if cleaned.startswith(chr(96) * 3):
                lines = cleaned.splitlines()
                if lines and lines[0].startswith(chr(96) * 3):
                    lines = lines[1:]
                if lines and lines[-1].startswith(chr(96) * 3):
                    lines = lines[:-1]
                cleaned = chr(10).join(lines)
            self.signals.done.emit(cleaned)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")

_PROVIDER_HEALTH_TIMEOUT_SECONDS = 8.0

# VS Code-style outline icons (Feather-style 24x24 stroke paths) rendered to
# QIcons and tinted with the theme's muted text color.
_RAIL_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</svg>'
)
_RAIL_ICONS: dict[str, str] = {
    # Agent chat (message circle)
    "agent": (
        '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 '
        '8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 '
        '8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>'
    ),
    # Explorer (file with folded corner)
    "files": (
        '<path d="M13 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/>'
        '<polyline points="13 2 13 9 20 9"/>'
    ),
    # Search (magnifier)
    "search": (
        '<circle cx="11" cy="11" r="8"/>'
        '<line x1="21" y1="21" x2="16.65" y2="16.65"/>'
    ),
    # Git (branch)
    "git": (
        '<line x1="6" y1="3" x2="6" y2="15"/>'
        '<circle cx="18" cy="6" r="3"/>'
        '<circle cx="6" cy="18" r="3"/>'
        '<path d="M18 9a9 9 0 0 1-9 9"/>'
    ),
    # Plan (clipboard with check)
    "plan": (
        '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>'
        '<rect x="8" y="2" width="8" height="4" rx="1" ry="1"/>'
        '<path d="M9 12.5l2 2 4-4.5"/>'
    ),
    # Models (cpu)
    "models": (
        '<rect x="4" y="4" width="16" height="16" rx="2"/>'
        '<rect x="9" y="9" width="6" height="6"/>'
        '<line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/>'
        '<line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/>'
        '<line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/>'
        '<line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/>'
    ),
    # History (clock)
    "history": (
        '<circle cx="12" cy="12" r="10"/>'
        '<polyline points="12 6 12 12 16 14"/>'
    ),
    # Command palette (⌘)
    "palette": (
        '<path d="M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z"/>'
    ),
    # Theme cycle (moon)
    "theme": '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    # Privacy (shield)
    "privacy": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    # Settings (gear)
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/>'
    ),
}
# Text fallbacks used only if SVG rendering is unavailable.
_RAIL_ICON_GLYPHS = {
    "agent": "◈", "files": "▣", "search": "⌕", "git": "⑂", "plan": "☰",
    "models": "◉", "history": "≡", "palette": "⌘", "theme": "◐",
    "privacy": "⛨", "settings": "⚙",
}


def _rail_icon(name: str, color: str = "#8b8e96") -> QIcon:
    """Render a named rail icon to a QIcon tinted ``color``."""
    if QSvgRenderer is None:
        return QIcon()
    body = _RAIL_ICONS.get(name, "")
    svg = _RAIL_ICON_SVG.replace("{color}", color).replace("{body}", body)
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        return QIcon()
    image = QImage(48, 48, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, 48, 48))
    painter.end()
    return QIcon(QPixmap.fromImage(image))


class _ProviderHealthSignals(QObject):
    completed = Signal(bool, str)


_ACTIVE_PROVIDER_HEALTH_SIGNALS: set[_ProviderHealthSignals] = set()
_PROVIDER_HEALTH_SIGNALS_LOCK = threading.Lock()


class _ProviderHealthWorker(QRunnable):
    def __init__(
        self, list_models: Callable[[], Awaitable[list[Any]]]
    ) -> None:
        super().__init__()
        self._list_models = list_models
        self.signals = _ProviderHealthSignals()
        self._cancelled = False
        self._signal_lock = threading.Lock()
        with _PROVIDER_HEALTH_SIGNALS_LOCK:
            _ACTIVE_PROVIDER_HEALTH_SIGNALS.add(self.signals)

    def cancel(self) -> None:
        with self._signal_lock:
            self._cancelled = True

    def run(self) -> None:
        from aura.ai.http_pool import run_async
        from aura.ai.model_manager import ModelConnectionError

        try:
            models = run_async(
                asyncio.wait_for(
                    self._list_models(),
                    timeout=_PROVIDER_HEALTH_TIMEOUT_SECONDS,
                )
            )
            detail = f"{len(models)} models available"
            result = (True, detail)
        except ModelConnectionError as exc:
            result = (False, str(exc))
        except TimeoutError:
            result = (
                False,
                f"Provider health check timed out after "
                f"{_PROVIDER_HEALTH_TIMEOUT_SECONDS:g} seconds",
            )
        except Exception as exc:
            result = (False, f"{type(exc).__name__}: {exc}")
        try:
            with self._signal_lock:
                if not self._cancelled:
                    try:
                        self.signals.completed.emit(*result)
                    except RuntimeError:
                        pass  # window (signal source) was deleted mid-check
        finally:
            with _PROVIDER_HEALTH_SIGNALS_LOCK:
                _ACTIVE_PROVIDER_HEALTH_SIGNALS.discard(self.signals)


class _PrewarmWorker(QRunnable):
    """Silent Ollama load (keep_alive=-1) so the first prompt skips model load."""

    def __init__(self, base_url: str, model: str) -> None:
        super().__init__()
        self._base_url = base_url
        self._model = model

    def run(self) -> None:
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            OllamaRuntimeManager(self._base_url).load_model(self._model, keep_alive="-1")
        except Exception:
            pass


class _IndexFileWorker(QRunnable):
    """Incrementally re-indexes one saved file in the symbol store."""

    def __init__(self, root: str, path: str) -> None:
        super().__init__()
        self._root = root
        self._path = path

    def run(self) -> None:
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import SymbolIndex

            SymbolIndex(data_dir() / "symbols.db").index_file(self._root, self._path)
        except Exception:
            pass


class _WatchIndexSignals(QObject):
    done = Signal()


class _WatchIndexWorker(QRunnable):
    """Re-index symbols after external workspace changes.

    ``paths`` lists changed files; an empty list means a directory-level
    event where the exact file is unknown, so a full Merkle diff runs.
    """

    def __init__(self, root: str, paths: list[str]) -> None:
        super().__init__()
        self._root = root
        self._paths = paths
        self.signals = _WatchIndexSignals()

    def run(self) -> None:
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import _LANG_BY_SUFFIX, SymbolIndex, _is_secret

            index = SymbolIndex(data_dir() / "symbols.db")
            base = Path(self._root).resolve()
            if not self._paths:
                index.index_merkle(base)
            else:
                touched = False
                for raw in self._paths:
                    path = Path(raw)
                    if not path.is_absolute():
                        path = base / raw
                    if not path.exists():
                        if index.remove_file(base, path):
                            touched = True
                        continue
                    if path.suffix.lower() not in _LANG_BY_SUFFIX or _is_secret(path.name):
                        continue
                    if index.index_file(base, path, rebuild_fts=False):
                        touched = True
                if touched:
                    index.rebuild_fts()
        except Exception:
            pass
        finally:
            self.signals.done.emit()


_WATCH_MAX_DIRS = 800
_WATCH_MAX_FILES = 2500


class _WorkspaceWatcher(QObject):
    """QFileSystemWatcher wrapper that reports debounced workspace changes.

    The watcher is not recursive, so every non-ignored directory (capped) and
    every indexable source file is subscribed. ``files_changed`` emits a list
    of changed paths; an empty list means "rescan everything" (a directory
    event where the exact entry is unknown).
    """

    files_changed = Signal(list)

    def __init__(self, parent: QObject | None = None, *, debounce_ms: int = 400) -> None:
        super().__init__(parent)
        self._fs = QFileSystemWatcher(self)
        self._fs.directoryChanged.connect(self._on_directory_changed)
        self._fs.fileChanged.connect(self._on_file_changed)
        self._root: Path | None = None
        self._pending: set[str] = set()
        self._pending_rescan = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(debounce_ms)
        self._timer.timeout.connect(self._flush)

    # -- public API ----------------------------------------------------
    def watch(self, root) -> None:
        self.stop()
        base = Path(root).resolve()
        if not base.is_dir():
            return
        self._root = base
        self._add_tree(base)

    def stop(self) -> None:
        self._timer.stop()
        self._pending.clear()
        self._pending_rescan = False
        watched = self._fs.files() + self._fs.directories()
        if watched:
            self._fs.removePaths(watched)
        self._root = None

    # -- internals -----------------------------------------------------
    def _indexable(self, path: Path) -> bool:
        from aura.core.symbol_index import _LANG_BY_SUFFIX, _is_secret

        return (
            path.is_file()
            and path.suffix.lower() in _LANG_BY_SUFFIX
            and not _is_secret(path.name)
        )

    def _add_tree(self, base: Path) -> None:
        from aura.core.project_index import IGNORE_DIRS

        dirs: list[Path] = []
        files: list[Path] = []
        stack = [base]
        while stack and len(dirs) < _WATCH_MAX_DIRS and len(files) < _WATCH_MAX_FILES:
            current = stack.pop()
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name)
            except OSError:
                continue
            dirs.append(current)
            for entry in entries:
                if entry.is_dir():
                    if entry.name not in IGNORE_DIRS and len(dirs) < _WATCH_MAX_DIRS:
                        stack.append(entry)
                elif len(files) < _WATCH_MAX_FILES and self._indexable(entry):
                    files.append(entry)
        paths = [str(p) for p in dirs] + [str(p) for p in files]
        if paths:
            self._fs.addPaths(paths)

    def _on_directory_changed(self, path: str) -> None:
        # A directory event does not identify the changed entry; schedule a
        # Merkle rescan. Also pick up newly created subdirectories.
        self._pending_rescan = True
        self._arm_timer()
        changed = Path(path)
        if self._root is not None and changed.is_dir():
            try:
                for child in changed.iterdir():
                    if child.is_dir() and str(child) not in self._fs.directories():
                        self._add_tree(child)
                        break
            except OSError:
                pass

    def _on_file_changed(self, path: str) -> None:
        target = Path(path)
        if not target.exists():
            self._pending.add(path)
        elif self._root is not None and self._indexable(target):
            self._pending.add(path)
            # Some platforms drop file watches after a modification.
            if path not in self._fs.files():
                self._fs.addPath(path)
        self._arm_timer()

    def _arm_timer(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def _flush(self) -> None:
        if self._pending_rescan:
            self._pending_rescan = False
            self._pending.clear()
            self.files_changed.emit([])
            return
        if self._pending:
            paths = sorted(self._pending)
            self._pending.clear()
            self.files_changed.emit(paths)


class _AutomationWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, engine, workflow, trigger_type=None):
        super().__init__()
        self.engine = engine
        self.workflow = workflow
        self.trigger_type = trigger_type

    def run(self):
        try:
            run = self.engine.run_workflow(self.workflow, trigger_type=self.trigger_type)
            self.finished.emit(run)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MainWindow(QMainWindow):
    # Emitted from worker threads when background scans finish.
    _workspace_index_ready = Signal()
    _reindex_finished = Signal(int)
    _repo_rules_generated = Signal(str)

    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setMinimumSize(LAYOUT["min_window_width"], LAYOUT["min_window_height"])
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._drag_pos = None
        self._current_workspace = "editor"
        self._provider_health_worker: _ProviderHealthWorker | None = None
        self._automation_thread: QThread | None = None
        self._automation_worker: _AutomationWorker | None = None
        self._settings_dock_visibility: dict[QDockWidget, bool] | None = None
        self._settings_return_workspace = "agent"
        self._workspace_index_cache: dict[str, WorkspaceIndex] = {}
        self._workspace_index_pending: set[str] = set()
        self._reindex_quiet = False
        self._reindex_error = ""
        self._workspace_watcher = _WorkspaceWatcher(self)
        self._workspace_watcher.files_changed.connect(self._on_workspace_files_changed)
        self._watch_index_worker: _WatchIndexWorker | None = None
        self._lsp_supervisor = None
        self.resize(state.config_service.config.window.width, state.config_service.config.window.height)
        if state.config_service.config.window.maximized:
            self.showMaximized()
        self._build_widgets()
        self._build_header()
        self._build_rail()
        self._build_titlebar()
        self._build_docks()
        self._build_menu()
        self._connect_events()
        self._workspace_index_ready.connect(self._refresh_context)
        self._reindex_finished.connect(self._on_reindex_finished)
        self._repo_rules_generated.connect(self._on_repo_rules_generated)
        self._apply_window_icon()
        self._apply_theme()
        self._apply_settings()
        self._select_workspace("agent")
        self._restore_last_workspace()
        self._start_automation_scheduler()
        self._shell_sized = False
        self.statusBar().showMessage("Ready", 3000)
        # Probe provider health after the window is shown so the health chip
        # reflects the real connection state from the start.
        QTimer.singleShot(500, self._check_provider_health)
        QTimer.singleShot(1500, self._prewarm_model)

    def _on_file_saved_reindex(self, path: str) -> None:
        try:
            root = str(self.state.workspace.root or "")
            if root and path:
                QThreadPool.globalInstance().start(_IndexFileWorker(root, path))
        except Exception:
            pass

    def _on_workspace_files_changed(self, paths: list) -> None:
        """External file change: incrementally re-index symbols in background."""
        try:
            root = str(self.state.workspace.root or "")
            if not root or self._watch_index_worker is not None:
                return
            worker = _WatchIndexWorker(root, list(paths or []))
            worker.signals.done.connect(self._on_watch_index_done)
            self._watch_index_worker = worker
            QThreadPool.globalInstance().start(worker)
            # Keep workspace LSP servers in sync so agent edits to unopened
            # files still produce diagnostics.
            supervisor = getattr(self, "_lsp_supervisor", None)
            if supervisor is not None and paths:
                from aura.core.lsp_supervisor import MAX_SYNC_FILES

                for raw in list(paths)[:MAX_SYNC_FILES]:
                    try:
                        supervisor.sync_file(raw)
                    except Exception:
                        pass
        except Exception:
            pass

    def _restart_lsp_supervisor(self, root) -> None:
        """(Re)start workspace language servers for the newly opened root."""
        old = getattr(self, "_lsp_supervisor", None)
        if old is not None:
            try:
                old.shutdown()
            except Exception:
                pass
        try:
            from aura.core.lsp_supervisor import WorkspaceLSP

            supervisor = WorkspaceLSP(root)
            supervisor.start()
            self._lsp_supervisor = supervisor
        except Exception:
            self._lsp_supervisor = None

    def _lsp_diagnostics_text(self, *, limit: int = 40, max_chars: int = 4000) -> str:
        """Merged LSP diagnostics: workspace servers + open-editor clients."""
        from aura.core.lsp_supervisor import format_diagnostic_rows

        rows: list[dict] = []
        seen: set[tuple] = set()

        def _add(row: dict) -> None:
            key = (row.get("path"), row.get("line"), row.get("message"))
            if key not in seen:
                seen.add(key)
                rows.append(row)

        supervisor = getattr(self, "_lsp_supervisor", None)
        if supervisor is not None:
            try:
                for row in supervisor.diagnostics(limit=limit):
                    _add(row)
            except Exception:
                pass
        try:
            for group in self._editor_groups():
                for row in group.workspace_diagnostics(limit=limit):
                    _add(row)
        except Exception:
            pass
        rows.sort(key=lambda r: (r.get("severity", 1) != 1, str(r.get("path")), r.get("line", 0)))
        return format_diagnostic_rows(rows, max_chars=max_chars)

    def _on_watch_index_done(self) -> None:
        self._watch_index_worker = None
        # Keep git/branch indicators fresh after external edits too.
        try:
            self._update_branch_label()
            refresh = getattr(self.chat_panel, "_refresh_git_strip", None)
            if callable(refresh):
                refresh()
        except Exception:
            pass

    def _prewarm_model(self) -> None:
        try:
            ai = self.state.config_service.config.ai
            if not getattr(ai, "prewarm_on_startup", True):
                return
            kilo_model = str(self.state.config_service.config.kilo.default_model or "").strip()
            model = str(ai.model_name or "").strip() or kilo_model
            if model.startswith("ollama/"):
                model = model[len("ollama/"):]
            if not model:
                return
            if str(ai.provider or "ollama").lower() not in {"ollama", "ollama_v1", ""}:
                return
            base_url = str(ai.base_url or "").strip() or "http://127.0.0.1:11434"
            QThreadPool.globalInstance().start(_PrewarmWorker(base_url, model))
        except Exception:
            pass

    def _apply_window_icon(self) -> None:
        icon_path = Path(__file__).resolve().parent / "assets" / "kali.svg"
        if icon_path.exists():
            try:
                from aura.ui.qt import QIcon

                self.setWindowIcon(QIcon(str(icon_path)))
            except Exception:
                pass

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if not self._shell_sized:
            self._shell_sized = True
            # Apply after the first layout pass so Qt keeps the dock widths.
            QTimer.singleShot(0, self._apply_shell_sizes)
            self._apply_shell_sizes()

    def _apply_shell_sizes(self) -> None:
        """Apply token widths to the visible shell docks."""
        # Explorer dock no longer exists; removed.
        pass

    def _build_widgets(self) -> None:
        self.editor_tabs = EditorTabs(self)
        split_btn = QToolButton(self.editor_tabs)
        split_btn.setObjectName("splitOpenButton")
        split_btn.setToolTip("Split editor (Ctrl+\\)")
        split_btn.setAutoRaise(True)
        split_btn.setFixedSize(20, 20)
        split_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        split_btn.clicked.connect(self._toggle_split_editor)
        split_icon = ui_icon("split", self._rail_icon_color(), size=14)
        if not split_icon.isNull():
            split_btn.setIcon(split_icon)
        else:
            split_btn.setText(chr(0x25EB))
        self.editor_tabs.setCornerWidget(split_btn, Qt.Corner.TopRightCorner)
        self.settings_workspace = SettingsWorkspace(
            self.state.config_service.config,
            self,
            mcp_manager=getattr(self.state, "mcp_manager", None),
        )
        self.workspace_stack = QStackedWidget(self)
        # VS Code parity: split-editor support. Group B stays hidden until
        # the user splits (Ctrl+\ or the View command).
        self.editor_tabs_b = EditorTabs(self)
        self.editor_tabs_b.setObjectName("editorTabsB")
        close_split_btn = QToolButton(self.editor_tabs_b)
        close_split_btn.setObjectName("splitCloseButton")
        close_split_btn.hide()
        close_split_btn.setText("✕")
        close_split_btn.setToolTip("Open group B (Ctrl+\\)")
        close_split_btn.setAutoRaise(True)
        close_split_btn.setFixedSize(18, 18)
        close_split_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_split_btn.clicked.connect(self._toggle_split_editor)
        self.editor_tabs_b.setCornerWidget(close_split_btn, Qt.Corner.TopRightCorner)
        self._split_close_btn = close_split_btn
        self.editor_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.editor_splitter.setObjectName("editorSplitter")
        self.editor_splitter.setChildrenCollapsible(False)
        self.editor_splitter.addWidget(self.editor_tabs)
        self.editor_splitter.addWidget(self.editor_tabs_b)
        self.editor_tabs_b.hide()
        self.editor_split_container = QWidget(self)
        self.editor_split_container.setObjectName("editorSplitContainer")
        split_lay = QVBoxLayout(self.editor_split_container)
        split_lay.setContentsMargins(0, 0, 0, 0)
        split_lay.setSpacing(0)
        split_lay.addWidget(self.editor_splitter)
        self.workspace_stack.addWidget(self.editor_split_container)
        if QShortcut is not None:
            self._split_shortcut = QShortcut(QKeySequence("Ctrl+\\"), self)
            self._split_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._split_shortcut.activated.connect(self._toggle_split_editor)
        self.workspace_stack.addWidget(self.settings_workspace)

        # Wrap the stack + titlebar so the frameless titlebar sits above the
        # central content area and pushes content down by its height.
        self.titlebar = QFrame(self)
        self.titlebar.setObjectName("kali-titlebar")
        self.titlebar.setFixedHeight(32)

        self._shell_container = QWidget(self)
        self._shell_container.setObjectName("shellContainer")
        shell_layout = QVBoxLayout(self._shell_container)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(self.titlebar)
        shell_layout.addWidget(self.workspace_stack, 1)
        self.setCentralWidget(self._shell_container)
        self.settings_workspace.settings_saved.connect(self._save_settings)
        self.settings_workspace.cancel_requested.connect(self._cancel_settings)
        self.settings_workspace.model_requested.connect(self.open_model_dialog)

        self.explorer = ProjectExplorer(self)
        self.terminal = TerminalPanel(self.state.process_supervisor, self)
        self.output_panel = OutputPanel(self)
        self.checks_panel = ChecksPanel(self)
        self.git_panel = GitPanel(self)
        self.search_panel = SearchPanel(self)
        self.explorer_panel = ExplorerPanel(self.explorer, self.search_panel, self.git_panel, self)
        self.chat_panel = ChatPanel(self.state, self, explorer_panel=self.explorer_panel)
        self.chat_panel.set_lsp_diagnostics_provider(self._lsp_diagnostics_text)
        self.activity_panel = ActivityPanel(self)
        self.automation_panel = AutomationPanel(self.state, self)
        self.preview_panel = PreviewPanel(self)
        self.spatial_widget = SpatialArchitectureWidget(self)
        self.context_sidebar = ContextSidebar(self)
        self.local_models_panel = LocalModelsPanel(self)
        cfg = self.state.config_service.config
        if cfg.ai.base_url:
            self.local_models_panel.set_base_url(cfg.ai.base_url)
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        if root:
            self.local_models_panel.set_workspace_root(root)
        self.changes_panel = ChangesPanel(
            self.state.storage,
            root,
            self,
        )
        self._build_workspace_pages()
        self._build_status_bar()

    def _build_workspace_pages(self) -> None:
        """Central pages: editor, models, history and settings.

        Cursor-style shell: the agent chat lives in a right-hand dock
        (see _build_docks); the workspace stack holds the editor (default),
        the models page, the session history page and settings.
        """
        self.sessions_sidebar = self.chat_panel.sessions_sidebar
        self.sessions_sidebar.session_selected.connect(self._on_session_selected)
        self.sessions_sidebar.new_session_requested.connect(self._on_new_session)
        # Cursor layout: the agent chat lives in a right-hand dock next to
        # the editor (built in _build_docks), not as a full-screen page.
        self.agent_page = None

        # Web-parity views: a dedicated Ollama & Kilo models page and a
        # full-page session history with search, filters and JSON import.
        self.models_page = QWidget(self)
        models_layout = QVBoxLayout(self.models_page)
        models_layout.setContentsMargins(0, 0, 0, 0)
        models_layout.setSpacing(0)
        self.local_models_panel.setObjectName("modelsPagePanel")
        models_layout.addWidget(self.local_models_panel)
        self.workspace_stack.addWidget(self.models_page)

        self.history_page = SessionHistoryPage(self)
        self.history_page.open_session.connect(self._on_history_session_open)
        self.history_page.new_session_requested.connect(self._on_new_session)
        self.workspace_stack.addWidget(self.history_page)

        self.settings_page = QWidget(self)
        page_layout = QVBoxLayout(self.settings_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        page_layout.addWidget(self.settings_workspace)
        self.workspace_stack.addWidget(self.settings_page)

    # -- navigation ------------------------------------------------------
    def _build_header(self) -> None:
        """Qoder-style shell: no header bar.

        View switching lives in the left activity rail, model/permission
        controls live inside the agent chat panel, project and health state
        live in the status bar, and everything else is reachable from the
        menu bar and command palette.
        """
        self.chat_panel.permission_mode_changed.connect(self._set_permission_mode)

    def _build_titlebar(self) -> None:
        """Cursor-style frameless titlebar: app mark + title + window controls.

        Sits above the left activity rail and spans the full window width.
        Provides drag-to-move and min/maximize/close since the OS titlebar
        is removed (FramelessWindowHint).
        """
        self.titlebar.setFixedHeight(32)

        lay = QHBoxLayout(self.titlebar)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(8)

        # App mark + title
        self.title_icon = QLabel("K")
        self.title_icon.setObjectName("kali-title-icon")
        self.title_icon.setFixedSize(20, 20)
        self.title_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title_icon)

        self.title_label = QLabel(APP_DISPLAY_NAME)
        self.title_label.setObjectName("kali-title-label")
        lay.addWidget(self.title_label)
        lay.addStretch(1)

        # Window controls
        self.btn_min = QToolButton()
        self.btn_min.setObjectName("kali-win-btn")
        self.btn_min.setText("─")
        self.btn_min.setFixedSize(32, 32)
        self.btn_min.setToolTip("Minimize")
        self.btn_min.clicked.connect(self.showMinimized)
        lay.addWidget(self.btn_min)

        self.btn_max = QToolButton()
        self.btn_max.setObjectName("kali-win-btn")
        self.btn_max.setText("□")
        self.btn_max.setFixedSize(32, 32)
        self.btn_max.setToolTip("Maximize")
        self.btn_max.clicked.connect(self._toggle_maximize)
        lay.addWidget(self.btn_max)

        self.btn_close = QToolButton()
        self.btn_close.setObjectName("kali-win-close")
        self.btn_close.setText("✕")
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setToolTip("Close")
        self.btn_close.clicked.connect(self.close)
        lay.addWidget(self.btn_close)

        self.titlebar.raise_()

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # -- frameless drag support -------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._titlebar_hit(event.pos()):
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def _titlebar_hit(self, pos) -> bool:
        """True if ``pos`` is within the titlebar bounds (for drag initiation)."""
        if not hasattr(self, "titlebar"):
            return False
        tb = self.titlebar
        return tb.geometry().contains(pos)

    def _build_rail(self) -> None:
        """VS Code-style activity bar: views on top, utilities at the bottom.

        Top: app logo, the Agent workspace, the sidebar views (Files,
        Search, Git, Plan) and the Models/History workspaces. Bottom:
        command palette, theme cycle, privacy toggle and settings.
        """
        rail = QToolBar("Navigation", self)
        rail.setObjectName("navRail")
        rail.setMovable(False)
        rail.setFloatable(False)
        rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        rail.setFixedWidth(PANEL["rail"])
        rail_layout = rail.layout()
        if rail_layout is not None:
            rail_layout.setContentsMargins(4, 6, 4, 6)
            rail_layout.setSpacing(4)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, rail)
        self.nav_rail = rail
        self._rail_buttons: dict[str, QToolButton] = {}
        self._rail_view_buttons: dict[str, QToolButton] = {}
        self._rail_icon_buttons: list[QToolButton] = []

        def spacer() -> None:
            pad = QWidget()
            pad.setObjectName("railSpacer")
            pad.setFixedWidth(PANEL["rail"] - 10)
            rail.addWidget(pad)

        def separator() -> None:
            sep = QFrame()
            sep.setObjectName("railSeparator")
            sep.setFixedSize(PANEL["rail"] - 18, 1)
            rail.addWidget(sep)

        def style_icon_button(btn: QToolButton, icon_name: str) -> None:
            glyph = _RAIL_ICON_GLYPHS.get(icon_name, "")
            icon = _rail_icon(icon_name, self._rail_icon_color())
            if icon.isNull():
                btn.setText(glyph)
            else:
                btn.setIcon(icon)
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
                btn.setProperty("railIcon", icon_name)
                self._rail_icon_buttons.append(btn)

        def add_button(label: str, icon_name: str, tip: str, key: str) -> QToolButton:
            btn = QToolButton()
            btn.setObjectName("railButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAccessibleDescription(label)
            size = PANEL["rail_button"]
            btn.setFixedSize(size, size)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            style_icon_button(btn, icon_name)
            btn.clicked.connect(lambda _checked=False, k=key: self._select_workspace(k))
            rail.addWidget(btn)
            self._rail_buttons[key] = btn
            return btn

        def add_view_button(label: str, icon_name: str, tip: str, view: str) -> QToolButton:
            """Activity-bar button that opens a sidebar view on the agent page."""
            btn = QToolButton()
            btn.setObjectName("railButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setAccessibleDescription(label)
            size = PANEL["rail_button"]
            btn.setFixedSize(size, size)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            style_icon_button(btn, icon_name)
            btn.clicked.connect(lambda _checked=False, v=view: self._open_sidebar_view(v))
            rail.addWidget(btn)
            self._rail_view_buttons[view] = btn
            return btn

        def add_action_button(label: str, icon_name: str, tip: str, callback, checkable: bool = False) -> QToolButton:
            btn = QToolButton()
            btn.setObjectName("railButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            size = PANEL["rail_button"]
            btn.setFixedSize(size, size)
            btn.setCheckable(checkable)
            btn.setAutoRaise(True)
            style_icon_button(btn, icon_name)
            btn.clicked.connect(callback)
            rail.addWidget(btn)
            return btn

        logo = QToolButton()
        logo.setObjectName("railLogo")
        logo.setText("K")
        logo.setToolTip(f"{APP_DISPLAY_NAME} — Agent workspace")
        logo.setFixedSize(28, 28)
        logo.clicked.connect(lambda: self._select_workspace("agent"))
        rail.addWidget(logo)

        spacer()
        add_button("Agent", "agent", "Agent workspace (Ctrl+Shift+A)", "agent")
        separator()
        add_view_button("Files", "files", "Explorer (Ctrl+Shift+E)", "files")
        add_view_button("Search", "search", "Search in files", "search")
        self._rail_git_button = add_view_button("Git", "git", "Source control", "git")
        add_view_button("Plan", "plan", "Agent plan", "plan")
        separator()
        add_button("Models", "models", "Ollama & Kilo models", "models")
        add_button("History", "history", "Session history", "history")
        spacer()
        self.palette_button = add_action_button(
            "Palette", "palette", "Command Palette (Ctrl+K)", self.show_command_palette
        )
        self.theme_button = add_action_button("Theme", "theme", "Cycle theme", self._cycle_theme)
        self.privacy_button = add_action_button(
            "Privacy", "privacy", "Toggle local-only privacy", self._toggle_privacy_mode, checkable=True
        )
        add_button("Settings", "settings", "Settings", "settings")
        self._update_privacy_button()

        # Pending-changes badge on the Git activity icon (VS Code parity).
        self._rail_git_badge = QLabel(self._rail_git_button)
        self._rail_git_badge.setObjectName("railBadge")
        self._rail_git_badge.setFixedSize(16, 16)
        self._rail_git_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rail_git_badge.move(24, 24)
        self._rail_git_badge.hide()

    # -- workspace switching -------------------------------------------
    def _select_workspace(self, key: str) -> None:
        """Switch the visible workspace page and refresh the context state."""
        # Leaving the agent page always exits chat focus mode so the rail
        # and status bar come back for navigation.
        expand_btn = getattr(self.chat_panel, "expand_btn", None)
        if key != "agent" and expand_btn is not None and expand_btn.isChecked():
            expand_btn.setChecked(False)
        if key == "settings":
            self._show_settings_workspace()
            for name, button in self._rail_buttons.items():
                button.setChecked(name == key)
            self._sync_dock_rail()
            return
        if self._current_workspace == "settings":
            self._leave_settings()
        self._current_workspace = key
        if key == "agent":
            # Cursor layout: the agent chat is a right-hand dock; the editor
            # stays visible as the central widget.
            self._show_chat_dock(True)
            self._refresh_sessions_sidebar()
            self.chat_panel.input.setFocus()
        elif key == "models":
            self.workspace_stack.setCurrentWidget(self.models_page)
            self.local_models_panel.refresh()
        elif key == "history":
            self.workspace_stack.setCurrentWidget(self.history_page)
            self._refresh_sessions_sidebar()
        elif key in ("repository", "git"):
            # VS Code parity: Files and Git are tabs of the left Explorer
            # sidebar, so these rail entries open the sidebar on that tab.
            self._show_explorer_dock(True)
            self.explorer_panel.switch_tab("git" if key == "git" else "files")
        else:
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
            if key == "editor":
                self.editor_tabs.setFocus()

        for name, button in self._rail_buttons.items():
            button.setChecked(name == self._current_workspace)
        self._sync_dock_rail()
        self._refresh_context()

    def _rail_icon_color(self) -> str:
        """Current theme's muted text color for rail icons."""
        try:
            name = resolve_theme(self.state.config_service.config.theme)
            return str(tokens_for(name).get("text_muted") or "#8b8e96")
        except Exception:
            return "#8b8e96"

    def _refresh_rail_icons(self, tokens: dict[str, Any] | None = None) -> None:
        """Re-render rail SVG icons with the active theme color."""
        if tokens is not None:
            color = str(tokens.get("text_muted") or "#8b8e96")
        else:
            color = self._rail_icon_color()
        for btn in getattr(self, "_rail_icon_buttons", []):
            name = btn.property("railIcon")
            if name:
                btn.setIcon(_rail_icon(str(name), color))
        self._refresh_dock_icons(color)

    def _refresh_dock_icons(self, color: str) -> None:
        """Re-render dock-rail button and bottom-panel tab icons."""
        for btn, name in getattr(self, "_dock_icon_buttons", []):
            icon = ui_icon(name, color)
            if not icon.isNull():
                btn.setIcon(icon)
        tabs = getattr(self, "_panel_tabs", None)
        for index, name in getattr(self, "_panel_tab_icon_names", {}).items():
            if tabs is None or index >= tabs.count():
                continue
            icon = ui_icon(name, color, size=16)
            if not icon.isNull():
                tabs.setTabIcon(index, icon)

    def _open_sidebar_view(self, view: str) -> None:
        """Activity-bar entry: open the left Explorer sidebar on a view."""
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab(view if view in ("files", "search", "git") else "files")
        self._sync_dock_rail()

    def _on_rail_git_count(self, count: int) -> None:
        """Show the pending-changes count on the Git activity icon."""
        badge = getattr(self, "_rail_git_badge", None)
        if badge is None:
            return
        badge.setText(str(count) if 0 < count <= 99 else "")
        badge.setVisible(0 < count <= 99)

    def _show_settings_workspace(self) -> None:
        if self._current_workspace != "settings":
            self._settings_return_workspace = self._current_workspace
            self._settings_dock_visibility = {}
        self.settings_workspace.load_config(self.state.config_service.config)
        self._current_workspace = "settings"
        self.workspace_stack.setCurrentWidget(self.settings_page)

    def _leave_settings(self) -> None:
        target = {
            "models": self.models_page,
            "history": self.history_page,
        }.get(self._settings_return_workspace, self.editor_split_container)
        self.workspace_stack.setCurrentWidget(target)
        self._settings_dock_visibility = None
        self._current_workspace = self._settings_return_workspace

    def _on_chat_fullscreen(self, on: bool) -> None:
        """Chat focus mode: collapse the left sidebar and status bar for max space."""
        self._show_explorer_dock(not on)
        status_bar = self.statusBar()
        if status_bar is not None:
            status_bar.setVisible(not on)

    def _set_permission_mode(self, mode: str) -> None:
        mode = normalize_mode(mode)
        self.state.config_service.config.approval.mode = mode
        self.state.config_service.save()
        self.chat_panel.set_permission_mode(mode)
        self.statusBar().showMessage(f"Permission mode: {MODE_LABELS[mode]}", 3000)

    # -- agent sessions sidebar -------------------------------------------
    def _refresh_sessions_sidebar(self) -> None:
        root = self.state.workspace.root
        session = getattr(self.chat_panel, "session", None)
        active_id = str(getattr(session, "id", "") or "")
        self.sessions_sidebar.refresh(self.state.storage, str(root) if root else "")
        self.history_page.refresh(self.state.storage, str(root) if root else "", active_id)

    def _on_history_session_open(self, session_id: str) -> None:
        if self.chat_panel.load_session(session_id):
            self.sessions_sidebar.set_active(session_id)
            self._select_workspace("agent")
        else:
            self.statusBar().showMessage("Could not load that session", 4000)

    def _on_session_selected(self, session_id: str) -> None:
        if self.chat_panel.load_session(session_id):
            self.sessions_sidebar.set_active(session_id)
            self.history_page.refresh(
                self.state.storage,
                str(self.state.workspace.root or ""),
                session_id,
            )
        else:
            self.statusBar().showMessage("Could not load that session", 4000)

    def _on_new_session(self) -> None:
        self.chat_panel.clear_chat()
        self.sessions_sidebar.set_active("")
        self._refresh_sessions_sidebar()
        self.chat_panel.input.setFocus()

    # -- rail utility actions ---------------------------------------------
    def _cycle_theme(self) -> None:
        """Web parity: cycle dark -> light -> system -> cyber -> dark."""
        order = ("dark", "light", "system", "cyber", "cursor")
        cfg = self.state.config_service.config
        try:
            nxt = order[(order.index(cfg.theme) + 1) % len(order)]
        except ValueError:
            nxt = "dark"
        cfg.theme = nxt
        self.state.config_service.save()
        self._apply_theme()
        self.statusBar().showMessage(f"Theme: {nxt}", 3000)

    def _toggle_privacy_mode(self) -> None:
        """Web parity: toggle local-only routing for all AI requests."""
        cfg = self.state.config_service.config
        cfg.ai.local_only = not cfg.ai.local_only
        self.state.config_service.save()
        self._update_privacy_button()
        state = "Local-Only Privacy" if cfg.ai.local_only else "Standard Routing"
        self.statusBar().showMessage(f"Privacy: {state}", 4000)

    def _update_privacy_button(self) -> None:
        local_only = bool(self.state.config_service.config.ai.local_only)
        self.privacy_button.setChecked(local_only)
        tip = (
            "Privacy: Local-Only (click for Standard)"
            if local_only
            else "Privacy: Standard (click for Local-Only)"
        )
        self.privacy_button.setToolTip(tip)
        self._update_privacy_label()

    def _update_privacy_label(self) -> None:
        if not hasattr(self, "privacy_label"):
            return
        local_only = bool(self.state.config_service.config.ai.local_only)
        self.privacy_label.setText("Local-Only Privacy" if local_only else "Standard Routing")

    def _update_branch_label(self) -> None:
        """Web footer parity: show the real Git branch and change count."""
        if not hasattr(self, "branch_label"):
            return
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        if not root:
            self.branch_label.setText("No Git")
            return
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(root)
            if not adapter.is_repo():
                self.branch_label.setText("No Git")
                return
            status = adapter.status()
            branch = status.branch or "HEAD"
            count = len(status.entries)
            self.branch_label.setText(f"{branch} ({count})" if count else branch)
        except Exception:
            self.branch_label.setText("No Git")

    # -- dock rail ---------------------------------------------------------
    def _focus_explorer_tab(self, tab: str) -> None:
        """Open the left Explorer sidebar on the requested view (files/search/git)."""
        self._show_explorer_dock(True)
        view = tab if tab in ("files", "search", "git") else "files"
        self.explorer_panel.switch_tab(view)

    def _build_dock_titlebar(
        self,
        dock: QDockWidget,
        label_widget: QWidget,
        tip: str,
        toggle_cb: Callable[[], None],
    ) -> None:
        title_bar = QWidget()
        title_bar.setObjectName("dockTitleBar")
        lay = QHBoxLayout(title_bar)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(6)
        lay.addWidget(label_widget)
        lay.addStretch(1)
        btn = QToolButton()
        btn.setObjectName("dockTitleButton")
        btn.setText("\u2715")
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setAutoRaise(True)
        btn.clicked.connect(toggle_cb)
        lay.addWidget(btn)
        dock.setTitleBarWidget(title_bar)

    def _sync_panel_title(self, tabs: QTabWidget) -> None:
        self._panel_title_label.setText(tabs.tabText(tabs.currentIndex()))

    def _toggle_dock_panel(self) -> None:
        """Show or hide the terminal dock (web dock-strip parity)."""
        if self.terminal_dock is not None:
            self.terminal_dock.setVisible(not self.terminal_dock.isVisible())

    def _toggle_explorer_dock(self) -> None:
        """Show or hide the left Explorer sidebar (VS Code Ctrl+B parity)."""
        if getattr(self, "explorer_dock", None) is not None:
            self.explorer_dock.setVisible(not self.explorer_dock.isVisible())
            self._sync_dock_rail()

    def _toggle_chat_dock(self) -> None:
        """Show or hide the right-hand agent chat dock."""
        if getattr(self, "chat_dock", None) is not None:
            self.chat_dock.setVisible(not self.chat_dock.isVisible())
            self._sync_dock_rail()

    def _show_explorer_dock(self, visible: bool) -> None:
        if getattr(self, "explorer_dock", None) is not None:
            self.explorer_dock.setVisible(visible)
            self._sync_dock_rail()

    def _show_chat_dock(self, visible: bool) -> None:
        if getattr(self, "chat_dock", None) is not None:
            self.chat_dock.setVisible(visible)
            self._sync_dock_rail()

    # -- split editor (VS Code parity) ------------------------------------
    def _editor_groups(self) -> list[EditorTabs]:
        """All editor groups (primary + optional split group)."""
        groups = [self.editor_tabs]
        if getattr(self, "editor_tabs_b", None) is not None:
            groups.append(self.editor_tabs_b)
        return groups

    def _editor_set_preferences(self, *args) -> None:
        for group in self._editor_groups():
            group.set_preferences(*args)

    def _editor_set_completion(self, *args, **kwargs) -> None:
        for group in self._editor_groups():
            group.set_completion_settings(*args, **kwargs)

    def _sync_external_change(self, path: str) -> None:
        for group in self._editor_groups():
            group.handle_external_change(path)

    def _sync_external_delete(self, path: str) -> None:
        for group in self._editor_groups():
            group.handle_external_delete(path)

    def _toggle_split_editor(self) -> None:
        """Toggle the split editor view (VS Code Ctrl+\\ parity)."""
        group_b = self.editor_tabs_b
        if group_b.isVisible():
            group_b.hide()
            self._split_close_btn.hide()
            self._split_close_btn.setToolTip("Open group B (Ctrl+\\)")
            self.editor_splitter.setSizes([1])
            self.editor_tabs.setFocus()
            self.statusBar().showMessage("Split editor: off", 2000)
            return
        group_b.new_untitled()
        group_b.show()
        self._split_close_btn.show()
        self._split_close_btn.setToolTip("Collapse group B (Ctrl+\\)")
        total = max(self.editor_splitter.width(), 400)
        half = total // 2
        self.editor_splitter.setSizes([half, total - half])
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor: new file", 2000)

    def _sync_dock_rail(self) -> None:
        """Reflect dock + sidebar-view state onto the rails."""
        explorer_visible = getattr(self, "explorer_dock", None) is not None and self.explorer_dock.isVisible()
        view = self.explorer_panel.current_tab() if explorer_visible else ""
        for v, btn in getattr(self, "_rail_view_buttons", {}).items():
            btn.setChecked(explorer_visible and view == v)
        agent_btn = getattr(self, "_rail_buttons", {}).get("agent")
        if agent_btn is not None:
            agent_btn.setChecked(getattr(self, "chat_dock", None) is not None and self.chat_dock.isVisible())
        if hasattr(self, "explorer_toggle_button"):
            self.explorer_toggle_button.setChecked(explorer_visible)
        if hasattr(self, "chat_toggle_button"):
            self.chat_toggle_button.setChecked(
                getattr(self, "chat_dock", None) is not None and self.chat_dock.isVisible()
            )
        if hasattr(self, "docks_toggle_button"):
            self.docks_toggle_button.setChecked(
                self.terminal_dock is not None and self.terminal_dock.isVisible()
            )

    def _set_context_visible(self, visible: bool) -> None:
        """Show or hide the Kilo sidebar in the agent page."""
        stack = getattr(self.chat_panel, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(visible)
        else:
            sidebar = getattr(self.chat_panel, "sessions_sidebar", None)
            if sidebar is not None:
                sidebar.setVisible(visible)
        self._refresh_context()

    def _show_agent(self) -> None:
        self._select_workspace("agent")

    def _show_spatial_map_dialog(self) -> None:
        """Open the 3D workspace map in a dialog (chat pill: graph icon)."""
        self._refresh_spatial_map()
        dlg = QDialog(self)
        dlg.setWindowTitle("Workspace Map")
        dlg.setModal(False)
        dlg.resize(960, 640)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.spatial_widget)
        dlg.exec()
        # Reparent back so the dialog can be garbage-collected safely.
        self.spatial_widget.setParent(self)

    def _refresh_spatial_map(self) -> None:
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        git_modified: set[str] = set()
        if root:
            try:
                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(root)
                if adapter.is_repo():
                    git_modified = {e.path.replace("\\", "/") for e in adapter.status().entries}
            except Exception:
                git_modified = set()
        model_text = self._model_status_text()
        self.spatial_widget.set_workspace(root, git_modified_paths=git_modified, model_text=model_text)

    def _toggle_context(self) -> None:
        """Toggle the left Explorer sidebar (VS Code Ctrl+B parity)."""
        self._toggle_explorer_dock()

    def _context_payload(
        self, key: str
    ) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]], list[str], str, str]:
        """Build sidebar content from real application state only."""
        root = self.state.workspace.root
        project = str(root) if root else "No project open"
        cfg = self.state.config_service.config

        if key == "agent":
            mode_label = getattr(self.chat_panel, "_mode_label", "") or "Code"
            task = self.chat_panel.task_title.text() if self.chat_panel.task_card.isVisible() else ""
            memory_count = 0
            if root and self.state.project_memory is not None:
                try:
                    memory_count = len(self.state.project_memory.facts(root))
                except Exception:
                    memory_count = 0
            rows = [
                ("Project", project),
                ("Mode", mode_label),
                ("Agent status", self.chat_panel.status_label.text() or "Ready"),
                ("Current task", task or "No task started in this session"),
                ("Project memory", f"{memory_count} facts indexed" if root else "No project"),
            ]
            files: list[str] = []
            if root:
                stats = self._workspace_index(root)
                if stats.file_count:
                    rows.append(
                        (
                            "Workspace index",
                            f"{stats.file_count} files · {stats.dir_count} dirs"
                            f" · {format_bytes(stats.total_bytes)}",
                        )
                    )
                    if stats.top_languages:
                        langs = ", ".join(
                            f"{name} ({count})" for name, count in stats.top_languages[:3]
                        )
                        rows.append(("Top languages", langs))
                    if stats.truncated:
                        rows.append(("Index note", f"Scan capped at {MAX_INDEX_FILES} files"))
                    files = [
                        entry if Path(entry).is_absolute() else str(Path(root) / entry)
                        for entry in stats.entrypoints
                    ]
            actions = [
                ("New task", "agent.new"),
                ("Clear conversation", "agent.clear"),
            ]
            if root:
                actions.append(("Reindex project", "memory.refresh"))
            note = "" if root else "Open a project so the agent has a workspace."
            return ("Agent", rows, actions, files, note, "Kilo Code task workspace")

        if key == "editor":
            files = self.editor_tabs.open_paths()
            active = self.editor_tabs.current_editor()
            rows = [
                ("Project", project),
                ("Open files", str(len(files))),
                ("Active file", Path(active.path).name if active and active.path else "None"),
            ]
            note = "" if files else "No files open. Use Quick Open (Ctrl+P)."
            return ("Editor", rows, [("Open file…", "editor.open")], files, note, "Current editor")

        if key in ("repository", "git"):
            branch = "Not a Git repository"
            changes = "—"
            if root:
                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(str(root))
                try:
                    if adapter.is_repo():
                        status = adapter.status()
                        branch = status.branch or "Detached HEAD"
                        changes = str(len(status.entries))
                except Exception:
                    branch = "Git status unavailable"
            rows = [("Root", project), ("Branch", branch), ("Changed files", changes)]
            actions = [("Open explorer", "repo.explorer"), ("Open Git", "repo.git")]
            return (
                "Repository" if key == "repository" else "Git",
                rows,
                actions,
                [],
                "" if root else "Open a project folder to browse files.",
                "Files, changes and branch",
            )

        if key == "terminal":
            rows = [
                ("Working directory", getattr(self.terminal, "_cwd", "—")),
                ("Shell", self.terminal._default_shell()),
            ]
            return (
                "Terminal",
                rows,
                [("Open terminal", "terminal.open")],
                [],
                "",
                "Local shell sessions",
            )

        if key == "preview":
            url = self.preview_panel.url_edit.text().strip() or "Not set"
            rows = [("Preview URL", url), ("Embedded browser", "Unavailable in this build")]
            return (
                "Preview",
                rows,
                [("Open preview panel", "preview.open")],
                [],
                "This PySide6 build has no QtWebEngine, so preview opens in your browser.",
                "Local web preview",
            )

        if key == "automation":
            runs = self.automation_panel.engine.list_runs(limit=5)
            workflows = self.automation_panel.engine.list_workflows()
            last = runs[0].summary if runs else "No runs yet"
            rows = [
                ("Workflows", str(len(workflows))),
                ("Enabled", str(len([w for w in workflows if w.enabled]))),
                ("Last run", last),
            ]
            return (
                "Automation",
                rows,
                [("Open automations", "automation.open"), ("Refresh index", "memory.refresh")],
                [],
                "Automations run local workflows. Agent-task actions use the configured Kilo/runtime settings.",
                "Workflows and schedules",
            )

        rows = [
            ("Theme", cfg.theme),
            ("Provider", cfg.ai.provider),
            ("Model", cfg.ai.model_name or cfg.ai.model_path or "none"),
        ]
        return (
            "Settings",
            rows,
            [("Open settings", "settings.open")],
            [],
            "",
            "Application configuration",
        )

    def _refresh_context(self) -> None:
        if not hasattr(self, "context_sidebar"):
            return
        title, rows, actions, files, note, subtitle = self._context_payload(
            self._current_workspace
        )
        self.context_sidebar.set_content(
            self._current_workspace,
            title,
            rows=rows,
            actions=actions,
            files=files,
            note=note,
            subtitle=subtitle,
        )

    def _on_context_action(self, action_id: str) -> None:
        if action_id == "agent.new":
            self._select_workspace("agent")
            self.chat_panel.input.setFocus()
        elif action_id == "agent.clear":
            self.chat_panel.clear_chat()
        elif action_id == "editor.open":
            self.open_file_dialog()
        elif action_id == "repo.explorer":
            self._focus_explorer_tab(TAB_FILES)
        elif action_id == "repo.git":
            self._focus_explorer_tab(TAB_GIT)
        elif action_id == "terminal.open":
            self.statusBar().showMessage("The agent runs terminal commands on this device", 3000)
        elif action_id == "preview.open":
            self.preview_panel.open_external()
        elif action_id == "settings.open":
            self.open_settings()
        elif action_id == "automation.open":
            self._select_workspace("automation")
        elif action_id == "memory.refresh":
            self._reindex_project()
        self._refresh_context()

    def _start_automation_scheduler(self) -> None:
        self._automation_timer = QTimer(self)
        self._automation_timer.setInterval(30000)
        self._automation_timer.timeout.connect(self._poll_automation_schedules)
        self._automation_timer.start()

    def _poll_automation_schedules(self) -> None:
        if self._automation_thread is not None and self._automation_thread.isRunning():
            return
        self.automation_panel.run_due_schedules()

    def _run_automation_workflow(self, workflow) -> None:
        if self._automation_thread is not None and self._automation_thread.isRunning():
            self.statusBar().showMessage("An automation is already running", 3000)
            self.automation_panel.handle_run_finished(None)
            return
        self._automation_thread = QThread(self)
        self._automation_worker = _AutomationWorker(self.automation_panel.engine, workflow)
        self._automation_worker.moveToThread(self._automation_thread)
        self._automation_thread.started.connect(self._automation_worker.run)
        self._automation_worker.finished.connect(self._on_automation_finished)
        self._automation_worker.failed.connect(self._on_automation_failed)
        self._automation_worker.finished.connect(self._automation_thread.quit)
        self._automation_worker.failed.connect(self._automation_thread.quit)
        self._automation_thread.finished.connect(self._cleanup_automation_worker)
        self._automation_thread.start()
        self.output_panel.log(f"Automation started: {workflow.name}", "Automation")

    def _on_automation_finished(self, run) -> None:
        self.automation_panel.handle_run_finished(run)
        status = getattr(run, "status", None)
        name = getattr(run, "workflow_name", "workflow")
        summary = getattr(run, "summary", "finished")
        self.output_panel.log(f"Automation finished: {name} — {summary}", "Automation")
        self.statusBar().showMessage(f"Automation: {summary}", 5000)
        outcome = "done" if str(getattr(status, "value", status)) == "completed" else "fail"
        self.activity_panel.add("Automation", summary, outcome)

    def _on_automation_failed(self, message: str) -> None:
        self.automation_panel.handle_run_finished(None)
        self.output_panel.log(f"Automation failed: {message}", "Error")
        self.statusBar().showMessage("Automation failed", 5000)
        self.activity_panel.add("Automation failed", message, "fail")

    def _on_local_model_selected(self, model_name: str) -> None:
        cfg = self.state.config_service.config
        if cfg.ai.local_only and cfg.ai.provider not in ("ollama", "ollama_v1", "llamacpp", "openai_compatible"):
            QMessageBox.warning(
                self,
                "Local-only mode",
                "Local-only mode is enabled. Switch provider to Ollama before selecting a local model.",
            )
            return
        cap = ModelCapabilityStore().get(model_name, "ollama")
        if cap.tool_call_ok is False:
            answer = QMessageBox.warning(
                self,
                "Model tool-calling not validated",
                f"'{model_name}' failed the last local tool-calling validation.\n\n"
                f"Detail: {cap.tool_call_detail or 'unknown'}\n\n"
                "This model may not work reliably as a coding agent. Select it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        elif cap.tool_call_ok is None:
            # Unvalidated is not a failure: keep the flow unblocked and surface
            # the caveat in the status bar instead of a blocking modal.
            self.statusBar().showMessage(
                f"'{model_name}' has not passed tool-calling validation yet. "
                "Run 'Validate tool calls' in Local Models.",
                6000,
            )
        previous_provider = cfg.ai.provider
        cfg.ai.provider = "ollama"
        if previous_provider not in ("ollama", "ollama_v1", "llamacpp"):
            cfg.ai.base_url = "http://127.0.0.1:11434"
        else:
            cfg.ai.base_url = cfg.ai.base_url or "http://127.0.0.1:11434"
        cfg.ai.model_name = model_name
        cfg.ai.model_path = model_name
        self.state.config_service.save()
        self._apply_settings()
        self.state.initialize()
        self._apply_settings()
        self.settings_workspace.load_config(self.state.config_service.config)
        self.model_label.setText(self._model_status_text())
        self.statusBar().showMessage(f"Local model selected: {model_name}", 5000)

    def _on_local_models_status(self, message: str) -> None:
        if message.startswith("role:"):
            _, role, model = message.split(":", 2)
            self._assign_model_role(role, model)
            return
        if message.startswith("model:"):
            return
        self.statusBar().showMessage(message, 5000)

    def _on_local_base_url_changed(self, base_url: str) -> None:
        cfg = self.state.config_service.config
        cfg.ai.base_url = base_url
        self.state.config_service.save()
        self.state.initialize()
        self.chat_panel.refresh_runtime_state()
        self.settings_workspace.load_config(cfg)
        self.statusBar().showMessage(f"Ollama URL updated: {base_url}", 4000)
        self._check_provider_health()

    def _assign_model_role(self, role: str, model_name: str) -> None:
        cfg = self.state.config_service.config
        attr = {
            "coding_agent": "role_coding_agent",
            "fast_assistant": "role_fast_assistant",
            "code_review": "role_code_review",
            "prompt_enhancement": "role_prompt_enhancement",
            "documentation": "role_documentation",
        }.get(role)
        if not attr:
            return
        setattr(cfg.ai, attr, model_name)
        self.state.config_service.save()
        self.settings_workspace.load_config(cfg)
        self.statusBar().showMessage(f"Assigned {model_name} to {role}", 5000)

    def _cleanup_automation_worker(self) -> None:
        if self._automation_worker is not None:
            self._automation_worker.deleteLater()
            self._automation_worker = None
        if self._automation_thread is not None:
            self._automation_thread.deleteLater()
            self._automation_thread = None

    def _build_status_bar(self) -> None:
        """A permanent right-hand indicator for token spend.

        Uses ``QLabel`` widgets added via ``addPermanentWidget`` so transient
        ``showMessage`` calls (cursor position, save confirmations) never hide it.
        """
        self.project_label = QLabel("No project")
        self.project_label.setObjectName("projectIndicator")
        self.project_label.setToolTip("Current workspace")

        self.model_label = QLabel(self._model_status_text())
        self.model_label.setObjectName("modelIndicator")
        self.model_label.setToolTip("Active AI provider and model")

        self.usage_label = QLabel("0 tok")
        self.usage_label.setObjectName("usageIndicator")
        self.usage_label.setToolTip("Tokens used in this session")
        self.cost_label = QLabel("—")
        self.cost_label.setObjectName("costIndicator")
        self.cost_label.setToolTip(
            "Estimated session cost. Shows — when the model has no known price."
        )
        self.budget_label = QLabel("")
        self.budget_label.setObjectName("budgetIndicator")
        self.budget_label.setVisible(False)

        # VS Code-style right-hand indicators: cursor position and language
        # mode stay visible instead of flashing through showMessage.
        self.cursor_label = QLabel("Ln –, Col –")
        self.cursor_label.setObjectName("cursorIndicator")
        self.cursor_label.setToolTip("Cursor position")
        self.lang_label = QLabel("Plain Text")
        self.lang_label.setObjectName("langIndicator")
        self.lang_label.setToolTip("Language mode of the active editor")

        # Qoder-style status indicators: agent state and provider health live
        # in the status bar instead of a header.
        self.agent_label = QLabel("")
        self.agent_label.setObjectName("agentIndicator")
        self.agent_label.setToolTip("Agent status")

        self._status_icon_labels: list[tuple[QLabel, str]] = []
        self._health_state = "checking"
        self.health_chip = QLabel("")
        self.health_chip.setObjectName("healthChip")
        self.health_chip.setProperty("state", "checking")
        self.health_chip.setFixedSize(18, 18)
        self.health_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.health_chip.setToolTip("Provider connection unknown\nClick to re-check")
        self.health_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.health_chip.mousePressEvent = (  # type: ignore[method-assign]
            lambda _event: self._check_provider_health()
        )

        bar = self.statusBar()
        # Web footer parity: git branch and privacy state on the left.
        self.branch_label = QLabel("No Git")
        self.branch_label.setObjectName("branchIndicator")
        self.branch_label.setToolTip("Current Git branch — click to open the Git panel")
        self.branch_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.branch_label.mousePressEvent = (  # type: ignore[method-assign]
            lambda _event: self._select_workspace("git")
        )
        self.privacy_label = QLabel("")
        self.privacy_label.setObjectName("privacyIndicator")
        self.privacy_label.setToolTip("Privacy routing — click to toggle local-only mode")
        self.privacy_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.privacy_label.mousePressEvent = (  # type: ignore[method-assign]
            lambda _event: self._toggle_privacy_mode()
        )
        self._update_privacy_label()
        bar.addPermanentWidget(self._make_status_icon("git_branch"))
        bar.addPermanentWidget(self.branch_label)
        bar.addPermanentWidget(self._make_status_icon("shield"))
        bar.addPermanentWidget(self.privacy_label)
        bar.addPermanentWidget(self.project_label)
        bar.addPermanentWidget(self.agent_label)
        bar.addPermanentWidget(self.model_label)
        bar.addPermanentWidget(self.budget_label)
        bar.addPermanentWidget(self.usage_label)
        bar.addPermanentWidget(self.cost_label)
        bar.addPermanentWidget(self.cursor_label)
        bar.addPermanentWidget(self.lang_label)
        bar.addPermanentWidget(self.health_chip)
        self.refresh_usage_indicator()
        self._refresh_status_icons()

    def _set_health_chip_checking(self) -> None:
        self._set_health_chip_state("checking", "◌", "Checking provider connection...")

    def _set_health_chip(self, healthy: bool, detail: str = "") -> None:
        state = "healthy" if healthy else "unhealthy"
        tooltip = detail or ("Provider connected" if healthy else "Provider unreachable")
        self._set_health_chip_state(state, "●", tooltip)

    _HEALTH_ICONS = {
        "checking": ("activity", "warning"),
        "healthy": ("check", "health_healthy"),
        "unhealthy": ("close", "health_unhealthy"),
    }

    def _make_status_icon(self, name: str) -> QLabel:
        """Small themed SVG icon label for the status bar."""
        lbl = QLabel()
        lbl.setObjectName("statusIcon")
        lbl.setFixedSize(16, 16)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_icon_labels.append((lbl, name))
        return lbl

    def _refresh_status_icons(self) -> None:
        """Re-tint status-bar icons and the health chip with the theme."""
        color = str(getattr(self, "_tokens", {}).get("text_muted") or "#8b8e96")
        for lbl, name in getattr(self, "_status_icon_labels", []):
            icon = ui_icon(name, color, size=14)
            if not icon.isNull():
                lbl.setPixmap(icon.pixmap(14, 14))
        self._update_health_chip_icon()

    def _update_health_chip_icon(self) -> None:
        chip = getattr(self, "health_chip", None)
        if chip is None:
            return
        icon_name, token_key = self._HEALTH_ICONS.get(
            getattr(self, "_health_state", "checking"), ("activity", "warning")
        )
        tokens = getattr(self, "_tokens", {})
        color = str(tokens.get(token_key) or tokens.get("text_muted") or "#8b8e96")
        icon = ui_icon(icon_name, color, size=14)
        if not icon.isNull():
            chip.setPixmap(icon.pixmap(14, 14))

    def _set_health_chip_state(self, state: str, glyph: str, tooltip: str) -> None:
        self._health_state = state
        self._update_health_chip_icon()
        self.health_chip.setProperty("state", state)
        self.health_chip.setToolTip(f"{tooltip}\nClick to re-check")
        self.health_chip.style().unpolish(self.health_chip)
        self.health_chip.style().polish(self.health_chip)

    def _set_agent_status(self, text: str) -> None:
        self.agent_label.setText(text)

    def _model_status_text(self) -> str:
        ai = self.state.config_service.config.ai
        model = ai.model_name or ai.model_path or "no model"
        local = " local-only" if getattr(ai, "local_only", False) else ""
        return f"{ai.provider}:{model}{local}"

    def _check_provider_health(self) -> None:
        """Check the provider off the GUI thread and update the health chip."""
        if self._provider_health_worker is not None:
            self.statusBar().showMessage("Provider health check is already running", 3000)
            return
        model_manager = self.state.model_manager
        if model_manager is None:
            self._on_provider_health_result(False, "AI model manager is unavailable")
            return

        worker = _ProviderHealthWorker(model_manager.list_models)
        self._provider_health_worker = worker
        worker.signals.completed.connect(self._on_provider_health_result)
        self._set_health_chip_checking()
        self.statusBar().showMessage("Checking provider connection...", 3000)
        QThreadPool.globalInstance().start(worker)

    def _on_provider_health_result(self, healthy: bool, detail: str) -> None:
        self._provider_health_worker = None
        self._set_health_chip(healthy, detail)
        status = "Provider connected" if healthy else "Provider unreachable"
        self.statusBar().showMessage(f"{status}: {detail}", 5000)

    def refresh_usage_indicator(self) -> None:
        """Re-read session totals from storage and update the status bar."""
        tracker = getattr(self.state, "usage_tracker", None)
        if tracker is None:
            return
        try:
            totals = tracker.session_totals()
            budget = tracker.budget_state()
        except Exception:
            return

        total_tokens = int(totals.get("total_tokens") or 0)
        if total_tokens >= 1000:
            self.usage_label.setText(f"{total_tokens / 1000:.1f}k tok")
        else:
            self.usage_label.setText(f"{total_tokens} tok")
        source = "estimated (provider gave no counts)" if totals.get("estimated_rows") else "reported by provider"
        self.usage_label.setToolTip(
            f"Input: {totals.get('input_tokens', 0):,}\n"
            f"Output: {totals.get('output_tokens', 0):,}\n"
            f"Cached: {totals.get('cached_tokens', 0):,}\n"
            f"Source: {source}"
        )

        cost = totals.get("cost")
        # Never render an unpriced session as $0.00 — that would be a lie.
        self.cost_label.setText("—" if cost is None else f"${cost:.4f}")

        if budget.get("over") and budget.get("spent") is not None:
            self.budget_label.setText(f"over ${budget['budget']:.2f}")
            self.budget_label.setProperty("state", "over")
            self.budget_label.setVisible(True)
        else:
            self.budget_label.setVisible(False)
        # Re-polish so the QSS [state="over"] selector takes effect.
        self.budget_label.style().unpolish(self.budget_label)
        self.budget_label.style().polish(self.budget_label)

    def _build_docks(self) -> None:
        """Cursor/VS Code shell: left Explorer sidebar, right Agent dock,
        bottom Terminal/Output panel and a 36px dock rail on the right edge."""
        # VS Code parity: the Explorer (files / search / git) is the left
        # sidebar dock, next to the central editor.
        self.explorer_dock = QDockWidget("Explorer", self)
        self.explorer_dock.setObjectName("dock_explorer")
        self._explorer_title_label = QLabel("Explorer")
        self._explorer_title_label.setObjectName("dockTitleLabel")
        self._build_dock_titlebar(
            self.explorer_dock,
            self._explorer_title_label,
            "Hide explorer sidebar",
            self._toggle_explorer_dock,
        )
        self.explorer_dock.setWidget(self.explorer_panel)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.explorer_dock)
        self.resizeDocks([self.explorer_dock], [PANEL["sidebar"]], Qt.Orientation.Horizontal)

        # Cursor parity: the agent chat is a persistent right-hand panel.
        self.chat_dock = QDockWidget("Agent", self)
        self.chat_dock.setObjectName("dock_agent")
        self._chat_title_label = QLabel("Agent")
        self._chat_title_label.setObjectName("dockTitleLabel")
        self._build_dock_titlebar(
            self.chat_dock,
            self._chat_title_label,
            "Hide agent panel",
            self._toggle_chat_dock,
        )
        self.chat_dock.setWidget(self.chat_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.chat_dock)
        self.resizeDocks([self.chat_dock], [PANEL["agent"]], Qt.Orientation.Horizontal)

        # Bottom panel (Cursor-style): Terminal | Output tabs under a flat
        # title bar, docked to the bottom and hidden by default.
        self.terminal_dock = QDockWidget("Panel", self)
        self.terminal_dock.setObjectName("dock_terminal")
        panel_tabs = QTabWidget()
        panel_tabs.setObjectName("kali-bottom-tabs")
        panel_tabs.addTab(self.terminal, "Terminal")
        panel_tabs.addTab(self.output_panel, "Output")
        self._panel_tabs = panel_tabs
        self._panel_tab_icon_names = {0: "terminal", 1: "output"}
        self.terminal_dock.setWidget(panel_tabs)
        self._panel_title_label = QLabel("Terminal")
        self._panel_title_label.setObjectName("dockTitleLabel")
        self._build_dock_titlebar(
            self.terminal_dock,
            self._panel_title_label,
            "Hide terminal panel",
            self._toggle_dock_panel,
        )
        panel_tabs.currentChanged.connect(lambda _i: self._sync_panel_title(panel_tabs))
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.terminal_dock)
        self.terminal_dock.setMinimumHeight(150)
        self.terminal_dock.resize(self.width() or 1400, 200)

        # -- dock rail (web DevDocks strip) --------------------------------
        dock_rail = QToolBar("Docks", self)
        dock_rail.setObjectName("dockRail")
        dock_rail.setMovable(False)
        dock_rail.setFloatable(False)
        dock_rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        dock_rail.setFixedWidth(36)
        self.addToolBar(Qt.ToolBarArea.RightToolBarArea, dock_rail)
        self.dock_rail = dock_rail

        self._dock_icon_buttons: list[tuple[QToolButton, str]] = []

        def dock_button(icon_name: str, tip: str, callback, checkable: bool = False) -> QToolButton:
            btn = QToolButton()
            btn.setObjectName("dockRailButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setFixedSize(30, 30)
            btn.setCheckable(checkable)
            btn.setAutoRaise(True)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            icon = ui_icon(icon_name, self._rail_icon_color())
            if icon.isNull():
                btn.setText(icon_name)
            else:
                btn.setIcon(icon)
                self._dock_icon_buttons.append((btn, icon_name))
            btn.clicked.connect(callback)
            dock_rail.addWidget(btn)
            return btn

        pad = QWidget()
        pad.setObjectName("dockRailPad")
        pad.setFixedWidth(30)
        dock_rail.addWidget(pad)
        self.explorer_toggle_button = dock_button(
            "files", "Toggle explorer sidebar (Ctrl+B)", self._toggle_explorer_dock, checkable=True
        )
        self.explorer_toggle_button.setChecked(True)
        self.chat_toggle_button = dock_button(
            "agent", "Toggle agent panel", self._toggle_chat_dock, checkable=True
        )
        self.chat_toggle_button.setChecked(True)
        self.docks_toggle_button = dock_button(
            "panel", "Toggle dock panel", self._toggle_dock_panel, checkable=True
        )
        self.docks_toggle_button.setChecked(False)
        more_btn = QToolButton()
        more_btn.setObjectName("dockRailButton")
        more_btn.setToolTip("More tools")
        more_btn.setAccessibleName("More tools")
        more_btn.setFixedSize(30, 30)
        more_btn.setAutoRaise(True)
        more_icon = ui_icon("more", self._rail_icon_color())
        if more_icon.isNull():
            more_btn.setText("…")
        else:
            more_btn.setIcon(more_icon)
            self._dock_icon_buttons.append((more_btn, "more"))
        more_menu = QMenu(more_btn)
        more_menu.addAction(self.explorer_dock.toggleViewAction())
        more_menu.addAction(self.chat_dock.toggleViewAction())
        more_menu.addAction(self.terminal_dock.toggleViewAction())
        more_menu.addSeparator()
        more_menu.addAction("Settings", self.open_settings)
        more_btn.setMenu(more_menu)
        more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        dock_rail.addWidget(more_btn)

    def _build_menu(self) -> None:
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&File")
        new_action = QAction("New File", self)
        new_action.setShortcut(QKeySequence.StandardKey.New)
        new_action.triggered.connect(self.editor_tabs.new_untitled)
        file_menu.addAction(new_action)

        open_file_action = QAction("Open File...", self)
        open_file_action.setShortcut(QKeySequence.StandardKey.Open)
        open_file_action.triggered.connect(self.open_file_dialog)
        file_menu.addAction(open_file_action)

        open_folder_action = QAction("Open Folder...", self)
        open_folder_action.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(open_folder_action)

        add_folder_action = QAction("Add Folder to Workspace...", self)
        add_folder_action.triggered.connect(self._add_folder_dialog)
        file_menu.addAction(add_folder_action)

        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(lambda: self.editor_tabs.save_editor())
        file_menu.addAction(save_action)

        save_all_action = QAction("Save All", self)
        save_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        save_all_action.triggered.connect(self.editor_tabs.save_all)
        file_menu.addAction(save_all_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menubar.addMenu("&Edit")
        find_action = QAction("Find / Replace", self)
        find_action.setShortcut(QKeySequence("Ctrl+F"))
        find_action.triggered.connect(self._toggle_find)
        edit_menu.addAction(find_action)

        view_menu = menubar.addMenu("&View")

        agent_action = QAction("Agent Workspace", self)
        agent_action.setShortcut(QKeySequence("Ctrl+Shift+A"))
        agent_action.triggered.connect(lambda: self._select_workspace("agent"))
        view_menu.addAction(agent_action)

        editor_action = QAction("Editor", self)
        editor_action.setShortcut(QKeySequence("Ctrl+E"))
        editor_action.triggered.connect(lambda: self._select_workspace("editor"))
        view_menu.addAction(editor_action)

        repo_action = QAction("Repository", self)
        repo_action.setShortcut(QKeySequence("Ctrl+Shift+E"))
        repo_action.triggered.connect(lambda: self._select_workspace("repository"))
        view_menu.addAction(repo_action)

        models_action = QAction("Ollama & Kilo Models", self)
        models_action.triggered.connect(lambda: self._select_workspace("models"))
        view_menu.addAction(models_action)

        history_action = QAction("Session History", self)
        history_action.triggered.connect(lambda: self._select_workspace("history"))
        view_menu.addAction(history_action)

        sidebar_action = QAction("Toggle Sidebar", self)
        sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        sidebar_action.setCheckable(True)
        sidebar_action.setChecked(True)
        sidebar_action.triggered.connect(self._toggle_context)
        view_menu.addAction(sidebar_action)
        view_menu.addSeparator()
        view_menu.addAction(self.terminal_dock.toggleViewAction())
        view_menu.addSeparator()

        theme_menu = view_menu.addMenu("Theme")
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        current_theme = self.state.config_service.config.theme
        for key, label in (
            ("dark", "Dark"),
            ("light", "Light"),
            ("cyber", "Cyber"),
            ("system", "System"),
            ("cursor", "Cursor"),
        ):
            action = QAction(label, self, checkable=True)
            action.setChecked(current_theme == key)
            action.triggered.connect(lambda _checked, k=key: self.set_theme(k))
            self.theme_group.addAction(action)
            theme_menu.addAction(action)

        tools_menu = menubar.addMenu("&Tools")
        command_palette_action = QAction("Command Palette...", self)
        command_palette_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        command_palette_action.triggered.connect(self.show_command_palette)
        tools_menu.addAction(command_palette_action)

        # Web parity: Ctrl+K also opens the command palette.
        palette_k_action = QAction("Command Palette (Ctrl+K)", self)
        palette_k_action.setShortcut(QKeySequence("Ctrl+K"))
        palette_k_action.triggered.connect(self.show_command_palette)
        tools_menu.addAction(palette_k_action)

        quick_open_action = QAction("Quick Open File...", self)
        quick_open_action.setShortcut(QKeySequence("Ctrl+P"))
        quick_open_action.triggered.connect(self.show_quick_open)
        tools_menu.addAction(quick_open_action)
        model_action = QAction("AI Model...", self)
        model_action.setShortcut(QKeySequence("Ctrl+Shift+M"))
        model_action.triggered.connect(self.open_model_dialog)
        tools_menu.addAction(model_action)
        history_action = QAction("Session History...", self)
        history_action.triggered.connect(self.open_history)
        tools_menu.addAction(history_action)
        settings_action = QAction("Settings...", self)
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        help_menu = menubar.addMenu("&Help")
        about_action = QAction(f"About {APP_DISPLAY_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def _connect_events(self) -> None:
        self.explorer.file_open_requested.connect(self.editor_tabs.open_file)
        self.explorer.file_open_requested.connect(lambda path: self.explorer.reveal_path(path))
        self.explorer.file_renamed.connect(self._on_file_renamed)
        self.explorer.file_deleted.connect(self._sync_external_delete)
        self.explorer.project_open_requested.connect(self.open_folder_dialog)
        self.explorer.project_create_requested.connect(self._create_project_dialog)
        self.explorer.file_context_requested.connect(self._attach_file_to_agent_chat)
        self.explorer.open_in_terminal_requested.connect(self._open_terminal_at)
        self.explorer_panel.project_open_requested.connect(self.open_folder_dialog)
        git_count_signal = getattr(self.explorer_panel, "git_count_changed", None)
        if git_count_signal is not None:
            git_count_signal.connect(self._on_rail_git_count)
        self.search_panel.file_open_requested.connect(self._open_file_at_line)
        self.editor_tabs.cursor_position_changed.connect(self._update_cursor_status)
        self.editor_tabs.diff_file_open_requested.connect(self.editor_tabs.open_file)
        self.editor_tabs.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        self.editor_tabs.file_saved.connect(self._on_file_saved_reindex)
        self.state.events.output_message.connect(self.output_panel.log)
        self.state.events.status_message.connect(self.statusBar().showMessage)
        self.chat_panel.run_finished.connect(self.refresh_usage_indicator)
        self.chat_panel.run_finished.connect(self.git_panel.refresh)
        self.chat_panel.open_git_requested.connect(
            lambda _=None: self._select_workspace("git")
        )
        self.chat_panel.run_finished.connect(self.explorer_panel.refresh_git)
        self.git_panel.commit_message_requested.connect(self._generate_commit_message)
        self.chat_panel.run_finished.connect(self._refresh_open_editors)
        self.chat_panel.activity.connect(self._on_agent_activity)
        self.chat_panel.status_changed.connect(self._set_agent_status)
        self.chat_panel.status_changed.connect(lambda _text: self._refresh_context())
        self.chat_panel.run_finished.connect(self._refresh_context)
        self.chat_panel.run_finished.connect(self._refresh_sessions_sidebar)
        self.chat_panel.run_finished.connect(self._update_branch_label)
        self.sessions_sidebar.sessions_changed.connect(self._refresh_sessions_sidebar)
        self.chat_panel.agent_changes_updated.connect(self.changes_panel.refresh)
        self.chat_panel.agent_changes_updated.connect(self._show_changes_dock)
        self.chat_panel.agent_files_changed.connect(self._refresh_agent_files)
        self.changes_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.preview_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.spatial_widget.file_open_requested.connect(self.editor_tabs.open_file)
        self.automation_panel.workflow_run_requested.connect(self._run_automation_workflow)
        self.local_models_panel.status_changed.connect(self._on_local_models_status)
        self.local_models_panel.model_selected.connect(self._on_local_model_selected)
        self.local_models_panel.base_url_changed.connect(self._on_local_base_url_changed)
        self.local_models_panel.models_discovered.connect(self.chat_panel.set_runtime_models)
        self.editor_tabs.current_file_changed.connect(lambda _path: self._refresh_context())
        self.editor_tabs.current_file_changed.connect(self._update_lang_status)
        self.editor_tabs.ai_action_requested.connect(self._on_editor_ai_action)
        self.editor_tabs.inline_edit_requested.connect(self._on_inline_edit)
        editor_b = self.editor_tabs_b
        editor_b.cursor_position_changed.connect(self._update_cursor_status)
        editor_b.diff_file_open_requested.connect(editor_b.open_file)
        editor_b.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_b.file_saved.connect(self._on_file_saved_reindex)
        editor_b.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_b.current_file_changed.connect(self._update_lang_status)
        editor_b.ai_action_requested.connect(self._on_editor_ai_action)
        editor_b.inline_edit_requested.connect(self._on_inline_edit)
        self.explorer.file_deleted.connect(editor_b.handle_external_delete)
        self.chat_panel.code_insert_requested.connect(self._insert_code_into_editor)
        self.chat_panel.context_requested.connect(self._attach_workspace_context)
        self.chat_panel.fullscreen_toggled.connect(self._on_chat_fullscreen)
        self.chat_panel.sidebar_view_changed.connect(lambda _v: self._sync_dock_rail())
        self.chat_panel.open_workspace_requested.connect(self._open_agent_worktree)
        self.chat_panel.model_selected.connect(self._on_local_model_selected)
        self.chat_panel.run_checks_requested.connect(self._on_chat_run_checks)
        self.chat_panel.spatial_map_requested.connect(self._show_spatial_map_dialog)
        self.context_sidebar.action_requested.connect(self._on_context_action)
        self.context_sidebar.file_activated.connect(self.editor_tabs.open_file)
        self.git_panel.review_requested_signal.connect(self._on_git_ai_review)
        self.git_panel.worktree_open_requested.connect(self.open_workspace)
        self.git_panel.open_diff_requested.connect(self._open_git_diff_tab)
        self.checks_panel.file_open_requested.connect(self._open_file_at_line)
        self.checks_panel.fix_requested.connect(self._on_checks_fix_requested)

    def _insert_code_into_editor(self, code: str) -> None:
        editor = self.editor_tabs.current_editor() or self.editor_tabs.new_untitled()
        editor.editor.insertPlainText(code)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        editor.editor.setFocus()
        self.statusBar().showMessage("Inserted code block into editor", 3000)

    def _attach_workspace_context(self, kind: str) -> None:
        if kind == "active_file":
            editor = self.editor_tabs.current_editor()
            if editor is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            name = Path(editor.path).name if editor.path else "Untitled"
            text = editor.text()
            if not text.strip():
                self.statusBar().showMessage("Active file is empty", 3000)
                return
            self.chat_panel.attach_context(f"File: {name}", text[:24000])
            self.statusBar().showMessage(f"Attached {name} to chat", 3000)
            return

        if kind == "selection":
            editor = self.editor_tabs.current_editor()
            if editor is None or not editor.editor.textCursor().hasSelection():
                self.statusBar().showMessage("Select code in the editor first", 3000)
                return
            name = Path(editor.path).name if editor.path else "Untitled"
            sel = editor.editor.textCursor().selectedText().replace("\u2029", "\n")
            self.chat_panel.attach_context(f"Selection: {name}", sel[:16000])
            self.statusBar().showMessage(f"Attached selection from {name}", 3000)
            return

        if kind == "git_diff":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(str(root))
            try:
                if not adapter.is_repo():
                    self.statusBar().showMessage("Current workspace is not a Git repository", 3000)
                    return
                diff = adapter.diff()
            except Exception as exc:
                self.statusBar().showMessage(f"Git diff failed: {exc}", 4000)
                return
            if not diff.strip():
                self.statusBar().showMessage("Working tree has no unstaged diff", 3000)
                return
            self.chat_panel.attach_context("Git Diff", diff[:24000])
            self.statusBar().showMessage("Attached Git diff to chat", 3000)
            return

        if kind == "workspace":
            root = self.state.workspace.root
            if root is None:
                self.statusBar().showMessage("Open a workspace first", 3000)
                return
            try:
                entries = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())[:60]
            except OSError:
                entries = []
            open_tabs = [Path(p).name for p in self.editor_tabs.open_paths()]
            summary = (
                f"Workspace root: {root}\n"
                f"Open tabs: {', '.join(open_tabs) or 'none'}\n"
                f"Top-level entries: {', '.join(entries) or 'none'}"
            )
            self.chat_panel.attach_context(f"Workspace: {root.name}", summary)
            self.statusBar().showMessage("Attached workspace overview to chat", 3000)
            return

        if kind == "kilo_rules":
            from aura.integrations.kilo_config import discover_rules, read_rule_file

            rules = discover_rules(self.state.workspace.root)
            if not rules:
                self.statusBar().showMessage("No Kilo rules or AGENTS.md files found", 3000)
                return
            parts: list[str] = []
            for r in rules[:6]:
                text = read_rule_file(Path(r["path"])).strip()
                if text:
                    parts.append(f"### [{r['scope']}] {r['name']}\n{text[:4000]}")
            if not parts:
                self.statusBar().showMessage("Kilo rule files are empty", 3000)
                return
            self.chat_panel.attach_context("Kilo Rules", "\n\n".join(parts)[:20000])
            self.statusBar().showMessage(f"Attached {len(parts)} rule file(s) to chat", 3000)

    def _on_git_ai_review(self, diff: str) -> None:
        self._select_workspace("agent")
        self.chat_panel.attach_context("Git Diff (working tree)", diff)
        self.chat_panel.set_prefilled_prompt(
            "Review the uncommitted changes in this repository for bugs, edge cases, "
            "security issues, and maintainability improvements. Summarize each change "
            "and list concrete issues with file references.",
            auto_send=True,
        )
        self.statusBar().showMessage("Sent working-tree diff for AI review", 3000)

    def _open_git_diff_tab(self, path: str, staged: bool) -> None:
        """Open a file's staged/worktree diff as a read-only editor tab."""
        diff_text = self.git_panel.diff_text(path, staged)
        if not diff_text.strip():
            self.statusBar().showMessage("No diff for that file", 3000)
            return
        name = Path(path).name
        label = "Staged" if staged else "Working Tree"
        root = self.git_panel._cwd  # noqa: SLF001
        icon_path = str(Path(root) / path) if root else path
        key = f"{icon_path}|{'s' if staged else 'w'}"
        self.editor_tabs.open_diff(key, f"{name} ({label})", diff_text, icon_path)
        self._select_workspace("editor")

    def _on_chat_run_checks(self) -> None:
        """Run the default check preset internally from the chat follow-up chip."""
        if not self.checks_panel.run_command("npx tsc --noEmit"):
            self.statusBar().showMessage("No workspace open for checks", 3000)
        else:
            self.statusBar().showMessage("Checks running", 3000)

    def _on_checks_fix_requested(self, diagnostics_text: str) -> None:
        self._select_workspace("agent")
        self.chat_panel.attach_context("Diagnostics", diagnostics_text[:16000])
        self.chat_panel.set_prefilled_prompt(
            "Fix the diagnostics attached from the last check run. Address each "
            "reported error with minimal, targeted changes and keep existing "
            "behavior intact.",
            auto_send=True,
        )
        self.statusBar().showMessage("Sent diagnostics for AI fix", 3000)

    def _on_editor_ai_action(self, action: str, file_path: str, code: str) -> None:
        self._select_workspace("agent")
        label = Path(file_path).name if file_path else "Selection"
        self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
        prompts = {
            "explain": f"Explain how `{label}` works, including key control flow, inputs, and side effects.",
            "review": f"Review `{label}` for bugs, edge cases, security issues, and maintainability improvements.",
            "refactor": f"Propose a clean, safer refactor for `{label}` without changing its public behavior.",
            "docs": f"Generate clear docstrings and inline documentation for `{label}`.",
        }
        prompt = prompts.get(action, f"Analyze `{label}`:")
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=False)
        self.chat_panel.input.setFocus()

    def _trigger_editor_action(self, action: str) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        code = editor.selected_or_all_text()
        if not code.strip():
            self.statusBar().showMessage("Current file is empty", 3000)
            return
        self._on_editor_ai_action(action, str(editor.path or ""), code)

    def _on_agent_activity(self, phase: str, title: str, detail: str) -> None:
        if phase == "start":
            self._select_workspace("agent")
            self.activity_panel.start_task(title)
        else:
            self.activity_panel.add(title, detail, phase)
        self._set_agent_status(self.chat_panel.status_label.text())

    def _refresh_open_editors(self) -> None:
        """Reload clean tabs after an agent may have changed files externally."""
        for path in self.editor_tabs.open_paths():
            self._sync_external_change(path)

    def _generate_commit_message(self, diff_text: str) -> None:
        """Generate a commit message from the diff via the configured model."""
        ai = self.state.config_service.config.ai
        base_url = str(getattr(ai, "base_url", "") or "")
        model = str(getattr(ai, "model_name", "") or "")
        api_key = str(getattr(ai, "api_key", "") or "")
        if not base_url or not model:
            self.statusBar().showMessage("Configure a model first (Tools: AI Model)", 4000)
            return
        self.git_panel.ai_msg_btn.setEnabled(False)
        self.statusBar().showMessage("Generating commit message\u2026", 2500)
        worker = _CommitMsgWorker(base_url, model, api_key, diff_text)
        worker.signals.done.connect(self._on_commit_message_done)
        worker.signals.failed.connect(self._on_commit_message_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_commit_message_done(self, message: str) -> None:
        self.git_panel.ai_msg_btn.setEnabled(True)
        stripped = message.strip().strip('"')
        if not stripped:
            self.statusBar().showMessage("Model returned an empty message", 4000)
            return
        self.git_panel.commit_input.setText(stripped.splitlines()[0][:100])
        self.statusBar().showMessage("Commit message generated", 3000)

    def _on_commit_message_failed(self, err: str) -> None:
        self.git_panel.ai_msg_btn.setEnabled(True)
        self.statusBar().showMessage(f"Commit message failed: {err}", 5000)

    def _on_inline_edit(self, instruction: str, code: str) -> None:
        """Run the Ctrl+K inline edit: model rewrites the selection in place."""
        group = self.sender()
        editor = None
        if isinstance(group, EditorTabs):
            editor = group.current_editor()
        if editor is None:
            editor = self.editor_tabs.current_editor()
        ai = self.state.config_service.config.ai
        base_url = str(getattr(ai, "base_url", "") or "")
        model = str(getattr(ai, "model_name", "") or "")
        api_key = str(getattr(ai, "api_key", "") or "")
        if not base_url or not model:
            self.statusBar().showMessage("Configure a model first (Tools: AI Model)", 4000)
            return
        self._inline_edit_editor = editor
        self.statusBar().showMessage("AI edit: generating replacement\u2026", 3000)
        worker = _InlineEditWorker(base_url, model, api_key, instruction, code)
        worker.signals.done.connect(self._on_inline_edit_done)
        worker.signals.failed.connect(self._on_inline_edit_failed)
        QThreadPool.globalInstance().start(worker)

    def _on_inline_edit_done(self, new_code: str) -> None:
        editor = getattr(self, "_inline_edit_editor", None)
        if editor is None:
            return
        if not new_code.strip():
            self.statusBar().showMessage("AI edit: model returned nothing", 4000)
            return
        editor.show_inline_diff(new_code)
        self.statusBar().showMessage("AI edit ready \u2014 Accept or Reject in the editor", 4000)

    def _on_inline_edit_failed(self, err: str) -> None:
        self.statusBar().showMessage(f"AI edit failed: {err}", 5000)

    def _show_changes_dock(self) -> None:
        """Agent changes run internally; surfaces a lightweight status note."""
        self.statusBar().showMessage("Agent changes recorded - see Git for the working tree", 4000)

    def _refresh_agent_files(self, records: object) -> None:
        if not isinstance(records, list):
            return
        root = self.state.workspace.root
        if root is None:
            return
        for record in records:
            path = str(root / record.file_path)
            if record.change_type == "deleted":
                self._sync_external_delete(path)
            else:
                self._sync_external_change(path)

    # -- layout helpers ------------------------------------------------
    def set_theme(self, theme: str) -> None:
        """Persist and apply a theme preference (dark, light, cyber, system)."""
        self.state.config_service.config.theme = theme
        self.state.config_service.save()
        labels = {"Dark": "dark", "Light": "light", "Cyber": "cyber", "System": "system", "Cursor": "cursor"}
        for action in self.theme_group.actions():
            action.setChecked(labels.get(action.text()) == theme)
        self._apply_theme()
        self._refresh_spatial_map()

    def _apply_theme(self) -> None:
        raw_theme = self.state.config_service.config.theme
        name = resolve_theme(raw_theme)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(build_qss(name))
        tokens = tokens_for(name)
        self._tokens = tokens
        self._refresh_rail_icons(tokens)
        self._refresh_status_icons()
        for group in self._editor_groups():
            group.set_theme(tokens)
        self.terminal.apply_theme(tokens)
        self.chat_panel.apply_theme(tokens)
        self.git_panel.apply_theme(tokens)
        self.explorer.apply_theme(tokens)
        self.activity_panel.apply_theme(tokens)
        if hasattr(self.preview_panel, "apply_theme"):
            self.preview_panel.apply_theme(tokens)
        if hasattr(self.changes_panel, "apply_theme"):
            self.changes_panel.apply_theme(tokens)
        if hasattr(self.spatial_widget, "apply_theme"):
            self.spatial_widget.apply_theme(tokens)

    def _toggle_find(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is not None:
            editor.toggle_find()

    def _on_file_renamed(self, old_path: str, new_path: str) -> None:
        editor = self.editor_tabs.editor_for_path(old_path)
        if editor is not None:
            editor.path = new_path
            index = self.editor_tabs.indexOf(editor)
            self.editor_tabs.setTabText(index, Path(new_path).name)
            self.editor_tabs.setTabToolTip(index, new_path)

    def _restore_last_workspace(self) -> None:
        last = self.state.config_service.config.last_workspace
        if last and Path(last).exists():
            self.open_workspace(last)

    def open_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Open Workspace", str(Path.home()))
        if path:
            self.open_workspace(path)

    def _add_folder_dialog(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Add Folder to Workspace", str(Path.home()))
        if path:
            self.open_additional_workspace(path)

    def _create_project_dialog(self) -> None:
        """Create a new project folder (with git init) and open it."""
        name, ok = QInputDialog.getText(self, "New Project", "Project name:")
        if not ok or not name.strip():
            return
        name = name.strip()
        base = QFileDialog.getExistingDirectory(self, "Parent Folder for New Project", str(Path.home()))
        if not base:
            return
        target = Path(base) / name
        if target.exists():
            QMessageBox.warning(self, "Already exists", f"{target} already exists.")
            return
        try:
            target.mkdir(parents=True)
            import subprocess

            subprocess.run(
                ["git", "init"], cwd=str(target), check=True, capture_output=True
            )
        except Exception as exc:
            QMessageBox.critical(self, "Project Error", str(exc))
            return
        self.open_workspace(str(target))

    def _attach_file_to_agent_chat(self, path: str) -> None:
        """Attach an explorer file's contents as chat context."""
        target = Path(path)
        try:
            text = target.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            QMessageBox.critical(self, "Read Error", str(exc))
            return
        self.chat_panel.attach_context(f"File: {target.name}", text[:16000])
        self._select_workspace("agent")

    def _open_terminal_at(self, path: str) -> None:
        """Open (and raise) the terminal dock rooted at an explorer folder."""
        self.terminal.set_cwd(path)
        self.terminal_dock.show()
        self.terminal_dock.raise_()

    def open_workspace(self, path: str) -> None:
        try:
            root = self.state.workspace.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        self.explorer.set_root(str(root))
        for group in self._editor_groups():
            group.set_workspace_root(str(root))
        self.explorer_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.search_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.terminal.set_cwd(str(root))
        self.git_panel.set_cwd(str(root))
        self.checks_panel.set_cwd(str(root))
        self.changes_panel.set_project_root(str(root))
        self._workspace_index_cache.clear()
        try:
            modified_paths: set[str] = set()
            from aura.integrations.git import GitAdapter

            git = GitAdapter(str(root))
            if git.is_repo():
                modified_paths = {e.path for e in git.status().entries}
            self.preview_panel.set_workspace(
                str(root),
                git_modified_paths=modified_paths,
                model_text=self._model_status_text(),
            )
        except Exception:
            pass
        try:
            self.local_models_panel.set_workspace_root(str(root))
            self.local_models_panel.refresh()
        except Exception:
            pass
        self.state.config_service.add_recent_workspace(str(root))
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {root.name}")
        self.project_label.setText(root.name)
        self.project_label.setToolTip(str(root))
        self.project_label.setText(root.name)
        self.output_panel.log(f"Opened workspace: {root}", "Output")
        self.statusBar().showMessage(f"Workspace: {root}", 5000)
        self._refresh_sessions_sidebar()
        self._update_branch_label()
        self._reindex_project(quiet=True)
        self._refresh_context()
        self._maybe_generate_repo_rules(root)
        try:
            self._workspace_watcher.watch(root)
        except Exception:
            pass
        self._restart_lsp_supervisor(root)
        try:
            self.chat_panel.warm_context_indexes(str(root))
        except Exception:
            pass

    def _maybe_generate_repo_rules(self, root) -> None:
        """Spawn AGENTS.md / .kilocode rules on a worker when none exist."""
        try:
            from aura.core import repo_rules

            if not bool(getattr(self.state.config_service.config.ai, "repo_rules_autogen", True)):
                return
            needs_rules = not repo_rules.has_agent_rules(root)
            needs_agents = not repo_rules.has_agent_templates(root)
            if not (needs_rules or needs_agents):
                return
        except Exception:
            return

        def _run() -> None:
            try:
                written = repo_rules.ensure_repo_rules(root) if needs_rules else []
                written += repo_rules.ensure_agent_templates(root) if needs_agents else []
            except Exception:
                return
            if written:
                names = ", ".join(str(p.relative_to(root)) for p in written)
                self._repo_rules_generated.emit(
                    f"Generated agent rules for {root.name}: {names}"
                )

        threading.Thread(target=_run, daemon=True, name="repo-rules").start()

    def _on_repo_rules_generated(self, message: str) -> None:
        self.output_panel.log(message, "Output")
        self.statusBar().showMessage(message, 5000)

    def _open_agent_worktree(self, path: str) -> None:
        """Open a worktree path as the primary workspace for an agent run.

        ``WorkspaceManager.open`` only sets the primary root when none exists,
        so reset roots first — otherwise the worktree would land as a
        secondary root while Kilo sessions stay scoped to the old checkout.
        """
        self.state.workspace.close_all()
        self.open_workspace(path)

    def open_additional_workspace(self, path: str) -> None:
        """Add ``path`` as an additional workspace root (non-primary)."""
        try:
            self.state.workspace.open(path, primary=False)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        root = str(self.state.workspace.root_for_path(path) or path)
        # Register the additional root with panels that support multiple roots.
        self.explorer_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.search_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.state.config_service.add_recent_workspace(path)
        self.output_panel.log(f"Added workspace root: {root}", "Output")
        self.statusBar().showMessage(f"Added workspace root: {root}", 5000)

    def _workspace_index(self, root) -> WorkspaceIndex:
        """Cached workspace index stats; the walk runs on a worker thread."""
        key = str(root)
        cached = self._workspace_index_cache.get(key)
        if cached is None:
            cached = WorkspaceIndex()
            self._workspace_index_cache[key] = cached
            if key not in self._workspace_index_pending:
                self._workspace_index_pending.add(key)
                threading.Thread(
                    target=self._compute_workspace_index,
                    args=(key, root),
                    daemon=True,
                    name="workspace-index",
                ).start()
        return cached

    def _compute_workspace_index(self, key: str, root) -> None:
        try:
            stats = workspace_index_stats(root)
        except Exception:
            stats = WorkspaceIndex()
        self._workspace_index_cache[key] = stats
        self._workspace_index_pending.discard(key)
        self._workspace_index_ready.emit()

    def _reindex_project(self, quiet: bool = False) -> None:
        """Scan the open project into local memory (off the GUI thread)."""
        self._workspace_index_cache.clear()
        self._reindex_quiet = quiet
        try:
            root = self.state.workspace.root
        except Exception:
            root = None
        if root is None or self.state.project_memory is None:
            if not quiet:
                self.statusBar().showMessage("Open a project to index memory", 3000)
            return

        def _work() -> None:
            try:
                count = self.state.refresh_project_memory()
            except Exception as exc:
                self._reindex_error = f"{type(exc).__name__}: {exc}"
                self._reindex_finished.emit(-1)
                return
            self._reindex_error = ""
            self._reindex_finished.emit(count)

        threading.Thread(target=_work, daemon=True, name="project-memory-scan").start()

    def _on_reindex_finished(self, count: int) -> None:
        if count < 0:
            error = getattr(self, "_reindex_error", "")
            if error:
                self.output_panel.log(f"Project memory scan failed: {error}", "Error")
            if not self._reindex_quiet:
                self.statusBar().showMessage("Project memory scan failed", 4000)
            return
        self.output_panel.log(f"Project memory: {count} facts indexed", "Output")
        if not self._reindex_quiet:
            self.statusBar().showMessage(f"Project memory: {count} facts indexed", 4000)
        self._refresh_context()

    def open_history(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self.statusBar().showMessage("Open a project to see session history", 3000)
            return
        dialog = HistoryDialog(self.state.storage, str(root), self)
        if not dialog.exec() or not dialog.chosen_id:
            return
        if self.chat_panel.load_session(dialog.chosen_id):
            self._select_workspace("agent")
            self.statusBar().showMessage("Session restored", 3000)
            self._refresh_context()
        else:
            self.statusBar().showMessage("Could not open session", 4000)

    def open_file_dialog(self) -> None:
        start = str(self.state.workspace.root or Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open File", start)
        if path:
            self.editor_tabs.open_file(path)

    def _open_file_at_line(self, path: str, line: int) -> None:
        editor = self.editor_tabs.open_file(path)
        editor.goto_line(line)

    _LANGUAGE_NAMES = {
        "python": "Python",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "tsx": "TypeScript React",
        "jsx": "JavaScript React",
        "json": "JSON",
        "jsonc": "JSON with Comments",
        "markdown": "Markdown",
        "html": "HTML",
        "css": "CSS",
        "rust": "Rust",
        "go": "Go",
        "cpp": "C++",
        "c": "C",
        "csharp": "C#",
        "java": "Java",
        "ruby": "Ruby",
        "php": "PHP",
        "shell": "Shell Script",
        "yaml": "YAML",
        "toml": "TOML",
        "xml": "XML",
        "sql": "SQL",
    }

    def _update_cursor_status(self, line: int, col: int) -> None:
        label = getattr(self, "cursor_label", None)
        if label is not None:
            label.setText(f"Ln {line}, Col {col}")

    def _update_lang_status(self, path: str) -> None:
        label = getattr(self, "lang_label", None)
        if label is None:
            return
        lang_id = language_id_for_path(path) if path else None
        label.setText(self._LANGUAGE_NAMES.get(lang_id or "", "Plain Text"))

    def show_command_palette(self) -> None:
        palette = CommandPalette(self)
        root = self.state.workspace.root
        palette.add_command("new_file", "File: New File", self.editor_tabs.new_untitled, "new_file")
        palette.add_command("open_file", "File: Open File", self.open_file_dialog, "file")
        palette.add_command("open_folder", "File: Open Folder", self.open_folder_dialog, "open_folder")
        palette.add_command("save", "File: Save", lambda: self.editor_tabs.save_editor(), "save")
        palette.add_command("save_all", "File: Save All", self.editor_tabs.save_all, "save")
        palette.add_command("split_editor", "View: Split Editor", self._toggle_split_editor, "split")
        palette.add_command("toggle_find", "Edit: Find / Replace", self._toggle_find, "search")
        palette.add_command("show_explorer", "View: Explorer", lambda: self._focus_explorer_tab(TAB_FILES), "open_folder")
        palette.add_command("show_search", "View: Search", lambda: self._focus_explorer_tab(TAB_SEARCH), "search")
        palette.add_command("show_git", "View: Git", lambda: self._focus_explorer_tab(TAB_GIT), "git_branch")
        palette.add_command("show_chat", "View: KALI Agent", lambda: self._select_workspace("agent"), "chat")
        palette.add_command("show_editor", "View: Full Editor", lambda: self._select_workspace("editor"), "file")
        palette.add_command("show_models", "View: Ollama & Kilo Models", lambda: self._select_workspace("models"), "models")
        palette.add_command("show_history", "View: Session History", lambda: self._select_workspace("history"), "history")
        palette.add_command("new_session", "Agent: New Chat Session", self._on_new_session, "chat")
        palette.add_command("cycle_theme", "View: Cycle Theme", self._cycle_theme, "theme")
        palette.add_command("toggle_privacy", "View: Toggle Local-Only Privacy", self._toggle_privacy_mode, "shield")
        palette.add_command("show_terminal", "View: Terminal", self.terminal_dock.raise_, "terminal")
        palette.add_command("ai_model", "Tools: AI Model", self.open_model_dialog, "models")
        palette.add_command("settings", "Tools: Settings", self.open_settings, "settings")
        palette.add_command("quick_open", "Go: Quick Open", self.show_quick_open, "file")
        palette.add_command(
            "agent_review_file", "Agent: Review Active File", lambda: self._trigger_editor_action("review"), "activity"
        )
        palette.add_command(
            "agent_explain_sel", "Agent: Explain Selection or File", lambda: self._trigger_editor_action("explain"), "activity"
        )
        palette.add_command(
            "agent_docs_file", "Agent: Generate Docstrings", lambda: self._trigger_editor_action("docs"), "activity"
        )
        palette.add_command("kilo_fork", "Kilo: Fork Active Session", self.chat_panel.fork_kilo_session, "chat")
        palette.add_command("kilo_close", "Kilo: Close Active Session", self.chat_panel.close_kilo_session, "chat")
        if root:
            palette.add_command("refresh_git", "Git: Refresh", self.git_panel.refresh, "refresh")
        palette.exec()

    def show_quick_open(self) -> None:
        root = self.state.workspace.root
        if not root:
            self.statusBar().showMessage("Open a workspace first", 3000)
            return
        dlg = QuickOpenDialog(str(root), self)
        dlg.file_selected = lambda p: self.editor_tabs.open_file(p)
        dlg.exec()

    def open_model_dialog(self) -> None:
        dlg = ModelDialog(
            self.state.config_service.config,
            self,
            project_root=self.state.workspace.root,
        )
        if dlg.exec():
            dlg.apply_to(self.state.config_service.config)
            self.state.config_service.save()
            self._apply_settings()
            self.model_label.setText(self._model_status_text())
            self.statusBar().showMessage(f"Model: {self.state.config_service.config.ai.model_name}", 3000)
            # Recreate agent runtime so it picks up new model settings
            self.state.initialize()
            self.settings_workspace.load_config(self.state.config_service.config)

    def open_settings(self) -> None:
        self._select_workspace("settings")

    def _apply_settings(self) -> None:
        cfg = self.state.config_service.config
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self._editor_set_completion(
            enabled=bool(getattr(cfg.editor, "completion_enabled", True)),
            model=str(getattr(cfg.editor, "completion_model", "") or "qwen2.5-coder:1.5b"),
            base_url=str(
                getattr(cfg.editor, "completion_base_url", "")
                or getattr(cfg.ai, "base_url", "")
                or "http://127.0.0.1:11434"
            ),
            suppressed=lambda: self.chat_panel.is_running(),
        )
        self.terminal.set_preferences(
            cfg.terminal.shell,
            cfg.terminal.font_family,
            cfg.terminal.font_size,
        )
        if self.state.usage_tracker is not None:
            self.state.usage_tracker.budget_usd = cfg.ai.session_budget_usd
        self.chat_panel.set_permission_mode(cfg.approval.mode)
        self.model_label.setText(self._model_status_text())
        theme_labels = {"dark": "Dark", "light": "Light", "cyber": "Cyber", "system": "System", "cursor": "Cursor"}
        for action in self.theme_group.actions():
            action.setChecked(action.text() == theme_labels.get(cfg.theme))

    def _save_settings(self, config: AppConfig) -> None:
        current = self.state.config_service.config
        current.theme = config.theme
        current.editor = config.editor
        current.terminal = config.terminal
        current.ai.temperature = config.ai.temperature
        current.ai.session_budget_usd = config.ai.session_budget_usd
        current.ai.local_only = config.ai.local_only
        current.ai.role_coding_agent = config.ai.role_coding_agent
        current.ai.role_fast_assistant = config.ai.role_fast_assistant
        current.ai.role_code_review = config.ai.role_code_review
        current.ai.role_prompt_enhancement = config.ai.role_prompt_enhancement
        current.ai.role_documentation = config.ai.role_documentation
        current.approval.mode = config.approval.mode
        self.state.config_service.save()
        self._apply_settings()
        self._apply_theme()
        self.refresh_usage_indicator()
        try:
            self.chat_panel.refresh_runtime_state()
        except Exception as exc:
            self.output_panel.log(f"Could not refresh the agent runtime: {exc}", "Error")
        self.model_label.setText(self._model_status_text())
        self.settings_workspace.load_config(current)
        self.statusBar().showMessage("Settings saved", 3000)

    def _cancel_settings(self) -> None:
        self._select_workspace(self._settings_return_workspace)

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_DISPLAY_NAME}",
            f"{APP_DISPLAY_NAME}\n\n{APP_TAGLINE}\n"
            "A local-first autonomous AI development environment.\n"
            "Editor, agent, terminal, git, multi-model.",
        )

    def closeEvent(self, event) -> None:  # noqa: N802
        cfg = self.state.config_service.config
        cfg.window.width = self.width()
        cfg.window.height = self.height()
        cfg.window.maximized = self.isMaximized()
        self.state.config_service.save()
        if not self.editor_tabs.close_all():
            event.ignore()
            return
        watcher = getattr(self, "_workspace_watcher", None)
        if watcher is not None:
            watcher.stop()
        if self._provider_health_worker is not None:
            self._provider_health_worker.cancel()
        mcp_manager = getattr(self.state, "mcp_manager", None)
        if mcp_manager is not None:
            try:
                mcp_manager.close()
            except Exception:
                pass
        super().closeEvent(event)
