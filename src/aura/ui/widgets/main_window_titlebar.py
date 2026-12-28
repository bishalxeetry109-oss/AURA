"""Custom title-bar construction for the main window."""
from __future__ import annotations

from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSize,
    QSizePolicy,
    Qt,
    QToolButton,
)
from aura.ui.widgets.command_capsule import CommandCapsule
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.titlebar_controls import WindowControlButton


def _rail_icon(name: str, color: str = ""):
    from aura.ui.main_window import _rail_icon as impl

    return impl(name, color)


class MainWindowTitlebarMixin:
    def _build_titlebar(self) -> None:
        """VS Code-style title strip: command center + window controls.

        Mounted in the menu bar's top-right corner so the whole window shares
        one 32 px chrome row (menus on the left, command center and window
        controls on the far right) that spans above the editor and both docks.
        """
        self.titlebar.setFixedHeight(32)

        lay = QHBoxLayout(self.titlebar)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(8)
        lay.addStretch(1)

        # VS Code-style layout controls: toggle the side bar, bottom panel and
        # agent dock without leaving the title bar.
        self._title_layout_buttons: list[tuple[QToolButton, str]] = []

        def layout_toggle(icon_name: str, tip: str, callback) -> QToolButton:
            btn = QToolButton(self.titlebar)
            btn.setObjectName("titleLayoutButton")
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setCheckable(True)
            btn.setAutoRaise(True)
            btn.setFixedSize(26, 24)
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            icon = _rail_icon(icon_name, self._rail_icon_color())
            if icon.isNull():
                icon = ui_icon(icon_name, self._rail_icon_color(), size=14)
            if not icon.isNull():
                btn.setIcon(icon)
                try:
                    from aura.ui.motion import attach_hover_lift

                    attach_hover_lift(btn, base=14, lift=2)
                except Exception:
                    pass
            else:
                btn.setText({"files": "\u25a4", "terminal": "\u25ad", "agent": "\u25c8"}.get(icon_name, "\u2022"))
            btn.clicked.connect(callback)
            self._title_layout_buttons.append((btn, icon_name))
            return btn

        self._title_sidebar_btn = layout_toggle(
            "files", "Toggle Primary Side Bar (Ctrl+B)", self._toggle_explorer_dock
        )
        self._title_panel_btn = layout_toggle(
            "terminal", "Toggle Panel (Ctrl+J)", self._toggle_dock_panel
        )
        self._title_agent_btn = layout_toggle(
            "agent", "Toggle Agent Panel (Ctrl+Alt+B)", self._toggle_chat_dock
        )
        for btn in (self._title_sidebar_btn, self._title_panel_btn, self._title_agent_btn):
            lay.addWidget(btn)

        self._title_layout_menu_btn = QToolButton(self.titlebar)
        self._title_layout_menu_btn.setObjectName("titleLayoutButton")
        self._title_layout_menu_btn.setText("\u25be")
        self._title_layout_menu_btn.setToolTip("Layout presets")
        self._title_layout_menu_btn.setAccessibleName("Layout presets")
        self._title_layout_menu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title_layout_menu_btn.setFixedSize(22, 24)
        self._title_layout_menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        layout_menu = QMenu(self._title_layout_menu_btn)
        for preset_key, preset_label in self._LAYOUT_PRESETS:
            preset_action = layout_menu.addAction(preset_label)
            preset_action.triggered.connect(
                lambda _checked=False, k=preset_key: self._apply_layout_preset(k)
            )
        self._title_layout_menu_btn.setMenu(layout_menu)
        lay.addWidget(self._title_layout_menu_btn)
        lay.addSpacing(4)

        self.title_project_chip = QToolButton(self.titlebar)
        self.title_project_chip.setObjectName("titleProjectChip")
        self.title_project_chip.setText("No folder")
        self.title_project_chip.setToolTip("Workspace switcher — open a folder or recent project")
        self.title_project_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_project_chip.setFixedHeight(22)
        self.title_project_chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.title_project_chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._title_project_menu = QMenu(self.title_project_chip)
        self._title_project_menu.aboutToShow.connect(self._rebuild_title_project_menu)
        self.title_project_chip.setMenu(self._title_project_menu)
        lay.addWidget(self.title_project_chip)
        lay.addSpacing(2)

        # Agent connection + current model + settings access (UI-02 title bar).
        self.title_status_chip = QToolButton(self.titlebar)
        self.title_status_chip.setObjectName("titleStatusChip")
        self.title_status_chip.setText("\u25cf Agent")
        self.title_status_chip.setToolTip("Agent connection state — click to toggle the agent panel")
        self.title_status_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_status_chip.setFixedHeight(22)
        self.title_status_chip.clicked.connect(self._toggle_chat_dock)
        lay.addWidget(self.title_status_chip)

        self.title_model_chip = QToolButton(self.titlebar)
        self.title_model_chip.setObjectName("titleStatusChip")
        self.title_model_chip.setText(self._model_status_text())
        self.title_model_chip.setToolTip("Current AI model — click to open Models")
        self.title_model_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_model_chip.setFixedHeight(22)
        self.title_model_chip.clicked.connect(lambda: self._select_workspace("models"))
        lay.addWidget(self.title_model_chip)

        self.title_settings_btn = layout_toggle(
            "settings", "Settings", lambda: self._select_workspace("settings")
        )
        lay.addWidget(self.title_settings_btn)
        lay.addSpacing(2)

        # VS Code-style command center: mounted as a centre overlay on the
        # menu bar by _mount_command_center (see _build_menu). A painted
        # float-glass capsule: shadow, lit lip, sweep and pointer glow.
        self.command_center = CommandCapsule()
        self.command_center.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.command_center.setMinimumWidth(220)
        self.command_center.setMaximumWidth(300)
        self.command_center.setFixedHeight(22)
        self.command_center.setText("⌕  Search files or run a command")
        self.command_center.setToolTip("Search files and run commands (Ctrl+K)")
        self.command_center.setAccessibleName("Command center")
        self.command_center.clicked.connect(self.show_command_palette)
        self._command_keycap = QLabel("Ctrl K", self.command_center)
        self._command_keycap.setObjectName("commandCenterKey")
        self._command_keycap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._command_keycap.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._command_keycap.setFixedHeight(16)

        self.btn_min = WindowControlButton()
        self.btn_min.setObjectName("kali-win-btn")
        self.btn_min.setToolTip("Minimize")
        self.btn_min.setAccessibleName("Minimize window")
        self.btn_min.clicked.connect(self.showMinimized)
        lay.addWidget(self.btn_min)

        self.btn_max = WindowControlButton()
        self.btn_max.setObjectName("kali-win-btn")
        self.btn_max.setToolTip("Maximize")
        self.btn_max.setAccessibleName("Maximize window")
        self.btn_max.clicked.connect(self._toggle_maximize)
        lay.addWidget(self.btn_max)

        self.btn_close = WindowControlButton()
        self.btn_close.setObjectName("kali-win-close")
        self.btn_close.setToolTip("Close")
        self.btn_close.setAccessibleName("Close window")
        self.btn_close.clicked.connect(self.close)
        lay.addWidget(self.btn_close)

        self._refresh_window_control_icons()
        try:
            self.windowStateChanged.connect(lambda _state: self._refresh_window_control_icons())
        except Exception:
            pass
        self.titlebar.raise_()
        ChromePointerLight(self.titlebar, getattr(self, "_tokens", None))

    _LAYOUT_PRESETS: tuple[tuple[str, str], ...] = (
        ("default", "Default (explorer + agent)"),
        ("editor", "Editor focus"),
        ("review", "Review changes"),
        ("debug", "Debug session"),
        ("terminal", "Terminal workspace"),
    )
