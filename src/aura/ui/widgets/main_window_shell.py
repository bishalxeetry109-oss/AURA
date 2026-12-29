"""Shell lifecycle, sizing and ambient motion for the main window."""
from __future__ import annotations

import time
from pathlib import Path

from aura.ui.motion import fade_window
from aura.ui.qt import QApplication, QCursor, QDockWidget, Qt, QTimer
from aura.ui.theme.tokens import BREAKPOINTS, PANEL
from aura.ui.widgets.living_chrome import ChromePointerLight


class MainWindowShellMixin:
    def _apply_window_icon(self) -> None:
        assets = Path(__file__).absolute().parents[1] / "assets"
        candidates = (assets / "images" / "kali-icon.ico", assets / "images" / "kali-icon.png", assets / "kali.svg")
        for icon_path in candidates:
            if not icon_path.exists():
                continue
            try:
                from aura.ui.qt import QIcon

                icon = QIcon(str(icon_path))
                if not icon.isNull():
                    self.setWindowIcon(icon)
                    return
            except Exception:
                continue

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
        foreground = getattr(self, "foreground_atmosphere", None)
        if foreground is not None:
            foreground.follow_host()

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
            try:
                from aura.ui.widgets.scroll_focus import install_scroll_pulse_filter

                install_scroll_pulse_filter()
            except Exception:
                pass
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

    def _sync_aurora(self) -> None:
        """Run the live aurora clock only while visible, focused and motion is allowed."""
        timer = getattr(self, "_aurora_timer", None)
        if timer is None:
            return
        live = bool(
            getattr(self, "_ambient_enabled", True)
            and getattr(self, "_motion_ok", True)
            and getattr(self, "_window_active", True)
        )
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
        # Skip the ambient repaint while the person is typing or clicking.
        from aura.ui.motion import input_recently_active

        if input_recently_active():
            return
        # Keep streaming replies smooth on ARM64: hold the last ambient frame
        # and pause the welcome hero clocks while the agent is generating.
        foreground = getattr(self, "foreground_atmosphere", None)
        if self._agent_busy():
            if not getattr(self, "_hero_motion_paused", False):
                self._hero_motion_paused = True
                for group in self._editor_groups():
                    group.set_motion_enabled(False)
            if foreground is not None:
                foreground.set_working(True)
                foreground.set_phase(
                    time.monotonic() - self._aurora_started,
                    (0.0, 0.0),
                    getattr(self, "_ambient_intensity", 1.0)
                    * self._depth_scale()
                    * (1.0 - 0.30 * getattr(self, "_inactive_level_value", 0.0)),
                )
            try:
                from aura.ui.widgets.primitives import set_sheen_busy

                set_sheen_busy(True)
            except Exception:
                pass
            return
        try:
            from aura.ui.widgets.primitives import set_sheen_busy

            set_sheen_busy(False)
        except Exception:
            pass
        if getattr(self, "_hero_motion_paused", False):
            self._hero_motion_paused = False
            for group in self._editor_groups():
                group.set_motion_enabled(bool(getattr(self, "_motion_ok", True)))
        self._aurora_phase = time.monotonic() - self._aurora_started
        self._update_ambient_parallax()
        if foreground is not None:
            foreground.set_working(False)
            foreground.set_phase(
                self._aurora_phase,
                getattr(self, "_ambient_parallax", (0.0, 0.0)),
                getattr(self, "_ambient_intensity", 1.0)
                * self._depth_scale()
                * (1.0 - 0.30 * getattr(self, "_inactive_level_value", 0.0)),
            )
        self.update()
        self._tick_chrome_pointer_lights()

    def _tick_chrome_pointer_lights(self) -> None:
        """Drive the shared pointer light on dock and panel headers."""
        pos = QCursor.pos()
        for light in self.findChildren(ChromePointerLight):
            light.tick_pointer(pos)

    def _depth_scale(self) -> float:
        """Scale factor for the live 3D stage from the user's depth level."""
        level = str(getattr(self.state.config_service.config, "depth_level", "balanced") or "balanced").lower()
        return {"subtle": 0.55, "balanced": 1.0, "cinematic": 1.35}.get(level, 1.0)

    def _parallax_strength(self) -> float:
        """Quiet the stage while typing or on narrow workbench layouts."""
        strength = (0.68 if self.width() < 1000 else 1.0) * self._depth_scale()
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
            self._ambient_cursor = (float(local.x()), float(local.y()))
        else:
            target_x, target_y = 0.0, 0.0
            self._ambient_cursor = None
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
