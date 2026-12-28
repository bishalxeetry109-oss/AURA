"""Main application window."""
from __future__ import annotations

import difflib
import time
from pathlib import Path

from aura.branding import APP_DISPLAY_NAME, APP_TAGLINE
from aura.core.config import AppConfig
from aura.core.state import AppState
from aura.ui.dialogs.model_dialog import ModelDialog
from aura.ui.motion import (
    stop_animation,
)
from aura.ui.qt import (
    QApplication,
    QByteArray,
    QDockWidget,
    QFileDialog,
    QIcon,
    QImage,
    QMainWindow,
    QMessageBox,
    QPainter,
    QPixmap,
    QRectF,
    Qt,
    QTimer,
    QWidget,
    Signal,
)
from aura.ui.widgets.command_palette import CommandPalette, QuickOpenDialog
from aura.ui.widgets.diff_review import ChangeSetReviewDialog, DiffReviewDialog
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT, TAB_SEARCH
from aura.ui.widgets.main_window_actions import MainWindowActionsMixin
from aura.ui.widgets.main_window_ai_actions import MainWindowAIActionsMixin
from aura.ui.widgets.main_window_automation import MainWindowAutomationMixin
from aura.ui.widgets.main_window_build import MainWindowBuildMixin
from aura.ui.widgets.main_window_chrome import MainWindowChromeMixin
from aura.ui.widgets.main_window_context import MainWindowContextMixin
from aura.ui.widgets.main_window_debug import MainWindowDebugMixin
from aura.ui.widgets.main_window_dock_build import MainWindowDockBuildMixin
from aura.ui.widgets.main_window_docks import MainWindowDocksMixin
from aura.ui.widgets.main_window_editor_commands import MainWindowEditorCommandsMixin
from aura.ui.widgets.main_window_editor_context import MainWindowEditorContextMixin
from aura.ui.widgets.main_window_editor_groups import MainWindowEditorGroupsMixin
from aura.ui.widgets.main_window_editor_status import MainWindowEditorStatusMixin
from aura.ui.widgets.main_window_events import MainWindowEventsMixin
from aura.ui.widgets.main_window_files import MainWindowFilesMixin
from aura.ui.widgets.main_window_layout import MainWindowLayoutMixin
from aura.ui.widgets.main_window_menu import MainWindowMenuMixin
from aura.ui.widgets.main_window_navigation import MainWindowNavigationMixin
from aura.ui.widgets.main_window_options import MainWindowOptionsMixin
from aura.ui.widgets.main_window_panels import MainWindowPanelsMixin
from aura.ui.widgets.main_window_rail import MainWindowRailMixin
from aura.ui.widgets.main_window_shell import MainWindowShellMixin
from aura.ui.widgets.main_window_status import MainWindowStatusMixin
from aura.ui.widgets.main_window_theme import MainWindowThemeMixin
from aura.ui.widgets.main_window_titlebar import MainWindowTitlebarMixin
from aura.ui.widgets.main_window_workspace import MainWindowWorkspaceMixin
from aura.ui.widgets.main_window_workspace_open import MainWindowWorkspaceOpenMixin
from aura.ui.widgets.main_window_workspace_ui import MainWindowWorkspaceUIMixin
from aura.ui.widgets.timeline_view import VersionDiffDialog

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
from aura.ui.theme.tokens import (
    LAYOUT,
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


class MainWindow(
    MainWindowChromeMixin,
    MainWindowEditorGroupsMixin,
    MainWindowDocksMixin,
    MainWindowStatusMixin,
    MainWindowMenuMixin,
    MainWindowLayoutMixin,
    MainWindowRailMixin,
    MainWindowContextMixin,
    MainWindowThemeMixin,
    MainWindowEventsMixin,
    MainWindowAIActionsMixin,
    MainWindowTitlebarMixin,
    MainWindowWorkspaceMixin,
    MainWindowShellMixin,
    MainWindowActionsMixin,
    MainWindowAutomationMixin,
    MainWindowEditorContextMixin,
    MainWindowFilesMixin,
    MainWindowBuildMixin,
    MainWindowWorkspaceUIMixin,
    MainWindowDockBuildMixin,
    MainWindowEditorStatusMixin,
    MainWindowWorkspaceOpenMixin,
    MainWindowPanelsMixin,
    MainWindowDebugMixin,
    MainWindowOptionsMixin,
    MainWindowNavigationMixin,
    MainWindowEditorCommandsMixin,
    QMainWindow,
):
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
        self._mount_foreground_atmosphere()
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

    def _open_modal_with_scrim(self, dialog) -> None:
        """Veil the room while a floating palette is open."""
        scrim = getattr(self, "_depth_scrim", None)
        if scrim is None:
            from aura.ui.widgets.depth_scrim import DepthScrim

            scrim = DepthScrim(self)
            self._depth_scrim = scrim
        scrim.set_animated(bool(getattr(self, "_motion_ok", True)))
        scrim.show_over()
        try:
            dialog.exec()
        finally:
            scrim.close_scrim()

    def show_command_palette(self) -> None:
        cfg = self.state.config_service.config
        palette = self._build_command_palette()
        self._open_modal_with_scrim(palette)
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
            "agent_rename_chat",
            "Agent: Rename Current Chat",
            self.chat_panel.rename_current_session,
            "chat",
        )
        palette.add_command(
            "agent_clear_chat",
            "Agent: Clear Conversation",
            self.chat_panel.clear_chat,
            "chat",
        )
        palette.add_command(
            "agent_jump_latest",
            "Agent: Jump to Latest Message",
            lambda: self.chat_panel._scroll_chat_to_bottom(force=True),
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
            ("sakura", "Sakura"),
            ("obsidian", "Obsidian"),
            ("system", "System"),
        ):
            palette.add_command(
                f"theme_pick_{_theme_key}",
                f"Preferences: Color Theme \u2014 {_theme_label}",
                lambda k=_theme_key: self._switch_theme_from_palette(k),
                "theme",
            )
        palette.add_command(
            "theme_summary",
            "Preferences: Current Theme Summary",
            self._show_theme_summary,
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
        for _depth_key, _depth_label in (
            ("subtle", "Subtle"),
            ("balanced", "Balanced"),
            ("cinematic", "Cinematic"),
        ):
            palette.add_command(
                f"depth_{_depth_key}",
                f"Preferences: Depth Level — {_depth_label}",
                lambda _k=_depth_key: self._set_depth_level(_k),
                "theme",
            )
        palette.add_command(
            "depth_cycle",
            "Preferences: Cycle 3D Depth Level",
            self._cycle_depth_level,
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
        self._open_modal_with_scrim(dlg)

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
            "sakura": "Sakura",
            "obsidian": "Obsidian",
        }
        for action in self.theme_group.actions():
            action.setChecked(action.text() == theme_labels.get(cfg.theme))
        depth_group = getattr(self, "_depth_level_group", None)
        if depth_group is not None:
            for action in depth_group.actions():
                action.setChecked(action.data() == cfg.depth_level)
        self._refresh_hero_recents()
        self._sync_editor_toolbar_state()
        self._sync_editor_context()

    def _save_settings(self, config: AppConfig) -> None:
        current = self.state.config_service.config
        current.theme = config.theme
        current.ambient_background = bool(getattr(config, "ambient_background", True))
        current.depth_level = str(getattr(config, "depth_level", "balanced") or "balanced")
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
