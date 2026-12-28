"""Workspace/session navigation and shell action handlers for the main window."""
from __future__ import annotations

from aura.core.permissions import MODE_LABELS, normalize_mode


class MainWindowActionsMixin:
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
        refresh_empty = getattr(self.chat_panel, "refresh_empty_recents", None)
        if callable(refresh_empty):
            refresh_empty()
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
        order = ("dark", "light", "solar", "sakura", "system", "cyber", "cursor", "aurora", "kali", "nord", "obsidian")
        cfg = self.state.config_service.config
        try:
            nxt = order[(order.index(cfg.theme) + 1) % len(order)]
        except ValueError:
            nxt = "dark"
        cfg.theme = nxt
        self.state.config_service.save()
        self._apply_theme()
        try:
            self.statusBar().showMessage(self._theme_summary(nxt), 3200)
        except Exception:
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
