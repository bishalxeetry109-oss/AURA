"""Primary widget construction for the main window."""
from __future__ import annotations

from aura.ui.debug_session import NodeDebugSession, PythonDebugSession
from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QKeySequence,
    QMenu,
    Qt,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from aura.ui.widgets.activity_panel import ActivityPanel
from aura.ui.widgets.changes_panel import ChangesPanel
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.checks_panel import ChecksPanel
from aura.ui.widgets.context_sidebar import ContextSidebar
from aura.ui.widgets.debug_console import DebugConsole
from aura.ui.widgets.editor_switcher import EditorSwitcher
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.editor_toolbar import EditorToolbar
from aura.ui.widgets.explorer_panel import ExplorerPanel
from aura.ui.widgets.extensions_view import ExtensionsView
from aura.ui.widgets.git_details_panel import GitDetailsPanel
from aura.ui.widgets.git_panel import GitPanel
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.local_models_panel import LocalModelsPanel
from aura.ui.widgets.notifications import ToastStack
from aura.ui.widgets.open_editors import OpenEditorsView
from aura.ui.widgets.outline_view import OutlineView
from aura.ui.widgets.output_panel import OutputPanel
from aura.ui.widgets.plan_panel import PlanPanel
from aura.ui.widgets.ports_panel import PortsPanel
from aura.ui.widgets.preview_panel import PreviewPanel
from aura.ui.widgets.problems_panel import ProblemsPanel
from aura.ui.widgets.project_explorer import ProjectExplorer
from aura.ui.widgets.run_debug_panel import RunDebugPanel
from aura.ui.widgets.search_panel import SearchPanel
from aura.ui.widgets.settings_workspace import SettingsWorkspace
from aura.ui.widgets.spatial_map import SpatialArchitectureWidget
from aura.ui.widgets.tasks_panel import TasksPanel
from aura.ui.widgets.terminal_panel import TerminalPanel
from aura.ui.widgets.timeline_view import TimelineView
from aura.ui.widgets.workspace_stage import WorkspaceStage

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


class MainWindowBuildMixin:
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
        self._auto_save_timer.setInterval(1500)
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
        self.workspace_stack = WorkspaceStage(self)
        # VS Code parity: split-editor support. Group B stays hidden until
        # the user splits (Ctrl+\ or the View command).
        self.editor_tabs_b = EditorTabs(self, defer_welcome=True)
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
        self.editor_tabs_c = EditorTabs(self, defer_welcome=True)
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
        self.editor_tabs_d = EditorTabs(self, defer_welcome=True)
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
        self.editor_tabs_e = EditorTabs(self, defer_welcome=True)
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
        ChromePointerLight(self.editor_toolbar, getattr(self, "_tokens", None))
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
        self.chat_panel.set_attachment_freshness_provider(self._attachment_fresh_text)
        self.chat_panel.plan_updated.connect(self.plan_panel.set_steps)
        self.plan_panel.execute_requested.connect(self._execute_plan_from_sidebar)
        self.plan_panel.steps_edited.connect(self.chat_panel._apply_plan_steps)
        self.activity_panel = ActivityPanel(self)
        self.preview_panel = PreviewPanel(self)
        self.spatial_widget = SpatialArchitectureWidget(self)
        self.context_sidebar = ContextSidebar(self)
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        self.changes_panel = ChangesPanel(
            self.state.storage,
            root,
            self,
            native_records_provider=self._native_change_records,
        )
        self._build_workspace_pages()
        self._build_status_bar()

    def _native_change_records(self):
        ledger = getattr(getattr(self, "chat_panel", None), "_native_change_ledger", None)
        return list(ledger.records) if ledger is not None else []

    def _build_settings_workspace(self):
        root = getattr(self, "_settings_pending_root", None) or (
            str(self.state.workspace.root) if self.state.workspace.root else None
        )
        workspace = SettingsWorkspace(
            self.state.config_service.config,
            self,
            workspace_root=root,
        )
        workspace.settings_saved.connect(self._save_settings)
        workspace.cancel_requested.connect(self._cancel_settings)
        workspace.model_requested.connect(self.open_model_dialog)
        layout = getattr(self, "_settings_page_layout", None)
        if layout is not None:
            workspace.setParent(self.settings_page)
            workspace.setVisible(True)
            layout.addWidget(workspace, 1)
        tokens = getattr(self, "_tokens", None)
        apply_tokens = getattr(workspace, "apply_tokens", None)
        if tokens and callable(apply_tokens):
            try:
                apply_tokens(tokens, getattr(self, "_motion_ok", True))
            except Exception:
                pass
        return workspace

    def _build_local_models_panel(self):
        panel = LocalModelsPanel(self)
        panel.setObjectName("modelsPagePanel")
        cfg = self.state.config_service.config
        if cfg.ai.base_url:
            panel.set_base_url(cfg.ai.base_url)
        root = getattr(self, "_local_models_pending_root", None) or (
            str(self.state.workspace.root) if self.state.workspace.root else ""
        )
        if root:
            panel.set_workspace_root(root)
        panel.status_changed.connect(self._on_local_models_status)
        panel.model_selected.connect(self._on_local_model_selected)
        panel.base_url_changed.connect(self._on_local_base_url_changed)
        panel.models_discovered.connect(self.chat_panel.set_runtime_models)
        layout = getattr(self, "_models_page_layout", None)
        if layout is not None:
            layout.addWidget(panel)
        tokens = getattr(self, "_tokens", None)
        apply_tokens = getattr(panel, "apply_tokens", None)
        if tokens and callable(apply_tokens):
            try:
                apply_tokens(tokens, getattr(self, "_motion_ok", True))
            except Exception:
                pass
        return panel
