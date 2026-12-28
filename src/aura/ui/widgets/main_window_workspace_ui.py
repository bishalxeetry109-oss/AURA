"""Workspace page, header and command-center construction for the main window."""
from __future__ import annotations

from aura.ui.qt import QPoint, QSizePolicy, QVBoxLayout, QWidget
from aura.ui.widgets.session_history import SessionHistoryPage


class MainWindowWorkspaceUIMixin:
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
