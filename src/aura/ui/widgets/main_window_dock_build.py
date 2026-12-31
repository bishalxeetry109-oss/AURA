"""Dock widget construction for the main window."""
from __future__ import annotations

from aura.ui.qt import (
    QDockWidget,
    QHBoxLayout,
    QLabel,
    Qt,
    QTabWidget,
    QToolButton,
    QWidget,
)
from aura.ui.theme.tokens import PANEL
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.panel_tab_bar import PanelTabBar
from aura.ui.widgets.titlebar_controls import PanelControlButton


class MainWindowDockBuildMixin:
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
        panel_tabs.setTabBar(PanelTabBar(panel_tabs))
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
            btn = PanelControlButton(corner)
            btn.setObjectName("dockTitleButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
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
        ChromePointerLight(panel_tabs.tabBar(), getattr(self, "_tokens", None))
        panel_tabs.currentChanged.connect(lambda _i: self._sync_panel_title(panel_tabs))
        panel_tabs.currentChanged.connect(self._fade_panel_tab)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.terminal_dock)
        self.terminal_dock.setMinimumHeight(150)
        self.terminal_dock.resize(self.width() or 1400, 200)
        self._apply_sidebar_position()
        self._apply_panel_position()
        self._apply_activity_bar_position()
