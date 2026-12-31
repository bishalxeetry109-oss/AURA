"""Workbench layout preference application for the main window."""
from __future__ import annotations

from aura.ui.qt import Qt, QTimer


class MainWindowLayoutMixin:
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
