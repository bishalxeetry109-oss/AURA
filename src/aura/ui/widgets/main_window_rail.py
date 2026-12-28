"""Activity rail construction and workspace navigation for the main window."""
from __future__ import annotations

from typing import Any

from aura.ui.motion import fade_in
from aura.ui.qt import QFrame, QLabel, QSize, Qt, QToolBar, QToolButton, QWidget
from aura.ui.theme.tokens import PANEL, active_tokens, resolve_theme, tokens_for
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.sidebar_3d import RailActiveIndicator, RailButton3D
from aura.ui.widgets.workspace_stage import WorkspaceStage

_RAIL_ICON_GLYPHS = {
    "agent": "◈", "files": "▣", "search": "⌕", "git": "⑂", "plan": "☰",
    "models": "◉", "history": "≡", "palette": "⌘", "theme": "◐",
    "privacy": "⛨", "settings": "⚙", "debug": "▷", "extensions": "⊞",
    "testing": "✓",
}


def _rail_icon(name: str, color: str = ""):
    from aura.ui.main_window import _rail_icon as impl

    return impl(name, color)


class MainWindowRailMixin:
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
        ChromePointerLight(rail, getattr(self, "_tokens", None))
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

        self._rail_indicator = RailActiveIndicator(rail, getattr(self, "_tokens", None))
        for btn in rail.findChildren(RailButton3D):
            btn.set_active_bar_visible(False)
            btn.toggled.connect(lambda checked, b=btn: self._on_rail_button_toggled(b, checked))
        self._rail_indicator.track(self._active_rail_button(), animate=False)

    def _active_rail_button(self) -> RailButton3D | None:
        rail = getattr(self, "nav_rail", None)
        if rail is None:
            return None
        buttons = rail.findChildren(RailButton3D)
        for btn in buttons:
            if btn.isChecked() and btn.isVisible():
                return btn
        return buttons[0] if buttons else None

    def _on_rail_button_toggled(self, button: RailButton3D, checked: bool) -> None:
        indicator = getattr(self, "_rail_indicator", None)
        if indicator is None:
            return
        if checked:
            indicator.track(button)
        elif indicator.button() is button:
            fallback = self._active_rail_button()
            indicator.track(fallback if fallback is not button else None)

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
        """Fallback cross-fade when the stage is not handling the switch."""
        if isinstance(self.workspace_stack, WorkspaceStage):
            return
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
