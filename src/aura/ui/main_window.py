"""Main application window."""
from __future__ import annotations

import difflib
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aura.ai.model_capabilities import (
    CAP_TOOL_CALL_UNSUPPORTED,
    CAP_TOOL_CALL_VERIFIED,
    CAP_TOOL_SELECTION_UNRELIABLE,
    CAP_VERIFICATION_FAILED,
    ModelCapabilityStore,
    resolve_capability_state,
)
from aura.branding import APP_DISPLAY_NAME, APP_TAGLINE
from aura.core.config import AppConfig
from aura.core.context_budget import MAX_INDEX_FILES, WorkspaceIndex, format_bytes
from aura.core.editor_context import (
    CHAT_ACTIONS,
    build_chat_context,
    build_compact_chat_context,
    build_workspace_edit_prompt,
    collect_editor_context,
)
from aura.core.lsp_client import language_id_for_path
from aura.core.permissions import MODE_LABELS, normalize_mode
from aura.core.state import AppState
from aura.core.workspace_rename import apply_rename, find_occurrences
from aura.ui.debug_session import NodeDebugSession, PythonDebugSession
from aura.ui.dialogs.history_dialog import HistoryDialog
from aura.ui.dialogs.model_dialog import ModelDialog
from aura.ui.motion import (
    animate_property,
    fade_in,
    fade_window,
    motion_allowed,
    single_shot,
    stop_animation,
)
from aura.ui.qt import (
    QAction,
    QActionGroup,
    QApplication,
    QByteArray,
    QColor,
    QCursor,
    QDialog,
    QDockWidget,
    QEasingCurve,
    QEvent,
    QFileDialog,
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
    QPainter,
    QPen,
    QPixmap,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    QSizePolicy,
    QStackedWidget,
    Qt,
    QTabWidget,
    QTextCursor,
    QTimer,
    QToolBar,
    QToolButton,
    QVariantAnimation,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
    Signal,
)
from aura.ui.widgets.activity_panel import ActivityPanel
from aura.ui.widgets.ambient_backdrop import paint_ambient, paint_ambient_rim, paint_header_glow
from aura.ui.widgets.automation_panel import AutomationPanel
from aura.ui.widgets.brand_mark import GlowLogo
from aura.ui.widgets.changes_panel import ChangesPanel
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.checks_panel import ChecksPanel
from aura.ui.widgets.command_palette import CommandPalette, QuickOpenDialog, _fuzzy_score
from aura.ui.widgets.context_sidebar import ContextSidebar
from aura.ui.widgets.debug_console import DebugConsole
from aura.ui.widgets.diff_review import ChangeSetReviewDialog, DiffReviewDialog
from aura.ui.widgets.editor_switcher import EditorSwitcher
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.editor_toolbar import EditorToolbar
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT, TAB_SEARCH, ExplorerPanel
from aura.ui.widgets.extensions_view import ExtensionsView
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.git_details_panel import GitDetailsPanel
from aura.ui.widgets.git_panel import GitPanel
from aura.ui.widgets.keybindings_editor import KeybindingsDialog
from aura.ui.widgets.living_chrome import ChromeSweep, SplitReveal, StatusBeacon
from aura.ui.widgets.local_models_panel import LocalModelsPanel
from aura.ui.widgets.notifications import ToastStack
from aura.ui.widgets.open_editors import OpenEditorsView
from aura.ui.widgets.outline_view import OutlineView
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.plan_panel import PlanPanel
from aura.ui.widgets.ports_panel import PortsPanel
from aura.ui.widgets.preview_panel import PreviewPanel
from aura.ui.widgets.problems_panel import ProblemsPanel, pick_next_problem
from aura.ui.widgets.project_explorer import ProjectExplorer
from aura.ui.widgets.run_debug_panel import RunDebugPanel
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.session_history import SessionHistoryPage
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.sidebar_3d import RailButton3D
from aura.ui.widgets.spatial_map import SpatialArchitectureWidget
from aura.ui.widgets.tasks_panel import TasksPanel
from aura.ui.widgets.terminal_panel import TerminalPanel
from aura.ui.widgets.timeline_view import TimelineView, VersionDiffDialog
from aura.ui.widgets.workspace_symbols import WorkspaceSymbolDialog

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
from aura.core.application_controller import ApplicationController
from aura.services.ai_assistant_service import (  # noqa: F401 (legacy re-exports)
    _CommitMsgWorker,
    _CommitMsgWorkerSignals,
    _InlineEditWorker,
    _PrewarmWorker,
)
from aura.services.automation_service import AutomationService, _AutomationWorker  # noqa: F401
from aura.services.editor_agent_service import EditorAgentService, InlineEditProposal
from aura.services.indexing_service import (  # noqa: F401 (legacy re-exports)
    IndexingService,
    _IndexFileWorker,
    _WatchIndexSignals,
    _WatchIndexWorker,
)
from aura.services.provider_health_service import (  # noqa: F401 (legacy re-exports)
    ProviderHealthService,
    _ProviderHealthSignals,
    _ProviderHealthWorker,
)
from aura.services.workspace_service import (  # noqa: F401 (legacy re-exports)
    WorkspaceService,
    _WorkspaceWatcher,
)
from aura.ui.theme.materials import material_for
from aura.ui.theme.tokens import (
    BREAKPOINTS,
    LAYOUT,
    PANEL,
    active_tokens,
    apply_app_font,
    build_qss,
    palette_for_tokens,
    resolve_theme,
    set_active_palette,
    tokens_for,
    with_accent,
)

_PROVIDER_HEALTH_TIMEOUT_SECONDS = 8.0
_WINDOW_CONTROL_ICONS: dict[tuple[str, str], QIcon] = {}

# VS Code-style outline icons (Feather-style 24x24 stroke paths) rendered to
# QIcons and tinted with the theme's muted text color.
_RAIL_ICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="{color}" stroke-width="1.75" stroke-linecap="round" '
    'stroke-linejoin="round">{body}</svg>'
)
_RAIL_ICONS: dict[str, str] = {
    # Agent chat (message circle)
    "agent": (
        '<path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 '
        '8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 '
        '8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/>'
    ),
    # Explorer (stacked documents, VS Code style)
    "files": (
        '<path d="M15 3H8a1 1 0 0 0-1 1v13a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1V7z"/>'
        '<polyline points="15 3 15 7 19 7"/>'
        '<path d="M4 7v13a1 1 0 0 0 1 1h10"/>'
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
    # Run and Debug (play)
    "debug": (
        '<polygon points="5 3 19 12 5 21 5 3"/>'
    ),
    # Extensions (grid)
    "extensions": (
        '<rect x="3" y="3" width="7" height="7" rx="1"/>'
        '<rect x="14" y="3" width="7" height="7" rx="1"/>'
        '<rect x="14" y="14" width="7" height="7" rx="1"/>'
        '<rect x="3" y="14" width="7" height="7" rx="1"/>'
    ),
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
    "privacy": "⛨", "settings": "⚙", "debug": "▷", "extensions": "⊞",
    "testing": "✓",
}


def _rail_icon(name: str, color: str = "") -> QIcon:
    """Render a named rail icon to a QIcon tinted ``color``."""
    if not color:
        from aura.ui.theme.tokens import active_tokens

        color = str(active_tokens().get("text_muted") or "#989aa3")
    try:
        from aura.ui.widgets.icon_pack import has_icon, icon_icon

        pack_name = f"nav_{name}"
        if has_icon(pack_name):
            icon = icon_icon(pack_name, color, size=22, glow=True)
            if not icon.isNull():
                return icon
    except Exception:
        pass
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


class MainWindow(QMainWindow):
    # Emitted from worker threads when background scans finish.
    _workspace_index_ready = Signal()
    _reindex_finished = Signal(int)
    _repo_rules_generated = Signal(str)

    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.controller = ApplicationController(state)
        self.workspace_service = self.controller.workspace_service
        self.indexing_service = self.controller.indexing_service
        self.automation_service = self.controller.automation_service
        self.provider_health_service = self.controller.provider_health_service
        self.ai_assistant_service = self.controller.ai_assistant_service
        self.change_proposal_service = getattr(
            self.controller, "change_proposal_service", None
        )
        self.change_set_service = getattr(self.controller, "change_set_service", None)
        self.coordinator = self.controller.agent_coordinator
        self.task_manager = self.controller.tasks
        self.editor_agent_service = EditorAgentService(
            client_provider=self._shared_kilo_client,
            coordinator=self.coordinator,
            binary_provider=lambda: str(getattr(self.state.config_service.config.kilo, "binary", "") or "kilo"),
            model_provider=lambda: str(getattr(self.state.config_service.config.kilo, "default_model", "") or ""),
            request_timeout=300.0,
            parent=self,
        )
        self._inline_edit_editor = None
        self._inline_edit_proposal: InlineEditProposal | None = None
        self._diff_review_dialog: DiffReviewDialog | None = None
        self._change_set_dialog: ChangeSetReviewDialog | None = None
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setMinimumSize(LAYOUT["min_window_width"], LAYOUT["min_window_height"])
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._drag_pos = None
        self._current_workspace = "editor"
        self._settings_dock_visibility: dict[QDockWidget, bool] | None = None
        self._settings_return_workspace = "agent"
        self._page_dock_visibility: dict[QDockWidget, bool] | None = None
        self.resize(state.config_service.config.window.width, state.config_service.config.window.height)
        if state.config_service.config.window.maximized:
            self.showMaximized()
        self.workspace_service.files_changed.connect(self._on_workspace_files_changed)
        self.workspace_service.repo_rules_generated.connect(self._on_repo_rules_generated)
        self.indexing_service.index_ready.connect(self._refresh_context)
        self.indexing_service.index_ready.connect(self._update_index_status)
        self.indexing_service.reindex_finished.connect(self._on_reindex_finished)
        self.indexing_service.watch_index_done.connect(self._on_watch_index_done)
        self.provider_health_service.completed.connect(self._on_provider_health_result)
        self.automation_service.finished.connect(self._on_automation_finished)
        self.automation_service.failed.connect(self._on_automation_failed)
        self.automation_service.busy.connect(self._on_automation_busy)
        self._build_widgets()
        self._build_header()
        self._build_rail()
        self._build_titlebar()
        self._build_docks()
        self._build_menu()
        self._apply_saved_keybindings()
        self._connect_events()
        self._apply_window_icon()
        self._apply_theme()
        self._apply_settings()
        self._select_workspace("agent")
        self._restore_last_workspace()
        self._restore_panel_view()
        self._start_automation_scheduler()
        self._shell_sized = False
        self.statusBar().showMessage("Ready", 3000)
        # Probe provider health after the window is shown so the health chip
        # reflects the real connection state from the start.
        QTimer.singleShot(500, self, self._boot_provider_health_probe)
        QTimer.singleShot(1500, self, self._prewarm_model)

    # Backward-compatible views onto service-owned state.
    @property
    def _workspace_index_cache(self) -> dict[str, WorkspaceIndex]:
        return self.indexing_service._cache

    @property
    def _workspace_index_pending(self) -> set[str]:
        return self.indexing_service._pending

    @property
    def _watch_index_worker(self) -> _WatchIndexWorker | None:
        return self.indexing_service.watch_worker

    @property
    def _provider_health_worker(self) -> _ProviderHealthWorker | None:
        return self.provider_health_service.worker

    @property
    def _workspace_watcher(self):
        return self.workspace_service.watcher

    @property
    def _lsp_supervisor(self):
        return self.workspace_service.lsp_supervisor

    def _on_file_saved_reindex(self, path: str) -> None:
        self.indexing_service.reindex_file(path)

    def _on_workspace_files_changed(self, paths: list) -> None:
        """External file change: incrementally re-index symbols in background."""
        try:
            self.indexing_service.on_files_changed(paths)
            self.workspace_service.sync_lsp_files(list(paths or []))
        except Exception:
            pass
        self._update_index_status()

    def _restart_lsp_supervisor(self, root) -> None:
        """(Re)start workspace language servers for the newly opened root."""
        self.workspace_service.restart_lsp(root)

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

        for row in self.workspace_service.diagnostics(limit=limit):
            _add(row)
        try:
            for group in self._editor_groups():
                for row in group.workspace_diagnostics(limit=limit):
                    _add(row)
        except Exception:
            pass
        rows.sort(key=lambda r: (r.get("severity", 1) != 1, str(r.get("path")), r.get("line", 0)))
        return format_diagnostic_rows(rows, max_chars=max_chars)

    def _git_context_text(self, *, limit: int = 20) -> str:
        """Compact git state block (branch, ahead/behind, dirty files) for prompts."""
        root = self.state.workspace.root
        if root is None:
            return ""
        try:
            from aura.integrations.git import GitAdapter

            git = GitAdapter(root)
            if not git.is_repo():
                return ""
            status = git.status()
        except Exception:
            return ""
        head = f"Branch: {status.branch or '(detached)'}"
        if status.ahead or status.behind:
            head += f" (ahead {status.ahead}, behind {status.behind})"
        lines = [head]
        entries = list(status.entries)
        if entries:
            lines.append(f"Uncommitted changes ({len(entries)}):")
            for entry in entries[:limit]:
                lines.append(f"  {entry.index_status}{entry.worktree_status} {entry.path}")
            if len(entries) > limit:
                lines.append(f"  ... {len(entries) - limit} more")
        else:
            lines.append("Working tree clean.")
        return "\n".join(lines)

    def _update_index_status(self) -> None:
        """Show honest workspace-index state in the status bar."""
        label = getattr(self, "index_label", None)
        if label is None:
            return
        try:
            root = self.state.workspace.root
        except Exception:
            root = None
        if root is None:
            label.setText("")
            label.setVisible(False)
            return
        key = str(root)
        pending = key in self._workspace_index_pending
        watch = getattr(self.indexing_service, "watch_worker", None) is not None
        indexed = key in self._workspace_index_cache and self._workspace_index_cache[key].file_count > 0
        if pending or watch:
            label.setText("◌ Indexing…")
            label.setToolTip("Workspace indexing in progress")
        elif indexed:
            label.setText("✓ Indexed")
            label.setToolTip("Workspace index is up to date")
        else:
            label.setText("○ Not indexed")
            label.setToolTip("Workspace has not been indexed yet")
        label.setVisible(self.width() >= 1120)

    def _on_watch_index_done(self) -> None:
        # Keep git/branch indicators fresh after external edits too.
        self._update_index_status()
        try:
            self._update_branch_label()
            refresh = getattr(self.chat_panel, "_refresh_git_strip", None)
            if callable(refresh):
                refresh()
        except Exception:
            pass

    def _prewarm_model(self) -> None:
        self.ai_assistant_service.prewarm()

    def _apply_window_icon(self) -> None:
        icon_path = Path(__file__).resolve().parent / "assets" / "kali.svg"
        if icon_path.exists():
            try:
                from aura.ui.qt import QIcon

                self.setWindowIcon(QIcon(str(icon_path)))
            except Exception:
                pass

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        stack = getattr(self, "toasts", None)
        if stack is not None:
            stack.reposition()
        self._sync_titlebar_compact()
        self._sync_statusbar_compact()
        self._position_command_center()
        self._sync_responsive_docks()
        sweep = getattr(self, "chrome_sweep", None)
        if sweep is not None:
            sweep.follow_host()

    _TEXT_STATUS_CHIPS = frozenset(
        {"blame_label", "cost_label", "usage_label", "agent_label", "index_label"}
    )

    @staticmethod
    def _status_chip_has_content(widget) -> bool:
        """A text chip with nothing to say collapses instead of drawing a pill."""
        text = str(widget.text() or "").strip() if hasattr(widget, "text") else ""
        if text:
            return True
        pixmap = widget.pixmap() if hasattr(widget, "pixmap") else None
        if pixmap is not None and not pixmap.isNull():
            return True
        icon = widget.icon() if hasattr(widget, "icon") else None
        return icon is not None and not icon.isNull()

    def _sync_statusbar_compact(self) -> None:
        """Drop secondary status-bar indicators when the window gets narrow."""
        width = self.width()
        for attr, visible in (
            ("blame_label", width >= 1480),
            ("cost_label", width >= 1620),
            ("usage_label", width >= 1300),
            ("indent_label", width >= 1180),
            ("encoding_label", width >= 1100),
            ("eol_label", width >= 1060),
            ("agent_label", width >= 1340),
            ("status_beacon", width >= 1340),
            ("model_label", width >= 1200),
            ("index_label", width >= 1120),
            ("privacy_label", width >= 1560),
            ("notification_button", width >= 1560),
        ):
            widget = getattr(self, attr, None)
            if widget is None:
                continue
            if attr in self._TEXT_STATUS_CHIPS and not self._status_chip_has_content(widget):
                widget.setVisible(False)
                continue
            if attr == "agent_label" and self._is_passive_agent_status(widget.text()):
                widget.setVisible(False)
                continue
            widget.setVisible(visible)
        # Transient status messages own the left cluster; never paint static
        # indicators underneath an active message.
        if self.statusBar().currentMessage():
            for widget in getattr(self, "_status_left_widgets", []):
                widget.setVisible(False)

    def _sync_responsive_docks(self) -> None:
        """Collapse secondary docks on narrow windows and restore them on widen.

        Only docks this method hid are ever re-shown; a dock the user toggled
        open (or closed) at a narrow width is left alone.
        """
        if not getattr(self, "_shell_sized", False):
            return
        width = self.width()
        auto_hidden = getattr(self, "_auto_hidden_docks", None)
        if auto_hidden is None:
            auto_hidden = self._auto_hidden_docks = set()
        narrow_keep = getattr(self, "_narrow_keep_docks", None)
        if narrow_keep is None:
            narrow_keep = self._narrow_keep_docks = set()
        for key, attr, limit in (
            ("agent", "chat_dock", BREAKPOINTS["narrow_agent"]),
            ("explorer", "explorer_dock", BREAKPOINTS["narrow_explorer"]),
        ):
            dock = getattr(self, attr, None)
            if dock is None:
                continue
            if width < limit:
                if key in narrow_keep:
                    continue
                if dock.isVisible():
                    dock.setVisible(False)
                    auto_hidden.add(key)
            else:
                narrow_keep.discard(key)
                if key in auto_hidden:
                    auto_hidden.discard(key)
                    dock.setVisible(True)
                    if key == "explorer":
                        self._animate_dock_reveal(dock, 220)
        self._sync_dock_rail()

    def _sync_titlebar_compact(self) -> None:
        """Drop secondary title-bar controls on narrow windows so the chrome stays clean."""
        width = self.width()
        for attr, visible in (
            ("title_model_chip", width >= 1720),
            ("title_status_chip", width >= 1560),
            ("title_settings_btn", width >= 1340),
            ("_title_layout_menu_btn", width >= 1340),
        ):
            control = getattr(self, attr, None)
            if control is not None:
                control.setVisible(visible)

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if not self._shell_sized:
            self._shell_sized = True
            # Apply after the first layout pass so Qt keeps the dock widths.
            QTimer.singleShot(0, self, self._apply_shell_sizes)
            self._apply_shell_sizes()
            self._apply_native_corner_preference()
        if not getattr(self, "_focus_hook_installed", False):
            app = QApplication.instance()
            if app is not None:
                app.focusChanged.connect(self._on_focus_changed)
                self._focus_hook_installed = True
        self._sync_aurora()
        self._position_command_center()
        if not getattr(self, "_boot_faded", False):
            self._boot_faded = True
            self._fade_window_in()

    def _fade_window_in(self) -> None:
        """Ease the window in on first show (skipped for reduced motion)."""
        if not getattr(self, "_motion_ok", True):
            return
        animation = fade_window(self, 260)
        if animation is None:
            try:
                self.setWindowOpacity(1.0)
            except RuntimeError:
                pass

    def _apply_native_corner_preference(self) -> None:
        """Ask Windows 11 to round the frameless window corners (no-op elsewhere)."""
        try:
            import ctypes
            import sys

            if sys.platform != "win32":
                return
            hwnd = int(self.winId())
            preference = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd,
                33,  # DWMWA_WINDOW_CORNER_PREFERENCE
                ctypes.byref(preference),
                ctypes.sizeof(preference),
            )
        except Exception:
            pass

    def _sync_aurora(self) -> None:
        """Run the live aurora clock only while visible and motion is allowed."""
        timer = getattr(self, "_aurora_timer", None)
        if timer is None:
            return
        live = bool(getattr(self, "_ambient_enabled", True) and getattr(self, "_motion_ok", True))
        if live and self.isVisible() and not self.isMinimized():
            self._aurora_started = time.monotonic()
            self._aurora_phase = 0.0
            timer.start()
        else:
            timer.stop()
            self._aurora_phase = None
            self._ambient_parallax = (0.0, 0.0)
            self._ambient_parallax_velocity = (0.0, 0.0)

    def _agent_busy(self) -> bool:
        """True while the agent runtime is streaming a turn."""
        chat = getattr(self, "chat_panel", None)
        running = getattr(chat, "is_running", None)
        if running is None:
            return False
        try:
            return bool(running())
        except Exception:
            return False

    def _tick_aurora(self) -> None:
        if not self.isVisible() or self.isMinimized():
            return
        # Keep streaming replies smooth on ARM64: hold the last ambient frame
        # and pause the welcome hero clocks while the agent is generating.
        if self._agent_busy():
            if not getattr(self, "_hero_motion_paused", False):
                self._hero_motion_paused = True
                for group in self._editor_groups():
                    group.set_motion_enabled(False)
            return
        if getattr(self, "_hero_motion_paused", False):
            self._hero_motion_paused = False
            for group in self._editor_groups():
                group.set_motion_enabled(bool(getattr(self, "_motion_ok", True)))
        self._aurora_phase = time.monotonic() - self._aurora_started
        self._update_ambient_parallax()
        self.update()

    def _parallax_strength(self) -> float:
        """Quiet the stage while typing or on narrow workbench layouts."""
        strength = 0.68 if self.width() < 1000 else 1.0
        if getattr(self, "_zen_mode", False):
            strength *= 0.55
        focus = QApplication.focusWidget()
        if focus is not None and any(
            focus.inherits(name) for name in ("QPlainTextEdit", "QTextEdit", "QLineEdit")
        ):
            strength *= 0.36
        return strength

    def _update_ambient_parallax(self) -> None:
        """Ease the live stage toward the pointer for a subtle head-tracking feel."""
        width, height = self.width(), self.height()
        if width <= 0 or height <= 0:
            return
        local = self.mapFromGlobal(QCursor.pos())
        if 0 <= local.x() < width and 0 <= local.y() < height:
            strength = self._parallax_strength()
            target_x = max(-1.0, min(1.0, (local.x() / width - 0.5) * 2.0)) * strength
            target_y = max(-1.0, min(1.0, (local.y() / height - 0.5) * 2.0)) * strength
        else:
            target_x, target_y = 0.0, 0.0
        current_x, current_y = getattr(self, "_ambient_parallax", (0.0, 0.0))
        vx, vy = getattr(self, "_ambient_parallax_velocity", (0.0, 0.0))
        vx = (vx + (target_x - current_x) * 0.11) * 0.78
        vy = (vy + (target_y - current_y) * 0.11) * 0.78
        next_x = max(-1.0, min(1.0, current_x + vx))
        next_y = max(-1.0, min(1.0, current_y + vy))
        if next_x in (-1.0, 1.0):
            vx = 0.0
        if next_y in (-1.0, 1.0):
            vy = 0.0
        self._ambient_parallax = (next_x, next_y)
        self._ambient_parallax_velocity = (vx, vy)

    def _apply_shell_sizes(self) -> None:
        """Restore persisted sidebar layout: visibility, widths and view."""
        sidebar = getattr(self.state.config_service.config, "sidebar", None)
        if sidebar is None:
            return
        explorer_dock = getattr(self, "explorer_dock", None)
        chat_dock = getattr(self, "chat_dock", None)
        panel_dock = getattr(self, "terminal_dock", None)
        if explorer_dock is not None:
            view = sidebar.explorer_view
            if view in ("files", "search", "git", "debug"):
                self.explorer_panel.switch_tab(view)
            explorer_dock.setVisible(bool(sidebar.explorer_visible))
        if chat_dock is not None:
            chat_dock.setVisible(bool(sidebar.agent_visible))
        if panel_dock is not None:
            panel_dock.setVisible(bool(sidebar.panel_visible))
        explorer_width = max(220, min(480, int(sidebar.explorer_width or PANEL["sidebar"])))
        agent_width = max(340, min(640, int(sidebar.agent_width or PANEL["agent"])))
        horizontal_docks: list[QDockWidget] = []
        horizontal_sizes: list[int] = []
        if explorer_dock is not None:
            horizontal_docks.append(explorer_dock)
            horizontal_sizes.append(explorer_width)
        if chat_dock is not None:
            horizontal_docks.append(chat_dock)
            horizontal_sizes.append(agent_width)
        if horizontal_docks:
            self.resizeDocks(horizontal_docks, horizontal_sizes, Qt.Orientation.Horizontal)
        if panel_dock is not None:
            self.resizeDocks(
                [panel_dock],
                [max(150, int(sidebar.panel_height or 200))],
                Qt.Orientation.Vertical,
            )
        explorer = getattr(self, "explorer", None)
        if explorer is not None:
            explorer.set_sort_order(str(getattr(sidebar, "sort_order", "name") or "name"))
        self._apply_status_bar_visibility(bool(getattr(sidebar, "status_bar_visible", True)))
        self._restore_agent_inner_sidebar(sidebar)
        open_editors = getattr(self, "open_editors", None)
        if open_editors is not None and hasattr(open_editors, "set_collapsed"):
            open_editors.set_collapsed(bool(sidebar.open_editors_collapsed))
        sessions = getattr(self, "sessions_sidebar", None)
        if sessions is not None and hasattr(sessions, "apply_persisted_state"):
            sessions.apply_persisted_state(
                list(getattr(sidebar, "sessions_collapsed_groups", []) or []),
                bool(getattr(sidebar, "sessions_minimap_visible", True)),
            )
        self._sync_dock_rail()

    def _restore_agent_inner_sidebar(self, sidebar) -> None:
        """Restore the agent rail's chats/plan page without forcing it open."""
        chat = getattr(self, "chat_panel", None)
        if chat is None:
            return
        view = sidebar.agent_inner_view
        if view not in ("chats", "plan"):
            view = "chats"
        select = getattr(chat, "select_sidebar_view", None)
        if callable(select):
            select(view)
        if sidebar.agent_inner_visible:
            return
        stack = getattr(chat, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(False)
        for name in ("sidebar_toggle", "plan_toggle"):
            toggle = getattr(chat, name, None)
            if toggle is not None:
                toggle.blockSignals(True)
                toggle.setChecked(False)
                toggle.blockSignals(False)
        signal = getattr(chat, "sidebar_visibility_changed", None)
        if signal is not None:
            signal.emit(False)

    def _build_widgets(self) -> None:
        self.editor_tabs = EditorTabs(self)
        self.editor_tabs.new_file_requested.connect(self.editor_tabs.new_untitled)
        self.editor_tabs.open_file_requested.connect(self.open_file_dialog)
        self.editor_tabs.open_folder_requested.connect(self.open_folder_dialog)
        self.editor_tabs.command_palette_requested.connect(self.show_command_palette)
        self.editor_tabs.session_requested.connect(self._on_history_session_open)
        self.open_editors = OpenEditorsView(self)
        self.outline_view = OutlineView(self)
        self.timeline_view = TimelineView(self)
        self.problems_panel = ProblemsPanel(self)
        self.toasts = ToastStack(self)
        self._notifications: list[dict] = []
        self._unread_notifications = 0
        self._outline_timer = QTimer(self)
        self._outline_timer.setSingleShot(True)
        self._outline_timer.setInterval(350)
        self._outline_timer.timeout.connect(self._refresh_outline)
        self._cursor_position = (1, 1)
        self._blame_cache: dict[tuple[str, int], dict | None] = {}
        self._last_blame_info: dict | None = None
        self._blame_timer = QTimer(self)
        self._blame_timer.setSingleShot(True)
        self._blame_timer.setInterval(220)
        self._blame_timer.timeout.connect(self._refresh_blame_status)
        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.setSingleShot(True)
        self._auto_save_timer.setInterval(1000)
        self._auto_save_timer.timeout.connect(self._auto_save_now)
        self._auto_saving = False
        self._panel_maximized = False
        self._panel_restore_height = 220
        self._zen_mode = False
        self._ambient_intensity = 1.0
        self._ambient_parallax_velocity = (0.0, 0.0)
        self._zen_state: dict[str, bool] = {}
        self._editor_mru: list[str] = []
        self._editor_switcher: EditorSwitcher | None = None
        self._editor_group_maximized: EditorTabs | None = None
        self._max_group_hidden: list[EditorTabs] = []
        self._compare_path: str | None = None
        self._auto_reveal_explorer = True
        editor_corner = QWidget(self.editor_tabs)
        editor_corner.setObjectName("editorTabCorner")
        corner_lay = QHBoxLayout(editor_corner)
        corner_lay.setContentsMargins(0, 0, 4, 0)
        corner_lay.setSpacing(2)
        new_tab_btn = QToolButton(editor_corner)
        new_tab_btn.setObjectName("editorNewTabButton")
        new_tab_btn.setToolTip("New File (Ctrl+N)")
        new_tab_btn.setAccessibleName("New File")
        new_tab_btn.setAutoRaise(True)
        new_tab_btn.setFixedSize(20, 20)
        new_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_tab_btn.setText("\uff0b")
        new_tab_btn.clicked.connect(self.editor_tabs.new_untitled)
        corner_lay.addWidget(new_tab_btn)
        self._editor_new_tab_button = new_tab_btn
        tabs_list_btn = QToolButton(editor_corner)
        tabs_list_btn.setObjectName("editorTabListButton")
        tabs_list_btn.setToolTip("Open editors")
        tabs_list_btn.setAccessibleName("Open editors")
        tabs_list_btn.setAutoRaise(True)
        tabs_list_btn.setFixedSize(20, 20)
        tabs_list_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        tabs_list_btn.setText("\u2304")
        tabs_list_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._tabs_menu = QMenu(tabs_list_btn)
        self._tabs_menu.aboutToShow.connect(self._populate_tabs_menu)
        tabs_list_btn.setMenu(self._tabs_menu)
        corner_lay.addWidget(tabs_list_btn)
        self.editor_tabs.setCornerWidget(editor_corner, Qt.Corner.TopRightCorner)
        self._editor_tabs_list_button = tabs_list_btn
        self.settings_workspace = SettingsWorkspace(
            self.state.config_service.config,
            self,
            mcp_manager=getattr(self.state, "mcp_manager", None),
            workspace_root=(
                str(self.state.workspace.root) if self.state.workspace.root else None
            ),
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
        close_split_btn.setAccessibleName("Toggle editor group B")
        close_split_btn.setAutoRaise(True)
        close_split_btn.setFixedSize(18, 18)
        close_split_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_split_btn.clicked.connect(self._toggle_split_editor)
        self.editor_tabs_b.setCornerWidget(close_split_btn, Qt.Corner.TopRightCorner)
        self._split_close_btn = close_split_btn
        self.editor_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.editor_splitter.setObjectName("editorSplitter")
        self.editor_splitter.setChildrenCollapsible(False)
        self.editor_tabs_c = EditorTabs(self)
        self.editor_tabs_c.setObjectName("editorTabsC")
        close_split_c_btn = QToolButton(self.editor_tabs_c)
        close_split_c_btn.setObjectName("splitCloseButton")
        close_split_c_btn.hide()
        close_split_c_btn.setText("✕")
        close_split_c_btn.setToolTip("Open group C (Ctrl+Alt+\\)")
        close_split_c_btn.setAccessibleName("Toggle editor group C")
        close_split_c_btn.setAutoRaise(True)
        close_split_c_btn.setFixedSize(18, 18)
        close_split_c_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_split_c_btn.clicked.connect(self._toggle_third_editor_group)
        self.editor_tabs_c.setCornerWidget(close_split_c_btn, Qt.Corner.TopRightCorner)
        self._split_close_btn_c = close_split_c_btn
        self.editor_tabs_d = EditorTabs(self)
        self.editor_tabs_d.setObjectName("editorTabsD")
        close_split_d_btn = QToolButton(self.editor_tabs_d)
        close_split_d_btn.setObjectName("splitCloseButton")
        close_split_d_btn.hide()
        close_split_d_btn.setText("✕")
        close_split_d_btn.setToolTip("Open group D (Ctrl+Alt+Shift+\\)")
        close_split_d_btn.setAccessibleName("Toggle editor group D")
        close_split_d_btn.setAutoRaise(True)
        close_split_d_btn.setFixedSize(18, 18)
        close_split_d_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_split_d_btn.clicked.connect(self._toggle_fourth_editor_group)
        self.editor_tabs_d.setCornerWidget(close_split_d_btn, Qt.Corner.TopRightCorner)
        self._split_close_btn_d = close_split_d_btn
        self.editor_splitter.addWidget(self.editor_tabs)
        self.editor_splitter.addWidget(self.editor_tabs_b)
        self.editor_splitter.addWidget(self.editor_tabs_c)
        self.editor_splitter.addWidget(self.editor_tabs_d)
        self.editor_tabs_e = EditorTabs(self)
        self.editor_tabs_e.setObjectName("editorTabsE")
        close_split_e_btn = QToolButton(self.editor_tabs_e)
        close_split_e_btn.setObjectName("splitCloseButton")
        close_split_e_btn.hide()
        close_split_e_btn.setText("✕")
        close_split_e_btn.setToolTip("Open group E (Split Down)")
        close_split_e_btn.setAccessibleName("Toggle editor group E")
        close_split_e_btn.setAutoRaise(True)
        close_split_e_btn.setFixedSize(18, 18)
        close_split_e_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_split_e_btn.clicked.connect(self._toggle_vertical_split_editor)
        self.editor_tabs_e.setCornerWidget(close_split_e_btn, Qt.Corner.TopRightCorner)
        self._split_close_btn_e = close_split_e_btn
        self.editor_vsplitter = QSplitter(Qt.Orientation.Vertical, self)
        self.editor_vsplitter.setObjectName("editorVerticalSplitter")
        self.editor_vsplitter.setChildrenCollapsible(False)
        self.editor_vsplitter.addWidget(self.editor_splitter)
        self.editor_vsplitter.addWidget(self.editor_tabs_e)
        for group in self._editor_groups():
            group.terminal_requested.connect(lambda: self._show_panel_tab("Terminal"))
            group.agent_requested.connect(lambda: self._show_chat_dock(True))
        self.editor_tabs_b.hide()
        self.editor_tabs_c.hide()
        self.editor_tabs_d.hide()
        self.editor_tabs_e.hide()
        self.editor_split_container = QWidget(self)
        self.editor_split_container.setObjectName("editorSplitContainer")
        split_lay = QVBoxLayout(self.editor_split_container)
        split_lay.setContentsMargins(0, 0, 0, 0)
        split_lay.setSpacing(0)
        self.editor_toolbar = EditorToolbar(self.editor_split_container)
        self.editor_toolbar.add_group()
        self.editor_toolbar.add_button("find", "search", "Find / Replace (Ctrl+F)", self._toggle_find)
        self.editor_toolbar.add_button("goto_line", "chevron_right", "Go to Line (Ctrl+G)", self._go_to_line)
        self.editor_toolbar.add_button("goto_symbol", "activity", "Go to Symbol (Ctrl+Shift+O)", self._go_to_symbol)
        self.editor_toolbar.end_group()
        self.editor_toolbar.add_group()
        self.editor_toolbar.add_button("split", "split", "Split Editor (Ctrl+\\)", self._toggle_split_editor)
        self.editor_toolbar.add_button(
            "copy_path", "file", "Copy Path of Active File", lambda: self._copy_active_path(False)
        )
        self.editor_toolbar.add_button(
            "reveal", "folder", "Reveal Active File in Explorer", self._reveal_active_in_explorer
        )
        self.editor_toolbar.end_group()
        self.editor_toolbar.add_group()
        self.editor_toolbar.add_button(
            "word_wrap", "panel", "Toggle Word Wrap (Alt+Z)", self._toggle_word_wrap, checkable=True
        )
        self.editor_toolbar.add_button(
            "minimap", "expand", "Toggle Minimap", self._toggle_minimap, checkable=True
        )
        self.editor_toolbar.end_group()
        self._sync_editor_toolbar_state()
        split_lay.addWidget(self.editor_toolbar)
        split_lay.addWidget(self.editor_vsplitter)
        self.workspace_stack.addWidget(self.editor_split_container)
        if QShortcut is not None:
            self._split_shortcut = QShortcut(QKeySequence("Ctrl+\\"), self)
            self._split_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._split_shortcut.activated.connect(self._toggle_split_editor)
            self._switch_shortcut = QShortcut(QKeySequence("Ctrl+Tab"), self)
            self._switch_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._switch_shortcut.activated.connect(lambda: self._show_editor_switcher(False))
            self._switch_back_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Tab"), self)
            self._switch_back_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._switch_back_shortcut.activated.connect(lambda: self._show_editor_switcher(True))
            self._group_shortcuts = []
            for group_index in range(5):
                sc = QShortcut(QKeySequence(f"Ctrl+{group_index + 1}"), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(lambda i=group_index: self._focus_editor_group(i))
                self._group_shortcuts.append(sc)
            self._view_shortcuts = []
            for sequence, view in (
                ("Ctrl+Shift+E", "files"),
                ("Ctrl+Shift+G", "git"),
                ("Ctrl+Shift+D", "debug"),
                ("Ctrl+Shift+X", "extensions"),
            ):
                sc = QShortcut(QKeySequence(sequence), self)
                sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(lambda v=view: self._open_sidebar_view(v))
                self._view_shortcuts.append(sc)
            self._language_shortcut = QShortcut(QKeySequence("Ctrl+K, M"), self)
            self._language_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            self._language_shortcut.activated.connect(self._show_language_menu)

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
        shell_layout.addWidget(self.workspace_stack, 1)
        self.setCentralWidget(self._shell_container)
        self.settings_workspace.settings_saved.connect(self._save_settings)
        self.settings_workspace.cancel_requested.connect(self._cancel_settings)
        self.settings_workspace.model_requested.connect(self.open_model_dialog)

        self.explorer = ProjectExplorer(self)
        self.terminal = TerminalPanel(self.state.process_supervisor, self)
        self.output_panel = OutputPanel(self)
        self.debug_console = DebugConsole(self)
        self.ports_panel = PortsPanel(self)
        self.git_details_panel = GitDetailsPanel(self)
        self.tasks_panel = TasksPanel(self.state.process_supervisor, self)
        self._task_problems: list[dict] = []
        self.checks_panel = ChecksPanel(self)
        self.git_panel = GitPanel(self)
        self.search_panel = SearchPanel(self)
        self.run_debug_panel = RunDebugPanel(self)
        self.debug_session = PythonDebugSession(self)
        self.node_debug_session = NodeDebugSession(self)
        self._last_debug_path = ""
        self.plan_panel = PlanPanel(self)
        self.extensions_view = ExtensionsView(self)
        self.explorer_panel = ExplorerPanel(
            self.explorer,
            self.search_panel,
            self.git_panel,
            self,
            debug=self.run_debug_panel,
            plan=self.plan_panel,
            extensions=self.extensions_view,
        )
        self.explorer_panel.attach_open_editors(self.open_editors)
        self.explorer_panel.attach_outline(self.outline_view)
        self.explorer_panel.attach_timeline(self.timeline_view)
        self.chat_panel = ChatPanel(self.state, self, explorer_panel=self.explorer_panel)
        self.chat_panel.hide_dock_requested.connect(self._toggle_chat_dock)
        self.chat_panel.set_lsp_diagnostics_provider(self._lsp_diagnostics_text)
        self.chat_panel.set_editor_context_provider(self._chat_editor_context_block)
        self.chat_panel.set_git_context_provider(self._git_context_text)
        self.chat_panel.set_unsaved_buffers_provider(self._dirty_editor_buffers)
        self.chat_panel.set_ide_state_provider(self._ide_context_state_for_mcp)
        self.chat_panel.set_attachment_freshness_provider(self._attachment_fresh_text)
        self.chat_panel.plan_updated.connect(self.plan_panel.set_steps)
        self.plan_panel.execute_requested.connect(self._execute_plan_from_sidebar)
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
        self.sessions_sidebar.state_changed.connect(self._persist_sessions_sidebar_state)
        self.chat_panel.session_updated.connect(self._on_chat_session_updated)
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

        # Project Intelligence: the workspace architecture map as a full page.
        self.intelligence_page = QWidget(self)
        intelligence_layout = QVBoxLayout(self.intelligence_page)
        intelligence_layout.setContentsMargins(0, 0, 0, 0)
        intelligence_layout.setSpacing(0)
        self.spatial_widget.setParent(self.intelligence_page)
        self.spatial_widget.setVisible(True)
        intelligence_layout.addWidget(self.spatial_widget)
        self.workspace_stack.addWidget(self.intelligence_page)

        self.settings_page = QWidget(self)
        page_layout = QVBoxLayout(self.settings_page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        page_layout.setSpacing(0)
        self.settings_workspace.setParent(self.settings_page)
        self.settings_workspace.setVisible(True)
        page_layout.addWidget(self.settings_workspace, 1)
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
        """VS Code-style title strip: command center + window controls.

        Mounted in the menu bar's top-right corner so the whole window shares
        one 32 px chrome row (menus on the left, command center and window
        controls on the far right) that spans above the editor and both docks.
        """
        self.titlebar.setFixedHeight(32)

        lay = QHBoxLayout(self.titlebar)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(8)
        lay.addStretch(1)

        # VS Code-style layout controls: toggle the side bar, bottom panel and
        # agent dock without leaving the title bar.
        self._title_layout_buttons: list[tuple[QToolButton, str]] = []

        def layout_toggle(icon_name: str, tip: str, callback) -> QToolButton:
            btn = QToolButton(self.titlebar)
            btn.setObjectName("titleLayoutButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            btn.setFixedSize(26, 24)
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            icon = _rail_icon(icon_name, self._rail_icon_color())
            if icon.isNull():
                icon = ui_icon(icon_name, self._rail_icon_color(), size=14)
            if not icon.isNull():
                btn.setIcon(icon)
                try:
                    from aura.ui.motion import attach_hover_lift

                    attach_hover_lift(btn, base=14, lift=2)
                except Exception:
                    pass
            else:
                btn.setText({"files": "\u25a4", "terminal": "\u25ad", "agent": "\u25c8"}.get(icon_name, "\u2022"))
            btn.clicked.connect(callback)
            self._title_layout_buttons.append((btn, icon_name))
            return btn

        self._title_sidebar_btn = layout_toggle(
            "files", "Toggle Primary Side Bar (Ctrl+B)", self._toggle_explorer_dock
        )
        self._title_panel_btn = layout_toggle(
            "terminal", "Toggle Panel (Ctrl+J)", self._toggle_dock_panel
        )
        self._title_agent_btn = layout_toggle(
            "agent", "Toggle Agent Panel (Ctrl+Alt+B)", self._toggle_chat_dock
        )
        for btn in (self._title_sidebar_btn, self._title_panel_btn, self._title_agent_btn):
            lay.addWidget(btn)

        self._title_layout_menu_btn = QToolButton(self.titlebar)
        self._title_layout_menu_btn.setObjectName("titleLayoutButton")
        self._title_layout_menu_btn.setText("\u25be")
        self._title_layout_menu_btn.setToolTip("Layout presets")
        self._title_layout_menu_btn.setAccessibleName("Layout presets")
        self._title_layout_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title_layout_menu_btn.setFixedSize(22, 24)
        self._title_layout_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        layout_menu = QMenu(self._title_layout_menu_btn)
        for preset_key, preset_label in self._LAYOUT_PRESETS:
            preset_action = layout_menu.addAction(preset_label)
            preset_action.triggered.connect(
                lambda _checked=False, k=preset_key: self._apply_layout_preset(k)
            )
        self._title_layout_menu_btn.setMenu(layout_menu)
        lay.addWidget(self._title_layout_menu_btn)
        lay.addSpacing(4)

        self.title_project_chip = QToolButton(self.titlebar)
        self.title_project_chip.setObjectName("titleProjectChip")
        self.title_project_chip.setText("No folder")
        self.title_project_chip.setToolTip("Workspace switcher — open a folder or recent project")
        self.title_project_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_project_chip.setFixedHeight(22)
        self.title_project_chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.title_project_chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._title_project_menu = QMenu(self.title_project_chip)
        self._title_project_menu.aboutToShow.connect(self._rebuild_title_project_menu)
        self.title_project_chip.setMenu(self._title_project_menu)
        lay.addWidget(self.title_project_chip)
        lay.addSpacing(2)

        # Agent connection + current model + settings access (UI-02 title bar).
        self.title_status_chip = QToolButton(self.titlebar)
        self.title_status_chip.setObjectName("titleStatusChip")
        self.title_status_chip.setText("\u25cf Agent")
        self.title_status_chip.setToolTip("Agent connection state — click to toggle the agent panel")
        self.title_status_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_status_chip.setFixedHeight(22)
        self.title_status_chip.clicked.connect(self._toggle_chat_dock)
        lay.addWidget(self.title_status_chip)

        self.title_model_chip = QToolButton(self.titlebar)
        self.title_model_chip.setObjectName("titleStatusChip")
        self.title_model_chip.setText(self._model_status_text())
        self.title_model_chip.setToolTip("Current AI model — click to open Models")
        self.title_model_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_model_chip.setFixedHeight(22)
        self.title_model_chip.clicked.connect(lambda: self._select_workspace("models"))
        lay.addWidget(self.title_model_chip)

        self.title_settings_btn = layout_toggle(
            "settings", "Settings", lambda: self._select_workspace("settings")
        )
        lay.addWidget(self.title_settings_btn)
        lay.addSpacing(2)

        # VS Code-style command center: mounted as a centre overlay on the
        # menu bar by _mount_command_center (see _build_menu).
        self.command_center = QToolButton()
        self.command_center.setObjectName("commandCenter")
        self.command_center.setCursor(Qt.CursorShape.PointingHandCursor)
        self.command_center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.command_center.setMinimumWidth(220)
        self.command_center.setMaximumWidth(300)
        self.command_center.setFixedHeight(22)
        self.command_center.setText("⌕  Search files or run a command")
        self.command_center.setToolTip("Search files and run commands (Ctrl+K)")
        self.command_center.setAccessibleName("Command center")
        self.command_center.clicked.connect(self.show_command_palette)
        self._command_keycap = QLabel("Ctrl K", self.command_center)
        self._command_keycap.setObjectName("commandCenterKey")
        self._command_keycap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._command_keycap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._command_keycap.setFixedHeight(16)

        self.btn_min = QToolButton()
        self.btn_min.setObjectName("kali-win-btn")
        self.btn_min.setIconSize(QSize(14, 14))
        self.btn_min.setFixedSize(32, 32)
        self.btn_min.setToolTip("Minimize")
        self.btn_min.setAccessibleName("Minimize window")
        self.btn_min.clicked.connect(self.showMinimized)
        lay.addWidget(self.btn_min)

        self.btn_max = QToolButton()
        self.btn_max.setObjectName("kali-win-btn")
        self.btn_max.setIconSize(QSize(14, 14))
        self.btn_max.setFixedSize(32, 32)
        self.btn_max.setToolTip("Maximize")
        self.btn_max.setAccessibleName("Maximize window")
        self.btn_max.clicked.connect(self._toggle_maximize)
        lay.addWidget(self.btn_max)

        self.btn_close = QToolButton()
        self.btn_close.setObjectName("kali-win-close")
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setFixedSize(32, 32)
        self.btn_close.setToolTip("Close")
        self.btn_close.setAccessibleName("Close window")
        self.btn_close.clicked.connect(self.close)
        lay.addWidget(self.btn_close)

        self._refresh_window_control_icons()
        try:
            self.windowStateChanged.connect(lambda _state: self._refresh_window_control_icons())
        except Exception:
            pass
        self.titlebar.raise_()

    def _window_control_icon(self, kind: str, color: str) -> QIcon:
        """Crisp vector glyphs for minimize / maximize / restore / close."""
        key = (kind, color)
        cached = _WINDOW_CONTROL_ICONS.get(key)
        if cached is not None:
            return cached
        scale = 2
        size = 16
        image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(color), 1.35 * scale)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        c = float(scale)
        if kind == "min":
            painter.drawLine(QPointF(4.0 * c, 10.5 * c), QPointF(12.0 * c, 10.5 * c))
        elif kind == "max":
            painter.drawRoundedRect(QRectF(4.2 * c, 4.2 * c, 7.6 * c, 7.6 * c), 1.2 * c, 1.2 * c)
        elif kind == "restore":
            painter.drawRoundedRect(QRectF(3.4 * c, 6.2 * c, 6.4 * c, 6.4 * c), 1.1 * c, 1.1 * c)
            painter.drawRoundedRect(QRectF(6.2 * c, 3.4 * c, 6.4 * c, 6.4 * c), 1.1 * c, 1.1 * c)
        else:
            painter.drawLine(QPointF(4.4 * c, 4.4 * c), QPointF(11.6 * c, 11.6 * c))
            painter.drawLine(QPointF(11.6 * c, 4.4 * c), QPointF(4.4 * c, 11.6 * c))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(c)
        icon = QIcon(pixmap)
        _WINDOW_CONTROL_ICONS[key] = icon
        return icon

    def _refresh_window_control_icons(self) -> None:
        tokens = getattr(self, "_tokens", None) or {}
        color = str(tokens.get("text_muted") or "#989aa3")
        try:
            self.btn_min.setIcon(self._window_control_icon("min", color))
            maximized = self.isMaximized()
            self.btn_max.setIcon(self._window_control_icon("restore" if maximized else "max", color))
            self.btn_max.setToolTip("Restore" if maximized else "Maximize")
            self.btn_max.setAccessibleName("Restore window" if maximized else "Maximize window")
            self.btn_close.setIcon(self._window_control_icon("close", color))
        except Exception:
            pass

    def _set_title_project(self, name: str) -> None:
        chip = getattr(self, "title_project_chip", None)
        if chip is None:
            return
        label = str(name or "").strip()
        chip.setText(label or "No folder")
        chip.setToolTip(label or "No folder open")

    def _rebuild_title_project_menu(self) -> None:
        menu = getattr(self, "_title_project_menu", None)
        if menu is None:
            return
        menu.clear()
        open_action = menu.addAction("Open Folder…")
        open_action.triggered.connect(self.open_folder_dialog)
        recents = [
            path
            for path in getattr(self.state.config_service.config, "recent_workspaces", []) or []
            if path and Path(path).is_dir()
        ]
        if recents:
            menu.addSeparator()
            for path in recents[:8]:
                action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
                action.setToolTip(path)
                action.triggered.connect(lambda _checked=False, p=path: self.open_workspace(p))
        menu.addSeparator()
        close_action = menu.addAction("Close Folder")
        root = getattr(self.state.workspace, "root", None)
        close_action.setEnabled(bool(root))
        close_action.triggered.connect(self._close_workspace)

    _LAYOUT_PRESETS: tuple[tuple[str, str], ...] = (
        ("default", "Default (explorer + agent)"),
        ("editor", "Editor focus"),
        ("review", "Review changes"),
        ("debug", "Debug session"),
        ("terminal", "Terminal workspace"),
    )

    def _apply_layout_preset(self, key: str) -> None:
        """Apply a curated workbench layout preset."""
        label = dict(self._LAYOUT_PRESETS).get(key, key)
        dock = getattr(self, "terminal_dock", None)

        def panel(title: str = "") -> None:
            if title:
                self._show_panel_tab(title)
            elif dock is not None and dock.isVisible():
                self._toggle_dock_panel()

        if key == "editor":
            self._show_explorer_dock(False)
            self._show_chat_dock(False)
            panel("")
        elif key == "review":
            self._show_explorer_dock(True)
            self.explorer_panel.switch_tab("git")
            self._show_chat_dock(True)
            panel("")
        elif key == "debug":
            self._show_explorer_dock(True)
            self.explorer_panel.switch_tab("debug")
            self._show_chat_dock(False)
            panel("Debug Console")
        elif key == "terminal":
            self._show_explorer_dock(False)
            self._show_chat_dock(False)
            panel("Terminal")
        else:
            self._show_explorer_dock(True)
            self.explorer_panel.switch_tab("files")
            self._show_chat_dock(True)
            panel("")
        self._sync_dock_rail()
        self.statusBar().showMessage(f"Layout: {label}", 2500)

    def _mount_command_center(self) -> None:
        """Place the command center as a true center overlay on the menu bar."""
        cc = getattr(self, "command_center", None)
        bar = self.menuBar()
        if cc is None or bar is None:
            return
        cc.setParent(bar)
        cc.setFixedHeight(24)
        cc.setMinimumWidth(280)
        cc.setMaximumWidth(460)
        cc.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        cc.show()
        self._position_command_center()

    def _position_command_center(self) -> None:
        cc = getattr(self, "command_center", None)
        if cc is None:
            return
        bar = cc.parentWidget()
        if bar is None:
            return
        span = self.width() if self.width() > 0 else bar.width()
        width = max(280, min(460, int(span * 0.32)))
        x = max(8, (span - width) // 2)
        # Keep the pill clear of the menus and the title-bar controls when the
        # window gets narrow; stay perfectly centred whenever it fits.
        left_edge = 8
        actions = bar.actions()
        if actions:
            geo = bar.actionGeometry(actions[-1])
            if geo.isValid() and not geo.isEmpty():
                left_edge = max(left_edge, geo.right() + 10)
        right_edge = span - 8
        tb = getattr(self, "titlebar", None)
        if tb is not None and tb.isVisible():
            tb_left = tb.mapTo(bar, QPoint(0, 0)).x()
            if 0 < tb_left < span:
                right_edge = min(right_edge, tb_left - 10)
        if right_edge - left_edge < 150:
            cc.setVisible(False)
            return
        cc.setVisible(True)
        gap = max(140, right_edge - left_edge)
        if span >= 1400:
            # Wide windows keep the pill truly centred (shrinking it if needed
            # so it clears the menus and the title-bar controls).
            max_centered = int(2 * min(span / 2 - left_edge, right_edge - span / 2))
            if max_centered >= 140:
                width = min(width, max_centered)
            x = max(8, (span - width) // 2)
        else:
            if width > gap:
                width = gap
            x = max(left_edge, min(x, max(left_edge, right_edge - width)))
        y = max(0, (max(bar.height(), 32) - 24) // 2)
        cc.setGeometry(x, y, width, 24)
        compact = width < 340
        label = "⌕  Search" if compact else "⌕  Search files or run a command"
        if cc.text() != label:
            cc.setText(label)
        keycap = getattr(self, "_command_keycap", None)
        if keycap is not None:
            keycap.setFixedWidth(42)
            keycap.setGeometry(width - 48, (24 - 16) // 2, 42, 16)
            keycap.setVisible(not compact)
            keycap.raise_()
        cc.raise_()

    def _brand_logo_pixmap(self, size: int = 22) -> QPixmap:
        """Render the bundled Kali logo SVG to a crisp pixmap for the header."""
        icon_path = Path(__file__).resolve().parent / "assets" / "kali.svg"
        if not icon_path.exists() or QSvgRenderer is None:
            return QPixmap()
        renderer = QSvgRenderer(str(icon_path))
        if not renderer.isValid():
            return QPixmap()
        scale = 2
        image = QImage(size * scale, size * scale, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter, QRectF(0, 0, size * scale, size * scale))
        painter.end()
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(float(scale))
        return pixmap

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._refresh_window_control_icons()

    # -- frameless drag support -------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._titlebar_hit(event.pos()):
            global_pos = event.globalPosition().toPoint()
            if self.isMaximized():
                # Restore first, keeping the cursor over the same relative spot
                # so the window continues under the pointer while dragging.
                ratio = event.pos().x() / max(1, self.width())
                self.showNormal()
                self.move(
                    int(global_pos.x() - ratio * self.width()),
                    max(0, global_pos.y() - 16),
                )
            self._drag_pos = global_pos - self.frameGeometry().topLeft()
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

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._titlebar_hit(event.pos()):
            self._toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _titlebar_hit(self, pos) -> bool:
        """True when ``pos`` is on draggable window chrome (title strip / bar)."""
        if hasattr(self, "titlebar"):
            tb = self.titlebar
            if tb.isVisible() and tb.rect().contains(tb.mapFrom(self, pos)):
                return True
        bar = self.menuBar() if hasattr(self, "menuBar") else None
        if bar is not None and bar.isVisible() and 0 <= pos.y() <= bar.height() + 1:
            child = self.childAt(pos)
            if child is None or child is bar:
                return True
        return False

    def _build_rail(self) -> None:
        """VS Code-style activity bar: views on top, utilities at the bottom.

        Top: app logo, the sidebar views (Files, Search, Git, Plan) and
        the Models/History workspaces. Bottom: command palette, theme
        cycle, privacy toggle and settings. The agent chat is reached from
        the right dock rail, not from this rail.
        """
        rail = QToolBar("Navigation", self)
        rail.setObjectName("navRail")
        rail.setMovable(False)
        rail.setFloatable(False)
        rail.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        rail.setFixedWidth(PANEL["rail"])
        rail_layout = rail.layout()
        if rail_layout is not None:
            rail_layout.setContentsMargins(5, 6, 5, 6)
            rail_layout.setSpacing(3)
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
                btn.setIconSize(QSize(15, 15))
                btn.setProperty("railIcon", icon_name)
                self._rail_icon_buttons.append(btn)
                try:
                    from aura.ui.motion import attach_hover_lift

                    attach_hover_lift(btn, base=15, lift=2)
                except Exception:
                    pass

        def add_button(label: str, icon_name: str, tip: str, key: str) -> QToolButton:
            btn = RailButton3D()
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
            btn = RailButton3D()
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
            btn = RailButton3D()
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

        add_view_button("Files", "files", "Explorer (Ctrl+Shift+E)", "files")
        add_view_button("Search", "search", "Search in files", "search")
        self._rail_git_button = add_view_button("Git", "git", "Source control", "git")
        add_view_button("Run and Debug", "debug", "Run and Debug (F5)", "debug")
        add_view_button("Extensions", "extensions", "Extensions", "extensions")
        add_action_button(
            "Testing",
            "testing",
            "Testing — tasks and test explorer",
            lambda: self._show_panel_tab("Tasks"),
        )
        add_view_button("Plan", "plan", "Agent plan", "plan")
        self._rail_intelligence_button = add_action_button(
            "Project Intelligence",
            "sparkles",
            "Project Intelligence — workspace map",
            lambda: self._select_workspace("intelligence"),
        )
        separator()
        self.chat_toggle_button = add_action_button(
            "Agent",
            "agent",
            "Toggle agent panel (Ctrl+Alt+B)",
            self._toggle_chat_dock,
            checkable=True,
        )
        self.chat_toggle_button.setChecked(True)
        self._rail_buttons["agent"] = self.chat_toggle_button
        spacer()
        add_button("Models", "models", "Ollama & Kilo models", "models")
        add_button("History", "history", "Session history", "history")
        separator()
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
        self._rail_git_badge.setFixedSize(14, 14)
        self._rail_git_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rail_git_badge.move(19, 19)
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
            self._fade_workspace_page()
            return
        if self._current_workspace == "settings":
            self._leave_settings()
        if self._current_workspace in ("models", "history", "intelligence") and key not in (
            "models",
            "history",
            "intelligence",
        ):
            self._leave_page_focus()
        self._current_workspace = key
        if key == "agent":
            # Cursor layout: the agent chat is a right-hand dock; the editor
            # stays visible as the central widget.
            self._show_chat_dock(True)
            self._refresh_sessions_sidebar()
            self.chat_panel.input.setFocus()
        elif key == "models":
            self.workspace_stack.setCurrentWidget(self.models_page)
            self._enter_page_focus()
            self.local_models_panel.refresh()
        elif key == "history":
            self.workspace_stack.setCurrentWidget(self.history_page)
            self._enter_page_focus()
            self._refresh_sessions_sidebar()
        elif key == "intelligence":
            self._refresh_spatial_map()
            self.workspace_stack.setCurrentWidget(self.intelligence_page)
            self._enter_page_focus()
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
        self._fade_workspace_page()

    def _fade_workspace_page(self) -> None:
        """Cross-fade a full-page workspace switch (models/history/settings)."""
        if not getattr(self, "_motion_ok", True):
            return
        page = self.workspace_stack.currentWidget()
        if page is None or page is self.editor_split_container:
            return
        fade_in(page, 220, rise=14)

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

    def _accent_icon_color(self) -> str:
        """Current theme's accent text color for active rail icons."""
        try:
            tokens = active_tokens()
            return str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9")
        except Exception:
            return "#8aabf9"

    def _refresh_dock_icons(self, color: str) -> None:
        """Re-render dock-rail button and bottom-panel tab icons."""
        accent = self._accent_icon_color()
        for btn, name, size in getattr(self, "_dock_icon_buttons", []):
            tint = accent if (btn.isCheckable() and btn.isChecked()) else color
            icon = ui_icon(name, tint, size=size)
            if not icon.isNull():
                btn.setIcon(icon)
        tabs = getattr(self, "_panel_tabs", None)
        for index, name in getattr(self, "_panel_tab_icon_names", {}).items():
            if tabs is None or index >= tabs.count():
                continue
            icon = ui_icon(name, color, size=16)
            if not icon.isNull():
                tabs.setTabIcon(index, icon)
        for btn, name in getattr(self, "_title_layout_buttons", []):
            tint = accent if btn.isChecked() else color
            icon = ui_icon(name, tint, size=14)
            if not icon.isNull():
                btn.setIcon(icon)

    def _open_sidebar_view(self, view: str) -> None:
        """Activity-bar entry: open a view, or collapse it when already active."""
        target = view if view in ("files", "search", "git", "debug", "extensions", "plan") else "files"
        visible = getattr(self, "explorer_dock", None) is not None and self.explorer_dock.isVisible()
        if visible and self.explorer_panel.current_tab() == target:
            self._show_explorer_dock(False)
            return
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab(target)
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
            docks = [
                dock
                for dock in (
                    getattr(self, "explorer_dock", None),
                    getattr(self, "chat_dock", None),
                )
                if dock is not None
            ]
            self._settings_dock_visibility = {dock: bool(dock.isVisible()) for dock in docks}
            for dock in docks:
                dock.setVisible(False)
        self.settings_workspace.load_config(self.state.config_service.config)
        self.settings_workspace.set_workspace_root(
            str(self.state.workspace.root) if self.state.workspace.root else None
        )
        self._current_workspace = "settings"
        self.workspace_stack.setCurrentWidget(self.settings_page)
        self._sync_dock_rail()

    def _leave_settings(self) -> None:
        target = {
            "models": self.models_page,
            "history": self.history_page,
        }.get(self._settings_return_workspace, self.editor_split_container)
        self.workspace_stack.setCurrentWidget(target)
        for dock, visible in (self._settings_dock_visibility or {}).items():
            try:
                dock.setVisible(bool(visible))
            except RuntimeError:
                pass
        self._settings_dock_visibility = None
        self._current_workspace = self._settings_return_workspace
        self._sync_dock_rail()

    def _enter_page_focus(self) -> None:
        """Give a full-page workspace (Models, History) the whole canvas."""
        if self._page_dock_visibility is not None:
            return
        docks = [
            dock
            for dock in (
                getattr(self, "explorer_dock", None),
                getattr(self, "chat_dock", None),
            )
            if dock is not None
        ]
        self._page_dock_visibility = {dock: bool(dock.isVisible()) for dock in docks}
        for dock in docks:
            dock.setVisible(False)
        self._sync_dock_rail()

    def _leave_page_focus(self) -> None:
        """Restore docks hidden for a full-page workspace."""
        visibility = self._page_dock_visibility or {}
        self._page_dock_visibility = None
        for dock, visible in visibility.items():
            try:
                dock.setVisible(bool(visible))
            except RuntimeError:
                pass
        self._sync_dock_rail()

    def _on_chat_fullscreen(self, on: bool) -> None:
        """Chat focus mode: collapse sidebar, navigation rail and status bar."""
        explorer_dock = getattr(self, "explorer_dock", None)
        rail = getattr(self, "nav_rail", None)
        status_bar = self.statusBar()
        if on:
            self._focus_surface_state = {
                "explorer": bool(explorer_dock is not None and explorer_dock.isVisible()),
                "rail": bool(rail is not None and rail.isVisible()),
                "status": bool(status_bar is not None and status_bar.isVisible()),
            }
            self._show_explorer_dock(False)
            if rail is not None:
                rail.setVisible(False)
            if status_bar is not None:
                status_bar.setVisible(False)
            return
        state = getattr(self, "_focus_surface_state", None) or {
            "explorer": True,
            "rail": True,
            "status": True,
        }
        self._show_explorer_dock(bool(state.get("explorer", True)))
        if rail is not None:
            rail.setVisible(bool(state.get("rail", True)))
        if status_bar is not None:
            status_bar.setVisible(bool(state.get("status", True)))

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
        if active_id and getattr(self.chat_panel, "_kilo_worker", None) is None:
            try:
                record = self.state.storage.load_session(active_id)
                missing = record is None
            except Exception:
                record = None
                missing = False
            if missing:
                self.chat_panel.clear_chat()
                self.sessions_sidebar.set_active("")
            elif record is not None:
                title = str(getattr(record, "title", "") or "").strip()
                header = getattr(self.chat_panel, "header_title", None)
                if title and header is not None and header.text() != title:
                    header.setText(title)
        self._refresh_hero_recents()

    def _on_history_session_open(self, session_id: str) -> None:
        if self.chat_panel.load_session(session_id):
            self.sessions_sidebar.set_active(session_id)
            self._select_workspace("agent")
            self._refresh_hero_recents()
        else:
            self.statusBar().showMessage("Could not load that session", 4000)

    def _on_chat_session_updated(self, session_id: str) -> None:
        self._refresh_sessions_sidebar()
        self.sessions_sidebar.set_active(session_id)
        self._refresh_hero_recents()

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

    def _agent_find_in_conversation(self) -> None:
        self._select_workspace("agent")
        self.chat_panel.show_chat_find()

    def _agent_select_messages(self) -> None:
        self._select_workspace("agent")
        self.chat_panel.toggle_message_selection()

    def _agent_select_chats(self) -> None:
        self._select_workspace("agent")
        sidebar = getattr(self, "sessions_sidebar", None)
        if sidebar is None:
            return
        if not sidebar.isVisible():
            self.chat_panel.toggle_agent_chats()
        sidebar.set_selection_mode(True)

    def _agent_select_history(self) -> None:
        self._select_workspace("history")
        history_page = getattr(self, "history_page", None)
        if history_page is not None:
            history_page.set_selection_mode(True)

    # -- rail utility actions ---------------------------------------------
    def _cycle_theme(self) -> None:
        """Cycle dark -> light -> system -> cyber -> cursor -> aurora -> dark."""
        order = ("dark", "light", "solar", "system", "cyber", "cursor", "aurora", "kali", "nord")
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
        self.privacy_label.setText("Local-only" if local_only else "Standard")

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
        view = tab if tab in ("files", "search", "git", "debug", "extensions") else "files"
        self.explorer_panel.switch_tab(view)

    def _build_dock_titlebar(
        self,
        dock: QDockWidget,
        label_widget: QWidget,
        tip: str,
        toggle_cb: Callable[[], None],
        extra_buttons: list[tuple[str, str, Callable[[], None]]] | None = None,
    ) -> None:
        title_bar = QWidget()
        title_bar.setObjectName("dockTitleBar")
        lay = QHBoxLayout(title_bar)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(6)
        lay.addWidget(label_widget)
        lay.addStretch(1)

        def title_button(icon_name: str, glyph: str, button_tip: str, callback) -> QToolButton:
            button = QToolButton(title_bar)
            button.setObjectName("dockTitleButton")
            button.setToolTip(button_tip)
            button.setAccessibleName(button_tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAutoRaise(True)
            button.setFixedSize(22, 22)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setIconSize(QSize(12, 12))
            icon = ui_icon(icon_name, self._rail_icon_color(), size=12)
            if icon.isNull():
                button.setText(glyph)
            else:
                button.setIcon(icon)
                self._dock_icon_buttons.append((button, icon_name, 12))
            button.clicked.connect(callback)
            return button

        for icon_name, button_tip, callback in extra_buttons or []:
            lay.addWidget(title_button(icon_name, icon_name, button_tip, callback))
        lay.addWidget(title_button("close", "\u2715", tip, toggle_cb))
        dock.setTitleBarWidget(title_bar)

    def _sync_panel_title(self, tabs: QTabWidget) -> None:
        self._panel_title_label.setText(tabs.tabText(tabs.currentIndex()))

    def _on_explorer_tab_changed(self, tab: str) -> None:
        """Mirror the active Explorer view in the dock title."""
        label = getattr(self, "_explorer_title_label", None)
        if label is None:
            return
        titles = {
            "files": "Explorer",
            "search": "Search",
            "git": "Source Control",
            "debug": "Run and Debug",
            "extensions": "Extensions",
            "plan": "Plan",
        }
        label.setText(titles.get(tab, "Explorer"))

    def _fade_panel_tab(self, index: int) -> None:
        """Cross-fade the panel tab that just became active."""
        if not getattr(self, "_motion_ok", True):
            return
        tabs = getattr(self, "_panel_tabs", None)
        if tabs is None:
            return
        widget = tabs.widget(index)
        if widget is not None:
            fade_in(widget, 160)

    def _toggle_dock_panel(self) -> None:
        """Show or hide the bottom panel (VS Code Ctrl+J parity)."""
        if self.terminal_dock is None:
            return
        if self.terminal_dock.isVisible():
            if getattr(self, "_panel_maximized", False):
                self._panel_maximized = False
                self._restore_docks_after_panel()
            self.terminal_dock.setVisible(False)
        else:
            self.terminal_dock.setVisible(True)
            self._refresh_problems()
            self._animate_panel_reveal()
        self._sync_dock_rail()

    def _animate_panel_reveal(self) -> None:
        """Slide the panel dock open from zero size (skipped for reduced motion)."""
        dock = getattr(self, "terminal_dock", None)
        if dock is None or not getattr(self, "_motion_ok", True):
            return
        try:
            horizontal = self.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
            if horizontal:
                target = max(dock.width(), 320)
                prop, floor, setter = b"maximumWidth", dock.minimumWidth(), dock.setMinimumWidth
                dock.setMinimumWidth(0)
            else:
                target = max(dock.height(), int(getattr(self, "_panel_restore_height", 220) or 220))
                prop, floor, setter = b"maximumHeight", dock.minimumHeight(), dock.setMinimumHeight
                dock.setMinimumHeight(0)
            animate_property(
                self,
                dock,
                prop,
                0,
                target,
                230,
                key="_panel_reveal",
                on_finished=lambda: self._finish_panel_reveal(dock, setter, floor),
            )
        except Exception:
            pass

    @staticmethod
    def _finish_panel_reveal(dock, setter, floor) -> None:
        try:
            dock.setMaximumWidth(16777215)
            dock.setMaximumHeight(16777215)
            setter(floor)
        except RuntimeError:
            pass

    def _restore_docks_after_panel(self) -> None:
        """Re-show only the side docks that were open before panel maximize."""
        restore = getattr(self, "_panel_restore_docks", None) or {}
        if restore.get("explorer", True):
            self.explorer_dock.show()
        if restore.get("agent", True):
            self.chat_dock.show()

    def _animate_dock_width(self, dock: QDockWidget, target: int, *, duration: int = 180) -> None:
        """Tween a dock's width with resizeDocks (instant when motion is off)."""
        if dock is None:
            return
        target = int(target)
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            self.resizeDocks([dock], [target], Qt.Orientation.Horizontal)
            return
        try:
            start = int(dock.width())
        except RuntimeError:
            return
        if start <= 0 or abs(target - start) < 4:
            self.resizeDocks([dock], [target], Qt.Orientation.Horizontal)
            return
        animation = QVariantAnimation(self)
        animation.setDuration(max(60, int(duration)))
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.setStartValue(float(start))
        animation.setEndValue(float(target))
        animation.valueChanged.connect(
            lambda value, d=dock: self._apply_dock_width_step(d, int(value))
        )
        self._dock_width_anim = animation
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _apply_dock_width_step(self, dock: QDockWidget, width: int) -> None:
        try:
            if dock.isVisible():
                self.resizeDocks([dock], [max(1, int(width))], Qt.Orientation.Horizontal)
        except RuntimeError:
            pass

    def _animate_dock_reveal(self, dock: QDockWidget, minimum_width: int) -> None:
        """Slide a side dock open from zero width (skipped for reduced motion)."""
        if dock is None or not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        try:
            target = max(dock.width(), minimum_width)
            dock.setMinimumWidth(0)
            animate_property(
                self,
                dock,
                b"maximumWidth",
                0,
                target,
                220,
                key="_dock_reveal",
                on_finished=lambda: self._release_dock_width(dock, minimum_width),
            )
        except Exception:
            pass

    @staticmethod
    def _release_dock_width(dock, minimum_width: int) -> None:
        try:
            current = int(dock.minimumWidth())
            dock.setMaximumWidth(16777215)
            dock.setMinimumWidth(max(int(minimum_width), current if current > 0 else 0))
        except RuntimeError:
            pass

    def _mark_dock_user_choice(self, key: str, visible: bool) -> None:
        """Remember a manual dock toggle so responsive collapsing respects it."""
        keep = getattr(self, "_narrow_keep_docks", None)
        if keep is None:
            keep = self._narrow_keep_docks = set()
        limits = {
            "agent": BREAKPOINTS["narrow_agent"],
            "explorer": BREAKPOINTS["narrow_explorer"],
        }
        narrow = self.width() < limits.get(key, 0)
        if visible and narrow:
            keep.add(key)
        else:
            keep.discard(key)
            if not visible:
                getattr(self, "_auto_hidden_docks", set()).discard(key)

    def _toggle_explorer_dock(self) -> None:
        """Show or hide the left Explorer sidebar (VS Code Ctrl+B parity)."""
        dock = getattr(self, "explorer_dock", None)
        if dock is not None:
            show = not dock.isVisible()
            dock.setVisible(show)
            self._mark_dock_user_choice("explorer", show)
            if show:
                self._animate_dock_reveal(dock, 220)
            self._sync_dock_rail()

    def _toggle_chat_dock(self) -> None:
        """Show or hide the right-hand agent chat dock."""
        dock = getattr(self, "chat_dock", None)
        if dock is not None:
            visible = not dock.isVisible()
            dock.setVisible(visible)
            self._mark_dock_user_choice("agent", visible)
            self._sync_dock_rail()

    def _show_explorer_dock(self, visible: bool) -> None:
        dock = getattr(self, "explorer_dock", None)
        if dock is not None:
            was_visible = dock.isVisible()
            dock.setVisible(visible)
            self._mark_dock_user_choice("explorer", visible)
            if visible and not was_visible:
                self._animate_dock_reveal(dock, 220)
            self._sync_dock_rail()

    def _show_chat_dock(self, visible: bool) -> None:
        # The agent dock's width is managed by the agent-rail expand/restore
        # logic, so it is shown without the reveal animation.
        dock = getattr(self, "chat_dock", None)
        if dock is not None:
            dock.setVisible(visible)
            self._mark_dock_user_choice("agent", visible)
            self._sync_dock_rail()

    def _on_agent_rail_visibility(self, visible: bool) -> None:
        """Give the agent dock room for its Chats/Plan rail, then restore it."""
        dock = getattr(self, "chat_dock", None)
        if dock is None:
            return
        if visible and not self.isVisible():
            return
        if visible:
            if getattr(self, "_agent_rail_expanded", False):
                return
            self._agent_rail_expanded = True
            QTimer.singleShot(0, self, lambda target_dock=dock: self._expand_agent_rail(target_dock))
            return
        if not getattr(self, "_agent_rail_expanded", False):
            return
        self._agent_rail_expanded = False
        previous = max(getattr(self, "_agent_rail_prev_width", PANEL["agent"]), PANEL["agent"])
        dock.setMinimumWidth(340)
        self._animate_dock_width(dock, previous)

    def _expand_agent_rail(self, dock) -> None:
        if not getattr(self, "_agent_rail_expanded", False):
            return
        try:
            self._agent_rail_prev_width = dock.width() or PANEL["agent"]
            target = max(self._agent_rail_prev_width, 620)
            window_width = self.width() or 1400
            target = max(560, target)
            target = min(target, max(560, int(window_width * 0.62)))
            dock.setMinimumWidth(560)
            self._animate_dock_width(dock, target, duration=220)
        except RuntimeError:
            pass

    # -- split editor (VS Code parity) ------------------------------------
    def _editor_groups(self) -> list[EditorTabs]:
        """All editor groups (primary, side splits and the bottom split)."""
        groups = [self.editor_tabs]
        for attr in ("editor_tabs_b", "editor_tabs_c", "editor_tabs_d", "editor_tabs_e"):
            group = getattr(self, attr, None)
            if group is not None:
                groups.append(group)
        return groups

    def _active_editor_group(self) -> EditorTabs:
        """The editor group that currently owns keyboard focus, else the first."""
        focus = QApplication.focusWidget()
        if focus is not None:
            for group in self._editor_groups():
                if focus is group or group.isAncestorOf(focus):
                    return group
        for group in self._editor_groups():
            if group.isVisible() and group.count():
                return group
        return self.editor_tabs

    def _cycle_editor_tab(self, delta: int) -> None:
        """Open the next/previous editor tab in the active group (Ctrl+PgDn/PgUp)."""
        group = self._active_editor_group()
        count = group.count()
        if count < 2:
            return
        group.setCurrentIndex((group.currentIndex() + delta) % count)
        group.setFocus()

    def _focus_adjacent_editor_group(self, delta: int) -> None:
        """Move keyboard focus to the next/previous visible editor group."""
        visible = [group for group in self._editor_groups() if group.isVisible()]
        if len(visible) < 2:
            self.statusBar().showMessage("Only one editor group is visible", 2000)
            return
        current = self._active_editor_group()
        index = visible.index(current) if current in visible else 0
        target = visible[(index + delta) % len(visible)]
        editor = target.current_editor()
        if editor is not None:
            editor.setFocus()
        else:
            target.setFocus()
        self._sync_editor_context()
        self.statusBar().showMessage(f"Group {self._editor_groups().index(target) + 1}", 1500)

    def _toggle_maximize_editor_group(self) -> None:
        """VS Code parity: give the active editor group the whole editor area."""
        if getattr(self, "_editor_group_maximized", None) is not None:
            self._restore_editor_groups()
            return
        target = self._active_editor_group()
        others = [group for group in self._editor_groups() if group is not target and group.isVisible()]
        if not others:
            self.statusBar().showMessage("Only one editor group is visible", 2000)
            self._update_maximize_group_action()
            return
        self._editor_group_maximized = target
        self._max_group_hidden = others
        for group in others:
            group.hide()
        self._update_maximize_group_action()
        self.statusBar().showMessage("Editor group maximized (Ctrl+Alt+E to restore)", 2500)

    def _restore_editor_groups(self) -> None:
        for group in getattr(self, "_max_group_hidden", []) or []:
            try:
                group.show()
            except RuntimeError:
                pass
        self._editor_group_maximized = None
        self._max_group_hidden = []
        self._update_maximize_group_action()
        self.statusBar().showMessage("Editor group restored", 1800)

    def _update_maximize_group_action(self) -> None:
        action = getattr(self, "_maximize_group_action", None)
        if action is not None:
            action.setChecked(self._editor_group_maximized is not None)

    def _layout_editor_groups(self) -> None:
        """Give each visible group an even share of the splitter."""
        horizontal = [
            group
            for group in (
                self.editor_tabs,
                self.editor_tabs_b,
                self.editor_tabs_c,
                self.editor_tabs_d,
            )
            if group.isVisible()
        ]
        vertical = self.editor_splitter.orientation() == Qt.Orientation.Vertical
        span = self.editor_splitter.height() if vertical else self.editor_splitter.width()
        total = max(span, 320 * max(1, len(horizontal)))
        share = total // max(1, len(horizontal))
        self.editor_splitter.setSizes([share for _ in horizontal] or [1])

    def _play_split_reveal(self, group) -> None:
        """Spatial reveal for a freshly opened editor group.

        The pane starts under a curtain of its own background while a rim
        light and specular band settle over its boundary. The overlay is
        click-through and only paints; it never touches splitter geometry.
        """
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return

        def _start() -> None:
            host = getattr(self, "editor_split_container", None)
            if host is None or group is None:
                return
            try:
                overlay = getattr(self, "_split_reveal", None)
                if overlay is None:
                    overlay = self._split_reveal = SplitReveal(
                        host, getattr(self, "_tokens", None)
                    )
                origin = group.mapTo(host, QPoint(0, 0))
                pane = QRect(origin, group.size())
                if pane.width() < 8 or pane.height() < 8:
                    return
                overlay.set_tokens(getattr(self, "_tokens", None))
                overlay.play(pane)
            except RuntimeError:
                return

        single_shot(self, 0, _start)

    def _play_split_settle(self, group) -> None:
        """Settle-out echo for an editor group that is about to collapse."""
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        host = getattr(self, "editor_split_container", None)
        if host is None or group is None:
            return
        try:
            origin = group.mapTo(host, QPoint(0, 0))
            pane = QRect(origin, group.size())
            survivor = QRect()
            base = getattr(self, "editor_tabs", None)
            if base is not None and base is not group:
                base_origin = base.mapTo(host, QPoint(0, 0))
                survivor = QRect(base_origin, base.size()).united(pane)
        except RuntimeError:
            return
        if pane.width() < 8 or pane.height() < 8:
            return

        def _start() -> None:
            try:
                overlay = getattr(self, "_split_reveal", None)
                if overlay is None:
                    overlay = self._split_reveal = SplitReveal(
                        host, getattr(self, "_tokens", None)
                    )
                overlay.set_tokens(getattr(self, "_tokens", None))
                overlay.play_close(pane, survivor)
            except RuntimeError:
                return

        single_shot(self, 0, _start)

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
        """Toggle the second editor group (VS Code Ctrl+\\ parity)."""
        group_b = self.editor_tabs_b
        if group_b.isVisible():
            self._play_split_settle(group_b)
            group_b.hide()
            self._split_close_btn.hide()
            self._split_close_btn.setToolTip("Open group B (Ctrl+\\)")
            self.editor_splitter.setOrientation(Qt.Orientation.Horizontal)
            self._layout_editor_groups()
            self.editor_tabs.setFocus()
            self.statusBar().showMessage("Split editor: off", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_b.open_file(active.path)
        else:
            group_b.new_untitled()
        group_b.show()
        self._split_close_btn.show()
        self._split_close_btn.setToolTip("Collapse group B (Ctrl+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_b)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor", 2000)

    def _focus_editor_group(self, index: int) -> None:
        """Focus editor group ``index`` (Ctrl+1..4) when it is visible."""
        groups = self._editor_groups()
        if index < 0 or index >= len(groups):
            return
        group = groups[index]
        if not group.isVisible():
            self.statusBar().showMessage(f"Editor group {index + 1} is not open", 2000)
            return
        editor = group.current_editor()
        if editor is not None:
            editor.setFocus()
        else:
            group.setFocus()
        self._sync_editor_context()

    def _toggle_third_editor_group(self) -> None:
        """Toggle the third editor group for three-column layouts."""
        group_c = self.editor_tabs_c
        if group_c.isVisible():
            self._play_split_settle(group_c)
            group_c.hide()
            self._split_close_btn_c.hide()
            self._split_close_btn_c.setToolTip("Open group C (Ctrl+Alt+\\)")
            self._layout_editor_groups()
            self.statusBar().showMessage("Third editor group closed", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_c.open_file(active.path)
        else:
            group_c.new_untitled()
        group_c.show()
        self._split_close_btn_c.show()
        self._split_close_btn_c.setToolTip("Collapse group C (Ctrl+Alt+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_c)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor: third group", 2000)

    def _toggle_fourth_editor_group(self) -> None:
        """Toggle the fourth editor group for four-column layouts."""
        group_d = self.editor_tabs_d
        if group_d.isVisible():
            self._play_split_settle(group_d)
            group_d.hide()
            self._split_close_btn_d.hide()
            self._split_close_btn_d.setToolTip("Open group D (Ctrl+Alt+Shift+\\)")
            self._layout_editor_groups()
            self.statusBar().showMessage("Fourth editor group closed", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_d.open_file(active.path)
        else:
            group_d.new_untitled()
        group_d.show()
        self._split_close_btn_d.show()
        self._split_close_btn_d.setToolTip("Collapse group D (Ctrl+Alt+Shift+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_d)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor: fourth group", 2000)

    def _toggle_vertical_split_editor(self) -> None:
        """Toggle the bottom editor group for a stacked split layout."""
        group_e = self.editor_tabs_e
        if group_e.isVisible():
            self._play_split_settle(group_e)
            group_e.hide()
            self._split_close_btn_e.hide()
            self._split_close_btn_e.setToolTip("Open group E (Split Down)")
            self.statusBar().showMessage("Split editor down: off", 2000)
            return
        active = self._active_editor_group().current_editor()
        if active is not None and getattr(active, "path", None):
            group_e.open_file(active.path)
        else:
            group_e.new_untitled()
        group_e.show()
        self._split_close_btn_e.show()
        self._split_close_btn_e.setToolTip("Collapse group E (Split Down)")
        total = max(self.editor_vsplitter.height(), 400)
        top = (total * 2) // 3
        self.editor_vsplitter.setSizes([top, total - top])
        self._play_split_reveal(group_e)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor down", 2000)

    def _open_in_split_group(self, path: str, line: int | None = None) -> None:
        group_b = self.editor_tabs_b
        if not group_b.isVisible():
            group_b.show()
            self._split_close_btn.show()
            self._split_close_btn.setToolTip("Collapse group B (Ctrl+\\)")
            total = max(self.editor_splitter.width(), 400)
            half = total // 2
            self.editor_splitter.setSizes([half, total - half])
            self._play_split_reveal(group_b)
        if path:
            group_b.open_file(path, line)
        else:
            group_b.new_untitled()
        group_b.replay_tab_lift()
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Opened in split group", 2000)

    def _sync_dock_rail(self) -> None:
        """Reflect dock + sidebar-view state onto rails, buttons and menus."""
        explorer_visible = getattr(self, "explorer_dock", None) is not None and self.explorer_dock.isVisible()
        agent_visible = getattr(self, "chat_dock", None) is not None and self.chat_dock.isVisible()
        panel_visible = getattr(self, "terminal_dock", None) is not None and self.terminal_dock.isVisible()
        view = self.explorer_panel.current_tab() if explorer_visible else ""
        for v, btn in getattr(self, "_rail_view_buttons", {}).items():
            btn.setChecked(explorer_visible and view == v)
        agent_btn = getattr(self, "_rail_buttons", {}).get("agent")
        if agent_btn is not None:
            agent_btn.setChecked(agent_visible)
        if hasattr(self, "chat_toggle_button"):
            self.chat_toggle_button.setChecked(agent_visible)
        for attr, visible in (
            ("_title_sidebar_btn", explorer_visible),
            ("_title_panel_btn", panel_visible),
            ("_title_agent_btn", agent_visible),
        ):
            btn = getattr(self, attr, None)
            if btn is not None:
                btn.blockSignals(True)
                btn.setChecked(bool(visible))
                btn.blockSignals(False)
        for attr, visible in (
            ("_view_panel_action", panel_visible),
            ("_view_sidebar_action", explorer_visible),
            ("_view_agent_action", agent_visible),
        ):
            action = getattr(self, attr, None)
            if action is not None:
                action.blockSignals(True)
                action.setChecked(visible)
                action.blockSignals(False)
        self._refresh_dock_icons(self._rail_icon_color())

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

    def _execute_plan_from_sidebar(self) -> None:
        """Hand the sidebar plan off to the agent chat in Code mode."""
        self._show_chat_dock(True)
        execute = getattr(self.chat_panel, "_execute_active_plan", None)
        if callable(execute):
            execute()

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
        page = getattr(self, "intelligence_page", self)
        self.spatial_widget.setParent(page)
        self.spatial_widget.setVisible(True)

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
        self.automation_service.start_scheduler(self.automation_panel.run_due_schedules)

    def _poll_automation_schedules(self) -> None:
        if self.automation_service.is_running:
            return
        self.automation_panel.run_due_schedules()

    def _run_automation_workflow(self, workflow) -> None:
        started = self.automation_service.run_workflow(
            self.automation_panel.engine, workflow
        )
        if not started:
            self.automation_panel.handle_run_finished(None)
            return
        self.output_panel.log(f"Automation started: {workflow.name}", "Automation")

    def _on_automation_busy(self) -> None:
        self.statusBar().showMessage("An automation is already running", 3000)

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
        state = resolve_capability_state(cap)
        if state in {
            CAP_TOOL_CALL_UNSUPPORTED,
            CAP_TOOL_SELECTION_UNRELIABLE,
            CAP_VERIFICATION_FAILED,
        }:
            reason = cap.failure_reason or cap.tool_call_detail or "unknown"
            answer = QMessageBox.warning(
                self,
                "Model tool-calling not validated",
                f"'{model_name}' is not verified for structured tool calling.\n\n"
                f"State: {state}\nReason: {reason}\n\n"
                "This model may not work reliably as a coding agent. Select it anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        elif state != CAP_TOOL_CALL_VERIFIED:
            # Unvalidated is not a failure: keep the flow unblocked and surface
            # the caveat in the status bar instead of a blocking modal.
            self.statusBar().showMessage(
                f"'{model_name}' is not verified for tool calling ({state}). "
                "Use 'Verify agent' in Local Models.",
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
        # Kept for backward compatibility; the service owns worker cleanup.
        return

    def _make_status_button(self, text: str, name: str, tooltip: str, callback) -> QToolButton:
        btn = QToolButton()
        btn.setObjectName(name)
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
        btn.setFixedHeight(22)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(callback)
        return btn

    def _on_status_message_changed(self, message: str) -> None:
        """Transient status messages replace the left indicator cluster (no overlap)."""
        for widget in getattr(self, "_status_left_widgets", []):
            try:
                widget.setVisible(not message)
            except RuntimeError:
                pass

    def _build_status_bar(self) -> None:
        """A permanent right-hand indicator for token spend.

        Uses ``QLabel`` widgets added via ``addPermanentWidget`` so transient
        ``showMessage`` calls (cursor position, save confirmations) never hide it.
        """
        self.project_label = QLabel("No project")
        self.project_label.setObjectName("projectIndicator")
        self.project_label.setToolTip("Current workspace")

        self.index_label = QLabel("")
        self.index_label.setObjectName("indexIndicator")
        self.index_label.setToolTip("Workspace indexing status")
        self.index_label.setVisible(False)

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
        self.cursor_label = self._make_status_button(
            "Ln –, Col –",
            "cursorIndicator",
            "Cursor position — click to go to line (Ctrl+G)",
            self._go_to_line,
        )
        self.lang_label = self._make_status_button(
            "Plain Text",
            "langIndicator",
            "Language mode of the active editor — click to change",
            self._show_language_menu,
        )

        # Qoder-style status indicators: agent state and provider health live
        # in the status bar instead of a header.
        self.agent_label = QLabel("")
        self.agent_label.setObjectName("agentIndicator")
        self.agent_label.setToolTip("Agent status")

        # VS Code-style problem counters and language metadata. Each opens
        # the detail it describes instead of being inert chrome.
        self.problems_label = self._make_status_button(
            "\u2297 0  \u26a0 0",
            "problemsIndicator",
            "Problems in the workspace — click to open Problems",
            lambda: self._show_panel_tab("Problems"),
        )
        self.indent_label = self._make_status_button(
            "Spaces: 4",
            "indentIndicator",
            "Indentation of the active editor — click to change",
            self._show_indent_menu,
        )
        self.encoding_label = self._make_status_button(
            "UTF-8",
            "encodingIndicator",
            "File encoding — click to change",
            self._show_encoding_menu,
        )
        self.eol_label = self._make_status_button(
            "LF",
            "eolIndicator",
            "End of line sequence — click to change",
            self._show_eol_menu,
        )

        self.notification_button = QToolButton()
        self.notification_button.setObjectName("notificationButton")
        self.notification_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notification_button.setText("Notifications")
        self.notification_button.setToolTip("Recent notifications — click to review")
        self.notification_button.setAccessibleName("Recent notifications")
        self.notification_button.clicked.connect(self._show_notifications_menu)

        self._status_icon_labels: list[tuple[QLabel, str]] = []
        self._health_state = "checking"
        self.health_chip = self._make_status_button(
            "",
            "healthChip",
            "Provider connection unknown\nClick to re-check",
            self._check_provider_health,
        )
        self.health_chip.setProperty("state", "checking")
        self.health_chip.setFixedSize(18, 18)

        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        # Web footer parity: git branch and privacy state on the left.
        self.branch_label = self._make_status_button(
            "No Git",
            "branchIndicator",
            "Current Git branch — click to switch branches",
            self._show_branch_picker,
        )
        self.privacy_label = self._make_status_button(
            "",
            "privacyIndicator",
            "Privacy routing — click to toggle local-only mode",
            self._toggle_privacy_mode,
        )
        self._update_privacy_label()
        # Left cluster (VS Code): source control + problem counters.
        self._status_left_widgets = [
            self._make_status_icon("git_branch"),
            self.branch_label,
            self.problems_label,
            self.notification_button,
        ]
        for widget in self._status_left_widgets:
            bar.addWidget(widget)
        bar.messageChanged.connect(self._on_status_message_changed)
        self._on_status_message_changed(bar.currentMessage())
        # Right cluster: privacy, project, agent, model, spend, editor meta.
        bar.addPermanentWidget(self._make_status_icon("shield"))
        bar.addPermanentWidget(self.privacy_label)
        bar.addPermanentWidget(self.project_label)
        bar.addPermanentWidget(self.index_label)
        self.status_beacon = StatusBeacon("idle", getattr(self, "_tokens", None))
        self.status_beacon.setToolTip("Agent activity")
        bar.addPermanentWidget(self.status_beacon)
        bar.addPermanentWidget(self.agent_label)
        bar.addPermanentWidget(self.model_label)
        bar.addPermanentWidget(self.budget_label)
        bar.addPermanentWidget(self.usage_label)
        bar.addPermanentWidget(self.cost_label)
        self.blame_label = self._make_status_button(
            "",
            "blameIndicator",
            "Current line blame",
            self._on_blame_clicked,
        )
        bar.addPermanentWidget(self.blame_label)
        bar.addPermanentWidget(self.cursor_label)
        bar.addPermanentWidget(self.indent_label)
        bar.addPermanentWidget(self.encoding_label)
        bar.addPermanentWidget(self.eol_label)
        bar.addPermanentWidget(self.lang_label)
        bar.addPermanentWidget(self.health_chip)
        self.refresh_usage_indicator()
        self._refresh_status_icons()

    def _provider_display_name(self) -> str:
        """Human label for the active AI provider shown in health tooltips."""
        try:
            provider = str(self.state.config_service.config.ai.provider or "").lower()
        except Exception:
            provider = ""
        return "Ollama" if provider == "ollama" else "Provider"

    def _set_health_chip_checking(self) -> None:
        name = self._provider_display_name()
        self._set_health_chip_state("checking", "◌", f"Checking {name.lower()} connection...")

    def _set_health_chip(self, healthy: bool, detail: str = "") -> None:
        state = "healthy" if healthy else "unhealthy"
        name = self._provider_display_name()
        fallback = f"{name} connected" if healthy else f"{name} unreachable"
        tooltip = detail or fallback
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
            chip.setIcon(icon)
            chip.setIconSize(QSize(14, 14))

    def _set_health_chip_state(self, state: str, glyph: str, tooltip: str) -> None:
        self._health_state = state
        self._update_health_chip_icon()
        self.health_chip.setProperty("state", state)
        self.health_chip.setToolTip(f"{tooltip}\nClick to re-check")
        self.health_chip.setAccessibleName(tooltip)
        self.health_chip.style().unpolish(self.health_chip)
        self.health_chip.style().polish(self.health_chip)

    _BEACON_WORKING_WORDS = (
        "work",
        "run",
        "think",
        "stream",
        "busy",
        "execut",
        "tool",
        "call",
        "plan",
        "generat",
        "verif",
        "appl",
        "code",
        "writ",
        "search",
        "reading",
        "edit",
        "prepar",
        "check",
        "solv",
        "analy",
        "connect",
        "load",
        "init",
    )
    _BEACON_ERROR_WORDS = (
        "error",
        "fail",
        "timeout",
        "timed out",
        "unavailable",
        "unreachable",
        "offline",
        "cannot",
        "rejected",
        "stopped",
        "cancel",
        "denied",
    )

    @classmethod
    def _beacon_state_for(cls, text: str) -> str:
        lowered = str(text or "").strip().lower()
        if not lowered:
            return "idle"
        if any(word in lowered for word in cls._BEACON_ERROR_WORDS):
            return "error"
        if any(word in lowered for word in cls._BEACON_WORKING_WORDS):
            return "working"
        return "idle"

    @staticmethod
    def _is_passive_agent_status(text: str) -> bool:
        """Readiness chatter from the engine never earns a status pill."""
        value = str(text or "").strip().lower()
        if not value or value in {"ready", "idle"}:
            return True
        return value.startswith("kilo ready") or value.startswith("checking kilo")

    def _set_agent_status(self, text: str) -> None:
        self.agent_label.setText(text)
        show_chip = (
            not self._is_passive_agent_status(text) and self.width() >= 1340
        )
        self.agent_label.setVisible(show_chip)
        beacon = getattr(self, "status_beacon", None)
        if beacon is not None:
            beacon.set_state(self._beacon_state_for(text))
        chip = getattr(self, "title_status_chip", None)
        if chip is not None:
            chip.setText(f"\u25cf {text}" if text else "Agent")
            chip.setToolTip(f"Agent: {text}")

    def _model_status_text(self) -> str:
        ai = self.state.config_service.config.ai
        model = ai.model_name or ai.model_path or "no model"
        local = " local-only" if getattr(ai, "local_only", False) else ""
        return f"{ai.provider} · {model}{local}"

    def _boot_provider_health_probe(self) -> None:
        """Boot-time health probe: keeps the status bar free for real messages."""
        try:
            self._check_provider_health(quiet=True)
        except TypeError:
            self._check_provider_health()

    def _check_provider_health(self, quiet: bool = False) -> None:
        """Check the provider off the GUI thread and update the health chip.

        ``quiet`` is used for the boot probe: the chip still reflects the state,
        but the status bar is left alone so it does not stomp on user messages.
        """
        self._health_check_quiet = bool(quiet)
        if self.provider_health_service.is_running:
            if not quiet:
                self.statusBar().showMessage("Provider health check is already running", 3000)
            return
        model_manager = self.state.model_manager
        if model_manager is None:
            self._on_provider_health_result(False, "AI model manager is unavailable")
            return

        self._set_health_chip_checking()
        if not quiet:
            self.statusBar().showMessage("Checking provider connection...", 3000)
        self.provider_health_service.check(model_manager.list_models)

    def _on_provider_health_result(self, healthy: bool, detail: str) -> None:
        self._set_health_chip(healthy, detail)
        if getattr(self, "_health_check_quiet", False):
            return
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
        bottom Terminal/Output panel and a dock rail on the right edge."""
        self._dock_icon_buttons: list[tuple[QToolButton, str, int]] = []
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
        self.explorer_dock.setMinimumWidth(220)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.explorer_dock)
        self.resizeDocks([self.explorer_dock], [PANEL["sidebar"]], Qt.Orientation.Horizontal)

        # Cursor parity: the agent chat is a persistent right-hand panel.
        self.chat_dock = QDockWidget("Agent", self)
        self.chat_dock.setObjectName("dock_agent")
        self.chat_dock.setTitleBarWidget(QWidget(self.chat_dock))
        self.chat_dock.setWidget(self.chat_panel)
        self.chat_dock.setMinimumWidth(340)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.chat_dock)
        self.resizeDocks([self.chat_dock], [PANEL["agent"]], Qt.Orientation.Horizontal)

        # Bottom panel (Cursor-style): Terminal | Output tabs under a flat
        # title bar, docked to the bottom and hidden by default.
        self.terminal_dock = QDockWidget("Panel", self)
        self.terminal_dock.setObjectName("dock_terminal")
        panel_tabs = QTabWidget()
        panel_tabs.setObjectName("kali-bottom-tabs")
        panel_tabs.addTab(self.problems_panel, "Problems")
        panel_tabs.addTab(self.output_panel, "Output")
        panel_tabs.addTab(self.terminal, "Terminal")
        panel_tabs.addTab(self.debug_console, "Debug Console")
        panel_tabs.addTab(self.ports_panel, "Ports")
        panel_tabs.addTab(self.git_details_panel, "Git")
        panel_tabs.addTab(self.tasks_panel, "Tasks")
        self.tasks_panel.output_ready.connect(
            lambda text, channel: self.output_panel.log(text.rstrip("\n"), channel)
        )
        self.tasks_panel.problems_changed.connect(self._on_task_problems)
        self.tasks_panel.open_requested.connect(self._open_file_at_line)
        self._panel_tabs = panel_tabs
        self._panel_tab_icon_names = {
            0: "alert",
            1: "output",
            2: "terminal",
            3: "play",
            4: "activity",
            5: "git_branch",
            6: "check",
        }
        for index, tip in enumerate(
            (
                "Problems — diagnostics across the workspace",
                "Output — task, extension and runtime channels",
                "Terminal — integrated shells",
                "Debug Console — debugger output and evaluation",
                "Ports — listening ports in this workspace",
                "Git — repository details and history",
                "Tasks & Tests — task runner and test explorer",
            )
        ):
            panel_tabs.setTabToolTip(index, tip)
        self.terminal_dock.setWidget(panel_tabs)
        blank_titlebar = QWidget(self.terminal_dock)
        blank_titlebar.setFixedHeight(0)
        self.terminal_dock.setTitleBarWidget(blank_titlebar)
        self._panel_title_label = QLabel("Problems")
        self._panel_title_label.setObjectName("dockTitleLabel")
        self._panel_title_label.setVisible(False)

        # VS Code-style panel header: tabs on the left, window actions on the
        # right, with no separate dock title strip above them.
        corner = QWidget(panel_tabs)
        corner.setObjectName("panelTabCorner")
        corner_layout = QHBoxLayout(corner)
        corner_layout.setContentsMargins(0, 0, 6, 0)
        corner_layout.setSpacing(2)

        def panel_button(icon_name: str, tip: str, callback) -> QToolButton:
            btn = QToolButton(corner)
            btn.setObjectName("dockTitleButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setAutoRaise(True)
            btn.setFixedSize(22, 22)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            btn.setIconSize(QSize(12, 12))
            icon = ui_icon(icon_name, self._rail_icon_color(), size=12)
            if icon.isNull():
                btn.setText(icon_name)
            else:
                btn.setIcon(icon)
                self._dock_icon_buttons.append((btn, icon_name, 12))
            btn.clicked.connect(callback)
            corner_layout.addWidget(btn)
            return btn

        panel_button("expand", "Maximize panel size (Ctrl+J restores)", self._toggle_panel_maximize)
        panel_button("close", "Hide panel", self._toggle_dock_panel)
        panel_tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)
        panel_tabs.currentChanged.connect(lambda _i: self._sync_panel_title(panel_tabs))
        panel_tabs.currentChanged.connect(self._fade_panel_tab)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.terminal_dock)
        self.terminal_dock.setMinimumHeight(150)
        self.terminal_dock.resize(self.width() or 1400, 200)
        self._apply_sidebar_position()
        self._apply_panel_position()
        self._apply_activity_bar_position()

    def _apply_sidebar_position(self, position: str | None = None, *, announce: bool = False) -> None:
        """Place the primary side bar on the left or right (VS Code parity)."""
        cfg = self.state.config_service.config
        if position is None:
            position = str(getattr(cfg.sidebar, "position", "left") or "left")
        position = "right" if str(position).lower() == "right" else "left"
        dock = getattr(self, "explorer_dock", None)
        if dock is None:
            return
        target = (
            Qt.DockWidgetArea.RightDockWidgetArea
            if position == "right"
            else Qt.DockWidgetArea.LeftDockWidgetArea
        )
        try:
            if self.dockWidgetArea(dock) != target:
                self.removeDockWidget(dock)
                self.addDockWidget(target, dock)
                dock.show()
                chat = getattr(self, "chat_dock", None)
                if chat is not None and self.dockWidgetArea(chat) == target:
                    self.splitDockWidget(dock, chat, Qt.Orientation.Horizontal)
            dock.setProperty("side", position)
            style = dock.style()
            if style is not None:
                style.unpolish(dock)
                style.polish(dock)
        except Exception:
            pass
        if str(getattr(cfg.sidebar, "position", "left")) != position:
            try:
                cfg.sidebar.position = position
                if announce:
                    self.state.config_service.save()
            except Exception:
                pass
        group = getattr(self, "_sidebar_position_group", None)
        if group is not None:
            for action in group.actions():
                action.setChecked(action.data() == position)
        if announce:
            self.statusBar().showMessage(f"Side bar moved to the {position}", 2000)

    def _set_sidebar_position(self, position: str) -> None:
        self._apply_sidebar_position(position, announce=True)

    def _apply_activity_bar_position(self, position: str | None = None, *, announce: bool = False) -> None:
        """Place the activity rail on the left/right edge or hide it (VS Code parity)."""
        cfg = self.state.config_service.config
        if position is None:
            position = str(getattr(cfg.sidebar, "activity_bar_position", "left") or "left")
        position = str(position).lower()
        if position not in ("left", "right", "hidden"):
            position = "left"
        rail = getattr(self, "nav_rail", None)
        if rail is not None:
            try:
                if position == "hidden":
                    rail.hide()
                else:
                    area = (
                        Qt.ToolBarArea.RightToolBarArea
                        if position == "right"
                        else Qt.ToolBarArea.LeftToolBarArea
                    )
                    if self.toolBarArea(rail) != area:
                        self.removeToolBar(rail)
                        self.addToolBar(area, rail)
                    rail.show()
                    QTimer.singleShot(0, self, self._apply_shell_sizes)
            except Exception:
                pass
        if str(getattr(cfg.sidebar, "activity_bar_position", "left")) != position:
            try:
                cfg.sidebar.activity_bar_position = position
                if announce:
                    self.state.config_service.save()
            except Exception:
                pass
        group = getattr(self, "_activity_bar_position_group", None)
        if group is not None:
            for action in group.actions():
                action.setChecked(action.data() == position)
        if announce:
            self.statusBar().showMessage(f"Activity bar {position}", 2000)

    def _set_activity_bar_position(self, position: str) -> None:
        self._apply_activity_bar_position(position, announce=True)

    def _apply_status_bar_visibility(self, visible: bool | None = None, *, announce: bool = False) -> None:
        """Show or hide the status bar (VS Code View → Appearance → Status Bar)."""
        cfg = self.state.config_service.config
        if visible is None:
            visible = bool(getattr(cfg.sidebar, "status_bar_visible", True))
        visible = bool(visible)
        bar = self.statusBar()
        if bar is not None:
            bar.setVisible(visible)
        if bool(getattr(cfg.sidebar, "status_bar_visible", True)) != visible:
            try:
                cfg.sidebar.status_bar_visible = visible
                if announce:
                    self.state.config_service.save()
            except Exception:
                pass
        action = getattr(self, "_status_bar_action", None)
        if action is not None and action.isChecked() != visible:
            action.blockSignals(True)
            action.setChecked(visible)
            action.blockSignals(False)
        if announce:
            self.statusBar().showMessage(f"Status bar: {'shown' if visible else 'hidden'}", 2000)

    def _set_accent_color(self, accent: str) -> None:
        """Apply a custom accent tint (hex) or revert to the theme default."""
        cfg = self.state.config_service.config
        cfg.accent_color = str(accent or "")
        try:
            self.state.config_service.save()
        except Exception:
            pass
        self._apply_theme()
        self.statusBar().showMessage(f"Accent: {accent or 'theme default'}", 2500)

    def _set_ui_density(self, density: str) -> None:
        """Switch between comfortable and compact chrome density."""
        value = "compact" if str(density).lower() == "compact" else "comfortable"
        cfg = self.state.config_service.config
        cfg.ui_density = value
        try:
            self.state.config_service.save()
        except Exception:
            pass
        self._apply_theme()
        group = getattr(self, "_density_group", None)
        if group is not None:
            for action in group.actions():
                action.setChecked(action.data() == value)
        self.statusBar().showMessage(f"Density: {value}", 2000)

    def _set_glass_effects(self, enabled: bool) -> None:
        """Switch between Aurora Glass chrome and the flat lightweight chrome."""
        cfg = self.state.config_service.config
        cfg.glass_effects = bool(enabled)
        try:
            self.state.config_service.save()
        except Exception:
            pass
        self._apply_theme()
        self.statusBar().showMessage(f"Glass effects: {'on' if enabled else 'off'}", 2500)

    def _apply_panel_position(self, position: str | None = None, *, announce: bool = False) -> None:
        """Dock the bottom panel at the bottom, right or top (VS Code parity)."""
        cfg = self.state.config_service.config
        if position is None:
            position = str(getattr(cfg.sidebar, "panel_position", "bottom") or "bottom")
        position = str(position).lower()
        if position not in ("top", "right"):
            position = "bottom"
        dock = getattr(self, "terminal_dock", None)
        if dock is None:
            return
        target = {
            "top": Qt.DockWidgetArea.TopDockWidgetArea,
            "right": Qt.DockWidgetArea.RightDockWidgetArea,
        }.get(position, Qt.DockWidgetArea.BottomDockWidgetArea)
        try:
            if self.dockWidgetArea(dock) != target:
                was_visible = dock.isVisible()
                self.removeDockWidget(dock)
                self.addDockWidget(target, dock)
                if target == Qt.DockWidgetArea.RightDockWidgetArea:
                    chat = getattr(self, "chat_dock", None)
                    if chat is not None and self.dockWidgetArea(chat) == target:
                        self.splitDockWidget(chat, dock, Qt.Orientation.Horizontal)
                else:
                    dock.resize(self.width() or 1400, 200)
                dock.setVisible(was_visible)
            dock.setProperty("side", position)
            style = dock.style()
            if style is not None:
                style.unpolish(dock)
                style.polish(dock)
        except Exception:
            pass
        if str(getattr(cfg.sidebar, "panel_position", "bottom")) != position:
            try:
                cfg.sidebar.panel_position = position
                if announce:
                    self.state.config_service.save()
            except Exception:
                pass
        group = getattr(self, "_panel_position_group", None)
        if group is not None:
            for action in group.actions():
                action.setChecked(action.data() == position)
        if announce:
            self.statusBar().showMessage(f"Panel moved to the {position}", 2000)

    def _set_panel_position(self, position: str) -> None:
        self._apply_panel_position(position, announce=True)

    def _make_editor_action(self, menu, label: str, method: str, shortcut: str = "", args: tuple = ()) -> QAction:
        """Menu action that calls ``method`` on the active editor."""
        action = QAction(label, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(
            lambda _checked=False, m=method, a=args: self._run_editor_op(m, *a)
        )
        menu.addAction(action)
        return action

    def _build_menu(self) -> None:
        """VS Code-style menu bar: File, Edit, Selection, View, Go, Run,
        Terminal, Tools, Help."""
        menubar = self.menuBar()
        menubar.setFixedHeight(32)

        # Living Chrome: a click-through specular sweep over the title strip.
        self.chrome_sweep = ChromeSweep(self, getattr(self, "_tokens", None))
        self.chrome_sweep.follow_host()

        # Single brand mark, at the far top-left just before the File menu:
        # the logo pixmap inside an animated aurora halo ring.
        logo_pixmap = self._brand_logo_pixmap(16)
        self.brand_logo = GlowLogo(logo_pixmap)
        self.brand_logo.setToolTip(f"{APP_DISPLAY_NAME} — Agent workspace")
        self.brand_logo.setAccessibleName(f"{APP_DISPLAY_NAME} logo")
        if logo_pixmap is None or logo_pixmap.isNull():
            self.brand_logo.setText("K")
        menubar.setCornerWidget(self.brand_logo, Qt.Corner.TopLeftCorner)
        menubar.setCornerWidget(self.titlebar, Qt.Corner.TopRightCorner)
        self._mount_command_center()

        # Reserve the corner-widget slot so the first menu never sits under
        # the brand mark (TopLeftCorner widgets do not offset menu items).
        brand_spacer = QWidget(menubar)
        brand_spacer.setObjectName("menuBrandSpacer")
        brand_spacer.setFixedWidth(20)
        brand_spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        brand_action = QWidgetAction(menubar)
        brand_action.setDefaultWidget(brand_spacer)
        menubar.addAction(brand_action)

        # -- File -----------------------------------------------------------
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
        open_folder_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+O"))
        open_folder_action.triggered.connect(self.open_folder_dialog)
        file_menu.addAction(open_folder_action)

        add_folder_action = QAction("Add Folder to Workspace...", self)
        add_folder_action.triggered.connect(self._add_folder_dialog)
        file_menu.addAction(add_folder_action)

        self._open_recent_menu = QMenu("Open Recent", self)
        file_menu.addMenu(self._open_recent_menu)
        self._rebuild_recent_menu()

        close_folder_action = QAction("Close Folder", self)
        close_folder_action.triggered.connect(self._close_workspace)
        file_menu.addAction(close_folder_action)

        file_menu.addSeparator()
        save_action = QAction("Save", self)
        save_action.setShortcut(QKeySequence.StandardKey.Save)
        save_action.triggered.connect(self._save_active_editor)
        file_menu.addAction(save_action)

        save_without_action = QAction("Save Without Formatting", self)
        save_without_action.setShortcut(QKeySequence("Ctrl+K, S"))
        save_without_action.triggered.connect(self._save_without_formatting)
        file_menu.addAction(save_without_action)

        save_all_action = QAction("Save All", self)
        save_all_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        save_all_action.triggered.connect(self._save_all_editors)
        file_menu.addAction(save_all_action)

        save_as_action = QAction("Save As...", self)
        save_as_action.setShortcut(QKeySequence("Ctrl+Shift+Alt+S"))
        save_as_action.triggered.connect(self._save_active_editor_as)
        file_menu.addAction(save_as_action)

        auto_save_action = QAction("Auto Save", self)
        auto_save_action.setCheckable(True)
        auto_save_action.setChecked(bool(getattr(self.state.config_service.config.editor, "auto_save", False)))
        auto_save_action.triggered.connect(self._set_auto_save)
        file_menu.addAction(auto_save_action)
        self._auto_save_action = auto_save_action

        file_menu.addSeparator()
        reopen_action = QAction("Reopen Closed Editor", self)
        reopen_action.setShortcut(QKeySequence("Ctrl+Shift+T"))
        reopen_action.triggered.connect(self._reopen_closed_editor)
        file_menu.addAction(reopen_action)

        close_editor_action = QAction("Close Editor", self)
        close_editor_action.setShortcut(QKeySequence("Ctrl+W"))
        close_editor_action.triggered.connect(self._close_active_editor)
        file_menu.addAction(close_editor_action)

        close_others_action = QAction("Close Other Editors", self)
        close_others_action.triggered.connect(self._close_other_editors)
        file_menu.addAction(close_others_action)

        close_right_action = QAction("Close Editors to the Right", self)
        close_right_action.triggered.connect(self._close_editors_to_the_right)
        file_menu.addAction(close_right_action)

        close_left_action = QAction("Close Editors to the Left", self)
        close_left_action.triggered.connect(self._close_editors_to_the_left)
        file_menu.addAction(close_left_action)

        close_saved_action = QAction("Close Saved Editors", self)
        close_saved_action.triggered.connect(self._close_saved_editors)
        file_menu.addAction(close_saved_action)

        close_all_action = QAction("Close All Editors", self)
        close_all_action.triggered.connect(self._close_all_editors)
        file_menu.addAction(close_all_action)

        revert_action = QAction("Revert File", self)
        revert_action.triggered.connect(self._revert_active_file)
        file_menu.addAction(revert_action)

        compare_action = QAction("Compare with Saved", self)
        compare_action.triggered.connect(self._compare_active_file)
        file_menu.addAction(compare_action)

        compare_clipboard_action = QAction("Compare with Clipboard", self)
        compare_clipboard_action.triggered.connect(self._compare_active_with_clipboard)
        file_menu.addAction(compare_clipboard_action)

        compare_file_action = QAction("Compare with File...", self)
        compare_file_action.triggered.connect(self._compare_active_with_file)
        file_menu.addAction(compare_file_action)

        file_menu.addSeparator()
        keybindings_action = QAction("Keyboard Shortcuts...", self)
        keybindings_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+S"))
        keybindings_action.triggered.connect(self.show_keybindings_dialog)
        file_menu.addAction(keybindings_action)

        file_menu.addSeparator()
        exit_action = QAction("Exit", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        # -- Edit -----------------------------------------------------------
        edit_menu = menubar.addMenu("&Edit")
        self._make_editor_action(edit_menu, "Undo", "undo", "Ctrl+Z")
        self._make_editor_action(edit_menu, "Redo", "redo", "Ctrl+Y")
        edit_menu.addSeparator()
        self._make_editor_action(edit_menu, "Cut", "cut", "Ctrl+X")
        self._make_editor_action(edit_menu, "Copy", "copy", "Ctrl+C")
        self._make_editor_action(edit_menu, "Paste", "paste", "Ctrl+V")
        edit_menu.addSeparator()
        find_action = QAction("Find / Replace", self)
        find_action.setShortcut(QKeySequence("Ctrl+F"))
        find_action.triggered.connect(self._toggle_find)
        edit_menu.addAction(find_action)

        replace_action = QAction("Replace...", self)
        replace_action.setShortcut(QKeySequence("Ctrl+H"))
        replace_action.triggered.connect(lambda: self._run_editor_op("toggle_replace"))
        edit_menu.addAction(replace_action)

        find_in_files = QAction("Find in Files", self)
        find_in_files.setShortcut(QKeySequence("Ctrl+Shift+F"))
        find_in_files.triggered.connect(self._find_selection_in_files)
        edit_menu.addAction(find_in_files)

        replace_in_files = QAction("Replace in Files", self)
        replace_in_files.setShortcut(QKeySequence("Ctrl+Shift+H"))
        replace_in_files.triggered.connect(self._replace_in_files)
        edit_menu.addAction(replace_in_files)
        self._make_editor_action(edit_menu, "Find Next", "find_next", "F3")
        self._make_editor_action(edit_menu, "Find Previous", "find_prev", "Shift+F3")
        self._make_editor_action(edit_menu, "Select All Find Matches", "select_all_find_matches")
        self._make_editor_action(edit_menu, "Duplicate Selection", "duplicate_selection")
        self._make_editor_action(edit_menu, "Transpose Characters", "transpose_characters")
        self._make_editor_action(edit_menu, "Delete All Left", "delete_all_left")
        self._make_editor_action(edit_menu, "Delete All Right", "delete_all_right")
        edit_menu.addSeparator()
        self._make_editor_action(edit_menu, "Format Document", "format_document", "Shift+Alt+F")
        self._make_editor_action(edit_menu, "Format Selection", "format_selection", "Ctrl+K, Ctrl+F")
        self._make_editor_action(edit_menu, "Trim Trailing Whitespace", "trim_trailing_whitespace")
        quick_fix_action = QAction("Quick Fix…", self)
        quick_fix_action.setShortcut(QKeySequence("Ctrl+."))
        quick_fix_action.triggered.connect(self._show_quick_fix)
        edit_menu.addAction(quick_fix_action)
        self._make_editor_action(edit_menu, "Rename Symbol", "rename_symbol", "F2")
        rename_ws_action = QAction("Rename Symbol in Workspace...", self)
        rename_ws_action.triggered.connect(self.rename_symbol_in_workspace)
        edit_menu.addAction(rename_ws_action)

        # -- Selection ------------------------------------------------------
        selection_menu = menubar.addMenu("&Selection")
        self._make_editor_action(selection_menu, "Select All", "select_all", "Ctrl+A")
        self._make_editor_action(selection_menu, "Select Line", "select_line", "Ctrl+L")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Move Line Up", "move_line", "Alt+Up", args=(True,))
        self._make_editor_action(selection_menu, "Move Line Down", "move_line", "Alt+Down", args=(False,))
        self._make_editor_action(selection_menu, "Copy Line Up", "copy_line_up", "Shift+Alt+Up")
        self._make_editor_action(selection_menu, "Copy Line Down", "duplicate_line", "Shift+Alt+Down")
        self._make_editor_action(selection_menu, "Delete Line", "delete_line", "Ctrl+Shift+K")
        self._make_editor_action(selection_menu, "Insert Line Above", "insert_line_above", "Ctrl+Shift+Enter")
        self._make_editor_action(selection_menu, "Insert Line Below", "insert_line_below", "Ctrl+Enter")
        self._make_editor_action(selection_menu, "Join Lines", "join_lines")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Expand Selection", "expand_selection", "Shift+Alt+Right")
        self._make_editor_action(selection_menu, "Shrink Selection", "shrink_selection", "Shift+Alt+Left")
        self._make_editor_action(selection_menu, "Select to Bracket", "select_to_bracket")
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Toggle Line Comment", "toggle_line_comment", "Ctrl+/")
        self._make_editor_action(selection_menu, "Toggle Block Comment", "toggle_block_comment", "Shift+Alt+A")
        self._make_editor_action(selection_menu, "Indent Line", "indent_lines", "Ctrl+]")
        self._make_editor_action(selection_menu, "Outdent Line", "outdent_lines", "Ctrl+[")
        selection_menu.addSeparator()
        self._make_editor_action(
            selection_menu, "Add Cursors to Line Ends", "add_cursors_to_line_ends", "Shift+Alt+I"
        )
        self._make_editor_action(selection_menu, "Add Cursor Above", "add_cursor_above", "Ctrl+Alt+Up")
        self._make_editor_action(selection_menu, "Add Cursor Below", "add_cursor_below", "Ctrl+Alt+Down")
        self._make_editor_action(
            selection_menu, "Add Next Occurrence", "add_next_occurrence", "Ctrl+D"
        )
        self._make_editor_action(
            selection_menu, "Select All Occurrences", "select_all_occurrences", "Ctrl+Shift+L"
        )
        selection_menu.addSeparator()
        self._make_editor_action(selection_menu, "Transform to Uppercase", "transform_uppercase")
        self._make_editor_action(selection_menu, "Transform to Lowercase", "transform_lowercase")
        self._make_editor_action(selection_menu, "Transform to Title Case", "transform_titlecase")
        self._make_editor_action(selection_menu, "Transform to Snake Case", "transform_snake_case")
        self._make_editor_action(selection_menu, "Transform to Kebab Case", "transform_kebab_case")
        self._make_editor_action(selection_menu, "Transform to Camel Case", "transform_camel_case")
        self._make_editor_action(selection_menu, "Transform to Pascal Case", "transform_pascal_case")
        self._make_editor_action(selection_menu, "Sort Lines Ascending", "sort_lines_ascending")
        self._make_editor_action(selection_menu, "Sort Lines Descending", "sort_lines_descending")

        # -- View -----------------------------------------------------------
        view_menu = menubar.addMenu("&View")

        command_palette_action = QAction("Command Palette...", self)
        command_palette_action.setShortcuts(
            [QKeySequence("Ctrl+Shift+P"), QKeySequence("F1")]
        )
        command_palette_action.triggered.connect(self.show_command_palette)
        view_menu.addAction(command_palette_action)

        agent_action = QAction("Agent Workspace", self)
        agent_action.setShortcut(QKeySequence("Ctrl+Shift+A"))
        agent_action.triggered.connect(lambda: self._select_workspace("agent"))
        view_menu.addAction(agent_action)

        editor_action = QAction("Editor", self)
        editor_action.setShortcut(QKeySequence("Ctrl+E"))
        editor_action.triggered.connect(lambda: self._select_workspace("editor"))
        view_menu.addAction(editor_action)

        repo_action = QAction("Repository", self)
        repo_action.setShortcut(QKeySequence("Ctrl+Shift+Alt+R"))
        repo_action.triggered.connect(lambda: self._select_workspace("repository"))
        view_menu.addAction(repo_action)

        models_action = QAction("Ollama & Kilo Models", self)
        models_action.triggered.connect(lambda: self._select_workspace("models"))
        view_menu.addAction(models_action)

        history_action = QAction("Session History", self)
        history_action.triggered.connect(lambda: self._select_workspace("history"))
        view_menu.addAction(history_action)

        view_menu.addSeparator()
        sidebar_action = QAction("Toggle Primary Side Bar", self)
        sidebar_action.setShortcut(QKeySequence("Ctrl+B"))
        sidebar_action.setCheckable(True)
        sidebar_action.setChecked(True)
        sidebar_action.triggered.connect(self._toggle_context)
        view_menu.addAction(sidebar_action)
        self._view_sidebar_action = sidebar_action

        chat_panel_action = QAction("Toggle Agent Side Bar", self)
        chat_panel_action.setShortcut(QKeySequence("Ctrl+Alt+B"))
        chat_panel_action.setCheckable(True)
        chat_panel_action.setChecked(True)
        chat_panel_action.triggered.connect(self._toggle_chat_dock)
        view_menu.addAction(chat_panel_action)
        self._view_agent_action = chat_panel_action

        agent_chats_action = QAction("Toggle Agent Chats Side Bar", self)
        agent_chats_action.setShortcut(QKeySequence("Ctrl+Alt+S"))
        agent_chats_action.triggered.connect(self.chat_panel.toggle_agent_chats)
        view_menu.addAction(agent_chats_action)

        agent_plan_action = QAction("Toggle Agent Plan Side Bar", self)
        agent_plan_action.setShortcut(QKeySequence("Ctrl+Alt+P"))
        agent_plan_action.triggered.connect(self.chat_panel.toggle_agent_plan)
        view_menu.addAction(agent_plan_action)

        panel_action = QAction("Toggle Panel", self)
        panel_action.setShortcut(QKeySequence("Ctrl+J"))
        panel_action.setCheckable(True)
        panel_action.setChecked(False)
        panel_action.triggered.connect(self._toggle_panel)
        self._view_panel_action = panel_action
        view_menu.addAction(panel_action)

        problems_action = QAction("Problems", self)
        problems_action.setShortcut(QKeySequence("Ctrl+Shift+M"))
        problems_action.triggered.connect(self._focus_diagnostics)
        view_menu.addAction(problems_action)

        output_action = QAction("Output", self)
        output_action.setShortcut(QKeySequence("Ctrl+Shift+U"))
        output_action.triggered.connect(lambda: self._show_panel_tab("Output"))
        view_menu.addAction(output_action)

        debug_console_action = QAction("Debug Console", self)
        debug_console_action.setShortcut(QKeySequence("Ctrl+Shift+Y"))
        debug_console_action.triggered.connect(lambda: self._show_panel_tab("Debug Console"))
        view_menu.addAction(debug_console_action)

        next_problem_action = QAction("Next Problem", self)
        next_problem_action.setShortcut(QKeySequence("F8"))
        next_problem_action.triggered.connect(lambda: self._navigate_problem(1))
        view_menu.addAction(next_problem_action)

        prev_problem_action = QAction("Previous Problem", self)
        prev_problem_action.setShortcut(QKeySequence("Shift+F8"))
        prev_problem_action.triggered.connect(lambda: self._navigate_problem(-1))
        view_menu.addAction(prev_problem_action)

        minimap_action = QAction("Show Minimap", self)
        minimap_action.setCheckable(True)
        minimap_action.setChecked(True)
        minimap_action.triggered.connect(self._toggle_minimap)
        view_menu.addAction(minimap_action)

        line_numbers_action = QAction("Show Line Numbers", self)
        line_numbers_action.setCheckable(True)
        line_numbers_action.setChecked(True)
        line_numbers_action.triggered.connect(self._toggle_line_numbers)
        view_menu.addAction(line_numbers_action)
        self._line_numbers_action = line_numbers_action

        markdown_preview_action = QAction("Open Markdown Preview", self)
        markdown_preview_action.setShortcut(QKeySequence("Ctrl+Shift+V"))
        markdown_preview_action.triggered.connect(self._open_markdown_preview)
        view_menu.addAction(markdown_preview_action)

        markdown_side_action = QAction("Open Markdown Preview to the Side", self)
        markdown_side_action.setShortcut(QKeySequence("Ctrl+K, V"))
        markdown_side_action.triggered.connect(self._open_markdown_preview_to_side)
        view_menu.addAction(markdown_side_action)

        breadcrumbs_action = QAction("Show Breadcrumbs", self)
        breadcrumbs_action.setCheckable(True)
        breadcrumbs_action.setChecked(True)
        breadcrumbs_action.toggled.connect(self._toggle_breadcrumbs)
        self._breadcrumbs_action = breadcrumbs_action
        view_menu.addAction(breadcrumbs_action)

        auto_reveal_action = QAction("Auto Reveal Active File in Explorer", self)
        auto_reveal_action.setCheckable(True)
        auto_reveal_action.setChecked(True)
        auto_reveal_action.toggled.connect(self._toggle_auto_reveal)
        view_menu.addAction(auto_reveal_action)

        whitespace_action = QAction("Render Whitespace", self)
        whitespace_action.setCheckable(True)
        whitespace_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "render_whitespace", False))
        )
        whitespace_action.triggered.connect(self._toggle_render_whitespace)
        view_menu.addAction(whitespace_action)

        rulers_action = QAction("Show Column Rulers", self)
        rulers_action.setCheckable(True)
        rulers_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "rulers", False))
        )
        rulers_action.triggered.connect(self._toggle_rulers)
        view_menu.addAction(rulers_action)

        indent_guides_action = QAction("Show Indent Guides", self)
        indent_guides_action.setCheckable(True)
        indent_guides_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "indent_guides", True))
        )
        indent_guides_action.triggered.connect(self._toggle_indent_guides)
        self._indent_guides_action = indent_guides_action
        view_menu.addAction(indent_guides_action)

        bracket_colors_action = QAction("Colorize Bracket Pairs", self)
        bracket_colors_action.setCheckable(True)
        bracket_colors_action.setChecked(
            bool(getattr(self.state.config_service.config.editor, "bracket_colorization", True))
        )
        bracket_colors_action.triggered.connect(self._toggle_bracket_colorization)
        self._bracket_colors_action = bracket_colors_action
        view_menu.addAction(bracket_colors_action)

        self._make_editor_action(view_menu, "Fold at Cursor", "fold_at_cursor", "Ctrl+Shift+[")
        self._make_editor_action(view_menu, "Unfold at Cursor", "unfold_at_cursor", "Ctrl+Shift+]")
        fold_all_action = QAction("Fold All", self)
        fold_all_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+0"))
        fold_all_action.triggered.connect(lambda: self._run_editor_op("fold_all"))
        view_menu.addAction(fold_all_action)

        unfold_all_action = QAction("Unfold All", self)
        unfold_all_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+J"))
        unfold_all_action.triggered.connect(lambda: self._run_editor_op("unfold_all"))
        view_menu.addAction(unfold_all_action)

        word_wrap_action = QAction("Toggle Word Wrap", self)
        word_wrap_action.setShortcut(QKeySequence("Alt+Z"))
        word_wrap_action.triggered.connect(self._toggle_word_wrap)
        view_menu.addAction(word_wrap_action)

        sticky_action = QAction("Sticky Scroll", self)
        sticky_action.setCheckable(True)
        sticky_action.setChecked(bool(getattr(self.state.config_service.config.editor, "sticky_scroll", True)))
        sticky_action.triggered.connect(self._toggle_sticky_scroll)
        view_menu.addAction(sticky_action)

        zoom_in_action = QAction("Zoom In", self)
        zoom_in_action.setShortcut(QKeySequence("Ctrl+="))
        zoom_in_action.triggered.connect(lambda: self._zoom_editor(1))
        view_menu.addAction(zoom_in_action)

        zoom_out_action = QAction("Zoom Out", self)
        zoom_out_action.setShortcut(QKeySequence("Ctrl+-"))
        zoom_out_action.triggered.connect(lambda: self._zoom_editor(-1))
        view_menu.addAction(zoom_out_action)

        zoom_reset_action = QAction("Reset Zoom", self)
        zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        zoom_reset_action.triggered.connect(self._reset_zoom)
        view_menu.addAction(zoom_reset_action)

        view_menu.addSeparator()
        appearance_menu = view_menu.addMenu("Appearance")
        fullscreen_action = QAction("Toggle Full Screen", self)
        fullscreen_action.setShortcut(QKeySequence("F11"))
        fullscreen_action.triggered.connect(self._toggle_fullscreen)
        appearance_menu.addAction(fullscreen_action)

        zen_action = QAction("Toggle Zen Mode", self)
        zen_action.setShortcut(QKeySequence("Ctrl+K, Z"))
        zen_action.triggered.connect(self._toggle_zen_mode)
        appearance_menu.addAction(zen_action)

        self._status_bar_action = QAction("Status Bar", self)
        self._status_bar_action.setCheckable(True)
        self._status_bar_action.setChecked(
            bool(getattr(self.state.config_service.config.sidebar, "status_bar_visible", True))
        )
        self._status_bar_action.toggled.connect(
            lambda checked: self._apply_status_bar_visibility(checked, announce=True)
        )
        appearance_menu.addAction(self._status_bar_action)

        # VS Code parity: move the primary side bar to the right.
        side_menu = appearance_menu.addMenu("Side Bar Position")
        self._sidebar_position_group = QActionGroup(self)
        self._sidebar_position_group.setExclusive(True)
        current_side = str(getattr(self.state.config_service.config.sidebar, "position", "left") or "left")
        for key, label in (("left", "Left"), ("right", "Right")):
            side_action = QAction(label, self, checkable=True)
            side_action.setData(key)
            side_action.setChecked(current_side == key)
            side_action.triggered.connect(lambda _checked=False, k=key: self._set_sidebar_position(k))
            self._sidebar_position_group.addAction(side_action)
            side_menu.addAction(side_action)

        # VS Code parity: move the bottom panel (Terminal / Output / Problems).
        panel_pos_menu = appearance_menu.addMenu("Panel Position")
        self._panel_position_group = QActionGroup(self)
        self._panel_position_group.setExclusive(True)
        current_panel_side = str(
            getattr(self.state.config_service.config.sidebar, "panel_position", "bottom") or "bottom"
        )
        for key, label in (("bottom", "Bottom"), ("right", "Right"), ("top", "Top")):
            panel_pos_action = QAction(label, self, checkable=True)
            panel_pos_action.setData(key)
            panel_pos_action.setChecked(current_panel_side == key)
            panel_pos_action.triggered.connect(lambda _checked=False, k=key: self._set_panel_position(k))
            self._panel_position_group.addAction(panel_pos_action)
            panel_pos_menu.addAction(panel_pos_action)

        # VS Code parity: dock the activity rail on either edge or hide it.
        activity_menu = appearance_menu.addMenu("Activity Bar Position")
        self._activity_bar_position_group = QActionGroup(self)
        self._activity_bar_position_group.setExclusive(True)
        current_activity = str(
            getattr(self.state.config_service.config.sidebar, "activity_bar_position", "left") or "left"
        )
        for key, label in (("left", "Left"), ("right", "Right"), ("hidden", "Hidden")):
            activity_action = QAction(label, self, checkable=True)
            activity_action.setData(key)
            activity_action.setChecked(current_activity == key)
            activity_action.triggered.connect(
                lambda _checked=False, k=key: self._set_activity_bar_position(k)
            )
            self._activity_bar_position_group.addAction(activity_action)
            activity_menu.addAction(activity_action)

        # VS Code parity: comfortable / compact interface density.
        density_menu = appearance_menu.addMenu("UI Density")
        self._density_group = QActionGroup(self)
        self._density_group.setExclusive(True)
        current_density = str(getattr(self.state.config_service.config, "ui_density", "comfortable") or "comfortable")
        for key, label in (("comfortable", "Comfortable"), ("compact", "Compact")):
            density_action = QAction(label, self, checkable=True)
            density_action.setData(key)
            density_action.setChecked(current_density == key)
            density_action.triggered.connect(lambda _checked=False, k=key: self._set_ui_density(k))
            self._density_group.addAction(density_action)
            density_menu.addAction(density_action)

        theme_menu = appearance_menu.addMenu("Theme")
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        current_theme = self.state.config_service.config.theme
        for key, label in (
            ("dark", "Dark"),
            ("light", "Light"),
            ("cyber", "Cyber"),
            ("system", "System"),
            ("cursor", "Cursor"),
            ("aurora", "Aurora"),
            ("kali", "KALI"),
            ("nord", "Nord"),
            ("solar", "Solar"),
        ):
            action = QAction(label, self, checkable=True)
            action.setChecked(current_theme == key)
            action.triggered.connect(lambda _checked, k=key: self.set_theme(k))
            self.theme_group.addAction(action)
            theme_menu.addAction(action)

        view_menu.addSeparator()
        split_action = QAction("Split Editor Right", self)
        split_action.setShortcut(QKeySequence("Ctrl+\\"))
        split_action.triggered.connect(self._toggle_split_editor)
        view_menu.addAction(split_action)

        third_split_action = QAction("Split Editor into Three Groups", self)
        third_split_action.setShortcut(QKeySequence("Ctrl+Alt+\\"))
        third_split_action.triggered.connect(self._toggle_third_editor_group)
        view_menu.addAction(third_split_action)

        fourth_split_action = QAction("Split Editor into Four Groups", self)
        fourth_split_action.setShortcut(QKeySequence("Ctrl+Alt+Shift+\\"))
        fourth_split_action.triggered.connect(self._toggle_fourth_editor_group)
        view_menu.addAction(fourth_split_action)

        vertical_split_action = QAction("Split Editor Down", self)
        vertical_split_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+\\"))
        vertical_split_action.triggered.connect(self._toggle_vertical_split_editor)
        view_menu.addAction(vertical_split_action)

        self._maximize_group_action = QAction("Maximize Editor Group", self)
        self._maximize_group_action.setShortcut(QKeySequence("Ctrl+Alt+E"))
        self._maximize_group_action.setCheckable(True)
        self._maximize_group_action.triggered.connect(self._toggle_maximize_editor_group)
        view_menu.addAction(self._maximize_group_action)

        next_editor_action = QAction("Open Next Editor", self)
        next_editor_action.setShortcut(QKeySequence("Ctrl+PageDown"))
        next_editor_action.triggered.connect(lambda: self._cycle_editor_tab(1))
        view_menu.addAction(next_editor_action)

        prev_editor_action = QAction("Open Previous Editor", self)
        prev_editor_action.setShortcut(QKeySequence("Ctrl+PageUp"))
        prev_editor_action.triggered.connect(lambda: self._cycle_editor_tab(-1))
        view_menu.addAction(prev_editor_action)

        focus_next_group = QAction("Focus Next Editor Group", self)
        focus_next_group.triggered.connect(lambda: self._focus_adjacent_editor_group(1))
        view_menu.addAction(focus_next_group)

        focus_prev_group = QAction("Focus Previous Editor Group", self)
        focus_prev_group.triggered.connect(lambda: self._focus_adjacent_editor_group(-1))
        view_menu.addAction(focus_prev_group)

        layout_presets_menu = view_menu.addMenu("Layout Presets")
        for preset_key, preset_label in self._LAYOUT_PRESETS:
            preset_action = layout_presets_menu.addAction(preset_label)
            preset_action.triggered.connect(
                lambda _checked=False, k=preset_key: self._apply_layout_preset(k)
            )

        # -- Go -------------------------------------------------------------
        go_menu = menubar.addMenu("&Go")
        back_action = QAction("Back", self)
        back_action.setShortcut(QKeySequence("Alt+Left"))
        back_action.triggered.connect(self._go_back)
        go_menu.addAction(back_action)

        forward_action = QAction("Forward", self)
        forward_action.setShortcut(QKeySequence("Alt+Right"))
        forward_action.triggered.connect(self._go_forward)
        go_menu.addAction(forward_action)

        go_menu.addSeparator()
        quick_open_action = QAction("Go to File...", self)
        quick_open_action.setShortcut(QKeySequence("Ctrl+P"))
        quick_open_action.triggered.connect(self.show_quick_open)
        go_menu.addAction(quick_open_action)

        goto_line_action = QAction("Go to Line/Column...", self)
        goto_line_action.setShortcut(QKeySequence("Ctrl+G"))
        goto_line_action.triggered.connect(self._go_to_line)
        go_menu.addAction(goto_line_action)

        definition_action = QAction("Go to Definition", self)
        definition_action.setShortcut(QKeySequence("F12"))
        definition_action.triggered.connect(self._go_to_definition)
        go_menu.addAction(definition_action)

        definition_side_action = QAction("Go to Definition to the Side", self)
        definition_side_action.setShortcut(QKeySequence("Ctrl+K, F12"))
        definition_side_action.triggered.connect(self._go_to_definition_to_side)
        go_menu.addAction(definition_side_action)

        peek_action = QAction("Peek Definition", self)
        peek_action.setShortcut(QKeySequence("Alt+F12"))
        peek_action.triggered.connect(self._peek_definition)
        go_menu.addAction(peek_action)

        implementation_action = QAction("Go to Implementation", self)
        implementation_action.setShortcut(QKeySequence("Ctrl+F12"))
        implementation_action.triggered.connect(self._go_to_implementation)
        go_menu.addAction(implementation_action)

        references_action = QAction("Find All References", self)
        references_action.setShortcut(QKeySequence("Shift+F12"))
        references_action.triggered.connect(self._find_all_references)
        go_menu.addAction(references_action)

        bracket_action = QAction("Go to Bracket", self)
        bracket_action.setShortcut(QKeySequence("Ctrl+Shift+\\"))
        bracket_action.triggered.connect(self._go_to_bracket)
        go_menu.addAction(bracket_action)

        symbol_action = QAction("Go to Symbol in Editor...", self)
        symbol_action.setShortcut(QKeySequence("Ctrl+Shift+O"))
        symbol_action.triggered.connect(self._go_to_symbol)
        go_menu.addAction(symbol_action)

        workspace_symbol_action = QAction("Go to Symbol in Workspace...", self)
        workspace_symbol_action.setShortcut(QKeySequence("Ctrl+T"))
        workspace_symbol_action.triggered.connect(self._go_to_workspace_symbol)
        go_menu.addAction(workspace_symbol_action)

        last_edit_action = QAction("Go to Last Edit Location", self)
        last_edit_action.setShortcut(QKeySequence("Ctrl+K, Ctrl+Q"))
        last_edit_action.triggered.connect(self._go_to_last_edit_location)
        go_menu.addAction(last_edit_action)

        go_menu.addSeparator()
        search_view_action = QAction("Search", self)
        search_view_action.triggered.connect(lambda: self._focus_explorer_tab(TAB_SEARCH))
        go_menu.addAction(search_view_action)

        # -- Run ------------------------------------------------------------
        run_menu = menubar.addMenu("&Run")
        run_file_action = QAction("Run Active File in Terminal", self)
        run_file_action.setShortcut(QKeySequence("Ctrl+F5"))
        run_file_action.triggered.connect(self._run_active_file_in_terminal)
        run_menu.addAction(run_file_action)

        run_selection_action = QAction("Run Selected Text in Terminal", self)
        run_selection_action.triggered.connect(self._run_selected_text_in_terminal)
        run_menu.addAction(run_selection_action)

        start_debug_action = QAction("Start Debugging", self)
        start_debug_action.setShortcut(QKeySequence("F5"))
        start_debug_action.triggered.connect(self._start_debugging)
        run_menu.addAction(start_debug_action)

        stop_debug_action = QAction("Stop", self)
        stop_debug_action.setShortcut(QKeySequence("Shift+F5"))
        stop_debug_action.triggered.connect(self._stop_debugging)
        run_menu.addAction(stop_debug_action)

        restart_debug_action = QAction("Restart", self)
        restart_debug_action.setShortcut(QKeySequence("Ctrl+Shift+F5"))
        restart_debug_action.triggered.connect(self._restart_debugging)
        run_menu.addAction(restart_debug_action)

        step_over_action = QAction("Step Over", self)
        step_over_action.setShortcut(QKeySequence("F10"))
        step_over_action.triggered.connect(lambda _checked=False: self._debug_step_over())
        run_menu.addAction(step_over_action)

        step_into_action = QAction("Step Into", self)
        step_into_action.setShortcut(QKeySequence("F11"))
        step_into_action.triggered.connect(lambda _checked=False: self._debug_step_into())
        run_menu.addAction(step_into_action)

        step_out_action = QAction("Step Out", self)
        step_out_action.setShortcut(QKeySequence("Shift+F11"))
        step_out_action.triggered.connect(lambda _checked=False: self._debug_step_out())
        run_menu.addAction(step_out_action)

        toggle_bp_action = QAction("Toggle Breakpoint", self)
        toggle_bp_action.setShortcut(QKeySequence("F9"))
        toggle_bp_action.triggered.connect(self._toggle_breakpoint)
        run_menu.addAction(toggle_bp_action)
        run_menu.addSeparator()

        checks_action = QAction("Run Checks", self)
        checks_action.setShortcut(QKeySequence("Ctrl+Shift+R"))
        checks_action.triggered.connect(self._on_chat_run_checks)
        run_menu.addAction(checks_action)

        run_menu.addSeparator()
        review_action = QAction("Agent: Review Active File", self)
        review_action.triggered.connect(lambda: self._trigger_editor_action("review"))
        run_menu.addAction(review_action)

        explain_action = QAction("Agent: Explain Selection or File", self)
        explain_action.triggered.connect(lambda: self._trigger_editor_action("explain"))
        run_menu.addAction(explain_action)

        docs_action = QAction("Agent: Generate Docstrings", self)
        docs_action.triggered.connect(lambda: self._trigger_editor_action("docs"))
        run_menu.addAction(docs_action)

        # -- Terminal -------------------------------------------------------
        terminal_menu = menubar.addMenu("&Terminal")
        new_terminal_action = QAction("New Terminal", self)
        new_terminal_action.setShortcut(QKeySequence("Ctrl+Shift+`"))
        new_terminal_action.triggered.connect(self._new_terminal)
        terminal_menu.addAction(new_terminal_action)

        toggle_terminal_action = QAction("Toggle Terminal", self)
        toggle_terminal_action.setShortcut(QKeySequence("Ctrl+`"))
        toggle_terminal_action.triggered.connect(self._toggle_terminal)
        terminal_menu.addAction(toggle_terminal_action)

        split_terminal_action = QAction("Split Terminal", self)
        split_terminal_action.setShortcut(QKeySequence("Ctrl+Shift+5"))
        split_terminal_action.triggered.connect(self._toggle_terminal_split)
        terminal_menu.addAction(split_terminal_action)

        clear_terminal_action = QAction("Clear Terminal", self)
        clear_terminal_action.triggered.connect(self._clear_terminal)
        terminal_menu.addAction(clear_terminal_action)

        kill_terminal_action = QAction("Kill Terminal", self)
        kill_terminal_action.triggered.connect(self._kill_terminal)
        terminal_menu.addAction(kill_terminal_action)

        terminal_menu.addSeparator()
        terminal_menu.addAction(self.terminal_dock.toggleViewAction())
        terminal_menu.addAction(self.explorer_dock.toggleViewAction())
        terminal_menu.addAction(self.chat_dock.toggleViewAction())

        # -- Tools (AI-native extras) --------------------------------------
        tools_menu = menubar.addMenu("&Tools")
        palette_k_action = QAction("Command Palette (Ctrl+K)", self)
        palette_k_action.setShortcut(QKeySequence("Ctrl+K"))
        palette_k_action.triggered.connect(self.show_command_palette)
        tools_menu.addAction(palette_k_action)

        model_action = QAction("AI Model...", self)
        model_action.setShortcut(QKeySequence("Ctrl+Alt+M"))
        model_action.triggered.connect(self.open_model_dialog)
        tools_menu.addAction(model_action)

        history_tool_action = QAction("Session History...", self)
        history_tool_action.triggered.connect(self.open_history)
        tools_menu.addAction(history_tool_action)

        settings_action = QAction("Settings...", self)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        settings_action.triggered.connect(self.open_settings)
        tools_menu.addAction(settings_action)

        settings_json_action = QAction("Settings (JSON)...", self)
        settings_json_action.triggered.connect(self.open_settings_json)
        tools_menu.addAction(settings_json_action)

        export_settings_action = QAction("Export Settings...", self)
        export_settings_action.triggered.connect(self.export_settings_sync)
        tools_menu.addAction(export_settings_action)

        import_settings_action = QAction("Import Settings...", self)
        import_settings_action.triggered.connect(self.import_settings_sync)
        tools_menu.addAction(import_settings_action)

        # -- Help -----------------------------------------------------------
        help_menu = menubar.addMenu("&Help")
        help_palette_action = QAction("Keyboard Shortcuts / Command Palette", self)
        help_palette_action.triggered.connect(self.show_command_palette)
        help_menu.addAction(help_palette_action)
        help_menu.addSeparator()
        about_action = QAction(f"About {APP_DISPLAY_NAME}", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)

    def _connect_events(self) -> None:
        self.explorer.file_open_requested.connect(self.editor_tabs.open_file)
        self.explorer.file_open_requested.connect(lambda path: self.explorer.reveal_path(path))
        self.explorer.file_preview_requested.connect(
            lambda path: self.editor_tabs.open_file(path, preview=True)
        )
        self.explorer.file_split_requested.connect(self._open_in_split_group)
        self.explorer.find_in_folder_requested.connect(self._find_in_folder)
        self.explorer.file_renamed.connect(self._on_file_renamed)
        self.explorer.file_deleted.connect(self._sync_external_delete)
        self.explorer.project_open_requested.connect(self.open_folder_dialog)
        self.explorer.workspace_folder_removed.connect(self._remove_workspace_folder)
        self.explorer.project_create_requested.connect(self._create_project_dialog)
        self.explorer.file_context_requested.connect(self._attach_file_to_agent_chat)
        self.explorer.compare_select_requested.connect(self._select_for_compare)
        self.explorer.compare_with_requested.connect(self._compare_with_selected)
        self.explorer.sort_order_changed.connect(self._on_explorer_sort_order)
        self.explorer.open_in_terminal_requested.connect(self._open_terminal_at)
        self.explorer_panel.project_open_requested.connect(self.open_folder_dialog)
        git_count_signal = getattr(self.explorer_panel, "git_count_changed", None)
        if git_count_signal is not None:
            git_count_signal.connect(self._on_rail_git_count)
        self.search_panel.file_open_requested.connect(self._open_file_at_line)
        self.run_debug_panel.start_requested.connect(self._start_debugging)
        self.run_debug_panel.stop_requested.connect(self._stop_debugging)
        self.run_debug_panel.restart_requested.connect(self._restart_debugging)
        self.run_debug_panel.frame_activated.connect(self._on_debug_frame_activated)
        self.run_debug_panel.pause_on_exceptions_changed.connect(
            self._on_pause_on_exceptions_changed
        )
        self.run_debug_panel.breakpoint_removed.connect(self._remove_breakpoint)
        self.run_debug_panel.continue_requested.connect(self._debug_continue)
        self.run_debug_panel.step_over_requested.connect(self._debug_step_over)
        self.run_debug_panel.step_into_requested.connect(self._debug_step_into)
        self.run_debug_panel.step_out_requested.connect(self._debug_step_out)
        self.run_debug_panel.watch_added.connect(self._on_debug_watch_added)
        self.run_debug_panel.breakpoint_condition_changed.connect(
            self._on_breakpoint_condition_changed
        )
        self.run_debug_panel.breakpoint_enabled_changed.connect(
            self._on_breakpoint_enabled_changed
        )
        self.debug_console.evaluate_requested.connect(self._on_debug_console_evaluate)
        for session in (self.debug_session, self.node_debug_session):
            session.stopped.connect(self._on_debug_stopped)
            session.evaluated.connect(self._on_debug_evaluated)
            session.output.connect(self._on_debug_output)
            session.finished.connect(self._on_debug_finished)
        self.editor_tabs.breakpoint_toggled.connect(self._on_breakpoint_toggled)
        for extra_group in (
            getattr(self, "editor_tabs_b", None),
            getattr(self, "editor_tabs_c", None),
            getattr(self, "editor_tabs_d", None),
        ):
            if extra_group is not None:
                extra_group.breakpoint_toggled.connect(self._on_breakpoint_toggled)
        self.editor_tabs.current_file_changed.connect(self._sync_editor_breakpoints)
        for group in self._editor_groups():
            group.current_file_changed.connect(self._record_recent_file)
            group.current_file_changed.connect(self._auto_reveal_active_file)
            group.current_file_changed.connect(self._remember_editor_path)
            group.current_file_changed.connect(lambda _p: self._sync_editor_context())
            group.tabs_changed.connect(self._sync_editor_context)
            group.definition_side_requested.connect(self._open_in_split_group)
        self.extensions_view.extension_toggled.connect(self._on_extension_toggled)
        self.extensions_view.install_requested.connect(self._on_extension_install)
        self.extensions_view.refresh_requested.connect(self._refresh_extensions)
        self._refresh_extensions()
        self.editor_tabs.cursor_position_changed.connect(self._update_cursor_status)
        self.editor_tabs.diff_file_open_requested.connect(self.editor_tabs.open_file)
        self.open_editors.editor_activated.connect(self.editor_tabs.setCurrentIndex)
        self.open_editors.editor_close_requested.connect(self.editor_tabs.close_tab)
        self.editor_tabs.tabs_changed.connect(self._refresh_open_editors_view)
        self.editor_tabs.tabs_changed.connect(self._refresh_outline)
        for group in self._editor_groups():
            group.reveal_requested.connect(self._reveal_in_explorer)
        self.editor_tabs.editor_text_changed.connect(self._outline_timer.start)
        self.editor_tabs.editor_text_changed.connect(self._queue_auto_save)
        self.editor_tabs.current_file_changed.connect(lambda _p: self._refresh_outline())
        self.outline_view.symbol_activated.connect(self._goto_outline_symbol)
        self.timeline_view.entry_activated.connect(self._on_timeline_entry_activated)
        for group in self._editor_groups():
            group.current_file_changed.connect(lambda _p: self._refresh_timeline())
            group.file_saved.connect(self._on_file_saved_timeline)
        self._refresh_timeline()
        self.problems_panel.problem_activated.connect(self._show_problem)
        self.editor_tabs.file_saved.connect(lambda _p: self._refresh_problems())
        self.editor_tabs.file_saved.connect(lambda _p: self._blame_cache.clear())
        self.editor_tabs.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        self.editor_tabs.file_saved.connect(lambda p: self.notify("File saved", Path(p).name, "success", 2500))
        self.checks_panel.check_finished.connect(self._on_checks_finished_notify)
        self.chat_panel.run_finished.connect(
            lambda: self.notify("Agent run finished", "Review the changes in the editor.", "success", 4000)
        )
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
        self.chat_panel.change_set_review_requested.connect(self.open_change_set_review)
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
        self.editor_agent_service.inline_edit_ready.connect(self._on_ai_edit_proposal)
        self.editor_agent_service.inline_edit_failed.connect(self._on_inline_edit_failed)
        self.editor_agent_service.status_changed.connect(
            lambda message: self.statusBar().showMessage(message, 4000)
        )
        self.editor_tabs.split_requested.connect(self._open_in_split_group)
        self.editor_tabs.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_b = self.editor_tabs_b
        editor_b.split_requested.connect(self._open_in_split_group)
        editor_b.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_b.cursor_position_changed.connect(self._update_cursor_status)
        editor_b.diff_file_open_requested.connect(editor_b.open_file)
        editor_b.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_b.file_saved.connect(self._on_file_saved_reindex)
        editor_b.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_b.current_file_changed.connect(self._update_lang_status)
        editor_b.ai_action_requested.connect(self._on_editor_ai_action)
        editor_b.inline_edit_requested.connect(self._on_inline_edit)
        self.explorer.file_deleted.connect(editor_b.handle_external_delete)
        editor_c = self.editor_tabs_c
        editor_c.split_requested.connect(self._open_in_split_group)
        editor_c.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_c.cursor_position_changed.connect(self._update_cursor_status)
        editor_c.diff_file_open_requested.connect(editor_c.open_file)
        editor_c.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_c.file_saved.connect(self._on_file_saved_reindex)
        editor_c.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_c.current_file_changed.connect(self._update_lang_status)
        editor_c.ai_action_requested.connect(self._on_editor_ai_action)
        editor_c.inline_edit_requested.connect(self._on_inline_edit)
        self.explorer.file_deleted.connect(editor_c.handle_external_delete)
        editor_d = self.editor_tabs_d
        editor_d.split_requested.connect(self._open_in_split_group)
        editor_d.editor_fallback.connect(
            lambda msg: self.statusBar().showMessage(f"Editor fallback: {msg}", 5000)
        )
        editor_d.cursor_position_changed.connect(self._update_cursor_status)
        editor_d.diff_file_open_requested.connect(editor_d.open_file)
        editor_d.file_saved.connect(lambda p: self.statusBar().showMessage(f"Saved: {p}", 3000))
        editor_d.file_saved.connect(self._on_file_saved_reindex)
        editor_d.current_file_changed.connect(lambda _path: self._refresh_context())
        editor_d.current_file_changed.connect(self._update_lang_status)
        editor_d.ai_action_requested.connect(self._on_editor_ai_action)
        editor_d.inline_edit_requested.connect(self._on_inline_edit)
        self.explorer.file_deleted.connect(editor_d.handle_external_delete)
        self.chat_panel.code_insert_requested.connect(self._insert_code_into_editor)
        self.chat_panel.context_requested.connect(self._attach_workspace_context)
        self.chat_panel.fullscreen_toggled.connect(self._on_chat_fullscreen)
        self.chat_panel.sidebar_view_changed.connect(lambda _v: self._sync_dock_rail())
        self.chat_panel.sidebar_visibility_changed.connect(self._on_agent_rail_visibility)
        self.explorer_panel.tab_changed.connect(self._on_explorer_tab_changed)
        self._on_explorer_tab_changed(self.explorer_panel.current_tab())
        self.chat_panel.open_workspace_requested.connect(self._open_agent_worktree)
        self.chat_panel.file_open_requested.connect(self.editor_tabs.open_file)
        self.chat_panel.model_selected.connect(self._on_local_model_selected)
        self.chat_panel.run_checks_requested.connect(self._on_chat_run_checks)
        self.chat_panel.spatial_map_requested.connect(self._show_spatial_map_dialog)
        self.context_sidebar.action_requested.connect(self._on_context_action)
        self.context_sidebar.file_activated.connect(self.editor_tabs.open_file)
        self.git_panel.review_requested_signal.connect(self._on_git_ai_review)
        self.git_panel.worktree_open_requested.connect(self.open_workspace)
        self.git_panel.open_diff_requested.connect(self._open_git_diff_tab)
        self.git_panel.file_open_requested.connect(self._open_git_file)
        self.checks_panel.file_open_requested.connect(self._open_file_at_line)
        self.checks_panel.fix_requested.connect(self._on_checks_fix_requested)

    def _insert_code_into_editor(self, code: str) -> None:
        editor = self._active_editor()
        if editor is None:
            editor = self._active_editor_group().new_untitled()
        editor.editor.insertPlainText(code)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        editor.editor.setFocus()
        self.statusBar().showMessage("Inserted code block into editor", 3000)

    def _shared_kilo_client(self):
        panel = getattr(self, "chat_panel", None)
        if panel is None:
            return None
        return getattr(panel, "_kilo_acp_client", None)

    def _ide_context_state_for_mcp(self) -> dict:
        """Read-only IDE state for the context server's editor/diagnostics tools (G-08)."""
        root = self.state.workspace.root
        if root is None:
            return {}
        try:
            root_path = Path(root).resolve()
        except OSError:
            return {}
        open_editors: list[dict] = []
        diagnostics: list[dict] = []
        for group in self._editor_groups():
            try:
                paths = group.open_paths()
            except Exception:
                continue
            try:
                current = group.current_editor()
            except Exception:
                current = None
            for path in paths:
                editor = group.editor_for_path(path)
                if editor is None:
                    continue
                try:
                    rel = Path(path).resolve().relative_to(root_path).as_posix()
                except (OSError, ValueError):
                    continue
                cursor = {}
                get_cursor = getattr(editor, "get_cursor_position", None)
                if callable(get_cursor):
                    try:
                        cursor = get_cursor() or {}
                    except Exception:
                        cursor = {}
                is_dirty = getattr(editor, "is_dirty", None)
                try:
                    dirty = bool(is_dirty()) if callable(is_dirty) else False
                except Exception:
                    dirty = False
                open_editors.append(
                    {
                        "path": rel,
                        "active": editor is current,
                        "dirty": dirty,
                        "line": int(cursor.get("line", 1) or 1),
                        "column": int(cursor.get("column", 1) or 1),
                    }
                )
            diag_fn = getattr(group, "workspace_diagnostics", None)
            if callable(diag_fn):
                try:
                    rows = diag_fn(limit=80) or []
                except Exception:
                    rows = []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    try:
                        rel = (
                            Path(str(row.get("path") or ""))
                            .resolve()
                            .relative_to(root_path)
                            .as_posix()
                        )
                    except (OSError, ValueError):
                        continue
                    diagnostics.append(
                        {
                            "path": rel,
                            "line": row.get("line", 1),
                            "column": row.get("column", 1),
                            "severity": row.get("severity", 3),
                            "message": str(row.get("message") or "")[:300],
                            "source": str(row.get("source") or ""),
                        }
                    )
        test_results = getattr(self.chat_panel, "_last_verify_result", None)
        return {
            "open_editors": open_editors[:50],
            "diagnostics": diagnostics[:80],
            "test_results": test_results if isinstance(test_results, dict) else None,
        }

    def _attachment_fresh_text(self, source: str) -> str | None:
        """Latest text for an attached file source: live buffer first, else disk."""
        if not source:
            return None
        try:
            path = Path(source)
        except (TypeError, ValueError):
            return None
        for group in self._editor_groups():
            try:
                editor = group.editor_for_path(str(path))
            except Exception:
                editor = None
            if editor is None:
                continue
            try:
                return editor.text()
            except Exception:
                break
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None

    def _dirty_editor_buffers(self) -> dict[str, str]:
        """Unsaved editor buffers as {workspace-relative path: text} (G-06)."""
        root = self.state.workspace.root
        if root is None:
            return {}
        try:
            root_path = Path(root).resolve()
        except OSError:
            return {}
        from aura.core.unsaved_overlay import MAX_OVERLAY_FILE_CHARS

        buffers: dict[str, str] = {}
        for group in self._editor_groups():
            try:
                paths = group.open_paths()
            except Exception:
                continue
            for path in paths:
                editor = group.editor_for_path(path)
                is_dirty = getattr(editor, "is_dirty", None)
                if editor is None or not callable(is_dirty) or not is_dirty():
                    continue
                try:
                    rel = Path(path).resolve().relative_to(root_path).as_posix()
                except (OSError, ValueError):
                    continue
                text = editor.text() if hasattr(editor, "text") else ""
                if isinstance(text, str) and text:
                    buffers[rel] = text[:MAX_OVERLAY_FILE_CHARS]
        return buffers

    def _chat_editor_context_block(self) -> str:
        """Compact live-editor block attached to chat prompts (G-05)."""
        editor, context = self._current_editor_context()
        if editor is None or context is None:
            return ""
        try:
            return build_compact_chat_context(context)
        except Exception:
            return ""

    def _current_editor_context(self):
        editor = self._active_editor()
        if editor is None:
            return None, None
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        return editor, collect_editor_context(editor, workspace_root=root)

    def _attach_workspace_context(self, kind: str) -> None:
        if kind in {"active_file", "editor_context"}:
            editor, context = self._current_editor_context()
            if editor is None or context is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            if not context.text.strip():
                self.statusBar().showMessage("Active file is empty", 3000)
                return
            name = Path(context.path).name if context.path else "Untitled"
            if kind == "editor_context":
                body = build_chat_context(context)
                label = f"Editor context: {name}"
            else:
                body = context.text
                label = f"File: {name}"
            self.chat_panel.attach_context(label, body[:24000], source=context.path)
            self.statusBar().showMessage(f"Attached {name} context to chat", 3000)
            return

        if kind == "diagnostics":
            editor, context = self._current_editor_context()
            if editor is None or context is None:
                self.statusBar().showMessage("No active file open in editor", 3000)
                return
            diags = context.diagnostics
            if not diags:
                diagnostics_fn = getattr(self.editor_tabs, "workspace_diagnostics_text", None)
                text = diagnostics_fn() if callable(diagnostics_fn) else ""
            else:
                lines = []
                for item in diags[:40]:
                    line = item.get("range", {}).get("start", {}).get("line")
                    if isinstance(line, int):
                        line += 1
                    lines.append(f"line {line or '?'}: {item.get('message', '')}")
                text = "\n".join(lines)
            if not text.strip():
                self.statusBar().showMessage("No diagnostics available for the active editor", 3000)
                return
            self.chat_panel.attach_context("Diagnostics", text[:16000])
            self.statusBar().showMessage("Attached editor diagnostics to chat", 3000)
            return

        if kind == "selection":
            editor, context = self._current_editor_context()
            if editor is None or context is None or not context.selection.get("text", "").strip():
                self.statusBar().showMessage("Select code in the editor first", 3000)
                return
            name = Path(context.path).name if context.path else "Untitled"
            self.chat_panel.attach_context(
                f"Selection: {name}", str(context.selection.get("text", ""))[:16000]
            )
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
        if action == "multi_file":
            self._start_multi_file_edit()
            return
        if action == "diagnostics":
            diagnostics = self._lsp_diagnostics_text() or ""
            if not diagnostics.strip():
                self.statusBar().showMessage("No diagnostics for the active file", 2500)
                return
            self._select_workspace("agent")
            name = Path(file_path).name if file_path else "Active file"
            self.chat_panel.attach_context(f"Diagnostics — {name}", diagnostics[:20000])
            self.chat_panel.set_prefilled_prompt(
                f"Explain the diagnostics in {name} and suggest a safe, read-only correction plan.",
                auto_send=False,
            )
            self.chat_panel.input.setFocus()
            return
        self._select_workspace("agent")
        editor, context = self._current_editor_context()
        if context is None and file_path:
            label = Path(file_path).name if file_path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
            self.chat_panel.set_prefilled_prompt(self._editor_action_prompt(action, label), auto_send=False)
            self.chat_panel.input.setFocus()
            return
        if context is not None:
            label = Path(context.path).name if context.path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", build_chat_context(context)[:20000])
            if not context.path and code:
                self.chat_panel.attach_context("Selection", code[:16000])
        else:
            label = Path(file_path).name if file_path else "Selection"
            self.chat_panel.attach_context(f"{label} ({action})", code[:16000])
        action_map = {
            "explain": "explain_selection",
            "review": "review_current_file",
            "refactor": "refactor_selection",
            "docs": "add_documentation",
            "fix": "fix_error",
            "tests": "generate_tests",
            "optimize": "optimize_function",
            "apply": "propose_fix",
        }
        canonical = action_map.get(action, action)
        if canonical in CHAT_ACTIONS:
            _, prompt = CHAT_ACTIONS[canonical]
        else:
            prompt = self._editor_action_prompt(action, label)
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=False)
        self.chat_panel.input.setFocus()

    def _start_multi_file_edit(self) -> None:
        editor, context = self._current_editor_context()
        if editor is None or context is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        if self.coordinator.has_active_kilo_task():
            self.statusBar().showMessage("Kilo is busy with another task; wait or cancel it first", 5000)
            return
        instruction, ok = QInputDialog.getText(
            self,
            "Multi-file edit with Kilo",
            "Describe the change to apply across the workspace:",
        )
        if not ok or not instruction.strip():
            return
        prompt = build_workspace_edit_prompt(instruction, context)
        self._select_workspace("agent")
        self.chat_panel.attach_context(
            f"Editor context: {Path(context.path).name if context.path else 'Untitled'}",
            build_chat_context(context)[:20000],
        )
        self.chat_panel.set_prefilled_prompt(prompt, auto_send=True)
        self.statusBar().showMessage("Sent multi-file edit request to Kilo", 3000)

    @staticmethod
    def _editor_action_prompt(action: str, label: str) -> str:
        prompts = {
            "explain": f"Explain how `{label}` works, including key control flow, inputs, and side effects.",
            "review": f"Review `{label}` for bugs, edge cases, security issues, and maintainability improvements.",
            "refactor": f"Propose a clean, safer refactor for `{label}` without changing its public behavior.",
            "docs": f"Generate clear docstrings and inline documentation for `{label}`.",
            "fix": f"Fix the current error in `{label}` using the attached diagnostics.",
            "tests": f"Generate focused unit tests for `{label}`.",
            "optimize": f"Optimize `{label}` without changing behavior.",
            "multi_file": "Apply the requested multi-file edit for the workspace.",
        }
        return prompts.get(action, f"Analyze `{label}`:")

    def _trigger_editor_action(self, action: str) -> None:
        editor = self._active_editor()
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
        started, error = self.ai_assistant_service.generate_commit_message(
            diff_text,
            self._on_commit_message_done,
            self._on_commit_message_failed,
        )
        if not started:
            self.statusBar().showMessage(error or "Commit message unavailable", 4000)
            return
        self.git_panel.ai_msg_btn.setEnabled(False)
        self.statusBar().showMessage("Generating commit message\u2026", 2500)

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
        """Run Ctrl+K through the real Kilo ACP agent and show a hunk review."""
        group = self.sender()
        editor = group.current_editor() if isinstance(group, EditorTabs) else None
        if editor is None:
            editor = self.editor_tabs.current_editor() or (
                self.editor_tabs_b.current_editor() if hasattr(self, "editor_tabs_b") else None
            )
        if editor is None:
            self.statusBar().showMessage("Open a file in the editor first", 3000)
            return
        if self.coordinator.has_active_kilo_task():
            self.statusBar().showMessage("Kilo is busy with another task; wait or cancel it first", 5000)
            return
        self._inline_edit_editor = editor
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        has_selection = bool(str(editor.get_selected_text() or "").strip())
        scope = "selection" if has_selection else "function"
        started, error = self.editor_agent_service.request_inline_edit(
            editor,
            instruction,
            scope=scope,
            workspace_root=root,
        )
        if not started:
            self.statusBar().showMessage(error or "AI edit unavailable", 5000)
            return
        self.statusBar().showMessage("Kilo is drafting a read-only proposal\u2026", 3000)

    def _on_ai_edit_proposal(self, proposal: object) -> None:
        if not isinstance(proposal, InlineEditProposal):
            return
        editor = self._inline_edit_editor or self._active_editor()
        if editor is None:
            self.statusBar().showMessage("The target editor is no longer open", 4000)
            return
        if not proposal.changed:
            self.statusBar().showMessage("Kilo returned the same code; no proposal changes", 4000)
            return
        self._inline_edit_proposal = proposal
        root = self.state.workspace.root
        service = self.change_proposal_service
        if root is None or service is None:
            self.statusBar().showMessage(
                "Proposal review requires an open workspace and proposal service", 5000
            )
            return
        try:
            raw_path = Path(proposal.path)
            relative = (
                raw_path.resolve().relative_to(Path(root).resolve()).as_posix()
                if raw_path.is_absolute()
                else raw_path.as_posix()
            )
            change = service.create_proposal(
                root,
                relative,
                proposal.original,
                proposal.proposed,
                summary=proposal.instruction or f"Proposed change to {relative}",
                instruction=proposal.instruction,
                task_id=proposal.task_id,
            )
        except Exception as exc:
            self.statusBar().showMessage(f"Proposal blocked: {exc}", 6000)
            return
        if change.state.value == "invalidated":
            self.statusBar().showMessage(
                f"Proposal invalidated: {change.invalidation_reason}", 6000
            )
        dialog = DiffReviewDialog(
            self,
            title="Review agent change proposal",
            path=change.file_path,
            original=change.original_content,
            proposed=change.proposed_content,
            tokens=self._tokens,
            target_label=str((proposal.context or {}).get("label", proposal.scope)),
            read_only=True,
            proposal=change,
            proposal_service=service,
            on_before_apply=lambda: self._prepare_proposal_apply(change),
            on_after_file_change=self._after_proposal_file_change,
        )
        dialog.rejected.connect(lambda: self.statusBar().showMessage("Proposal review closed", 3000))
        self._diff_review_dialog = dialog
        dialog.show()
        dialog.raise_()
        self.statusBar().showMessage(
            "Proposal ready for review; approval never writes. Apply is a separate explicit action",
            4000,
        )

    def _prepare_proposal_apply(self, change) -> tuple[bool, str]:
        target = str(Path(change.workspace_root) / change.file_path)
        for group in self._editor_groups():
            editor = group.editor_for_path(target)
            if editor is None or not editor.is_dirty():
                continue
            answer = QMessageBox.question(
                self,
                "Unsaved Editor Buffer",
                (
                    f"{Path(target).name} has unsaved changes. Save them before applying "
                    "the approved proposal?"
                ),
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Save:
                return (
                    False,
                    "unsaved editor buffer must be saved or closed before applying",
                )
            if not group.save_editor(editor):
                return False, "could not save the unsaved editor buffer"
            if editor.is_dirty():
                return False, "unsaved editor buffer is still dirty"
        return True, ""

    def _after_proposal_file_change(self, path: str, action: str) -> None:
        for group in self._editor_groups():
            try:
                group.handle_external_change(path)
            except Exception:
                pass
        try:
            self._on_workspace_files_changed([path])
        except Exception:
            pass
        label = "rolled back" if action == "rollback" else "applied"
        self.statusBar().showMessage(f"Proposal change {label}: {Path(path).name}", 4000)

    def open_change_set_review(self, change_set):
        """Open the controlled multi-file review dialog for a change set."""
        service = self.change_set_service
        if service is None:
            self.statusBar().showMessage("Change set service is unavailable", 5000)
            return None
        dialog = ChangeSetReviewDialog(
            self,
            title="Review change set",
            change_set=change_set,
            change_set_service=service,
            tokens=self._tokens,
            on_before_apply=lambda: self._prepare_change_set_apply(change_set),
            on_after_file_change=self._after_change_set_file_change,
            on_state_changed=lambda change_set_id: self.chat_panel.refresh_change_set_status(
                change_set_id
            ),
        )
        self._change_set_dialog = dialog
        dialog.show()
        dialog.raise_()
        self.statusBar().showMessage(
            "Change set ready for review; approval never writes. Apply is a separate action",
            4000,
        )
        return dialog

    def _prepare_change_set_apply(self, change_set) -> tuple[bool, str]:
        dirty_editors = []
        seen: set[str] = set()
        for item in change_set.included_files:
            target = str(Path(change_set.workspace_root) / item.file_path)
            if target in seen:
                continue
            seen.add(target)
            for group in self._editor_groups():
                editor = group.editor_for_path(target)
                if editor is not None and editor.is_dirty():
                    dirty_editors.append((group, editor, target))
        if not dirty_editors:
            return True, ""
        names = ", ".join(sorted({Path(path).name for _g, _e, path in dirty_editors}))
        answer = QMessageBox.question(
            self,
            "Unsaved Editor Buffers",
            (
                "These files have unsaved editor buffers: "
                f"{names}. Save all of them before applying the change set?"
            ),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Save:
            return (
                False,
                f"unsaved editor buffers must be saved or closed before applying: {names}",
            )
        for group, editor, path in dirty_editors:
            if not group.save_editor(editor):
                return False, f"could not save unsaved editor buffer: {Path(path).name}"
            if editor.is_dirty():
                return False, f"unsaved editor buffer is still dirty: {Path(path).name}"
        return True, ""

    def _after_change_set_file_change(self, path: str, action: str) -> None:
        for group in self._editor_groups():
            try:
                group.handle_external_change(path)
            except Exception:
                pass
        try:
            self._on_workspace_files_changed([path])
        except Exception:
            pass
        label = "rolled back" if action == "rollback" else "applied"
        self.statusBar().showMessage(f"Change set file {label}: {Path(path).name}", 4000)

    def _on_inline_edit_done(self, new_code: str) -> None:
        editor = getattr(self, "_inline_edit_editor", None)
        if editor is None:
            return
        target_path = str(getattr(editor, "path", "") or "")
        if target_path and self.coordinator.is_locked(target_path):
            self.statusBar().showMessage(
                "AI edit blocked: the file is locked by an active agent task", 5000
            )
            return
        if not new_code.strip():
            self.statusBar().showMessage("AI edit: model returned nothing", 4000)
            return
        editor.show_inline_diff(new_code)
        self.statusBar().showMessage("AI edit ready \u2014 Accept or Reject in the editor", 4000)

    def _on_inline_edit_failed(self, err: str) -> None:
        self._inline_edit_proposal = None
        self.statusBar().showMessage(err if str(err).startswith("AI edit") else f"AI edit failed: {err}", 5000)

    def _show_changes_dock(self) -> None:
        """Agent changes run internally; surfaces a lightweight status note."""
        self.statusBar().showMessage("Agent changes recorded - see Git for the working tree", 4000)

    def _refresh_agent_files(self, records: object) -> None:
        if not isinstance(records, list):
            return
        root = self.state.workspace.root
        if root is None:
            return
        preserved: list[str] = []
        for record in records:
            path = str(root / record.file_path)
            if record.change_type == "deleted":
                self._sync_external_delete(path)
                continue
            for group in self._editor_groups():
                open_editor = group.editor_for_path(path)
                if open_editor is not None and open_editor.is_dirty():
                    preserved.append(Path(path).name)
                    break
            self._sync_external_change(path)
        if preserved:
            self.statusBar().showMessage(
                f"Kept unsaved editor buffers for agent-changed files: {', '.join(sorted(set(preserved)))}",
                6000,
            )

    # -- layout helpers ------------------------------------------------
    def set_theme(self, theme: str) -> None:
        """Persist and apply a theme preference (dark, light, cyber, system)."""
        self.state.config_service.config.theme = theme
        self.state.config_service.save()
        labels = {
            "Dark": "dark",
            "Light": "light",
            "Cyber": "cyber",
            "System": "system",
            "Cursor": "cursor",
            "Aurora": "aurora",
            "KALI": "kali",
            "Nord": "nord",
            "Solar": "solar",
        }
        for action in self.theme_group.actions():
            action.setChecked(labels.get(action.text()) == theme)
        self._apply_theme()
        self._pulse_theme_change()
        self._refresh_spatial_map()

    def _pulse_theme_change(self, start: float = 0.84) -> None:
        """Ease the window back to full opacity after a theme or accent switch."""
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        animate_property(
            self,
            self,
            b"windowOpacity",
            start,
            1.0,
            180,
            key="_theme_fade",
        )

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        phase = getattr(self, "_aurora_phase", None)
        if not getattr(self, "_motion_ok", True):
            phase = None
        theme = getattr(self, "_theme_name", "dark")
        ambient_on = bool(getattr(self, "_ambient_enabled", True))
        paint_ambient(
            painter,
            self.rect(),
            theme,
            enabled=ambient_on,
            phase=phase,
            parallax=getattr(self, "_ambient_parallax", (0.0, 0.0)) if phase is not None else (0.0, 0.0),
            intensity=getattr(self, "_ambient_intensity", 1.0),
        )
        active = bool(getattr(self, "_window_active", True))
        if not active:
            painter.setOpacity(0.5)
        paint_header_glow(painter, self.rect(), theme, enabled=ambient_on)
        paint_ambient_rim(painter, self.rect(), theme, enabled=ambient_on)
        if not active:
            painter.setOpacity(1.0)
        painter.end()
        super().paintEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            self._window_active = bool(self.isActiveWindow())
            self.update()

    def _apply_theme(self) -> None:
        raw_theme = self.state.config_service.config.theme
        name = resolve_theme(raw_theme)
        glass = bool(getattr(self.state.config_service.config, "glass_effects", True))
        accent = str(getattr(self.state.config_service.config, "accent_color", "") or "")
        density = str(getattr(self.state.config_service.config, "ui_density", "comfortable") or "comfortable")
        material = material_for(name)
        tokens = dict(with_accent(tokens_for(name), accent))
        tokens["shadow_weight"] = float(material.shadow)
        tokens["specular_weight"] = float(material.specular)
        app = QApplication.instance()
        if app is not None:
            apply_app_font(app)
            app.setStyleSheet(build_qss(name, glass=glass, accent=accent, density=density))
            try:
                app.setPalette(palette_for_tokens(tokens))
            except Exception:
                pass
        self._tokens = tokens
        self._theme_name = name
        self._ambient_enabled = bool(
            getattr(self.state.config_service.config, "ambient_background", True)
        )
        self._motion_ok = motion_allowed(self.state.config_service)
        if not hasattr(self, "_aurora_timer"):
            self._aurora_timer = QTimer(self)
            # ~15 fps: slow ambient drift reads the same at a lower repaint cost.
            self._aurora_timer.setInterval(66)
            self._aurora_timer.timeout.connect(self._tick_aurora)
            self._aurora_started = time.monotonic()
            self._aurora_phase = None
        self._sync_aurora()
        self.update()
        set_active_palette(tokens)
        self._refresh_rail_icons(tokens)
        self._refresh_status_icons()
        self._refresh_window_control_icons()
        toolbar = getattr(self, "editor_toolbar", None)
        if toolbar is not None:
            toolbar.refresh_icons()
        brand = getattr(self, "brand_logo", None)
        if brand is not None and hasattr(brand, "set_tokens"):
            brand.set_tokens(tokens)
            brand.set_animated(self._motion_ok)
        sweep = getattr(self, "chrome_sweep", None)
        if sweep is not None:
            sweep.set_tokens(tokens)
            sweep.set_theme(name)
            sweep.set_animated(self._motion_ok)
        beacon = getattr(self, "status_beacon", None)
        if beacon is not None:
            beacon.set_tokens(tokens)
            beacon.set_theme(name)
            beacon.set_animated(self._motion_ok)
        reveal = getattr(self, "_split_reveal", None)
        if reveal is not None:
            reveal.set_tokens(tokens)
        for group in self._editor_groups():
            group.set_theme(tokens, name)
            group.set_motion_enabled(self._motion_ok)
            group.set_ambient_enabled(self._ambient_enabled)
        self.terminal.apply_theme(tokens)
        self.chat_panel.apply_theme(tokens)
        self.git_panel.apply_theme(tokens)
        self.explorer.apply_theme(tokens)
        if hasattr(self.explorer, "set_motion_enabled"):
            self.explorer.set_motion_enabled(self._motion_ok)
        self.activity_panel.apply_theme(tokens)
        if hasattr(self.preview_panel, "apply_theme"):
            self.preview_panel.apply_theme(tokens)
        if hasattr(self.changes_panel, "apply_theme"):
            self.changes_panel.apply_theme(tokens)
        if hasattr(self.spatial_widget, "apply_theme"):
            self.spatial_widget.apply_theme(tokens)
        for page in (self.settings_workspace, self.local_models_panel, self.history_page):
            apply_tokens = getattr(page, "apply_tokens", None)
            if callable(apply_tokens):
                apply_tokens(tokens, self._motion_ok)

    def _toggle_find(self) -> None:
        editor = self._active_editor()
        if editor is not None:
            editor.toggle_find()

    def _reopen_closed_editor(self) -> None:
        """Reopen the last closed tab in the focused editor group."""
        if self._active_editor_group().reopen_closed_tab() is None:
            self.statusBar().showMessage("No closed editor to reopen", 2000)

    def _close_active_editor(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_tab(group.indexOf(editor))

    def _close_other_editors(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_others(editor)

    def _close_editors_to_the_right(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_to_right(group.indexOf(editor))

    def _close_editors_to_the_left(self) -> None:
        group = self._active_editor_group()
        editor = group.current_editor()
        if editor is not None:
            group.close_to_left(group.indexOf(editor))

    def _close_saved_editors(self) -> None:
        self._active_editor_group().close_saved()

    def _close_all_editors(self) -> None:
        self._active_editor_group().close_all(force=True)

    def rename_symbol_in_workspace(self) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to rename a symbol", 2500)
            return
        widget = getattr(editor, "editor", None)
        if widget is None:
            return
        cursor = widget.textCursor()
        word = cursor.selectedText().strip()
        if not word:
            probe = QTextCursor(cursor)
            probe.select(QTextCursor.SelectionType.WordUnderCursor)
            word = probe.selectedText().strip()
        if not word or not word.isidentifier():
            self.statusBar().showMessage("Place the caret on an identifier to rename", 3000)
            return
        new_name, ok = QInputDialog.getText(
            self, "Rename Symbol in Workspace", f"Rename '{word}' to:", text=word
        )
        if not ok:
            return
        new_name = str(new_name).strip()
        if not new_name or new_name == word:
            return
        if not new_name.isidentifier():
            self.statusBar().showMessage("Rename cancelled: not a valid identifier", 3000)
            return
        roots = [str(root) for root in self.state.workspace.roots]
        if not roots:
            self.statusBar().showMessage("Open a folder to rename across the workspace", 3000)
            return
        occurrences = find_occurrences(roots, word)
        if not occurrences:
            self.statusBar().showMessage(f"No occurrences of '{word}' in the workspace", 3000)
            return
        total_hits = sum(count for _, count in occurrences)
        listing = [f"{path.name} — {count}" for path, count in occurrences[:12]]
        if len(occurrences) > 12:
            listing.append(f"…and {len(occurrences) - 12} more file(s)")
        prompt = (
            f"Rename '{word}' to '{new_name}' in {total_hits} place(s) across "
            f"{len(occurrences)} file(s)?\n\n" + "\n".join(listing)
        )
        answer = QMessageBox.question(
            self,
            "Rename Symbol in Workspace",
            prompt,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        files_changed, hits_changed, changed = apply_rename(roots, word, new_name)
        changed_set = {str(path.resolve()) for path in changed}
        for group in self._editor_groups():
            for index in range(group.count()):
                tab = group.widget(index)
                if not hasattr(tab, "rename_symbol_to"):
                    continue
                path = getattr(tab, "path", "") or ""
                if path and str(Path(path).resolve()) in changed_set:
                    was_dirty = tab.is_dirty() if hasattr(tab, "is_dirty") else False
                    tab.rename_symbol_to(word, new_name)
                    if not was_dirty:
                        tab._dirty = False  # noqa: SLF001
                        tab.editor.document().setModified(False)
                elif word in tab.text():
                    tab.rename_symbol_to(word, new_name)
        self.statusBar().showMessage(
            f"Renamed '{word}' to '{new_name}' in {hits_changed} place(s) across "
            f"{files_changed} file(s)",
            4000,
        )

    def _open_git_file(self, path: str) -> None:
        root = getattr(self.git_panel, "_cwd", "") or ""
        target = Path(path)
        if not target.is_absolute() and root:
            target = Path(root) / target
        self.editor_tabs.open_file(str(target))

    def _reveal_in_explorer(self, path: str) -> None:
        if not path:
            return
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("files")
        self.explorer.reveal_path(path)

    def _reveal_active_in_explorer(self) -> None:
        editor = self._active_editor()
        path = getattr(editor, "path", "") if editor is not None else ""
        if path:
            self._reveal_in_explorer(str(path))

    def _auto_reveal_active_file(self, path: str) -> None:
        """Keep the Explorer selection in sync with the active editor tab."""
        if not getattr(self, "_auto_reveal_explorer", True) or not path:
            return
        self.explorer.reveal_path(path)

    def _on_file_renamed(self, old_path: str, new_path: str) -> None:
        editor = self.editor_tabs.editor_for_path(old_path)
        if editor is not None:
            editor.path = new_path
            index = self.editor_tabs.indexOf(editor)
            self.editor_tabs.setTabText(index, Path(new_path).name)
            self.editor_tabs.setTabToolTip(index, new_path)

    def _record_recent_file(self, path: str) -> None:
        if not path:
            return
        try:
            self.state.config_service.add_recent_file(path)
        except Exception:
            pass
        self._refresh_hero_recents()

    def _refresh_hero_recents(self) -> None:
        """Sync the empty-editor hero's recent-file and recent-session chips."""
        recents = list(getattr(self.state.config_service.config, "recent_files", []) or [])
        sessions = self._recent_session_chips()
        for group in self._editor_groups():
            group.set_recent_files(recents)
            group.set_recent_sessions(sessions)

    def _recent_session_chips(self) -> list[tuple[str, str]]:
        """Return up to four resumable sessions for the hero, newest first."""
        try:
            root = str(self.state.workspace.root or "")
            if not root:
                return []
            rows: list[tuple[str, str, float]] = []
            for record in self.state.storage.list_sessions(root):
                if getattr(record, "archived", False):
                    continue
                if not any(
                    m.get("role") in ("user", "assistant") for m in (record.messages or [])
                ):
                    continue
                title = (record.title or "").strip() or "Untitled session"
                rows.append((record.id, title, float(record.updated_at or 0)))
            rows.sort(key=lambda item: -item[2])
            return [(sid, title) for sid, title, _ in rows[:4]]
        except Exception:
            return []

    def _rebuild_recent_menu(self) -> None:
        menu = getattr(self, "_open_recent_menu", None)
        if menu is None:
            return
        menu.clear()
        recents = [
            path
            for path in getattr(self.state.config_service.config, "recent_workspaces", []) or []
            if path and Path(path).is_dir()
        ]
        recent_files = [
            path
            for path in getattr(self.state.config_service.config, "recent_files", []) or []
            if path and Path(path).is_file()
        ]
        if not recents and not recent_files:
            empty = menu.addAction("No recent workspaces")
            empty.setEnabled(False)
            return
        for path in recents[:10]:
            action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
            action.setToolTip(path)
            action.triggered.connect(lambda _checked=False, p=path: self.open_workspace(p))
        if recent_files:
            if recents:
                menu.addSeparator()
            header = menu.addAction("Recent Files")
            header.setEnabled(False)
            for path in recent_files[:10]:
                action = menu.addAction(f"{Path(path).name}  —  {Path(path).parent}")
                action.setToolTip(path)
                action.triggered.connect(lambda _checked=False, p=path: self.editor_tabs.open_file(p))
        menu.addSeparator()
        clear_action = menu.addAction("Clear Recently Opened")
        clear_action.triggered.connect(self._clear_recent_workspaces)

    def _clear_recent_workspaces(self) -> None:
        cfg = self.state.config_service.config
        cfg.recent_workspaces = []
        cfg.recent_files = []
        cfg.last_workspace = ""
        self.state.config_service.save()
        self._rebuild_recent_menu()
        self._refresh_hero_recents()
        self.statusBar().showMessage("Recent workspaces cleared", 2500)

    def _close_workspace(self) -> None:
        if not self.state.workspace.roots:
            return
        for group in self._editor_groups():
            if not group.close_all(force=True):
                return
        try:
            self.workspace_service.stop_watching()
        except Exception:
            pass
        self.state.workspace.close_all()
        self.state.config_service.config.last_workspace = ""
        self._persist_workspace_roots()
        self.explorer.set_roots([])
        self.explorer_panel.set_root([])
        self.search_panel.set_root([])
        self.setWindowTitle(APP_DISPLAY_NAME)
        if getattr(self, "project_label", None) is not None:
            self.project_label.setText("No project")
            self.project_label.setToolTip("")
        self._set_title_project("")
        self.output_panel.log("Closed workspace", "Output")
        self.statusBar().showMessage("Workspace closed", 3000)
        self._update_index_status()

    def _restore_last_workspace(self) -> None:
        config = self.state.config_service.config
        candidates = [config.last_workspace] + list(getattr(config, "workspace_roots", []) or [])
        existing: list[Path] = []
        seen: set[Path] = set()
        for raw in candidates:
            if not raw:
                continue
            try:
                resolved = Path(raw).expanduser().resolve()
            except Exception:
                continue
            if not resolved.is_dir() or resolved in seen:
                continue
            seen.add(resolved)
            existing.append(resolved)
        if not existing:
            return
        self.open_workspace(str(existing[0]))
        for root in existing[1:]:
            self.open_additional_workspace(str(root))

    def _persist_workspace_roots(self) -> None:
        cfg = self.state.config_service.config
        cfg.workspace_roots = [str(root) for root in self.state.workspace.roots]
        try:
            self.state.config_service.save()
        except Exception:
            pass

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
            root = self.workspace_service.open(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        self._rebuild_recent_menu()
        self.settings_workspace.set_workspace_root(str(root))
        self.explorer.set_roots([str(r) for r in self.state.workspace.roots])
        for group in self._editor_groups():
            group.set_workspace_root(str(root))
        self.explorer_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.search_panel.set_root([str(r) for r in self.state.workspace.roots])
        self.terminal.set_cwd(str(root))
        self.git_panel.set_cwd(str(root))
        self.git_details_panel.set_root(str(root))
        self.tasks_panel.set_root(str(root))
        self.run_debug_panel.set_task_configs([task.label for task in self.tasks_panel.tasks()])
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
        self.setWindowTitle(f"{APP_DISPLAY_NAME} — {root.name}")
        self.project_label.setText(root.name)
        self.project_label.setToolTip(str(root))
        self._set_title_project(root.name)
        self.output_panel.log(f"Opened workspace: {root}", "Output")
        self.statusBar().showMessage(f"Workspace: {root}", 5000)
        self._refresh_sessions_sidebar()
        self._update_branch_label()
        self._reindex_project(quiet=True)
        self._refresh_context()
        self._update_index_status()
        self._maybe_generate_repo_rules(root)
        try:
            self.workspace_service.start_watching(root)
        except Exception:
            pass
        self.workspace_service.restart_lsp(root)
        supervisor = self.workspace_service.lsp_supervisor
        for group in self._editor_groups():
            group.set_lsp_supervisor(supervisor)
        if bool(getattr(self.state.config_service.config.editor, "restore_session", True)):
            try:
                self.editor_tabs.restore_last_session(str(root))
            except Exception:
                pass
        try:
            self.chat_panel.warm_context_indexes(str(root))
        except Exception:
            pass
        self._persist_workspace_roots()

    def _maybe_generate_repo_rules(self, root) -> None:
        """Spawn AGENTS.md / .kilocode rules on a worker when none exist."""
        self.workspace_service.generate_repo_rules(root)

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
        primary = self.state.workspace.root
        try:
            self.workspace_service.open_additional(path)
        except Exception as exc:
            QMessageBox.critical(self, "Workspace Error", str(exc))
            return
        if primary is not None:
            self.state.config_service.config.last_workspace = str(primary)
        root = str(self.state.workspace.root_for_path(path) or path)
        # Register the additional root with panels that support multiple roots.
        roots = [str(r) for r in self.state.workspace.roots]
        self.explorer.set_roots(roots)
        self.explorer_panel.set_root(roots)
        self.search_panel.set_root(roots)
        self.output_panel.log(f"Added workspace root: {root}", "Output")
        self.statusBar().showMessage(f"Added workspace root: {root}", 5000)
        self.notify("Folder added to workspace", Path(root).name, "success", 3000)
        self._persist_workspace_roots()

    def _remove_workspace_folder(self, path: str) -> None:
        """Remove one root from a multi-root workspace and refresh views."""
        try:
            self.state.workspace.close(path)
        except Exception:
            pass
        roots = [str(r) for r in self.state.workspace.roots]
        self.explorer.set_roots(roots)
        self.explorer_panel.set_root(roots)
        self.search_panel.set_root(roots)
        remaining = ", ".join(Path(r).name for r in roots) or "no folders"
        self.output_panel.log(f"Removed workspace root: {path}", "Output")
        self.statusBar().showMessage(f"Workspace folders: {remaining}", 4000)
        self._persist_workspace_roots()

    def _workspace_index(self, root) -> WorkspaceIndex:
        """Cached workspace index stats; the walk runs on a worker thread."""
        return self.indexing_service.workspace_index(root)

    def _compute_workspace_index(self, key: str, root) -> None:
        self.indexing_service._compute_index(key, root)

    def _reindex_project(self, quiet: bool = False) -> None:
        """Scan the open project into local memory (off the GUI thread)."""
        if not self.indexing_service.reindex_project(quiet=quiet) and not quiet:
            self.statusBar().showMessage("Open a project to index memory", 3000)

    def _on_reindex_finished(self, count: int) -> None:
        quiet = self.indexing_service._reindex_quiet
        if count < 0:
            error = getattr(self.indexing_service, "_reindex_error", "")
            if error:
                self.output_panel.log(f"Project memory scan failed: {error}", "Error")
            if not quiet:
                self.statusBar().showMessage("Project memory scan failed", 4000)
            return
        self.output_panel.log(f"Project memory: {count} facts indexed", "Output")
        if not quiet:
            self.statusBar().showMessage(f"Project memory: {count} facts indexed", 4000)
        self._refresh_context()
        self._update_index_status()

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
            text = f"Ln {line}, Col {col}"
            editor = self._active_editor()
            widget = getattr(editor, "editor", None) if editor is not None else None
            cursor = widget.textCursor() if widget is not None else None
            if cursor is not None and cursor.hasSelection():
                selected = len(cursor.selectedText())
                if selected:
                    text += f" ({selected} selected)"
            label.setText(text)
        outline = getattr(self, "outline_view", None)
        if outline is not None:
            outline.highlight_line(line)
        self._cursor_position = (int(line or 1), int(col or 1))
        timer = getattr(self, "_blame_timer", None)
        if timer is not None:
            timer.start()

    def _refresh_blame_status(self) -> None:
        label = getattr(self, "blame_label", None)
        if label is None:
            return
        editor = self._active_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if not path or not Path(path).is_file():
            label.setText("")
            label.setToolTip("")
            label.setVisible(False)
            self._last_blame_info = None
            return
        line = int(getattr(self, "_cursor_position", (1, 1))[0] or 1)
        key = (str(path), line)
        if key in self._blame_cache:
            info = self._blame_cache[key]
        else:
            info = None
            try:
                from aura.integrations.git import GitAdapter

                root = getattr(self.state.workspace, "root", "") or str(Path(path).parent)
                adapter = GitAdapter(str(root))
                if adapter.is_repo():
                    repo = adapter.repo_root()
                    if repo:
                        try:
                            rel = (
                                Path(path)
                                .resolve()
                                .relative_to(Path(repo).resolve())
                                .as_posix()
                            )
                            info = adapter.blame_line(rel, line)
                        except (ValueError, OSError):
                            info = None
            except Exception:
                info = None
            if len(self._blame_cache) > 200:
                self._blame_cache.clear()
            self._blame_cache[key] = info
        self._last_blame_info = info
        if not info:
            label.setText("")
            label.setToolTip("")
            label.setVisible(False)
            return
        from datetime import datetime

        stamp = int(info.get("timestamp") or 0)
        when = ""
        if stamp:
            try:
                when = datetime.fromtimestamp(stamp).strftime("%b %d")
            except (OSError, OverflowError, ValueError):
                when = ""
        author = str(info.get("author") or "")
        summary = str(info.get("summary") or "")
        short_hash = str(info.get("hash") or "")[:8]
        text = f"{author}, {when}" if when else author
        if summary:
            text = f"{text} • {summary}" if text else summary
        label.setText(text[:48])
        label.setToolTip(f"{short_hash}  {author}  {when}\n{summary}".strip())
        label.setVisible(bool(text))

    def _on_blame_clicked(self) -> None:
        info = getattr(self, "_last_blame_info", None)
        if not info:
            self.statusBar().showMessage("No blame information for this line", 2000)
            return
        text = f"{str(info.get('hash') or '')[:10]}  {info.get('author', '')}  {info.get('summary', '')}"
        self.output_panel.log(text, "Git Blame")
        self.statusBar().showMessage(text, 4000)

    def _update_lang_status(self, path: str) -> None:
        label = getattr(self, "lang_label", None)
        if label is None:
            return
        editor = self._active_editor()
        override = editor.language_mode() if editor is not None and hasattr(editor, "language_mode") else ""
        lang_id = override or (language_id_for_path(path) if path else None)
        label.setText(self._LANGUAGE_NAMES.get(lang_id or "", "Plain Text"))
        self._update_editor_meta_status()
        self._refresh_problems()
        timer = getattr(self, "_blame_timer", None)
        if timer is not None:
            timer.start()

    def _mark_active_editor_group(self) -> None:
        """Light the active group's pane rim and quiet the inactive ones."""
        try:
            active = self._active_editor_group()
        except Exception:
            return
        for group in self._editor_groups():
            want = group is active
            if hasattr(group, "set_active_focus"):
                group.set_active_focus(want)
            if bool(group.property("activeGroup")) == want:
                continue
            group.setProperty("activeGroup", want)
            style = group.style()
            if style is not None:
                style.unpolish(group)
                style.polish(group)
            group.update()

    def _sync_editor_context(self) -> None:
        """Mirror the active file's identity into the workspace context bar."""
        toolbar = getattr(self, "editor_toolbar", None)
        self._mark_active_editor_group()
        if toolbar is None:
            return
        try:
            group = self._active_editor_group()
            editor = group.current_editor() if group is not None else None
        except Exception:
            group = None
            editor = None
        path = str(getattr(editor, "path", "") or "") if editor is not None else ""
        if editor is None or not path:
            toolbar.set_context("No file open", "Start a file or open a folder", "")
            return
        name = Path(path).name
        rel = group.relative_path_for(path) if group is not None else name
        parent = Path(rel).parent
        detail = "" if str(parent) in ("", ".") else parent.as_posix()
        if len(detail) > 36:
            detail = "\u2026/" + detail[-32:].lstrip("/")
        override = editor.language_mode() if hasattr(editor, "language_mode") else ""
        lang_id = override or language_id_for_path(path)
        badge = self._LANGUAGE_NAMES.get(lang_id or "", "Plain Text")
        toolbar.set_context(name, detail, badge, path=path)

    def _sync_editor_toolbar_state(self) -> None:
        """Reflect editor config toggles on the context bar's checkable tools."""
        toolbar = getattr(self, "editor_toolbar", None)
        if toolbar is None:
            return
        cfg = self.state.config_service.config.editor
        toolbar.set_button_checked("word_wrap", bool(getattr(cfg, "word_wrap", False)))
        toolbar.set_button_checked("minimap", bool(getattr(cfg, "minimap", True)))

    def _show_language_menu(self) -> None:
        menu = QMenu(self)
        for lang_id, label in sorted(self._LANGUAGE_NAMES.items(), key=lambda item: item[1].lower()):
            action = menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, lid=lang_id: self._apply_language_mode(lid)
            )
        menu.addSeparator()
        plain = menu.addAction("Plain Text")
        plain.triggered.connect(lambda _checked=False: self._apply_language_mode("plaintext"))
        menu.exec(self.mapToGlobal(self.lang_label.rect().bottomLeft()))

    def _apply_language_mode(self, language_id: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change language mode", 2500)
            return
        editor.set_language_mode(language_id)
        display = self._LANGUAGE_NAMES.get(language_id, "Plain Text")
        if getattr(self, "lang_label", None) is not None:
            self.lang_label.setText(display)
        self.statusBar().showMessage(f"Language mode set to {display}", 2500)

    def _update_editor_meta_status(self) -> None:
        """Indentation, encoding and EOL of the active editor (VS Code parity)."""
        indent_label = getattr(self, "indent_label", None)
        eol_label = getattr(self, "eol_label", None)
        encoding_label = getattr(self, "encoding_label", None)
        if indent_label is None or eol_label is None:
            return
        cfg = self.state.config_service.config
        width = int(getattr(cfg.editor, "tab_width", 4) or 4)
        editor = self._active_editor()
        uses_tabs = False
        encoding = "utf-8"
        eol = "\n"
        if editor is not None:
            try:
                width = editor.tab_width()
                uses_tabs = editor.uses_tabs()
                encoding = editor.encoding_name()
                eol = editor.eol()
            except Exception:
                pass
        indent_label.setText(f"{'Tabs' if uses_tabs else 'Spaces'}: {width}")
        indent_label.setToolTip("Indentation of the active editor — click to change")
        eol_label.setText("CRLF" if eol == "\r\n" else "LF")
        eol_label.setToolTip("End of line sequence — click to change")
        if encoding_label is not None:
            encoding_label.setText(self._encoding_display(encoding))
            encoding_label.setToolTip("File encoding — click to change")

    _ENCODING_CHOICES = (
        ("UTF-8", "utf-8"),
        ("UTF-8 with BOM", "utf-8-sig"),
        ("UTF-16 LE", "utf-16"),
        ("ISO-8859-1", "latin-1"),
    )

    def _encoding_display(self, encoding: str) -> str:
        for label, code in self._ENCODING_CHOICES:
            if code == encoding:
                return label
        return "UTF-8"

    def _show_indent_menu(self) -> None:
        editor = self._active_editor()
        menu = QMenu(self)
        for width in (2, 4, 8):
            action = menu.addAction(f"Indent Using Spaces: {width}")
            action.setCheckable(True)
            action.setChecked(editor is not None and not editor.uses_tabs() and editor.tab_width() == width)
            action.triggered.connect(lambda _checked=False, w=width: self._apply_indent(w, False))
        menu.addSeparator()
        for width in (2, 4, 8):
            action = menu.addAction(f"Indent Using Tabs: {width}")
            action.setCheckable(True)
            action.setChecked(editor is not None and editor.uses_tabs() and editor.tab_width() == width)
            action.triggered.connect(lambda _checked=False, w=width: self._apply_indent(w, True))
        menu.addSeparator()
        to_spaces = menu.addAction("Convert Indentation to Spaces")
        to_spaces.setEnabled(editor is not None)
        to_spaces.triggered.connect(lambda: self._convert_indentation(False))
        to_tabs = menu.addAction("Convert Indentation to Tabs")
        to_tabs.setEnabled(editor is not None)
        to_tabs.triggered.connect(lambda: self._convert_indentation(True))
        menu.addSeparator()
        detect_action = menu.addAction("Detect Indentation from Content")
        detect_action.setEnabled(editor is not None)
        detect_action.triggered.connect(self._detect_indentation)
        menu.exec(self.mapToGlobal(self.indent_label.rect().bottomLeft()))

    def _detect_indentation(self) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "detect_indentation"):
            return
        detected = editor.detect_indentation()
        if detected is None:
            self.statusBar().showMessage("Could not detect indentation from content", 2500)
            return
        width, use_tabs = detected
        self.state.config_service.config.editor.tab_width = int(width)
        self.state.config_service.save()
        self._update_editor_meta_status()
        self.statusBar().showMessage(
            f"Detected indentation: {'Tabs' if use_tabs else 'Spaces'}: {width}", 2500
        )

    def _convert_indentation(self, use_tabs: bool) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "convert_indentation"):
            self.statusBar().showMessage("Open a file to convert indentation", 2500)
            return
        changed = editor.convert_indentation(bool(use_tabs))
        target = "Tabs" if use_tabs else "Spaces"
        self.statusBar().showMessage(f"Converted indentation to {target} in {changed} line(s)", 2500)

    def _apply_indent(self, width: int, use_tabs: bool) -> None:
        self.state.config_service.config.editor.tab_width = int(width)
        self.state.config_service.save()
        for group in self._editor_groups():
            for i in range(group.count()):
                editor = group.widget(i)
                if editor is not None and hasattr(editor, "set_tab_width"):
                    editor.set_tab_width(width)
                    editor.set_use_tabs(use_tabs)
        self._update_editor_meta_status()
        self.statusBar().showMessage(
            f"Indentation set to {'Tabs' if use_tabs else 'Spaces'}: {width}", 2500
        )

    def _show_encoding_menu(self) -> None:
        menu = QMenu(self)
        editor = self._active_editor()
        current = editor.encoding_name() if editor is not None else "utf-8"
        for label, code in self._ENCODING_CHOICES:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(code == current)
            action.triggered.connect(lambda _checked=False, c=code: self._apply_encoding(c))
        menu.exec(self.mapToGlobal(self.encoding_label.rect().bottomLeft()))

    def _apply_encoding(self, encoding: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change encoding", 2500)
            return
        editor.set_encoding(encoding)
        self._update_editor_meta_status()
        self.statusBar().showMessage(f"Encoding set to {self._encoding_display(encoding)}", 2500)

    def _show_eol_menu(self) -> None:
        menu = QMenu(self)
        editor = self._active_editor()
        current = editor.eol() if editor is not None else "\n"
        for label, value in (("LF", "\n"), ("CRLF", "\r\n")):
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(value == current)
            action.triggered.connect(lambda _checked=False, v=value: self._apply_eol(v))
        menu.exec(self.mapToGlobal(self.eol_label.rect().bottomLeft()))

    def _apply_eol(self, eol: str) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to change line endings", 2500)
            return
        editor.set_eol(eol)
        self._update_editor_meta_status()
        label = "CRLF" if eol == "\r\n" else "LF"
        self.statusBar().showMessage(f"End of line sequence set to {label}", 2500)

    def _collect_diagnostics_rows(self, limit: int = 200) -> list[dict]:
        rows: list[dict] = []
        seen: set[tuple] = set()

        def _add(row: dict) -> None:
            key = (row.get("path"), row.get("line"), row.get("message"))
            if key not in seen:
                seen.add(key)
                rows.append(row)

        try:
            for row in self.workspace_service.diagnostics(limit=limit):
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
        return rows[:limit]

    def _on_task_problems(self, rows: list) -> None:
        """Merge parsed test/build failures into the Problems panel."""
        self._task_problems = [row for row in (rows or []) if isinstance(row, dict)]
        self._refresh_problems()

    def _refresh_problems(self) -> None:
        """Populate the Problems panel and status-bar counters."""
        panel = getattr(self, "problems_panel", None)
        rows = self._collect_diagnostics_rows() + list(getattr(self, "_task_problems", []))
        errors = sum(1 for row in rows if int(row.get("severity", 1) or 1) == 1)
        warnings = sum(1 for row in rows if int(row.get("severity", 1) or 1) == 2)
        if panel is not None:
            panel.set_problems(rows)
            tabs = getattr(self, "_panel_tabs", None)
            if tabs is not None:
                for index in range(tabs.count()):
                    if tabs.tabText(index).startswith("Problems"):
                        tabs.setTabText(index, f"Problems {len(rows)}" if rows else "Problems")
                        break
        label = getattr(self, "problems_label", None)
        if label is not None:
            label.setText(f"\u2297 {errors}  \u26a0 {warnings}")
            label.setToolTip(
                f"{errors} error{'s' if errors != 1 else ''}, "
                f"{warnings} warning{'s' if warnings != 1 else ''} — click to open Problems"
            )
        self._push_minimap_markers(rows)

    def _push_minimap_markers(self, rows: list[dict]) -> None:
        """Group Problems rows by file and paint them on each editor."""
        grouped: dict[str, list[tuple[int, int]]] = {}
        rich: dict[str, list[dict]] = {}
        for row in rows:
            path = row.get("path")
            if not path:
                continue
            try:
                key = str(Path(str(path)).resolve()).lower()
            except OSError:
                key = str(path).lower()
            grouped.setdefault(key, []).append(
                (int(row.get("line", 1) or 1), int(row.get("severity", 1) or 1))
            )
            rich.setdefault(key, []).append(dict(row))
        for group in self._editor_groups():
            for index in range(group.count()):
                widget = group.widget(index)
                setter = getattr(widget, "set_diagnostic_markers", None)
                rich_setter = getattr(widget, "set_diagnostics", None)
                if setter is None and rich_setter is None:
                    continue
                path = getattr(widget, "path", None)
                if not path:
                    if setter is not None:
                        setter([])
                    if rich_setter is not None:
                        rich_setter([])
                    continue
                try:
                    key = str(Path(str(path)).resolve()).lower()
                except OSError:
                    key = str(path).lower()
                if setter is not None:
                    setter(grouped.get(key, []))
                if rich_setter is not None:
                    rich_setter(rich.get(key, []))

    def _show_problem(self, path: str, line: int) -> None:
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.editor_tabs.open_file(path, line)

    def _find_selection_in_files(self) -> None:
        editor = self._active_editor()
        selected = ""
        if editor is not None and hasattr(editor, "editor"):
            cursor = editor.editor.textCursor()
            if cursor.hasSelection():
                selected = cursor.selectedText().replace("\u2029", "\n")
        self._focus_explorer_tab(TAB_SEARCH)
        if selected:
            self.search_panel.query_edit.setText(selected)

    def _replace_in_files(self) -> None:
        """Open workspace search with the replace row visible (Ctrl+Shift+H)."""
        self._find_selection_in_files()
        panel = getattr(self, "search_panel", None)
        toggle = getattr(panel, "replace_toggle", None)
        if toggle is not None and not toggle.isChecked():
            toggle.setChecked(True)

    def _focus_diagnostics(self) -> None:
        """Expose the latest Problems rows and show the panel."""
        self._refresh_problems()
        self._show_panel_tab("Problems")

    def _navigate_problem(self, step: int) -> None:
        rows = self._collect_diagnostics_rows()
        if not rows:
            self.statusBar().showMessage("No problems found", 2000)
            return
        editor = self._active_editor()
        current_path = getattr(editor, "path", "") if editor is not None else ""
        current_line = 1
        if editor is not None and hasattr(editor, "get_cursor_position"):
            try:
                current_line = int(editor.get_cursor_position().get("line", 1) or 1)
            except Exception:
                current_line = 1
        row = pick_next_problem(rows, current_path, current_line, step)
        if row is not None and row.get("path"):
            self._show_problem(str(row.get("path")), int(row.get("line", 1) or 1))

    def _restore_panel_view(self) -> None:
        """Restore the bottom panel's last selected tab (safe on unknown names)."""
        tabs = getattr(self, "_panel_tabs", None)
        if tabs is None:
            return
        wanted = str(getattr(self.state.config_service.config.sidebar, "panel_view", "") or "")
        if not wanted:
            return
        for index in range(tabs.count()):
            if tabs.tabText(index) == wanted:
                tabs.setCurrentIndex(index)
                return

    def _show_panel_tab(self, title: str) -> None:
        dock = getattr(self, "terminal_dock", None)
        tabs = getattr(self, "_panel_tabs", None)
        if dock is None or tabs is None:
            return
        for index in range(tabs.count()):
            if tabs.tabText(index).startswith(title):
                tabs.setCurrentIndex(index)
                break
        was_visible = dock.isVisible()
        dock.setVisible(True)
        dock.raise_()
        if not was_visible:
            self._animate_panel_reveal()
        self._sync_dock_rail()

    def _toggle_panel(self) -> None:
        """Toggle the bottom panel (VS Code Ctrl+J)."""
        self._toggle_dock_panel()

    def _toggle_terminal_split(self) -> None:
        """Show the terminal and toggle its split layout (VS Code)."""
        self._show_panel_tab("Terminal")
        self.terminal.toggle_split()

    def _new_terminal(self) -> None:
        """Always open a fresh terminal tab and reveal the panel."""
        self._show_panel_tab("Terminal")
        self.terminal.new_terminal()

    def _toggle_terminal(self) -> None:
        """Show the terminal as the active bottom panel tab (VS Code Ctrl+`)."""
        dock = getattr(self, "terminal_dock", None)
        if dock is not None and dock.isVisible() and self._panel_tabs.currentWidget() is self.terminal:
            self._toggle_dock_panel()
            return
        self._show_panel_tab("Terminal")
        self.terminal.new_terminal()

    def _clear_terminal(self) -> None:
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.output.clear()

    def _kill_terminal(self) -> None:
        """Terminate the running process in the active terminal."""
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.kill_process()

    def _toggle_panel_maximize(self) -> None:
        """VS Code 'Maximize Panel Size': hide side docks and grow the panel."""
        dock = getattr(self, "terminal_dock", None)
        if dock is None:
            return
        if not self._panel_maximized:
            self._panel_restore_height = max(dock.height(), 200)
            self._panel_restore_docks = {
                "explorer": self.explorer_dock.isVisible(),
                "agent": self.chat_dock.isVisible(),
            }
            self._panel_maximized = True
            self.explorer_dock.hide()
            self.chat_dock.hide()
            target = max(320, int(self.height() * 0.68))
            self.resizeDocks([dock], [target], Qt.Orientation.Vertical)
            dock.setMinimumHeight(240)
            self._sync_dock_rail()
        else:
            self._panel_maximized = False
            self._restore_docks_after_panel()
            self.resizeDocks([dock], [self._panel_restore_height], Qt.Orientation.Vertical)
            self._sync_dock_rail()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _on_focus_changed(self, _old, new) -> None:
        if new is not None:
            for group in self._editor_groups():
                if new is group or group.isAncestorOf(new):
                    self._mark_active_editor_group()
                    break
        if not getattr(self, "_zen_mode", False) or new is None:
            return
        for group in self._editor_groups():
            if new is group or group.isAncestorOf(new):
                self._set_zen_focus_group(group)
                return

    def _set_zen_focus_group(self, focused_group) -> None:
        if focused_group is None or focused_group is getattr(self, "_zen_focus_group", None):
            return
        self._zen_focus_group = focused_group
        for group in self._editor_groups():
            group.set_zen_focus(
                group is focused_group,
                dim=group is not focused_group,
            )

    def _toggle_zen_mode(self) -> None:
        """VS Code Zen Mode (Ctrl+K Z): hide every chrome surface."""
        surfaces = [
            getattr(self, "titlebar", None),
            self.menuBar(),
            getattr(self, "nav_rail", None),
            self.statusBar(),
            getattr(self, "explorer_dock", None),
            getattr(self, "chat_dock", None),
            getattr(self, "terminal_dock", None),
        ]
        if not self._zen_mode:
            focused_group = self._active_editor_group()
            self._zen_state = {
                f"surface_{i}": bool(widget.isVisible()) for i, widget in enumerate(surfaces) if widget is not None
            }
            for widget in surfaces:
                if widget is not None:
                    widget.hide()
            self._zen_focus_group = None
            self._set_zen_focus_group(focused_group)
            self._zen_mode = True
            self._ambient_intensity = 0.55
            self.update()
            self._pulse_theme_change(0.9)
            self.statusBar().showMessage("Zen Mode — press Ctrl+K Z to exit", 3000)
            return
        for i, widget in enumerate(surfaces):
            if widget is not None and self._zen_state.get(f"surface_{i}", False):
                widget.show()
        self._zen_mode = False
        self._ambient_intensity = 1.0
        self._zen_focus_group = None
        for group in self._editor_groups():
            group.set_zen_focus(False)
        self._sync_dock_rail()
        self.update()
        self._pulse_theme_change(0.9)
        self.statusBar().showMessage("Zen Mode off", 2000)

    def _toggle_reduced_motion(self) -> None:
        """Flip the reduced-motion preference and re-apply the live motion gates."""
        config = self.state.config_service.config
        config.reduce_motion = not bool(getattr(config, "reduce_motion", False))
        self.state.config_service.save()
        self._apply_theme()
        settings = getattr(self, "settings_workspace", None)
        box = getattr(settings, "reduce_motion", None)
        if box is not None and hasattr(box, "setChecked"):
            box.setChecked(bool(config.reduce_motion))
        state = "on \u2014 animations paused" if config.reduce_motion else "off"
        self.statusBar().showMessage(f"Reduced motion {state}", 2500)

    def _toggle_ambient_background(self) -> None:
        """Flip the live aurora canvas on or off without opening Settings."""
        config = self.state.config_service.config
        config.ambient_background = not bool(getattr(config, "ambient_background", True))
        self.state.config_service.save()
        self._apply_theme()
        settings = getattr(self, "settings_workspace", None)
        box = getattr(settings, "ambient_background", None)
        if box is not None and hasattr(box, "setChecked"):
            box.setChecked(bool(config.ambient_background))
        state = "on" if config.ambient_background else "off"
        self.statusBar().showMessage(f"Ambient canvas background {state}", 2500)

    def _go_back(self) -> None:
        if self.editor_tabs.go_back():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No previous editor location", 2000)

    def _go_forward(self) -> None:
        if self.editor_tabs.go_forward():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No next editor location", 2000)

    def _go_to_last_edit_location(self) -> None:
        group = self._active_editor_group()
        if group.go_to_last_edit_location():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)
        else:
            self.statusBar().showMessage("No previous edit location", 2000)

    def _go_to_line(self) -> None:
        if self.editor_tabs.go_to_line():
            self.workspace_stack.setCurrentWidget(self.editor_split_container)

    def _show_quick_fix(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to use Quick Fix", 2500)
            return
        cursor = editor.get_cursor_position()
        actions = editor.code_actions(cursor.get("line", 1), cursor.get("column", 1))
        if not actions:
            self.statusBar().showMessage("No code actions available", 3000)
            return
        labels = []
        items = []
        for action in actions:
            title = str(action.get("title") or "")
            if not title:
                command = action.get("command") or {}
                title = str(command.get("title") or "") if isinstance(command, dict) else ""
            if not title:
                continue
            items.append(action)
            labels.append(title)
        if not items:
            self.statusBar().showMessage("No applicable code actions", 3000)
            return
        choice, ok = QInputDialog.getItem(
            self,
            "Quick Fix",
            "Choose a code action",
            labels,
            0,
            False,
        )
        if not ok or not choice:
            return
        action = items[labels.index(choice)]
        if editor.apply_code_action(action):
            self._refresh_problems()
            self.statusBar().showMessage(f"Applied: {action.get('title', '')}", 3000)
        else:
            self.statusBar().showMessage(
                f"Code action not applicable: {action.get('title', '')}", 3500
            )

    def _find_all_references(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to find references", 2500)
            return
        cursor = editor.get_cursor_position()
        results = editor.references(cursor.get("line", 1), cursor.get("column", 1))
        if not results:
            self.statusBar().showMessage("No references found", 3000)
            return
        labels = []
        items = []
        seen = set()
        for item in results:
            key = (str(item["path"]), int(item["line"]), int(item["column"]))
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
            labels.append(f"{Path(str(item['path'])).name}:{item['line']}:{item['column']}")
        choice, ok = QInputDialog.getItem(
            self,
            "Find All References",
            f"{len(items)} reference{'s' if len(items) != 1 else ''}",
            labels,
            0,
            False,
        )
        if not ok or not choice:
            return
        target = items[labels.index(choice)]
        self.editor_tabs.open_file(
            str(target["path"]),
            line=max(1, int(target.get("line") or 1)),
        )

    def _go_to_definition(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None:
            return
        cursor = editor.get_cursor_position()
        editor.goto_definition(int(cursor.get("line", 1)), int(cursor.get("column", 1)))

    def _go_to_definition_to_side(self) -> None:
        """Resolve the definition under the caret and open it in the split group."""
        group = self._active_editor_group()
        if not group.goto_definition_side():
            self.statusBar().showMessage("Open a file to go to its definition", 2000)

    def _save_active_editor(self) -> None:
        """Save the focused editor in whichever group owns focus (Ctrl+S)."""
        editor = self._active_editor()
        if editor is None:
            return
        self._active_editor_group().save_editor(editor)

    def _save_active_editor_as(self) -> None:
        """Save As for the focused editor in whichever group owns focus."""
        editor = self._active_editor()
        if editor is None:
            return
        self._active_editor_group().save_editor_as(editor)

    def _save_all_editors(self) -> None:
        """Save dirty editors in every split group (VS Code Save All)."""
        for group in self._editor_groups():
            group.save_all()

    def _save_without_formatting(self) -> None:
        """Save the active editor, skipping format-on-save (Ctrl+K S)."""
        editor = self._active_editor()
        if editor is None:
            return
        group = self._active_editor_group()
        if not group.save_editor(editor, format_code=False):
            self.statusBar().showMessage("Could not save the active file", 2000)

    def _peek_definition(self) -> None:
        """Preview the definition under the caret inline (Alt+F12)."""
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "peek_definition"):
            return
        cursor = editor.get_cursor_position()
        if not editor.peek_definition(
            int(cursor.get("line", 1)), int(cursor.get("column", 1))
        ):
            self.statusBar().showMessage("No definition found", 2000)

    def _go_to_implementation(self) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is None or not hasattr(editor, "goto_implementation"):
            return
        cursor = editor.get_cursor_position()
        editor.goto_implementation(int(cursor.get("line", 1)), int(cursor.get("column", 1)))

    def _quick_command_rows(self, query: str):
        """Provider for Quick Open `>` mode: run any command palette entry."""
        palette = getattr(self, "_quick_command_palette", None)
        if palette is None:
            palette = self._build_command_palette()
            self._quick_command_palette = palette
        needle = (query or "").strip()
        scored: list[tuple[int, str, object]] = []
        for _id, label, callback, _icon in palette._commands:  # noqa: SLF001
            if needle:
                score = _fuzzy_score(needle, label)
                if not score:
                    continue
            else:
                score = 1
            scored.append((score, label, callback))
        scored.sort(key=lambda row: (-row[0], row[1].lower()))
        rows = []
        for _score, label, callback in scored[:80]:
            detail = label.split(":", 1)[0].strip() if ":" in label else "command"
            rows.append((label, detail, callback))
        return rows

    def _quick_workspace_symbol_rows(self, query: str):
        """Provider for Quick Open `#` mode: symbols across workspace roots."""
        roots = [str(r) for r in self.state.workspace.roots]
        if not roots:
            root = getattr(self.state.workspace, "root", None)
            if root is not None:
                roots = [str(root)]
        if not roots:
            return []
        key = tuple(roots)
        if getattr(self, "_quick_symbol_key", None) != key:
            from aura.ui.widgets.workspace_symbols import _SymbolScanWorker

            worker = _SymbolScanWorker(roots)
            worker.run()
            self._quick_symbol_cache = list(worker.symbols)
            self._quick_symbol_key = key
        needle = (query or "").lower()
        rows = []
        base = Path(roots[0])
        for name, kind, path, line, _signature in getattr(self, "_quick_symbol_cache", []):
            if needle and needle not in f"{name} {path}".lower():
                continue
            try:
                rel = Path(path).relative_to(base).as_posix()
            except ValueError:
                rel = path
            rows.append(
                (
                    str(name),
                    f"{kind} \u00b7 {rel}:{line}",
                    lambda p=path, ln=line: self._open_file_at_line(p, ln),
                )
            )
        rows.sort(key=lambda row: row[0].lower())
        return rows[:80]

    def _palette_symbol_rows(self, query: str):
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "_breadcrumb_symbols"):
            return []
        try:
            symbols = list(editor._breadcrumb_symbols())
        except Exception:
            return []
        needle = (query or "").lower()
        rows = []
        for name, line, kind in symbols[:80]:
            if needle and needle not in str(name).lower():
                continue
            rows.append(
                (
                    str(name),
                    f"{kind}  ·  line {int(line)}",
                    lambda ln=int(line), p=editor.path, ed=editor: (
                        self._open_file_at_line(p, ln) if p else ed.goto_line(ln)
                    ),
                )
            )
        return rows

    def _go_to_symbol(self) -> None:
        editor = self._active_editor()
        if editor is not None and hasattr(editor, "show_symbol_menu"):
            editor.show_symbol_menu()

    def _show_branch_picker(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            self._select_workspace("git")
            return
        try:
            branches = adapter.branches()
            current = adapter.current_branch()
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        menu = QMenu(self)
        for branch in branches:
            action = menu.addAction(branch)
            action.setCheckable(True)
            action.setChecked(branch == current)
            action.triggered.connect(lambda _checked=False, name=branch: self._switch_branch_from_status(name))
        menu.addSeparator()
        menu.addAction("Create New Branch…", self._prompt_new_branch)
        menu.addAction("Rename Current Branch…", self._prompt_rename_branch)
        menu.addAction("Delete Branch…", self._prompt_delete_branch)
        menu.addAction("Show Git Panel", lambda: self._select_workspace("git"))
        menu.exec(self.mapToGlobal(self.branch_label.rect().bottomLeft()))

    def _prompt_new_branch(self) -> None:
        name, ok = QInputDialog.getText(self, "Create Branch", "New branch name:")
        if ok:
            self._create_branch_from_status(name.strip())

    def _prompt_delete_branch(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            current = adapter.current_branch()
            branches = [b for b in adapter.branches() if b != current]
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        if not branches:
            self.statusBar().showMessage("No other local branches to delete", 2500)
            return
        name, ok = QInputDialog.getItem(self, "Delete Branch", "Branch:", branches, 0, False)
        if ok:
            self._delete_branch_from_status(name)

    def _delete_branch_from_status(self, branch: str) -> None:
        if not branch:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.delete_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Delete branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Deleted branch {branch}", 2500)

    def _prompt_rename_branch(self) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            current = adapter.current_branch()
        except Exception as exc:
            self.statusBar().showMessage(f"Git error: {exc}", 3000)
            return
        name, ok = QInputDialog.getText(self, "Rename Branch", "New branch name:", text=current)
        if ok:
            self._rename_branch_from_status(name.strip())

    def _rename_branch_from_status(self, new_name: str) -> None:
        if not new_name:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            if new_name == adapter.current_branch():
                return
            adapter.rename_current_branch(new_name)
        except Exception as exc:
            self.statusBar().showMessage(f"Rename branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Renamed branch to {new_name}", 2500)

    def _create_branch_from_status(self, branch: str) -> None:
        if not branch:
            return
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.create_branch(branch)
            adapter.switch_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Create branch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Created and switched to branch {branch}", 2500)

    def _switch_branch_from_status(self, branch: str) -> None:
        adapter = getattr(self.git_panel, "_adapter", None)
        if adapter is None or not adapter.is_repo():
            return
        try:
            adapter.switch_branch(branch)
        except Exception as exc:
            self.statusBar().showMessage(f"Branch switch failed: {exc}", 3000)
            return
        self._update_branch_label()
        self.git_panel.refresh()
        self.statusBar().showMessage(f"Switched to branch {branch}", 2500)

    def _copy_active_path(self, relative: bool = False) -> None:
        editor = self._active_editor()
        path = getattr(editor, "path", "") if editor is not None else ""
        if not path:
            self.statusBar().showMessage("No active file to copy path for", 2000)
            return
        text = self.editor_tabs.relative_path_for(path) if relative else str(path)
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage(f"Copied {text}", 2500)

    def _go_to_bracket(self) -> None:
        editor = self._active_editor()
        if editor is None or not hasattr(editor, "goto_bracket"):
            return
        if not editor.goto_bracket():
            self.statusBar().showMessage("No matching bracket found", 2000)

    def _go_to_workspace_symbol(self) -> None:
        roots = [str(r) for r in self.state.workspace.roots]
        if not roots:
            root = getattr(self.state.workspace, "root", None)
            if root is not None:
                roots = [str(root)]
        if not roots:
            self.statusBar().showMessage("Open a folder to search workspace symbols", 2500)
            return
        dialog = WorkspaceSymbolDialog(roots, self)
        dialog.symbol_selected.connect(self._open_file_at_line)
        dialog.exec()

    def _active_editor(self):
        focus = QApplication.focusWidget()
        if focus is not None:
            for group in self._editor_groups():
                if focus is group or group.isAncestorOf(focus):
                    editor = group.current_editor()
                    if editor is not None:
                        return editor
        for group in self._editor_groups():
            editor = group.current_editor()
            if editor is not None:
                return editor
        return None

    def _remember_editor_path(self, path: str) -> None:
        """Keep a short most-recently-used order for the Ctrl+Tab switcher."""
        if not path:
            return
        mru = getattr(self, "_editor_mru", None)
        if mru is None:
            self._editor_mru = mru = []
        try:
            mru.remove(path)
        except ValueError:
            pass
        mru.insert(0, path)
        del mru[40:]

    def _editor_switch_entries(self) -> tuple[list[dict], int]:
        """Open editors across visible groups, sorted by recent use."""
        mru = getattr(self, "_editor_mru", []) or []
        entries: list[dict] = []
        active_key: tuple[int, int] | None = None
        order = 0
        for group_index, group in enumerate(self._editor_groups()):
            if not group.isVisible():
                continue
            current = group.currentIndex()
            for tab_index in range(group.count()):
                editor = group.widget(tab_index)
                path = str(getattr(editor, "path", "") or "")
                label = group.tabText(tab_index).strip() or (Path(path).name if path else "Untitled")
                parent_name = Path(path).parent.name if path else ""
                if path and path in mru:
                    rank = mru.index(path)
                else:
                    rank = 1000 + order
                entries.append(
                    {
                        "group_index": group_index,
                        "tab_index": tab_index,
                        "path": path,
                        "label": label,
                        "detail": parent_name or "Untitled",
                        "group": f"Group {group_index + 1}" if group_index else "",
                        "rank": rank,
                        "order": order,
                    }
                )
                if tab_index == current:
                    active_key = (group_index, tab_index)
                order += 1
        entries.sort(key=lambda entry: (entry["rank"], entry["order"]))
        active_index = 0
        for index, entry in enumerate(entries):
            if (entry["group_index"], entry["tab_index"]) == active_key:
                if len(entries) > 1:
                    active_index = (index + 1) % len(entries)
                break
        return entries, active_index

    def _show_editor_switcher(self, backward: bool = False) -> None:
        """VS Code-style Ctrl+Tab switcher over the visible editor groups."""
        entries, active_index = self._editor_switch_entries()
        if len(entries) < 2:
            self.statusBar().showMessage("No other open editors", 2000)
            return
        if backward:
            active_index = (active_index - 2) % len(entries)
        existing = getattr(self, "_editor_switcher", None)
        if existing is not None:
            try:
                existing.close()
            except Exception:
                pass
        switcher = EditorSwitcher(entries, active_index, self)
        switcher.chosen.connect(self._activate_switcher_entry)
        switcher.finished.connect(lambda _result: setattr(self, "_editor_switcher", None))
        self._editor_switcher = switcher
        switcher.show()

    def _activate_switcher_entry(self, entry: dict) -> None:
        groups = self._editor_groups()
        group_index = int(entry.get("group_index", 0))
        tab_index = int(entry.get("tab_index", 0))
        if not (0 <= group_index < len(groups)):
            return
        group = groups[group_index]
        if not (0 <= tab_index < group.count()):
            return
        group.setCurrentIndex(tab_index)
        group.setFocus()
        self._remember_editor_path(str(entry.get("path") or ""))

    def _run_editor_op(self, name: str, *args) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to use editor actions", 2000)
            return
        method = getattr(editor, name, None)
        if callable(method):
            method(*args)

    def _run_active_file_in_terminal(self) -> None:
        """VS Code Run menu: execute the active file in the integrated terminal."""
        editor = self._active_editor()
        path = editor.path if editor is not None else ""
        if not path:
            self.statusBar().showMessage("Open a file to run", 3000)
            return
        suffix = Path(path).suffix.lower()
        if suffix in {".py", ".pyw"}:
            command = f'python "{path}"'
        elif suffix in {".js", ".mjs", ".cjs"}:
            command = f'node "{path}"'
        elif suffix in {".ts"}:
            command = f'npx tsx "{path}"'
        elif suffix in {".sh", ".bash"}:
            command = f'bash "{path}"'
        elif suffix in {".ps1"}:
            command = f'powershell -File "{path}"'
        else:
            self.statusBar().showMessage(f"No run configuration for {suffix or 'this file'}", 3000)
            return
        self._show_panel_tab("Terminal")
        active = getattr(self.terminal, "_active", None)
        if active is not None:
            active.input.setText(command)
            active._run_command()
            self.statusBar().showMessage(f"Running {Path(path).name}", 3000)

    def _run_selected_text_in_terminal(self) -> None:
        """VS Code terminal command: send the editor selection to the terminal."""
        editor = self._active_editor()
        text = ""
        if editor is not None:
            widget = getattr(editor, "editor", None)
            cursor = widget.textCursor() if widget is not None else None
            if cursor is not None and cursor.hasSelection():
                text = cursor.selectedText().replace("\u2029", "\n")
        if not text.strip():
            self.statusBar().showMessage("Select text to run in the terminal", 2500)
            return
        self._show_panel_tab("Terminal")
        if not self.terminal.run_in_active(text):
            self.statusBar().showMessage("No active terminal", 2500)
            return
        first = text.strip().splitlines()[0].strip()
        self.statusBar().showMessage(f"Running {first[:48]}", 3000)

    def _debug_target(self):
        if self.node_debug_session.is_running():
            return self.node_debug_session
        return self.debug_session

    def _set_debug_variables(self, variables: dict | None, line: int | None = None) -> None:
        for group in self._editor_groups():
            for index in range(group.count()):
                editor = group.widget(index)
                setter = getattr(editor, "set_debug_variables", None)
                if callable(setter):
                    setter(variables or {}, line)

    def _debug_continue(self) -> None:
        self._debug_target().continue_()
        self._set_debug_variables({})

    def _debug_step_over(self) -> None:
        self._debug_target().step_over()
        self._set_debug_variables({})

    def _debug_step_into(self) -> None:
        self._debug_target().step_into()
        self._set_debug_variables({})

    def _debug_step_out(self) -> None:
        self._debug_target().step_out()
        self._set_debug_variables({})

    def _start_debugging(self, config: str = "") -> None:
        if isinstance(config, str) and config.startswith("Task: "):
            label = config.removeprefix("Task: ")
            for task in self.tasks_panel.tasks():
                if task.label == label:
                    self._show_panel_tab("Tasks")
                    self.tasks_panel.run_task(task)
                    return
        session = self._debug_target()
        if session.is_running():
            session.continue_()
            return
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a file to run", 3000)
            return
        suffix = Path(editor.path).suffix.lower()
        if suffix in {".py", ".pyw"} and "Node" not in str(config or ""):
            self._start_python_debug(editor.path)
            return
        if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
            self._start_node_debug(editor.path)
            return
        self._run_active_file_in_terminal()
        self.run_debug_panel.set_running(True, f"Running {Path(editor.path).name} in terminal")
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")

    def _launch_debug_session(self, session, path: str) -> None:
        self._last_debug_path = path
        breakpoints = self.run_debug_panel.breakpoints_payload()
        roots = [str(root) for root in self.state.workspace.roots] or [str(Path(path).parent)]
        session.start(path, breakpoints, roots)
        if hasattr(session, "set_pause_on_exceptions"):
            session.set_pause_on_exceptions(self.run_debug_panel.pause_on_exceptions())
        self.run_debug_panel.set_running(True, f"Debugging {Path(path).name}…")
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")
        self.statusBar().showMessage(f"Debugging {Path(path).name}", 3000)

    def _start_python_debug(self, path: str) -> None:
        self._launch_debug_session(self.debug_session, path)

    def _start_node_debug(self, path: str) -> None:
        self._launch_debug_session(self.node_debug_session, path)

    def _restart_debugging(self) -> None:
        path = str(getattr(self, "_last_debug_path", "") or "")
        for session in (self.debug_session, self.node_debug_session):
            if session.is_running():
                session.stop()
        self._set_debug_variables({})
        self.run_debug_panel.set_paused(None)
        self.run_debug_panel.set_running(False)
        if path and Path(path).is_file():
            suffix = Path(path).suffix.lower()
            if suffix in {".py", ".pyw"}:
                self._start_python_debug(path)
                return
            if suffix in {".js", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}:
                self._start_node_debug(path)
                return
        self._start_debugging()

    def _on_debug_frame_activated(self, path: str, line: int) -> None:
        if path and Path(path).is_file():
            self.editor_tabs.open_file(path, line=max(1, int(line or 1)))

    def _on_pause_on_exceptions_changed(self, enabled: bool) -> None:
        if self.node_debug_session.is_running():
            self.node_debug_session.set_pause_on_exceptions(bool(enabled))
        state = "on" if enabled else "off"
        self.statusBar().showMessage(f"Pause on uncaught exceptions: {state}", 2500)

    def _stop_debugging(self) -> None:
        session = self._debug_target()
        if session.is_running():
            session.stop()
            self.run_debug_panel.set_running(False)
            self._set_debug_variables({})
            self.statusBar().showMessage("Debugging stopped", 2000)
            return
        if not self.run_debug_panel.is_running() and self.terminal._active is None:
            return
        self.terminal.kill_process()
        self.run_debug_panel.set_running(False)
        self.statusBar().showMessage("Debugging stopped", 2000)

    def _on_debug_stopped(self, payload: dict) -> None:
        self.run_debug_panel.set_paused(payload)
        frames = payload.get("frames") or []
        paused_line = 0
        if frames:
            top = frames[0]
            file_path = str(top.get("file") or "")
            try:
                line = max(1, int(top.get("line") or 1))
            except (TypeError, ValueError):
                line = 1
            paused_line = line
            if file_path and Path(file_path).is_file():
                self.editor_tabs.open_file(file_path, line=line)
        self._set_debug_variables(payload.get("variables") or {}, paused_line)
        reason = str(payload.get("reason") or "paused").title()
        top = frames[0] if frames else {}
        name = Path(str(top.get("file") or "")).name
        self.debug_console.log(f"Paused on {reason} at {name}:{top.get('line', '')}")
        self.statusBar().showMessage(f"Paused on {reason} at {name}:{top.get('line', '')}", 3000)
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")
        session = self._debug_target()
        for expression in self.run_debug_panel.watch_expressions():
            session.evaluate(expression)

    def _on_debug_watch_added(self, expression: str) -> None:
        session = self._debug_target()
        if session.is_running():
            session.evaluate(expression)

    def _on_breakpoint_condition_changed(self, path: str, line: int, condition: str) -> None:
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _on_breakpoint_enabled_changed(self, path: str, line: int, enabled: bool) -> None:
        try:
            target = str(Path(path).resolve())
        except OSError:
            target = str(path)
        active = self.run_debug_panel.enabled_lines_for(path)
        for group in self._editor_groups():
            for index in range(group.count()):
                editor = group.widget(index)
                editor_path = getattr(editor, "path", None)
                if not editor_path:
                    continue
                try:
                    if str(Path(editor_path).resolve()) != target:
                        continue
                except OSError:
                    continue
                setter = getattr(editor, "set_breakpoints", None)
                if callable(setter):
                    setter(active)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _on_debug_console_evaluate(self, expression: str) -> None:
        session = self._debug_target()
        if not session.is_running():
            self.debug_console.log("Start a debug session and pause to evaluate expressions.")
            return
        if session.is_paused():
            session.evaluate(expression)
        else:
            session.write_stdin(expression)

    def _on_debug_evaluated(self, payload: dict) -> None:
        value = str(payload.get("value", ""))
        self.output_panel.log(f"eval → {value}", "Debug Console")
        self.debug_console.log(value if payload.get("ok", True) else f"Error: {value}")
        expression = payload.get("expression")
        if expression:
            self.run_debug_panel.set_watch_result(
                str(expression), value, bool(payload.get("ok", True))
            )

    def _on_debug_output(self, text: str) -> None:
        for line in str(text).splitlines() or [str(text)]:
            self.output_panel.log(line, "Debug Console")
            self.debug_console.log(line)

    def _on_debug_finished(self, code: int) -> None:
        self.run_debug_panel.set_running(False)
        self.run_debug_panel.set_paused(None)
        self._set_debug_variables({})
        message = "Debug session ended" if not code else f"Debug session exited with code {code}"
        self.statusBar().showMessage(message, 3000)
        self.output_panel.log(message, "Debug Console")
        self.debug_console.log(message)

    def _toggle_breakpoint(self) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to toggle a breakpoint", 2000)
            return
        line = editor.editor.textCursor().blockNumber() + 1
        enabled = editor.toggle_breakpoint(line)
        if not editor.path:
            return
        state = "on" if enabled else "off"
        self.statusBar().showMessage(f"Breakpoint {state} at line {line}", 2000)
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("debug")

    def _on_breakpoint_toggled(self, path: str, line: int, enabled: bool) -> None:
        if not path:
            return
        self.run_debug_panel.set_breakpoint(path, line, enabled)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _remove_breakpoint(self, path: str, line: int) -> None:
        for tabs in (
            self.editor_tabs,
            getattr(self, "editor_tabs_b", None),
            getattr(self, "editor_tabs_c", None),
            getattr(self, "editor_tabs_d", None),
        ):
            if tabs is None:
                continue
            for i in range(tabs.count()):
                editor = tabs.widget(i)
                if editor is not None and getattr(editor, "path", "") and str(editor.path) == str(path):
                    lines = set(editor.breakpoint_lines())
                    lines.discard(int(line))
                    editor.set_breakpoints(lines)
        session = self._debug_target()
        if session.is_running():
            session.set_breakpoints(self.run_debug_panel.breakpoints_payload())

    def _sync_editor_breakpoints(self, path: str) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            return
        editor.set_breakpoints(self.run_debug_panel.lines_for(str(editor.path)))

    def _keybinding_actions(self) -> dict[str, tuple[str, QAction]]:
        """Flatten menu commands into stable id -> (label, QAction) entries."""
        result: dict[str, tuple[str, QAction]] = {}

        def walk(menu) -> None:
            for action in menu.actions():
                if action.isSeparator():
                    continue
                submenu = action.menu()
                if submenu is not None:
                    walk(submenu)
                    continue
                text = action.text().replace("&", "").replace("...", "").strip()
                if not text:
                    continue
                slug = "_".join(
                    "".join(ch.lower() if ch.isalnum() else " " for ch in text).split()
                )
                if not slug:
                    continue
                key = slug
                suffix = 2
                while key in result:
                    key = f"{slug}_{suffix}"
                    suffix += 1
                result[key] = (text, action)

        for top in self.menuBar().actions():
            menu = top.menu()
            if menu is not None:
                walk(menu)
        return result

    def _apply_saved_keybindings(self) -> None:
        actions = self._keybinding_actions()
        saved = getattr(self.state.config_service.config, "keybindings", {}) or {}
        for command_id, sequence in saved.items():
            entry = actions.get(command_id)
            if entry is not None and sequence:
                entry[1].setShortcut(QKeySequence(sequence))

    def show_keybindings_dialog(self) -> None:
        actions = self._keybinding_actions()
        entries = [
            (cid, label, action.shortcut().toString(QKeySequence.SequenceFormat.PortableText))
            for cid, (label, action) in actions.items()
        ]
        dialog = KeybindingsDialog(entries, self)
        dialog.shortcut_changed.connect(self._set_keybinding)
        dialog.exec()

    def _set_keybinding(self, command_id: str, sequence: str) -> None:
        actions = self._keybinding_actions()
        entry = actions.get(command_id)
        if entry is None:
            return
        sequence = (sequence or "").strip()
        if sequence:
            for other_id, (_label, action) in actions.items():
                if other_id == command_id:
                    continue
                if action.shortcut().toString(QKeySequence.SequenceFormat.PortableText) == sequence:
                    action.setShortcut(QKeySequence())
                    self.state.config_service.config.keybindings.pop(other_id, None)
        entry[1].setShortcut(QKeySequence(sequence) if sequence else QKeySequence())
        keybindings = self.state.config_service.config.keybindings
        if sequence:
            keybindings[command_id] = sequence
        else:
            keybindings.pop(command_id, None)
        self.state.config_service.save()
        state = f"Shortcut set: {entry[0]} → {sequence}" if sequence else f"Shortcut cleared: {entry[0]}"
        self.statusBar().showMessage(state, 3000)

    def _refresh_extensions(self) -> None:
        self.extensions_view.refresh_from_manager(self._workspace_mcp_manager())

    def _workspace_mcp_manager(self):
        from aura.integrations.mcp_client import mcp_manager_for_workspace

        return mcp_manager_for_workspace(
            self.state.workspace.root, getattr(self.state, "mcp_manager", None)
        )

    def _on_extension_install(self, extension_id: str) -> None:
        """Install a curated marketplace MCP server into the manager config."""
        from aura.core.extension_catalog import build_server_config, catalog_entry

        entry = catalog_entry(extension_id)
        if entry is None:
            return
        manager = self._workspace_mcp_manager()
        if manager is None:
            self.statusBar().showMessage("MCP manager is unavailable", 3000)
            return
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        if entry.needs_workspace and not root:
            self.statusBar().showMessage(f"{entry.name} needs an open folder", 3500)
            return
        try:
            manager.add_server(build_server_config(entry, root))
        except Exception as exc:
            self.statusBar().showMessage(f"Could not install {entry.name}: {exc}", 4000)
            return
        self._refresh_extensions()
        self.notify("Extension installed", f"{entry.name} MCP server added", "success", 3000)

    def _on_extension_toggled(self, name: str, enabled: bool) -> None:
        manager = self._workspace_mcp_manager()
        if manager is None:
            return
        try:
            manager.set_enabled(name, enabled)
        except Exception as exc:
            self.statusBar().showMessage(f"Could not update extension: {exc}", 4000)
            return
        self._refresh_extensions()
        state = "enabled" if enabled else "disabled"
        self.notify("Extension updated", f"{name} {state}", "success", 2500)

    def _set_auto_save(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.state.config_service.config.editor.auto_save = enabled
        self.state.config_service.save()
        action = getattr(self, "_auto_save_action", None)
        if action is not None and action.isChecked() != enabled:
            action.setChecked(enabled)
        self.statusBar().showMessage(f"Auto save: {'on' if enabled else 'off'}", 2500)
        if enabled:
            self._queue_auto_save()

    def _toggle_auto_save(self) -> None:
        cfg = self.state.config_service.config
        self._set_auto_save(not bool(getattr(cfg.editor, "auto_save", False)))

    def _toggle_format_on_save(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.format_on_save = not bool(getattr(cfg.editor, "format_on_save", False))
        self._apply_format_on_save(cfg.editor.format_on_save)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Format on save: {'on' if cfg.editor.format_on_save else 'off'}", 2000
        )

    def _queue_auto_save(self) -> None:
        if not getattr(self.state.config_service.config.editor, "auto_save", False):
            return
        if getattr(self, "_auto_saving", False):
            return
        timer = getattr(self, "_auto_save_timer", None)
        if timer is not None:
            timer.start()

    def _auto_save_now(self) -> None:
        if not getattr(self.state.config_service.config.editor, "auto_save", False):
            return
        if getattr(self, "_auto_saving", False):
            return
        self._auto_saving = True
        try:
            for group in self._editor_groups():
                for i in range(group.count()):
                    editor = group.widget(i)
                    if editor is None or not hasattr(editor, "is_dirty"):
                        continue
                    if editor.is_dirty() and getattr(editor, "path", ""):
                        group.save_editor(editor)
        finally:
            self._auto_saving = False

    def _toggle_word_wrap(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.word_wrap = not bool(cfg.editor.word_wrap)
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self._sync_editor_toolbar_state()
        self.statusBar().showMessage(
            f"Word wrap: {'on' if cfg.editor.word_wrap else 'off'}", 2500
        )

    def _apply_sticky_scroll(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_sticky_scroll"):
                group.set_sticky_scroll(enabled)

    def _apply_format_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_format_on_save"):
                group.set_format_on_save(enabled)

    def _apply_trim_whitespace_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_trim_whitespace_on_save"):
                group.set_trim_whitespace_on_save(enabled)

    def _apply_insert_final_newline_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_insert_final_newline_on_save"):
                group.set_insert_final_newline_on_save(enabled)

    def _apply_render_whitespace(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_render_whitespace"):
                group.set_render_whitespace(enabled)

    def _apply_rulers(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_rulers"):
                group.set_rulers(enabled)

    def _apply_indent_guides(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_indent_guides"):
                group.set_indent_guides(enabled)

    def _apply_auto_closing_brackets(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_auto_closing_brackets"):
                group.set_auto_closing_brackets(enabled)

    def _apply_bracket_colorization(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_bracket_colorization"):
                group.set_bracket_colorization(enabled)

    def _apply_line_numbers(self, visible: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_line_numbers_visible"):
                group.set_line_numbers_visible(visible)
        action = getattr(self, "_line_numbers_action", None)
        if action is not None:
            action.setChecked(bool(visible))

    def _apply_minimap(self, visible: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_minimap_visible"):
                group.set_minimap_visible(visible)

    def _apply_diff_overview_rail(self, visible: bool) -> None:
        from aura.ui.widgets.diff_view import DiffView, set_overview_rail_default

        set_overview_rail_default(visible)
        for view in self.findChildren(DiffView):
            view.set_overview_rail_visible(visible)

    def _toggle_bracket_colorization(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.bracket_colorization = not bool(
            getattr(cfg.editor, "bracket_colorization", True)
        )
        self._apply_bracket_colorization(cfg.editor.bracket_colorization)
        self.state.config_service.save()
        action = getattr(self, "_bracket_colors_action", None)
        if action is not None:
            action.setChecked(bool(cfg.editor.bracket_colorization))
        self.statusBar().showMessage(
            f"Bracket colorization: {'on' if cfg.editor.bracket_colorization else 'off'}",
            2500,
        )

    def _toggle_indent_guides(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.indent_guides = not bool(getattr(cfg.editor, "indent_guides", True))
        self._apply_indent_guides(cfg.editor.indent_guides)
        self.state.config_service.save()
        action = getattr(self, "_indent_guides_action", None)
        if action is not None:
            action.setChecked(bool(cfg.editor.indent_guides))
        self.statusBar().showMessage(
            f"Indent guides: {'on' if cfg.editor.indent_guides else 'off'}", 2500
        )

    def _toggle_rulers(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.rulers = not bool(getattr(cfg.editor, "rulers", False))
        self._apply_rulers(cfg.editor.rulers)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Column rulers: {'on' if cfg.editor.rulers else 'off'}", 2500
        )

    def _toggle_render_whitespace(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.render_whitespace = not bool(
            getattr(cfg.editor, "render_whitespace", False)
        )
        self._apply_render_whitespace(cfg.editor.render_whitespace)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Render whitespace: {'on' if cfg.editor.render_whitespace else 'off'}", 2500
        )

    def _toggle_sticky_scroll(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.sticky_scroll = not bool(getattr(cfg.editor, "sticky_scroll", True))
        self._apply_sticky_scroll(cfg.editor.sticky_scroll)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Sticky scroll: {'on' if cfg.editor.sticky_scroll else 'off'}", 2500
        )

    def _zoom_editor(self, delta: int) -> None:
        cfg = self.state.config_service.config
        size = max(8, min(32, int(cfg.editor.font_size) + int(delta)))
        if size == cfg.editor.font_size:
            return
        cfg.editor.font_size = size
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self.statusBar().showMessage(f"Editor zoom: {size} pt", 2500)

    def _reset_zoom(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.font_size = 11
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self.statusBar().showMessage("Editor zoom reset", 2500)

    def _open_markdown_preview(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a Markdown file to preview", 2500)
            return
        if Path(editor.path).suffix.lower() not in {".md", ".markdown", ".mdx"}:
            self.statusBar().showMessage("Markdown preview is only available for Markdown files", 2500)
            return
        self.editor_tabs.open_markdown_preview(editor.path, editor.text())

    def _open_markdown_preview_to_side(self) -> None:
        """Open the Markdown preview in the side editor group (VS Code Ctrl+K V)."""
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a Markdown file to preview", 2500)
            return
        if Path(editor.path).suffix.lower() not in {".md", ".markdown", ".mdx"}:
            self.statusBar().showMessage("Markdown preview is only available for Markdown files", 2500)
            return
        self._open_in_split_group(editor.path)
        group_b = self.editor_tabs_b
        group_b.open_markdown_preview(editor.path, editor.text())
        group_b.setFocus()

    def _toggle_line_numbers(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.line_numbers = not bool(getattr(cfg.editor, "line_numbers", True))
        self._apply_line_numbers(cfg.editor.line_numbers)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Line numbers: {'shown' if cfg.editor.line_numbers else 'hidden'}", 2000
        )

    def _toggle_minimap(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.minimap = not bool(getattr(cfg.editor, "minimap", True))
        self._apply_minimap(cfg.editor.minimap)
        self.state.config_service.save()
        self._sync_editor_toolbar_state()
        self.statusBar().showMessage(
            f"Minimap: {'on' if cfg.editor.minimap else 'off'}", 2000
        )

    def _toggle_diff_overview_rail(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.diff_overview_rail = not bool(
            getattr(cfg.editor, "diff_overview_rail", True)
        )
        self._apply_diff_overview_rail(cfg.editor.diff_overview_rail)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Diff change rail: {'on' if cfg.editor.diff_overview_rail else 'off'}", 2000
        )

    def _populate_tabs_menu(self) -> None:
        """Fill the editor-group dropdown with the open tabs (VS Code overflow list)."""
        menu = self._tabs_menu
        menu.clear()
        tabs = self.editor_tabs
        current = tabs.currentIndex()
        for i in range(tabs.count()):
            name = tabs.tabText(i).replace("📌 ", "")
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(i == current)
            action.triggered.connect(lambda _checked=False, idx=i: tabs.setCurrentIndex(idx))
        if tabs.count():
            menu.addSeparator()
        menu.addAction("Split Editor", self._toggle_split_editor)
        menu.addAction("Close Saved", tabs.close_saved)
        menu.addAction("Close All", lambda: tabs.close_all(force=True))

    def _revert_active_file(self) -> None:
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        if self.editor_tabs.revert_editor(editor):
            self.statusBar().showMessage(f"Reverted {Path(editor.path).name}", 2500)
        else:
            self.statusBar().showMessage("Revert cancelled", 2000)

    def _find_in_folder(self, path: str) -> None:
        """Scope the Search view to a folder (VS Code Find in Folder)."""
        target = Path(path)
        if target.is_file():
            target = target.parent
        include = ""
        root = self.state.workspace.root
        if root:
            try:
                include = str(target.resolve().relative_to(Path(root).resolve()))
            except ValueError:
                include = str(target)
        include = include.replace("\\", "/")
        if include == ".":
            include = ""
        self._show_explorer_dock(True)
        self.explorer_panel.switch_tab("search")
        self.search_panel.include_edit.setText(include)
        self.search_panel.query_edit.setFocus()

    def _compare_active_file(self) -> None:
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        if not self.editor_tabs.compare_with_saved(editor):
            self.statusBar().showMessage("Could not compare with the saved file", 2000)

    def _compare_active_with_clipboard(self) -> None:
        """Diff the active editor buffer against the system clipboard."""
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("No file editor active", 2000)
            return
        clipboard = QApplication.clipboard()
        text = clipboard.text() if clipboard is not None else ""
        if not text:
            self.statusBar().showMessage("Clipboard is empty", 2000)
            return
        name = Path(editor.path).name if editor.path else "Untitled"
        diff = "".join(
            difflib.unified_diff(
                text.splitlines(keepends=True),
                editor.text().splitlines(keepends=True),
                fromfile="Clipboard",
                tofile=name,
            )
        )
        if not diff:
            diff = f"No differences between {name} and the clipboard.\n"
        key = f"compare-clipboard:{editor.path or 'untitled'}:{len(text)}"
        self.editor_tabs.open_diff(
            key,
            f"{name} \u2194 Clipboard",
            diff,
            icon_path=editor.path or "",
        )
        self.statusBar().showMessage(f"Comparing {name} with the clipboard", 2500)

    def _select_for_compare(self, path: str) -> None:
        """Mark a file as the source for the next Compare with Selected."""
        if not path:
            return
        self._compare_path = str(path)
        self.statusBar().showMessage(f"Selected for compare: {Path(path).name}", 2500)

    def _compare_with_selected(self, path: str) -> None:
        """Diff a file against the marked compare source in a diff tab."""
        source = getattr(self, "_compare_path", None)
        if not source:
            self.statusBar().showMessage("Select a file for compare first", 2500)
            return
        if self._compare_two_files(str(source), str(path)):
            self._compare_path = None

    def _compare_active_with_file(self) -> None:
        """Pick a file and diff the active editor against it."""
        editor = self._active_editor()
        if editor is None or not getattr(editor, "path", None):
            self.statusBar().showMessage("No file editor active", 2000)
            return
        start_dir = self.state.workspace.root or str(Path(editor.path).parent)
        path, _selected = QFileDialog.getOpenFileName(self, "Compare With...", str(start_dir))
        if not path:
            return
        self._compare_two_files(str(editor.path), str(path))

    def _compare_two_files(self, source: str, path: str) -> bool:
        if not source or not path or str(path) == str(source):
            self.statusBar().showMessage("Pick a different file to compare with", 2500)
            return False
        try:
            left = Path(source).read_text(encoding="utf-8", errors="replace")
            right = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            self.statusBar().showMessage("Could not read the files to compare", 3000)
            return False
        left_name, right_name = Path(source).name, Path(path).name
        diff = "".join(
            difflib.unified_diff(
                left.splitlines(keepends=True),
                right.splitlines(keepends=True),
                fromfile=left_name,
                tofile=right_name,
            )
        )
        if not diff:
            diff = f"No differences between {left_name} and {right_name}.\n"
        key = f"compare-files:{source}:{path}"
        self.editor_tabs.open_diff(key, f"{left_name} \u2194 {right_name}", diff, icon_path=str(path))
        self.statusBar().showMessage(f"Comparing {left_name} with {right_name}", 2500)
        return True

    def _on_explorer_sort_order(self, order: str) -> None:
        cfg = self.state.config_service.config
        try:
            cfg.sidebar.sort_order = order
            self.state.config_service.save()
        except Exception:
            pass

    def _toggle_breadcrumbs(self, checked: bool) -> None:
        for group in self._editor_groups():
            group.set_breadcrumbs_visible(bool(checked))
        self.statusBar().showMessage(
            f"Breadcrumbs: {'shown' if checked else 'hidden'}", 2000
        )

    def _toggle_auto_reveal(self, checked: bool) -> None:
        self._auto_reveal_explorer = bool(checked)
        self.statusBar().showMessage(
            f"Auto reveal active file: {'on' if checked else 'off'}", 2000
        )
        if checked:
            editor = self._active_editor()
            if editor is not None and getattr(editor, "path", None):
                self.explorer.reveal_path(editor.path)

    def _refresh_open_editors_view(self) -> None:
        """Sync the Explorer's OPEN EDITORS section with the editor group."""
        view = getattr(self, "open_editors", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        entries: list[tuple[int, str, bool, bool]] = []
        current = tabs.currentIndex()
        for index in range(tabs.count()):
            widget = tabs.widget(index)
            if not hasattr(widget, "is_dirty"):
                continue
            entries.append(
                (
                    index,
                    str(getattr(widget, "path", "") or ""),
                    bool(widget.is_dirty()),
                    index == current,
                )
            )
        view.set_editors(entries)

    # -- outline (VS Code Explorer outline) --------------------------------
    def _refresh_outline(self) -> None:
        view = getattr(self, "outline_view", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        editor = tabs.current_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if editor is None or not path:
            view.set_symbols([])
            return
        try:
            text = editor.text()[:400_000]
        except Exception:
            view.set_symbols([])
            return
        try:
            from aura.core.symbol_index import extract_symbols

            symbols = extract_symbols(text, Path(path).name)
        except Exception:
            symbols = []
        view.set_symbols(
            [
                (item.kind, item.name, int(item.line_start), item.signature)
                for item in symbols[:200]
            ]
        )

    def _goto_outline_symbol(self, line: int) -> None:
        editor = self.editor_tabs.current_editor()
        if editor is not None and line > 0:
            editor.goto_line(int(line))

    # -- timeline (VS Code Explorer timeline) ------------------------------
    def _timeline_history(self):
        from aura.core.local_history import LocalHistory

        history = getattr(self, "_local_history_store", None)
        if history is None:
            history = LocalHistory()
            self._local_history_store = history
        return history

    def _timeline_git_rel(self, path: str) -> str:
        root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
        if not root or not path:
            return ""
        try:
            return Path(path).resolve().relative_to(Path(str(root)).resolve()).as_posix()
        except (ValueError, OSError):
            return ""

    def _refresh_timeline(self) -> None:
        view = getattr(self, "timeline_view", None)
        tabs = getattr(self, "editor_tabs", None)
        if view is None or tabs is None:
            return
        editor = tabs.current_editor()
        path = getattr(editor, "path", None) if editor is not None else None
        if editor is None or not path:
            view.set_events([])
            return
        events: list[dict] = []
        try:
            for entry in self._timeline_history().entries(path):
                events.append(
                    {
                        "kind": "local",
                        "timestamp": entry.timestamp,
                        "title": "File saved",
                        "detail": Path(entry.path).name,
                        "payload": {
                            "kind": "local",
                            "path": path,
                            "snapshot": str(entry.path),
                        },
                    }
                )
        except Exception:
            pass
        rel = self._timeline_git_rel(path)
        root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
        if rel and root:
            try:
                from datetime import datetime

                from aura.integrations.git import GitAdapter

                adapter = GitAdapter(str(root))
                if adapter.is_repo():
                    for commit in adapter.file_log(rel):
                        try:
                            ts = datetime.fromisoformat(commit["date"]).timestamp()
                        except (TypeError, ValueError, OSError):
                            ts = 0.0
                        short = str(commit.get("hash") or "")[:8]
                        events.append(
                            {
                                "kind": "git",
                                "timestamp": ts,
                                "title": str(commit.get("subject") or "(no subject)"),
                                "detail": f"{short} · {commit.get('author', '')}",
                                "payload": {
                                    "kind": "git",
                                    "path": path,
                                    "rel": rel,
                                    "hash": str(commit.get("hash") or ""),
                                    "author": str(commit.get("author") or ""),
                                    "subject": str(commit.get("subject") or ""),
                                },
                            }
                        )
            except Exception:
                pass
        view.set_events(events)

    def _on_file_saved_timeline(self, path: str) -> None:
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            content = None
        if content is not None:
            try:
                self._timeline_history().record(path, content)
            except Exception:
                pass
        self._refresh_timeline()

    def _on_timeline_entry_activated(self, event: object) -> None:
        if not isinstance(event, dict):
            return
        payload = event.get("payload") or {}
        path = str(payload.get("path") or "")
        if not path:
            return
        try:
            current = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            current = ""
        kind = str(event.get("kind") or "local")
        old_text = ""
        title = str(event.get("title") or "Timeline")
        old_label = "Previous"
        new_label = "Current"
        if kind == "local":
            snapshot = Path(str(payload.get("snapshot") or ""))
            try:
                old_text = snapshot.read_text(encoding="utf-8", errors="replace")
            except OSError:
                old_text = ""
            old_label = "Saved"
        elif kind == "git":
            rel = str(payload.get("rel") or self._timeline_git_rel(path))
            root = getattr(getattr(self.state, "workspace", None), "root", "") or ""
            if rel and root:
                try:
                    from aura.integrations.git import GitAdapter

                    old_text = GitAdapter(str(root)).file_at_rev(
                        rel, str(payload.get("hash") or "")
                    )
                except Exception:
                    old_text = ""
            old_label = f"Commit {str(payload.get('hash') or '')[:8]}"
        if not old_text and not current:
            return
        if old_text == current:
            self.statusBar().showMessage("That version matches the current file", 3000)
            return
        dialog = VersionDiffDialog(
            self,
            path=path,
            title=title,
            old_label=old_label,
            old_text=old_text,
            new_label=new_label,
            new_text=current,
        )
        dialog.exec()
        if not dialog.restore_requested:
            return
        try:
            Path(path).write_text(old_text, encoding="utf-8")
        except OSError as exc:
            self.statusBar().showMessage(f"Could not restore: {exc}", 5000)
            return
        for group in self._editor_groups():
            editor = group.editor_for_path(path)
            if editor is not None:
                editor.reload_from_disk()
        self._refresh_timeline()
        self.notify("Restored from Timeline", Path(path).name, "success", 3000)

    # -- notifications (VS Code toast + status-bar entry) -------------------
    def notify(self, title: str, body: str = "", kind: str = "info", timeout_ms: int = 5000) -> None:
        """Record a notification, bump the status-bar counter and raise a toast."""
        entry = {
            "title": str(title),
            "body": str(body),
            "kind": str(kind),
            "time": time.strftime("%H:%M"),
        }
        self._notifications.append(entry)
        self._notifications = self._notifications[-50:]
        self._unread_notifications += 1
        self._update_notification_button()
        stack = getattr(self, "toasts", None)
        if stack is not None:
            stack.push(entry["title"], entry["body"], kind=entry["kind"], timeout_ms=timeout_ms)

    def _update_notification_button(self) -> None:
        button = getattr(self, "notification_button", None)
        if button is None:
            return
        unread = self._unread_notifications
        button.setText(f"Notifications {unread}" if unread else "Notifications")
        button.setToolTip(
            f"{unread} unread notification{'s' if unread != 1 else ''} — click to review"
            if unread
            else "Recent notifications — click to review"
        )

    def _show_notifications_menu(self) -> None:
        self._unread_notifications = 0
        self._update_notification_button()
        from aura.ui.widgets.notifications import NotificationCenter

        center = NotificationCenter(list(reversed(self._notifications)), self)
        center.dismissed.connect(self._dismiss_notification)
        center.clear_requested.connect(self._clear_notifications)
        center.exec()

    def _dismiss_notification(self, entry: dict) -> None:
        if entry in self._notifications:
            self._notifications.remove(entry)
            self._update_notification_button()

    def _clear_notifications(self) -> None:
        self._notifications.clear()
        self._unread_notifications = 0
        self._update_notification_button()

    def _on_checks_finished_notify(self, command: str, code: int, seconds: float) -> None:
        if code == 0:
            self.notify("Checks passed", f"{command} finished in {seconds:.1f}s", "success", 3500)
        else:
            self.notify("Checks failed", f"{command} exited with code {code}", "warning", 6000)

    def show_command_palette(self) -> None:
        cfg = self.state.config_service.config
        palette = self._build_command_palette()
        palette.exec()
        recents = palette.recent_labels()
        if recents != list(getattr(cfg, "palette_recents", []) or []):
            cfg.palette_recents = recents
            try:
                self.state.config_service.save()
            except Exception:
                pass

    def _build_command_palette(self) -> CommandPalette:
        palette = CommandPalette(self)
        palette.set_symbol_provider(self._palette_symbol_rows)
        cfg = self.state.config_service.config
        palette.set_recent_labels(list(getattr(cfg, "palette_recents", []) or []))
        root = self.state.workspace.root
        palette.add_command("new_file", "File: New File", self.editor_tabs.new_untitled, "new_file")
        palette.add_command("open_file", "File: Open File", self.open_file_dialog, "file")
        palette.add_command("open_folder", "File: Open Folder", self.open_folder_dialog, "open_folder")
        palette.add_command("close_folder", "File: Close Folder", self._close_workspace, "folder")
        for _recent_file in list(getattr(cfg, "recent_files", []) or [])[:8]:
            _recent_path = Path(_recent_file)
            if not _recent_file or not _recent_path.is_file():
                continue
            palette.add_command(
                f"recent_file:{_recent_file}",
                f"File: Open Recent \u2014 {_recent_path.name}",
                lambda _p=str(_recent_path): self.editor_tabs.open_file(_p),
                "file",
            )
        for _recent_root in list(getattr(cfg, "recent_workspaces", []) or [])[:5]:
            _recent_dir = Path(_recent_root)
            if not _recent_root or not _recent_dir.is_dir():
                continue
            palette.add_command(
                f"recent_workspace:{_recent_root}",
                f"File: Open Recent Folder \u2014 {_recent_dir.name}",
                lambda _p=str(_recent_dir): self.open_workspace(_p),
                "folder",
            )
        palette.add_command("save", "File: Save", self._save_active_editor, "save")
        palette.add_command(
            "toggle_auto_save", "File: Toggle Auto Save", self._toggle_auto_save, "save"
        )
        palette.add_command(
            "toggle_format_on_save",
            "File: Toggle Format On Save",
            self._toggle_format_on_save,
            "save",
        )
        palette.add_command(
            "save_without_formatting",
            "File: Save Without Formatting",
            self._save_without_formatting,
            "save",
        )
        palette.add_command("save_all", "File: Save All", self._save_all_editors, "save")
        palette.add_command(
            "save_as", "File: Save As...", self._save_active_editor_as, "save"
        )
        palette.add_command("revert_file", "File: Revert File", self._revert_active_file, "save")
        palette.add_command(
            "compare_saved", "File: Compare Active File with Saved", self._compare_active_file, "save"
        )
        palette.add_command(
            "compare_file", "File: Compare Active File With...", self._compare_active_with_file, "save"
        )
        palette.add_command(
            "compare_clipboard",
            "File: Compare Active File with Clipboard",
            self._compare_active_with_clipboard,
            "save",
        )
        palette.add_command("close_saved", "File: Close Saved Editors", self._close_saved_editors, "close")
        palette.add_command("close_editor", "File: Close Editor", self._close_active_editor, "close")
        palette.add_command("close_others", "File: Close Other Editors", self._close_other_editors, "close")
        palette.add_command("close_to_right", "File: Close Editors to the Right", self._close_editors_to_the_right, "close")
        palette.add_command("close_to_left", "File: Close Editors to the Left", self._close_editors_to_the_left, "close")
        palette.add_command("close_all", "File: Close All Editors", self._close_all_editors, "close")
        palette.add_command("split_editor", "View: Split Editor", self._toggle_split_editor, "split")
        palette.add_command(
            "split_editor_down", "View: Split Editor Down", self._toggle_vertical_split_editor, "split"
        )
        for group_index in range(5):
            palette.add_command(
                f"focus_group_{group_index + 1}",
                f"View: Focus Editor Group {group_index + 1}",
                lambda i=group_index: self._focus_editor_group(i),
                "split",
            )
        palette.add_command("split_editor_third", "View: Split Editor into Three Groups", self._toggle_third_editor_group, "split")
        palette.add_command("split_editor_fourth", "View: Split Editor into Four Groups", self._toggle_fourth_editor_group, "split")
        palette.add_command("switch_editor", "View: Switch Editor (Recently Used)", self._show_editor_switcher, "file")
        palette.add_command(
            "maximize_group",
            "View: Toggle Maximize Editor Group",
            self._toggle_maximize_editor_group,
            "split",
        )
        palette.add_command(
            "next_editor",
            "View: Open Next Editor",
            lambda: self._cycle_editor_tab(1),
            "file",
        )
        palette.add_command(
            "prev_editor",
            "View: Open Previous Editor",
            lambda: self._cycle_editor_tab(-1),
            "file",
        )
        palette.add_command(
            "next_group",
            "View: Focus Next Editor Group",
            lambda: self._focus_adjacent_editor_group(1),
            "split",
        )
        palette.add_command(
            "prev_group",
            "View: Focus Previous Editor Group",
            lambda: self._focus_adjacent_editor_group(-1),
            "split",
        )
        palette.add_command(
            "markdown_preview_side",
            "View: Open Markdown Preview to the Side",
            self._open_markdown_preview_to_side,
            "file",
        )
        palette.add_command("toggle_find", "Edit: Find / Replace", self._toggle_find, "search")
        palette.add_command(
            "toggle_replace",
            "Edit: Replace...",
            lambda: self._run_editor_op("toggle_replace"),
            "search",
        )
        palette.add_command(
            "replace_in_files",
            "Edit: Replace in Files",
            self._replace_in_files,
            "search",
        )
        palette.add_command("find_next", "Edit: Find Next", lambda: self._run_editor_op("find_next"), "search")
        palette.add_command("find_prev", "Edit: Find Previous", lambda: self._run_editor_op("find_prev"), "search")
        palette.add_command(
            "select_all_find_matches",
            "Selection: Select All Find Matches",
            lambda: self._run_editor_op("select_all_find_matches"),
            "search",
        )
        palette.add_command("show_explorer", "View: Explorer", lambda: self._focus_explorer_tab(TAB_FILES), "open_folder")
        palette.add_command(
            "collapse_folders",
            "Explorer: Collapse Folders in Explorer",
            lambda: self.explorer.tree.collapseAll(),
            "folder",
        )
        palette.add_command(
            "expand_folders",
            "Explorer: Expand All Folders",
            lambda: self.explorer.tree.expandAll(),
            "folder",
        )
        palette.add_command(
            "reveal_active_file",
            "View: Reveal Active File in Explorer",
            self._reveal_active_in_explorer,
            "folder",
        )
        palette.add_command("show_search", "View: Search", lambda: self._focus_explorer_tab(TAB_SEARCH), "search")
        palette.add_command("show_git", "View: Git", lambda: self._focus_explorer_tab(TAB_GIT), "git_branch")
        palette.add_command("show_chat", "View: KALI Agent", lambda: self._select_workspace("agent"), "chat")
        palette.add_command("show_editor", "View: Full Editor", lambda: self._select_workspace("editor"), "file")
        palette.add_command("show_models", "View: Ollama & Kilo Models", lambda: self._select_workspace("models"), "models")
        palette.add_command("show_history", "View: Session History", lambda: self._select_workspace("history"), "history")
        palette.add_command("new_session", "Agent: New Chat Session", self._on_new_session, "chat")
        palette.add_command(
            "agent_find",
            "Agent: Find in Conversation",
            self._agent_find_in_conversation,
            "search",
        )
        palette.add_command(
            "agent_select_messages",
            "Agent: Select Messages…",
            self._agent_select_messages,
            "chat",
        )
        palette.add_command(
            "agent_select_chats",
            "Agent: Select Chats in Side Bar",
            self._agent_select_chats,
            "chat",
        )
        palette.add_command(
            "history_select_chats",
            "Agent: Select Chats in Session History",
            self._agent_select_history,
            "history",
        )
        palette.add_command("cycle_theme", "View: Cycle Theme", self._cycle_theme, "theme")
        for _theme_key, _theme_label in (
            ("dark", "Dark"),
            ("light", "Light"),
            ("cursor", "Cursor"),
            ("cyber", "Cyber"),
            ("aurora", "Aurora"),
            ("kali", "KALI"),
            ("nord", "Nord"),
            ("solar", "Solar"),
            ("system", "System"),
        ):
            palette.add_command(
                f"theme_pick_{_theme_key}",
                f"Preferences: Color Theme \u2014 {_theme_label}",
                lambda k=_theme_key: self.set_theme(k),
                "theme",
            )
        palette.add_command("toggle_privacy", "View: Toggle Local-Only Privacy", self._toggle_privacy_mode, "shield")
        palette.add_command(
            "show_terminal", "View: Terminal", lambda: self._show_panel_tab("Terminal"), "terminal"
        )
        palette.add_command("ai_model", "Tools: AI Model", self.open_model_dialog, "models")
        palette.add_command("settings", "Tools: Settings", self.open_settings, "settings")
        palette.add_command(
            "settings_export",
            "Preferences: Export Settings (Sync)",
            self.export_settings_sync,
            "save",
        )
        palette.add_command(
            "settings_import",
            "Preferences: Import Settings (Sync)",
            self.import_settings_sync,
            "file",
        )
        palette.add_command(
            "settings_json", "Preferences: Open Settings (JSON)", self.open_settings_json, "settings"
        )
        palette.add_command("quick_open", "Go: Quick Open", self.show_quick_open, "file")
        palette.add_command("go_back", "Go: Back", self._go_back, "chevron_right")
        palette.add_command("go_forward", "Go: Forward", self._go_forward, "chevron_right")
        palette.add_command("go_to_line", "Go: Go to Line/Column...", self._go_to_line, "search")
        palette.add_command("last_edit_location", "Go: Go to Last Edit Location", self._go_to_last_edit_location, "chevron_right")
        palette.add_command("go_to_definition", "Go: Go to Definition", self._go_to_definition, "search")
        palette.add_command(
            "go_to_definition_side",
            "Go: Go to Definition to the Side",
            self._go_to_definition_to_side,
            "split",
        )
        palette.add_command(
            "go_peek_definition",
            "Go: Peek Definition",
            self._peek_definition,
            "search",
        )
        palette.add_command(
            "go_to_implementation",
            "Go: Go to Implementation",
            self._go_to_implementation,
            "search",
        )
        palette.add_command("go_symbol", "Go: Go to Symbol in Editor", self._go_to_symbol, "search")
        palette.add_command(
            "change_language_mode",
            "Change Language Mode",
            self._show_language_menu,
            "code",
        )
        palette.add_command("go_bracket", "Go: Go to Bracket", self._go_to_bracket, "code")
        palette.add_command("go_workspace_symbol", "Go: Go to Symbol in Workspace", self._go_to_workspace_symbol, "search")
        palette.add_command(
            "reindex_workspace",
            "Index: Reindex Workspace",
            lambda: self._reindex_project(),
            "refresh",
        )
        palette.add_command(
            "show_tasks",
            "View: Tasks & Tests",
            lambda: self._show_panel_tab("Tasks"),
            "activity",
        )
        palette.add_command("problems", "View: Problems", self._focus_diagnostics, "alert")
        palette.add_command(
            "output_panel", "View: Output", lambda: self._show_panel_tab("Output"), "panel"
        )
        palette.add_command(
            "debug_console_panel",
            "View: Debug Console",
            lambda: self._show_panel_tab("Debug Console"),
            "panel",
        )
        palette.add_command("next_problem", "Go: Next Problem", lambda: self._navigate_problem(1), "alert")
        palette.add_command("prev_problem", "Go: Previous Problem", lambda: self._navigate_problem(-1), "alert")
        palette.add_command("toggle_panel", "View: Toggle Panel", self._toggle_panel, "panel")
        palette.add_command(
            "panel_pos_bottom",
            "View: Move Panel to Bottom",
            lambda: self._set_panel_position("bottom"),
            "panel",
        )
        palette.add_command(
            "panel_pos_right",
            "View: Move Panel to Right",
            lambda: self._set_panel_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_pos_top",
            "View: Move Panel to Top",
            lambda: self._set_panel_position("top"),
            "panel",
        )
        palette.add_command(
            "activity_bar_left",
            "View: Move Activity Bar to Left",
            lambda: self._set_activity_bar_position("left"),
            "panel",
        )
        palette.add_command(
            "activity_bar_right",
            "View: Move Activity Bar to Right",
            lambda: self._set_activity_bar_position("right"),
            "panel",
        )
        palette.add_command(
            "activity_bar_hidden",
            "View: Hide Activity Bar",
            lambda: self._set_activity_bar_position("hidden"),
            "panel",
        )
        palette.add_command(
            "density_comfortable",
            "View: UI Density \u2014 Comfortable",
            lambda: self._set_ui_density("comfortable"),
            "panel",
        )
        palette.add_command(
            "density_compact",
            "View: UI Density \u2014 Compact",
            lambda: self._set_ui_density("compact"),
            "panel",
        )
        palette.add_command("toggle_sidebar", "View: Toggle Primary Side Bar", self._toggle_context, "folder")
        palette.add_command("toggle_agent_sidebar", "View: Toggle Agent Side Bar", self._toggle_chat_dock, "chat")
        palette.add_command("toggle_agent_chats", "View: Toggle Agent Chats Side Bar", self.chat_panel.toggle_agent_chats, "chat")
        palette.add_command("toggle_agent_plan", "View: Toggle Agent Plan Side Bar", self.chat_panel.toggle_agent_plan, "plan")
        palette.add_command("toggle_terminal", "Terminal: Toggle Terminal", self._toggle_terminal, "terminal")
        palette.add_command("new_terminal", "Terminal: New Terminal", self._new_terminal, "terminal")
        palette.add_command(
            "clear_terminal", "Terminal: Clear", self._clear_terminal, "trash"
        )
        palette.add_command(
            "kill_terminal",
            "Terminal: Kill the Active Terminal Instance",
            self._kill_terminal,
            "stop",
        )
        palette.add_command("split_terminal", "Terminal: Split Terminal", self._toggle_terminal_split, "split")
        palette.add_command("run_active_file", "Run: Run Active File in Terminal", self._run_active_file_in_terminal, "activity")
        palette.add_command(
            "run_selected_text",
            "Terminal: Run Selected Text in Active Terminal",
            self._run_selected_text_in_terminal,
            "terminal",
        )
        palette.add_command("start_debugging", "Run: Start Debugging", self._start_debugging, "play")
        palette.add_command("stop_debugging", "Run: Stop", self._stop_debugging, "stop")
        palette.add_command(
            "open_debug_console",
            "Debug: Open Debug Console",
            lambda: self._show_panel_tab("Debug Console"),
            "play",
        )
        palette.add_command("toggle_breakpoint", "Run: Toggle Breakpoint", self._toggle_breakpoint, "activity")
        palette.add_command("keybindings", "Preferences: Open Keyboard Shortcuts", self.show_keybindings_dialog, "settings")
        palette.add_command("run_checks", "Run: Run Checks", self._on_chat_run_checks, "check")
        palette.add_command("zen_mode", "View: Toggle Zen Mode", self._toggle_zen_mode, "expand")
        palette.add_command(
            "reduce_motion",
            "Preferences: Toggle Reduced Motion",
            self._toggle_reduced_motion,
            "theme",
        )
        palette.add_command(
            "ambient_background",
            "Preferences: Toggle Ambient Aurora Background",
            self._toggle_ambient_background,
            "theme",
        )
        from aura.ui.theme.palettes import ACCENT_PRESETS

        for _accent_key, (_accent_hex, _accent_label) in ACCENT_PRESETS.items():
            palette.add_command(
                f"accent_{_accent_key}",
                f"Preferences: Accent Color — {_accent_label}",
                lambda _h=_accent_hex: self._set_accent_color(_h),
                "theme",
            )
        for _preset_key, _preset_label in self._LAYOUT_PRESETS:
            palette.add_command(
                f"layout_{_preset_key}",
                f"View: Layout \u2014 {_preset_label}",
                lambda _k=_preset_key: self._apply_layout_preset(_k),
                "panel",
            )
        palette.add_command(
            "toggle_glass",
            "View: Toggle Glass Effects",
            lambda: self._set_glass_effects(
                not bool(getattr(self.state.config_service.config, "glass_effects", True))
            ),
            "theme",
        )
        palette.add_command(
            "sidebar_left",
            "View: Move Side Bar to Left",
            lambda: self._set_sidebar_position("left"),
            "panel",
        )
        palette.add_command(
            "sidebar_right",
            "View: Move Side Bar to Right",
            lambda: self._set_sidebar_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_bottom",
            "View: Move Panel to Bottom",
            lambda: self._set_panel_position("bottom"),
            "panel",
        )
        palette.add_command(
            "panel_right",
            "View: Move Panel to Right",
            lambda: self._set_panel_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_top",
            "View: Move Panel to Top",
            lambda: self._set_panel_position("top"),
            "panel",
        )
        palette.add_command(
            "activity_left",
            "View: Move Activity Bar to Left",
            lambda: self._set_activity_bar_position("left"),
            "panel",
        )
        palette.add_command(
            "activity_right",
            "View: Move Activity Bar to Right",
            lambda: self._set_activity_bar_position("right"),
            "panel",
        )
        palette.add_command(
            "activity_hidden",
            "View: Hide Activity Bar",
            lambda: self._set_activity_bar_position("hidden"),
            "panel",
        )
        palette.add_command(
            "toggle_status_bar",
            "View: Toggle Status Bar",
            lambda: self._apply_status_bar_visibility(
                not bool(getattr(self.state.config_service.config.sidebar, "status_bar_visible", True)),
                announce=True,
            ),
            "panel",
        )
        palette.add_command(
            "density_comfortable",
            "View: UI Density \u2014 Comfortable",
            lambda: self._set_ui_density("comfortable"),
            "panel",
        )
        palette.add_command(
            "density_compact",
            "View: UI Density \u2014 Compact",
            lambda: self._set_ui_density("compact"),
            "panel",
        )
        palette.add_command("fullscreen", "View: Toggle Full Screen", self._toggle_fullscreen, "expand")
        palette.add_command("toggle_minimap", "View: Toggle Minimap", self._toggle_minimap, "panel")
        palette.add_command(
            "toggle_diff_rail",
            "View: Toggle Diff Change Rail",
            self._toggle_diff_overview_rail,
            "panel",
        )
        palette.add_command(
            "toggle_line_numbers", "View: Toggle Line Numbers", self._toggle_line_numbers, "panel"
        )
        palette.add_command("toggle_breadcrumbs", "View: Toggle Breadcrumbs", self._breadcrumbs_action.trigger, "code")
        palette.add_command("toggle_word_wrap", "View: Toggle Word Wrap", self._toggle_word_wrap, "file")
        palette.add_command("toggle_sticky_scroll", "View: Toggle Sticky Scroll", self._toggle_sticky_scroll, "panel")
        palette.add_command("quick_fix", "Edit: Quick Fix", self._show_quick_fix, "code")
        palette.add_command("transform_uppercase", "Selection: Transform to Uppercase", lambda: self._run_editor_op("transform_uppercase"), "code")
        palette.add_command("transform_lowercase", "Selection: Transform to Lowercase", lambda: self._run_editor_op("transform_lowercase"), "code")
        palette.add_command(
            "transform_titlecase",
            "Selection: Transform to Title Case",
            lambda: self._run_editor_op("transform_titlecase"),
            "code",
        )
        palette.add_command(
            "transform_snake",
            "Selection: Transform to Snake Case",
            lambda: self._run_editor_op("transform_snake_case"),
            "code",
        )
        palette.add_command(
            "transform_kebab",
            "Selection: Transform to Kebab Case",
            lambda: self._run_editor_op("transform_kebab_case"),
            "code",
        )
        palette.add_command(
            "transform_camel",
            "Selection: Transform to Camel Case",
            lambda: self._run_editor_op("transform_camel_case"),
            "code",
        )
        palette.add_command(
            "transform_pascal",
            "Selection: Transform to Pascal Case",
            lambda: self._run_editor_op("transform_pascal_case"),
            "code",
        )
        palette.add_command("sort_lines", "Selection: Sort Lines Ascending", lambda: self._run_editor_op("sort_lines_ascending"), "code")
        palette.add_command(
            "sort_lines_desc",
            "Selection: Sort Lines Descending",
            lambda: self._run_editor_op("sort_lines_descending"),
            "code",
        )
        palette.add_command("render_whitespace", "View: Toggle Render Whitespace", self._toggle_render_whitespace, "code")
        palette.add_command("rulers", "View: Toggle Column Rulers", self._toggle_rulers, "code")
        palette.add_command(
            "indent_guides",
            "View: Toggle Indent Guides",
            self._toggle_indent_guides,
            "code",
        )
        palette.add_command(
            "bracket_colorization",
            "View: Toggle Bracket Pair Colorization",
            self._toggle_bracket_colorization,
            "code",
        )
        palette.add_command("fold_at_cursor", "View: Fold at Cursor", lambda: self._run_editor_op("fold_at_cursor"), "code")
        palette.add_command("unfold_at_cursor", "View: Unfold at Cursor", lambda: self._run_editor_op("unfold_at_cursor"), "code")
        palette.add_command("fold_all", "View: Fold All", lambda: self._run_editor_op("fold_all"), "code")
        palette.add_command("unfold_all", "View: Unfold All", lambda: self._run_editor_op("unfold_all"), "code")
        palette.add_command("format_document", "Format Document", lambda: self._run_editor_op("format_document"), "code")
        palette.add_command(
            "format_selection", "Edit: Format Selection", lambda: self._run_editor_op("format_selection"), "code"
        )
        palette.add_command("rename_symbol", "Rename Symbol", lambda: self._run_editor_op("rename_symbol"), "code")
        palette.add_command(
            "rename_symbol_workspace",
            "Rename Symbol in Workspace",
            self.rename_symbol_in_workspace,
            "code",
        )
        palette.add_command(
            "toggle_auto_save",
            "File: Toggle Auto Save",
            lambda: self._set_auto_save(not bool(self.state.config_service.config.editor.auto_save)),
            "save",
        )
        palette.add_command(
            "convert_indent_spaces",
            "View: Convert Indentation to Spaces",
            lambda: self._convert_indentation(False),
            "code",
        )
        palette.add_command(
            "convert_indent_tabs",
            "View: Convert Indentation to Tabs",
            lambda: self._convert_indentation(True),
            "code",
        )
        palette.add_command("zoom_in", "View: Zoom In", lambda: self._zoom_editor(1), "search")
        palette.add_command("zoom_out", "View: Zoom Out", lambda: self._zoom_editor(-1), "search")
        palette.add_command("zoom_reset", "View: Reset Zoom", self._reset_zoom, "search")
        palette.add_command("toggle_comment", "Edit: Toggle Line Comment", lambda: self._run_editor_op("toggle_line_comment"), "code")
        palette.add_command(
            "toggle_block_comment",
            "Edit: Toggle Block Comment",
            lambda: self._run_editor_op("toggle_block_comment"),
            "code",
        )
        palette.add_command(
            "trim_trailing_whitespace",
            "Edit: Trim Trailing Whitespace",
            lambda: self._run_editor_op("trim_trailing_whitespace"),
            "code",
        )
        palette.add_command(
            "add_cursors_line_ends",
            "Selection: Add Cursors to Line Ends",
            lambda: self._run_editor_op("add_cursors_to_line_ends"),
            "code",
        )
        palette.add_command(
            "add_cursor_above",
            "Selection: Add Cursor Above",
            lambda: self._run_editor_op("add_cursor_above"),
            "code",
        )
        palette.add_command(
            "add_cursor_below",
            "Selection: Add Cursor Below",
            lambda: self._run_editor_op("add_cursor_below"),
            "code",
        )
        palette.add_command(
            "select_line",
            "Selection: Select Line",
            lambda: self._run_editor_op("select_line"),
            "code",
        )
        palette.add_command(
            "add_next_occurrence",
            "Selection: Add Next Occurrence",
            lambda: self._run_editor_op("add_next_occurrence"),
            "code",
        )
        palette.add_command(
            "select_all_occurrences",
            "Selection: Select All Occurrences",
            lambda: self._run_editor_op("select_all_occurrences"),
            "code",
        )
        palette.add_command("indent_line", "Edit: Indent Line", lambda: self._run_editor_op("indent_lines"), "code")
        palette.add_command("outdent_line", "Edit: Outdent Line", lambda: self._run_editor_op("outdent_lines"), "code")
        palette.add_command("copy_line_up", "Edit: Copy Line Up", lambda: self._run_editor_op("copy_line_up"), "copy")
        palette.add_command("duplicate_line", "Edit: Copy Line Down", lambda: self._run_editor_op("duplicate_line"), "copy")
        palette.add_command(
            "insert_line_above",
            "Edit: Insert Line Above",
            lambda: self._run_editor_op("insert_line_above"),
            "code",
        )
        palette.add_command(
            "insert_line_below",
            "Edit: Insert Line Below",
            lambda: self._run_editor_op("insert_line_below"),
            "code",
        )
        palette.add_command("join_lines", "Edit: Join Lines", lambda: self._run_editor_op("join_lines"), "code")
        palette.add_command(
            "expand_selection",
            "Selection: Expand Selection",
            lambda: self._run_editor_op("expand_selection"),
            "code",
        )
        palette.add_command(
            "shrink_selection",
            "Selection: Shrink Selection",
            lambda: self._run_editor_op("shrink_selection"),
            "code",
        )
        palette.add_command(
            "select_to_bracket",
            "Selection: Select to Bracket",
            lambda: self._run_editor_op("select_to_bracket"),
            "code",
        )
        palette.add_command(
            "duplicate_selection",
            "Edit: Duplicate Selection",
            lambda: self._run_editor_op("duplicate_selection"),
            "copy",
        )
        palette.add_command(
            "transpose_characters",
            "Edit: Transpose Characters",
            lambda: self._run_editor_op("transpose_characters"),
            "code",
        )
        palette.add_command(
            "delete_all_left",
            "Edit: Delete All Left",
            lambda: self._run_editor_op("delete_all_left"),
            "code",
        )
        palette.add_command(
            "delete_all_right",
            "Edit: Delete All Right",
            lambda: self._run_editor_op("delete_all_right"),
            "code",
        )
        palette.add_command("move_line_up", "Edit: Move Line Up", lambda: self._run_editor_op("move_line", True), "arrow_up")
        palette.add_command("move_line_down", "Edit: Move Line Down", lambda: self._run_editor_op("move_line", False), "arrow_down")
        palette.add_command("reopen_closed", "File: Reopen Closed Editor", self._reopen_closed_editor, "refresh")
        palette.add_command(
            "copy_active_path",
            "File: Copy Path of Active File",
            lambda: self._copy_active_path(False),
            "copy",
        )
        palette.add_command(
            "copy_active_relative_path",
            "File: Copy Relative Path of Active File",
            lambda: self._copy_active_path(True),
            "copy",
        )
        palette.add_command("notifications", "View: Show Notifications", self._show_notifications_menu, "info")
        palette.add_command("refresh_outline", "View: Refresh Outline", self._refresh_outline, "refresh")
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
        self._attach_palette_shortcuts(palette)
        return palette

    def _attach_palette_shortcuts(self, palette) -> None:
        shortcuts: dict[str, str] = {}

        def visit(menu) -> None:
            for action in menu.actions():
                submenu = action.menu()
                if submenu is not None:
                    visit(submenu)
                    continue
                text = action.text().replace("&", "").strip()
                sequence = action.shortcut().toString()
                if text and sequence:
                    shortcuts.setdefault(text.rstrip(".").lower(), sequence)

        visit(self.menuBar())
        for command in getattr(palette, "_commands", []):
            command_id, label = command[0], command[1]
            if palette._command_shortcuts.get(command_id):
                continue
            suffix = label.split(":", 1)[1].strip() if ":" in label else label
            sequence = shortcuts.get(suffix.replace("&", "").rstrip(".").lower())
            if sequence:
                palette._command_shortcuts[command_id] = sequence

    def show_quick_open(self) -> None:
        root = self.state.workspace.root
        if not root:
            self.statusBar().showMessage("Open a workspace first", 3000)
            return
        dlg = QuickOpenDialog(
            str(root),
            self,
            recent_files=list(getattr(self.state.config_service.config, "recent_files", []) or []),
            symbol_provider=self._palette_symbol_rows,
            workspace_symbol_provider=self._quick_workspace_symbol_rows,
            command_provider=self._quick_command_rows,
            active_file_provider=self._quick_active_file_name,
        )
        dlg.file_selected = lambda p: self.editor_tabs.open_file(p)
        dlg.file_selected_at = lambda p, line: self.editor_tabs.open_file(p, line)
        dlg.file_side_selected = lambda p, line=0: self._open_in_split_group(p, line or None)
        dlg.line_selected = self._quick_go_to_line
        dlg.exec()

    def _quick_active_file_name(self) -> str:
        editor = self._active_editor()
        if editor is None:
            return ""
        return Path(editor.path).name if editor.path else "Untitled"

    def _quick_go_to_line(self, line: int, column: int = 1) -> None:
        editor = self._active_editor()
        if editor is None:
            self.statusBar().showMessage("Open a file to go to a line", 2000)
            return
        editor.goto_line(int(line), int(column))
        self.workspace_stack.setCurrentWidget(self.editor_split_container)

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

    def open_settings_json(self) -> None:
        self._select_workspace("settings")
        self.settings_workspace.show_json_view(True)

    def export_settings_sync(self) -> None:
        """Write a portable settings file (no API keys or local history)."""
        from aura.core.settings_sync import export_payload

        path, _selected = QFileDialog.getSaveFileName(
            self,
            "Export Settings",
            str(Path.home() / "kali-settings.json"),
            "JSON files (*.json)",
        )
        if not path:
            return
        try:
            Path(path).write_text(export_payload(self.state.config_service.config), encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, "Export Settings", f"Could not write the settings file:\n{exc}")
            return
        self.statusBar().showMessage(f"Settings exported to {path}", 5000)

    def import_settings_sync(self) -> None:
        """Load a portable settings file, keeping local secrets and workspace history."""
        from aura.core.settings_sync import apply_merged, merge_imported

        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Import Settings",
            str(Path.home()),
            "JSON files (*.json)",
        )
        if not path:
            return
        try:
            merged = merge_imported(
                self.state.config_service.config, Path(path).read_text(encoding="utf-8")
            )
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Import Settings", str(exc))
            return
        cfg = self.state.config_service.config
        apply_merged(cfg, merged)
        self.state.config_service.save()
        self.settings_workspace.load_config(cfg)
        self._apply_settings()
        self._apply_theme()
        self._apply_sidebar_position(cfg.sidebar.position)
        self._apply_panel_position(cfg.sidebar.panel_position)
        self._apply_activity_bar_position(getattr(cfg.sidebar, "activity_bar_position", "left"))
        self.refresh_usage_indicator()
        self.statusBar().showMessage(f"Settings imported from {path}", 5000)

    def _apply_settings(self) -> None:
        cfg = self.state.config_service.config
        engine = str(getattr(cfg.editor, "engine", "auto") or "auto")
        for group in self._editor_groups():
            try:
                group.set_engine_mode(engine)
            except Exception:
                pass
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self._apply_sticky_scroll(bool(getattr(cfg.editor, "sticky_scroll", True)))
        self._apply_format_on_save(bool(getattr(cfg.editor, "format_on_save", False)))
        self._apply_trim_whitespace_on_save(
            bool(getattr(cfg.editor, "trim_whitespace_on_save", False))
        )
        self._apply_insert_final_newline_on_save(
            bool(getattr(cfg.editor, "insert_final_newline_on_save", False))
        )
        self._apply_render_whitespace(bool(getattr(cfg.editor, "render_whitespace", False)))
        self._apply_rulers(bool(getattr(cfg.editor, "rulers", False)))
        self._apply_indent_guides(bool(getattr(cfg.editor, "indent_guides", True)))
        self._apply_auto_closing_brackets(
            bool(getattr(cfg.editor, "auto_closing_brackets", True))
        )
        self._apply_bracket_colorization(
            bool(getattr(cfg.editor, "bracket_colorization", True))
        )
        self._apply_minimap(bool(getattr(cfg.editor, "minimap", True)))
        self._apply_diff_overview_rail(
            bool(getattr(cfg.editor, "diff_overview_rail", True))
        )
        self._apply_line_numbers(bool(getattr(cfg.editor, "line_numbers", True)))
        self._editor_set_completion(
            enabled=bool(getattr(cfg.editor, "completion_enabled", True)),
            model=str(getattr(cfg.editor, "completion_model", "") or "qwen2.5-coder:1.5b"),
            base_url=str(
                getattr(cfg.editor, "completion_base_url", "")
                or getattr(cfg.ai, "base_url", "")
                or "http://127.0.0.1:11434"
            ),
            suppressed=lambda: self.chat_panel.is_running()
            or self.coordinator.has_active_kilo_task()
            or self.editor_agent_service.busy,
            coordinator=self.coordinator,
        )
        self.terminal.set_preferences(
            cfg.terminal.shell,
            cfg.terminal.font_family,
            cfg.terminal.font_size,
            profiles=list(getattr(cfg.terminal, "profiles", []) or []),
        )
        if self.state.usage_tracker is not None:
            self.state.usage_tracker.budget_usd = cfg.ai.session_budget_usd
        self.chat_panel.set_permission_mode(cfg.approval.mode)
        self.model_label.setText(self._model_status_text())
        title_model = getattr(self, "title_model_chip", None)
        if title_model is not None:
            title_model.setText(self._model_status_text())
        theme_labels = {
            "dark": "Dark",
            "light": "Light",
            "cyber": "Cyber",
            "system": "System",
            "cursor": "Cursor",
            "aurora": "Aurora",
            "kali": "KALI",
            "nord": "Nord",
            "solar": "Solar",
        }
        for action in self.theme_group.actions():
            action.setChecked(action.text() == theme_labels.get(cfg.theme))
        self._refresh_hero_recents()
        self._sync_editor_toolbar_state()
        self._sync_editor_context()

    def _save_settings(self, config: AppConfig) -> None:
        current = self.state.config_service.config
        current.theme = config.theme
        current.ambient_background = bool(getattr(config, "ambient_background", True))
        current.glass_effects = bool(getattr(config, "glass_effects", True))
        current.accent_color = str(getattr(config, "accent_color", "") or "")
        current.sidebar.position = getattr(getattr(config, "sidebar", None), "position", "left") or "left"
        current.sidebar.layout_preset = (
            getattr(getattr(config, "sidebar", None), "layout_preset", "default") or "default"
        )
        current.sidebar.panel_position = (
            getattr(getattr(config, "sidebar", None), "panel_position", "bottom") or "bottom"
        )
        current.reduce_motion = bool(getattr(config, "reduce_motion", False))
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
        self._apply_sidebar_position(current.sidebar.position)
        self._apply_panel_position(current.sidebar.panel_position)
        self._apply_activity_bar_position(getattr(current.sidebar, "activity_bar_position", "left"))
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

    def _save_sidebar_state(self, cfg) -> None:
        """Persist sidebar visibility, widths, active views and collapse state."""
        sidebar = getattr(cfg, "sidebar", None)
        if sidebar is None:
            return
        explorer_dock = getattr(self, "explorer_dock", None)
        chat_dock = getattr(self, "chat_dock", None)
        panel_dock = getattr(self, "terminal_dock", None)
        if explorer_dock is not None:
            sidebar.explorer_visible = bool(explorer_dock.isVisible())
            if explorer_dock.width() > 0:
                sidebar.explorer_width = explorer_dock.width()
            sidebar.explorer_view = self.explorer_panel.current_tab()
        if chat_dock is not None:
            sidebar.agent_visible = bool(chat_dock.isVisible())
            if chat_dock.width() > 0:
                sidebar.agent_width = chat_dock.width()
        if panel_dock is not None:
            sidebar.panel_visible = bool(panel_dock.isVisible())
            if panel_dock.height() > 0:
                sidebar.panel_height = panel_dock.height()
            tabs = getattr(self, "_panel_tabs", None)
            if tabs is not None:
                sidebar.panel_view = tabs.tabText(tabs.currentIndex()) or "Problems"
        stack = getattr(self.chat_panel, "sidebar_stack", None)
        if stack is not None:
            sidebar.agent_inner_visible = bool(stack.isVisible())
        view = self.chat_panel.current_sidebar_view()
        sidebar.agent_inner_view = view if view in ("chats", "plan") else "chats"
        open_editors = getattr(self, "open_editors", None)
        if open_editors is not None and hasattr(open_editors, "is_collapsed"):
            sidebar.open_editors_collapsed = bool(open_editors.is_collapsed())
        sessions = getattr(self, "sessions_sidebar", None)
        if sessions is not None and hasattr(sessions, "persisted_state"):
            groups, minimap = sessions.persisted_state()
            sidebar.sessions_collapsed_groups = list(groups)
            sidebar.sessions_minimap_visible = bool(minimap)

    def _persist_sessions_sidebar_state(self) -> None:
        """Write the sessions rail's collapsed groups and minimap preference."""
        try:
            cfg = self.state.config_service.config
            sidebar = getattr(cfg, "sidebar", None)
            sessions = getattr(self, "sessions_sidebar", None)
            if sidebar is None or sessions is None or not hasattr(sessions, "persisted_state"):
                return
            groups, minimap = sessions.persisted_state()
            sidebar.sessions_collapsed_groups = list(groups)
            sidebar.sessions_minimap_visible = bool(minimap)
            self.state.config_service.save()
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        try:
            for widget in (
                self,
                getattr(self, "chat_panel", None),
                getattr(getattr(self, "workspace_stack", None), "currentWidget", lambda: None)(),
                getattr(getattr(self, "_panel_tabs", None), "currentWidget", lambda: None)(),
            ):
                if widget is not None:
                    stop_animation(widget)
            for key in (
                "_panel_reveal",
                "_dock_reveal",
                "_dock_width_anim",
                "_theme_fade",
                "_boot_fade",
            ):
                stop_animation(self, key)
            local_panels = [
                child
                for child in self.findChildren(QWidget)
                if child.__class__.__name__ == "LocalModelsPanel"
            ]
            for panel in local_panels:
                shutdown = getattr(panel, "shutdown", None)
                if callable(shutdown):
                    shutdown()
        except Exception:
            pass
        cfg = self.state.config_service.config
        cfg.window.width = self.width()
        cfg.window.height = self.height()
        cfg.window.maximized = self.isMaximized()
        self._save_sidebar_state(cfg)
        self.state.config_service.save()
        try:
            self.editor_tabs.save_group_sessions(self._editor_groups())
        except Exception:
            pass
        if not self.editor_tabs.close_all():
            event.ignore()
            return
        try:
            self.chat_panel._shutdown_kilo_client()
        except Exception:
            pass
        try:
            self.chat_panel._shutdown_git_refresh()
        except Exception:
            pass
        try:
            self.chat_panel.shutdown_coding_workflow()
        except Exception:
            pass
        self.controller.shutdown()
        mcp_manager = getattr(self.state, "mcp_manager", None)
        if mcp_manager is not None:
            try:
                mcp_manager.close()
            except Exception:
                pass
        super().closeEvent(event)
