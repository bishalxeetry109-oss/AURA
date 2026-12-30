"""Main application window."""
from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from aura.branding import APP_DISPLAY_NAME
from aura.core.config import AppConfig
from aura.core.state import AppState
from aura.ui.motion import (
    stop_animation,
)
from aura.ui.qt import (
    QDockWidget,
    QFileDialog,
    QIcon,
    QMainWindow,
    QMessageBox,
    Qt,
    QTimer,
    QWidget,
)
from aura.ui.widgets.main_window_actions import MainWindowActionsMixin
from aura.ui.widgets.main_window_ai_actions import MainWindowAIActionsMixin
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
from aura.ui.widgets.main_window_local_models import MainWindowLocalModelsMixin
from aura.ui.widgets.main_window_menu import MainWindowMenuMixin
from aura.ui.widgets.main_window_navigation import MainWindowNavigationMixin
from aura.ui.widgets.main_window_options import MainWindowOptionsMixin
from aura.ui.widgets.main_window_palette import MainWindowPaletteMixin
from aura.ui.widgets.main_window_panels import MainWindowPanelsMixin
from aura.ui.widgets.main_window_rail import MainWindowRailMixin
from aura.ui.widgets.main_window_shell import MainWindowShellMixin
from aura.ui.widgets.main_window_status import MainWindowStatusMixin
from aura.ui.widgets.main_window_theme import MainWindowThemeMixin
from aura.ui.widgets.main_window_titlebar import MainWindowTitlebarMixin
from aura.ui.widgets.main_window_views import MainWindowViewsMixin
from aura.ui.widgets.main_window_workspace import MainWindowWorkspaceMixin
from aura.ui.widgets.main_window_workspace_open import MainWindowWorkspaceOpenMixin
from aura.ui.widgets.main_window_workspace_ui import MainWindowWorkspaceUIMixin

if TYPE_CHECKING:
    from aura.ui.widgets.diff_review import DiffReviewDialog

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
from aura.services.workspace_service import _WorkspaceWatcher  # noqa: F401 (used by tests)
from aura.ui.theme.tokens import (
    LAYOUT,
)

_WINDOW_CONTROL_ICONS: dict[tuple[str, str], QIcon] = {}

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
    MainWindowLocalModelsMixin,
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
    MainWindowViewsMixin,
    MainWindowPaletteMixin,
    QMainWindow,
):
    # Emitted from worker threads when background scans finish.

    def __getattr__(self, name: str):
        # Settings and the model manager are heavy pages most sessions never
        # open; materialise them on first use so startup and theme switches
        # don't restyle ~540 offscreen widgets.
        if name == "settings_workspace":
            value = self._build_settings_workspace()
            self.__dict__["settings_workspace"] = value
            return value
        if name == "local_models_panel":
            value = self._build_local_models_panel()
            self.__dict__["local_models_panel"] = value
            return value
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self.controller = ApplicationController(state)
        self.workspace_service = self.controller.workspace_service
        self.provider_health_service = self.controller.provider_health_service
        self.change_proposal_service = getattr(
            self.controller, "change_proposal_service", None
        )
        self.change_set_service = getattr(self.controller, "change_set_service", None)
        self.coordinator = self.controller.agent_coordinator
        self.task_manager = self.controller.tasks
        self._diff_review_dialog: DiffReviewDialog | None = None
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setMinimumSize(LAYOUT["min_window_width"], LAYOUT["min_window_height"])
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self._drag_pos = None
        self._current_workspace = "editor"
        self._settings_dock_visibility: dict[QDockWidget, bool] | None = None
        self._settings_return_workspace = "agent"
        self._page_dock_visibility: dict[QDockWidget, bool] | None = None
        self.resize(state.config_service.config.window.width, state.config_service.config.window.height)
        self.workspace_service.files_changed.connect(self._on_workspace_files_changed)
        self.provider_health_service.completed.connect(self._on_provider_health_result)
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
        self._shell_sized = False
        if state.config_service.config.window.maximized:
            self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self.statusBar().showMessage("Ready", 3000)
        # Probe provider health after the window is shown so the health chip
        # reflects the real connection state from the start.
        QTimer.singleShot(500, self, self._boot_provider_health_probe)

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
        from aura.ui.widgets.command_palette import QuickOpenDialog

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
        from aura.ui.dialogs.model_dialog import ModelDialog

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
        current.kilo.prewarm = bool(getattr(getattr(config, "kilo", None), "prewarm", True))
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
        from aura.ui.widgets.about_dialog import AboutDialog

        dialog = AboutDialog(self, getattr(self, "_tokens", None))
        dialog.exec()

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
        super().closeEvent(event)
