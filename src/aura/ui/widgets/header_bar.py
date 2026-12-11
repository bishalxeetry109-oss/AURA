"""Application header: identity, project, search, status and quick actions.

Mimics the compact top bar of modern AI IDEs. Every control is wired to a real
action; nothing here is decorative except the brand mark.
"""
from __future__ import annotations

from aura.branding import APP_NAME, APP_TAGLINE, APP_TAGLINE_CYBER
from aura.ui.qt import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    Qt,
    QToolButton,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import PANEL


class _SearchField(QLineEdit):
    """Read-only search affordance that opens the command palette on click."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit()
        super().mousePressEvent(event)


class HeaderBar(QFrame):
    search_requested = Signal()
    palette_requested = Signal()
    settings_requested = Signal()
    theme_cycled = Signal()  # 3-way theme cycle: dark → light → system → dark
    view_changed = Signal(str)  # Navigation: workspace/editor/spatial/models/sessions
    context_toggled = Signal()  # Toggle context inspector panel
    open_folder_requested = Signal()
    project_selected = Signal(str)
    model_requested = Signal()
    permission_mode_changed = Signal(str)
    sidebar_toggled = Signal()
    provider_health_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("appHeader")
        self.setFixedHeight(PANEL["toolbar"])
        self._active_view = "workspace"  # Track active navigation view
        self._current_theme = "dark"  # Track current theme for cycling
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(24)

        # Zone 1: Brand button (clickable, navigates to workspace)
        brand_btn = QPushButton()
        brand_btn.setObjectName("kali-brand-btn")
        brand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        brand_layout = QHBoxLayout()
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(10)
        
        logo = QLabel("K")
        logo.setObjectName("brandMark")
        logo.setFixedSize(24, 24)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_layout.addWidget(logo)
        
        word = QLabel(APP_NAME)
        word.setObjectName("brandWord")
        word.setToolTip(APP_TAGLINE)
        brand_layout.addWidget(word)
        
        brand_btn.setLayout(brand_layout)
        brand_btn.clicked.connect(lambda: self._switch_view("workspace"))
        layout.addWidget(brand_btn)

        # Zone 2: Navigation tabs
        nav_container = QWidget()
        nav_container.setObjectName("kali-nav-container")
        nav_layout = QHBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 0, 0)
        nav_layout.setSpacing(24)
        
        self._nav_buttons = {}
        nav_items = [
            ("workspace", "Workspace"),
            ("editor", "Editor"),
            ("spatial", "3D Spatial"),
            ("models", "Ollama & Kilo"),
            ("sessions", "Sessions"),
        ]
        
        for view_id, label in nav_items:
            btn = QPushButton(label)
            btn.setObjectName(f"kali-nav-btn-{view_id}")
            btn.setProperty("active", view_id == self._active_view)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, v=view_id: self._switch_view(v))
            nav_layout.addWidget(btn)
            self._nav_buttons[view_id] = btn
        
        layout.addWidget(nav_container, 1)

        # Zone 3: Right controls
        layout.addStretch(1)

        # Context toggle button (only visible in workspace view)
        self.context_btn = QPushButton()
        self.context_btn.setObjectName("kali-context-toggle-btn")
        self.context_btn.setText("⊟ Context")
        self.context_btn.setToolTip("Show Context & Checks panel")
        self.context_btn.setProperty("active", False)
        self.context_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.context_btn.clicked.connect(self._on_context_toggle)
        layout.addWidget(self.context_btn)

        # 3-way theme switcher
        self.theme_btn = QToolButton()
        self.theme_btn.setObjectName("kali-btn-icon-3d")
        self.theme_btn.setToolTip("Theme: Dark (click for Light)")
        self.theme_btn.setText("☾")  # Moon for dark
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self._cycle_theme)
        layout.addWidget(self.theme_btn)

        # Command palette button
        palette_btn = QPushButton()
        palette_btn.setObjectName("kali-btn-secondary-3d")
        palette_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        palette_layout = QHBoxLayout()
        palette_layout.setContentsMargins(12, 6, 12, 6)
        palette_layout.setSpacing(8)
        
        cmd_icon = QLabel("⌘")
        cmd_icon.setObjectName("kali-icon-muted")
        palette_layout.addWidget(cmd_icon)
        
        cmd_label = QLabel("Command Palette")
        palette_layout.addWidget(cmd_label)
        
        cmd_hint = QLabel("Ctrl+K")
        cmd_hint.setObjectName("kali-text-faint")
        palette_layout.addWidget(cmd_hint)
        
        palette_btn.setLayout(palette_layout)
        palette_btn.clicked.connect(self.palette_requested.emit)
        layout.addWidget(palette_btn)

    def _switch_view(self, view_id: str) -> None:
        """Switch active navigation view and update button states."""
        if view_id == self._active_view:
            return
        
        # Update old button
        if self._active_view in self._nav_buttons:
            old_btn = self._nav_buttons[self._active_view]
            old_btn.setProperty("active", False)
            old_btn.style().unpolish(old_btn)
            old_btn.style().polish(old_btn)
        
        # Update new button
        self._active_view = view_id
        if view_id in self._nav_buttons:
            new_btn = self._nav_buttons[view_id]
            new_btn.setProperty("active", True)
            new_btn.style().unpolish(new_btn)
            new_btn.style().polish(new_btn)
        
        # Toggle context button visibility (only show in workspace view)
        self.context_btn.setVisible(view_id == "workspace")
        
        self.view_changed.emit(view_id)

    def _on_context_toggle(self) -> None:
        """Toggle context inspector and update button state."""
        is_active = self.context_btn.property("active")
        new_state = not is_active
        self.context_btn.setProperty("active", new_state)
        self.context_btn.setToolTip(
            "Hide Context & Checks panel" if new_state else "Show Context & Checks panel"
        )
        self.context_btn.style().unpolish(self.context_btn)
        self.context_btn.style().polish(self.context_btn)
        self.context_toggled.emit()

    def _cycle_theme(self) -> None:
        """Cycle through dark → light → system → dark."""
        cycle_map = {
            "dark": ("light", "☀", "Theme: Light (click for System)"),
            "light": ("system", "⚙", "Theme: System (click for Dark)"),
            "system": ("dark", "☾", "Theme: Dark (click for Light)"),
        }
        
        next_theme, icon, tooltip = cycle_map.get(
            self._current_theme, ("dark", "☾", "Theme: Dark (click for Light)")
        )
        
        self._current_theme = next_theme
        self.theme_btn.setText(icon)
        self.theme_btn.setToolTip(tooltip)
        self.theme_cycled.emit()

    # -- state ---------------------------------------------------------
    def set_active_view(self, view_id: str) -> None:
        """Programmatically set the active navigation view."""
        self._switch_view(view_id)

    def set_context_visible(self, visible: bool) -> None:
        """Update context button state without emitting signal."""
        self.context_btn.setProperty("active", visible)
        self.context_btn.setToolTip(
            "Hide Context & Checks panel" if visible else "Show Context & Checks panel"
        )
        self.context_btn.style().unpolish(self.context_btn)
        self.context_btn.style().polish(self.context_btn)

    def set_project(self, name: str, recents: list[str] | None = None) -> None:
        # Deprecated - kept for compatibility but not displayed in new design
        pass

    def set_model(self, text: str) -> None:
        # Deprecated - moved to models view
        pass

    def set_provider_health(self, healthy: bool, detail: str = "") -> None:
        # Deprecated - moved to models view
        pass

    def set_provider_health_checking(self) -> None:
        # Deprecated - moved to models view
        pass

    def set_permission_mode(self, mode: str) -> None:
        # Deprecated - moved to settings
        pass

    def set_agent_status(self, text: str) -> None:
        # Deprecated - status moved to chat panel
        pass

    def set_theme(self, theme: str) -> None:
        """Update theme state and button appearance."""
        theme = theme.lower()
        if theme not in ("dark", "light", "system"):
            theme = "dark"
        
        self._current_theme = theme
        
        icon_map = {
            "dark": "☾",  # Moon
            "light": "☀",  # Sun
            "system": "⚙",  # Monitor/System icon
        }
        
        tooltip_map = {
            "dark": "Theme: Dark (click for Light)",
            "light": "Theme: Light (click for System)",
            "system": "Theme: System (click for Dark)",
        }
        
        self.theme_btn.setText(icon_map.get(theme, "☾"))
        self.theme_btn.setToolTip(tooltip_map.get(theme, "Theme: Dark"))
        
        # Update brand tagline based on theme
        word = self.findChild(QLabel, "brandWord")
        if word:
            if theme == "cyber":
                word.setToolTip(APP_TAGLINE_CYBER)
            else:
                word.setToolTip(APP_TAGLINE)
