"""Dock and panel visibility/animation behavior for the main window."""
from __future__ import annotations

from collections.abc import Callable

from aura.ui.motion import animate_property, fade_in
from aura.ui.qt import (
    QDockWidget,
    QEasingCurve,
    QHBoxLayout,
    QPoint,
    QPropertyAnimation,
    Qt,
    QTabWidget,
    QTimer,
    QToolButton,
    QVariantAnimation,
    QWidget,
)
from aura.ui.theme.tokens import BREAKPOINTS, PANEL
from aura.ui.widgets.dock_motion import DockEnterSettle, DockExitGhost
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight, DockRevealWash
from aura.ui.widgets.rail_header import RailHeaderSlab
from aura.ui.widgets.titlebar_controls import PanelControlButton


class MainWindowDocksMixin:
    def _build_dock_titlebar(
        self,
        dock: QDockWidget,
        label_widget: QWidget,
        tip: str,
        toggle_cb: Callable[[], None],
        extra_buttons: list[tuple[str, str, Callable[[], None]]] | None = None,
    ) -> None:
        title_bar = RailHeaderSlab()
        title_bar.setObjectName("dockTitleBar")
        lay = QHBoxLayout(title_bar)
        lay.setContentsMargins(10, 0, 6, 0)
        lay.setSpacing(6)
        lay.addWidget(label_widget)
        lay.addStretch(1)

        def title_button(icon_name: str, glyph: str, button_tip: str, callback) -> QToolButton:
            button = PanelControlButton(title_bar)
            button.setObjectName("dockTitleButton")
            button.setToolTip(button_tip)
            button.setAccessibleName(button_tip)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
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
        ChromePointerLight(title_bar, getattr(self, "_tokens", None))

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
            self._choreograph_dock_exit(self.terminal_dock)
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
            DockRevealWash(
                dock,
                self._dock_reveal_edge(dock),
                getattr(self, "_tokens", None),
                280,
                theme=getattr(self, "_theme_name", "dark"),
                depth_scale=self._depth_scale(),
            ).start()
        except Exception:
            pass

    def _dock_reveal_edge(self, dock) -> str:
        """Side of ``dock`` that faces the workplane (where the light rides)."""
        if dock is getattr(self, "explorer_dock", None):
            sidebar = getattr(getattr(self.state.config_service.config, "sidebar", None), "position", "left")
            return "left" if str(sidebar).lower() == "right" else "right"
        if dock is getattr(self, "terminal_dock", None):
            try:
                area = self.dockWidgetArea(dock)
                if area == Qt.DockWidgetArea.RightDockWidgetArea:
                    return "left"
                if area == Qt.DockWidgetArea.LeftDockWidgetArea:
                    return "right"
                if area == Qt.DockWidgetArea.TopDockWidgetArea:
                    return "bottom"
            except Exception:
                pass
            return "top"
        return "left"

    def _dock_exit_side(self, dock) -> str:
        """Screen-edge side a dock should recede toward when it closes."""
        edge = self._dock_reveal_edge(dock)
        return {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}.get(
            edge, "left"
        )

    def _choreograph_dock_exit(self, dock) -> None:
        """Float a snapshot of ``dock`` out while the real dock hides at once."""
        if dock is None or not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        try:
            if not dock.isVisible() or dock.width() < 8 or dock.height() < 8:
                return
            pixmap = dock.grab()
            top_left = dock.mapTo(self, QPoint(0, 0))
        except RuntimeError:
            return
        if pixmap.isNull():
            return
        ghost = DockExitGhost(
            self,
            pixmap,
            top_left,
            self._dock_exit_side(dock),
            getattr(self, "_tokens", None),
            190,
        )
        self._dock_exit_ghost = ghost
        self._dock_exit_ghosts = getattr(self, "_dock_exit_ghosts", [])
        self._dock_exit_ghosts.append(ghost)
        ghost.destroyed.connect(
            lambda *_args, g=ghost: self._dock_exit_ghosts.remove(g)
            if g in getattr(self, "_dock_exit_ghosts", [])
            else None
        )
        ghost.start()

    def _dock_enter_settle(self, dock) -> None:
        """Settle a freshly opened dock with a brief scale-into-place snapshot."""
        if dock is None or not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        try:
            if not dock.isVisible() or dock.width() < 8 or dock.height() < 8:
                return
        except RuntimeError:
            return
        settle = DockEnterSettle(
            dock, self._dock_exit_side(dock), getattr(self, "_tokens", None), 180
        )
        self._dock_enter_settle_widget = settle
        settle.start()

    def _finish_panel_reveal(self, dock, setter, floor) -> None:
        try:
            dock.setMaximumWidth(16777215)
            dock.setMaximumHeight(16777215)
            setter(floor)
        except RuntimeError:
            pass
        self._dock_enter_settle(dock)

    def _restore_docks_after_panel(self) -> None:
        """Re-show only the side docks that were open before panel maximize."""
        restore = getattr(self, "_panel_restore_docks", None) or {}
        if restore.get("explorer", True):
            self.explorer_dock.show()
            QTimer.singleShot(0, self, lambda: self._dock_enter_settle(self.explorer_dock))
        if restore.get("agent", True):
            self.chat_dock.show()
            QTimer.singleShot(0, self, lambda: self._dock_enter_settle(self.chat_dock))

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
                on_finished=lambda: self._finish_dock_reveal(dock, minimum_width),
            )
            DockRevealWash(
                dock,
                self._dock_reveal_edge(dock),
                getattr(self, "_tokens", None),
                270,
                theme=getattr(self, "_theme_name", "dark"),
                depth_scale=self._depth_scale(),
            ).start()
        except Exception:
            pass

    def _finish_dock_reveal(self, dock, minimum_width: int) -> None:
        self._release_dock_width(dock, minimum_width)
        self._dock_enter_settle(dock)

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
            if not show:
                self._choreograph_dock_exit(dock)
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
            if not visible:
                self._choreograph_dock_exit(dock)
            dock.setVisible(visible)
            self._mark_dock_user_choice("agent", visible)
            if visible and getattr(self, "_motion_ok", True) and self.isVisible():
                DockRevealWash(
                    dock,
                    "left",
                    getattr(self, "_tokens", None),
                    250,
                    theme=getattr(self, "_theme_name", "dark"),
                    depth_scale=self._depth_scale(),
                ).start()
                QTimer.singleShot(0, self, lambda target_dock=dock: self._dock_enter_settle(target_dock))
            self._sync_dock_rail()

    def _show_explorer_dock(self, visible: bool) -> None:
        dock = getattr(self, "explorer_dock", None)
        if dock is not None:
            was_visible = dock.isVisible()
            if was_visible and not visible:
                self._choreograph_dock_exit(dock)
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
            was_visible = dock.isVisible()
            if was_visible and not visible:
                self._choreograph_dock_exit(dock)
            dock.setVisible(visible)
            self._mark_dock_user_choice("agent", visible)
            if visible and not was_visible and getattr(self, "_motion_ok", True) and self.isVisible():
                DockRevealWash(
                    dock,
                    "left",
                    getattr(self, "_tokens", None),
                    250,
                    theme=getattr(self, "_theme_name", "dark"),
                    depth_scale=self._depth_scale(),
                ).start()
                QTimer.singleShot(0, self, lambda target_dock=dock: self._dock_enter_settle(target_dock))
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
