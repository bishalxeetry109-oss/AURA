"""Settings workspace for application preferences."""
from __future__ import annotations

import json

from aura.core.config import AppConfig
from aura.core.permissions import MODE_LABELS, MODES, describe
from aura.ui.motion import fade_in
from aura.ui.qt import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFont,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPainter,
    QPainterPath,
    QPlainTextEdit,
    QPushButton,
    QRectF,
    QScrollArea,
    QSize,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    Qt,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens, muted_color
from aura.ui.widgets.depth_preview import DepthPreview
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.page_header import PageHeader
from aura.ui.widgets.premium_pages import AuroraEmblem, GlassSection, GradientTextLabel
from aura.ui.widgets.sidebar_3d import paint_accent_bar, paint_glass_slab, qcolor, with_alpha
from aura.ui.widgets.theme_picker import AccentPicker, ThemePicker


class _SettingsNavDelegate(QStyledItemDelegate):
    """Paints Settings categories as icon-tiled glass navigation cards."""

    ICON_PAD = 14
    ROW_HEIGHT = 50
    TILE = 28

    _META = {
        "General": ("settings", "Appearance & layout"),
        "Editor": ("file", "Typography & edits"),
        "Terminal": ("terminal", "Shell & profiles"),
        "AI & Usage": ("models", "Providers & budget"),
        "Agent Safety": ("shield", "Approval policy"),
        "MCP Servers": ("extensions", "Tool servers"),
    }

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        return QSize(size.width(), max(self.ROW_HEIGHT, size.height() + 14))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        tokens = active_tokens()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        row = QRectF(option.rect)
        body = paint_glass_slab(
            painter,
            row,
            tokens,
            radius=11.0,
            lift=1.0 if hovered and not selected else 0.0,
            active=selected,
            sheen=0.5 if hovered and not selected else None,
        )
        accent = qcolor(tokens.get("accent"), "#6c94f5")
        muted = qcolor(tokens.get("text_muted"), "#989aa3")
        faint = qcolor(tokens.get("text_faint"), "#82848e")
        text_color = qcolor(tokens.get("text"), "#e8e9ee")
        title = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        icon_name, subtitle = self._META.get(title, ("settings", ""))

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if selected and body.width() > 8:
            paint_accent_bar(painter, body, accent, height_ratio=0.46)

        tile_size = float(self.TILE)
        tile_x = body.left() + 12.0
        tile_y = body.center().y() - tile_size / 2.0
        tile = QRectF(tile_x, tile_y, tile_size, tile_size)
        path = QPainterPath()
        path.addRoundedRect(tile, 8.0, 8.0)
        painter.fillPath(
            path,
            with_alpha(accent if selected else qcolor(tokens.get("surface_alt"), "#1f2026"), 0.22 if selected else 0.9),
        )
        painter.setPen(accent if selected else with_alpha(faint, 0.35))
        painter.drawPath(path)
        icon_tint = (tokens.get("accent_soft") if selected else tokens.get("text_muted")) or "#a0a9bd"
        icon = ui_icon(icon_name, icon_tint, 15)
        if not icon.isNull():
            pixmap = icon.pixmap(15, 15)
            painter.drawPixmap(
                int(tile.center().x() - pixmap.width() / 2),
                int(tile.center().y() - pixmap.height() / 2),
                pixmap,
            )

        text_left = tile.right() + 9.0
        text_width = max(20.0, body.right() - 10.0 - text_left)
        title_font = QFont(option.font)
        title_font.setPointSizeF(9.2)
        title_font.setWeight(QFont.Weight.DemiBold if selected else QFont.Weight.Medium)
        painter.setFont(title_font)
        painter.setPen(text_color if (selected or hovered) else muted)
        title_metrics = painter.fontMetrics()
        title_text = title_metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(text_width))
        if subtitle:
            painter.drawText(
                QRectF(text_left, tile_y - 1.0, text_width, 16.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                title_text,
            )
            sub_font = QFont(option.font)
            sub_font.setPointSizeF(7.4)
            painter.setFont(sub_font)
            painter.setPen(accent if selected else faint)
            sub_metrics = painter.fontMetrics()
            sub_text = sub_metrics.elidedText(subtitle, Qt.TextElideMode.ElideRight, int(text_width))
            painter.drawText(
                QRectF(text_left, tile_y + 13.0, text_width, 14.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                sub_text,
            )
        else:
            painter.drawText(
                QRectF(text_left, body.top(), text_width, body.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                title_text,
            )
        painter.restore()


class SettingsWorkspace(QWidget):
    settings_saved = Signal(object)
    cancel_requested = Signal()
    model_requested = Signal()

    def __init__(
        self,
        config: AppConfig,
        parent: QWidget | None = None,
        mcp_manager=None,
        workspace_root: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._config = config.model_copy(deep=True)
        self._fallback_mcp_manager = mcp_manager
        self._workspace_root = str(workspace_root) if workspace_root else ""
        self._mcp_manager = self._resolve_mcp_manager()
        self._motion_enabled = True
        self._build_ui()
        self.load_config(config)
        if self._mcp_manager is not None:
            self.refresh_mcp_servers()

    def _resolve_mcp_manager(self):
        if self._workspace_root:
            from aura.integrations.mcp_client import mcp_manager_for_workspace

            return mcp_manager_for_workspace(
                self._workspace_root, self._fallback_mcp_manager
            )
        return self._fallback_mcp_manager

    def set_workspace_root(self, root: str | None) -> None:
        """Switch the MCP page to the active project's isolated settings."""
        value = str(root) if root else ""
        if value == self._workspace_root:
            return
        self._workspace_root = value
        self._mcp_manager = self._resolve_mcp_manager()
        if hasattr(self, "mcp_server_list"):
            self.mcp_server_list.clear()
            self.mcp_status.setText("")
            if self._mcp_manager is not None:
                self.refresh_mcp_servers()
                self.mcp_status.setText(
                    f"MCP settings are scoped to {self._workspace_root or 'the global configuration'}."
                )

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(14)

        header = PageHeader(
            "Settings",
            "Configure the editor, agent, and local runtime.",
            icon="settings",
        )
        self.page_header = header
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("settingsSearch")
        self.search_edit.setPlaceholderText("Search settings")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setAccessibleName("Search settings")
        self.search_edit.textChanged.connect(self._apply_search)
        search_icon = ui_icon("search", muted_color(), size=14)
        if not search_icon.isNull():
            self.search_edit.addAction(search_icon, QLineEdit.ActionPosition.LeadingPosition)
        header.actions_layout.addWidget(self.search_edit, 1)

        self.json_toggle = QToolButton()
        self.json_toggle.setObjectName("settingsIconButton")
        self.json_toggle.setCheckable(True)
        self.json_toggle.setText("{ }")
        self.json_toggle.setToolTip("Open Settings (JSON)")
        self.json_toggle.setAccessibleName("Toggle settings JSON editor")
        self.json_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.json_toggle.toggled.connect(self._toggle_json_view)
        header.add_action(self.json_toggle)
        root.addWidget(header)

        self.body_stack = QStackedWidget()
        root.addWidget(self.body_stack, 1)

        form_view = QWidget()
        self._form_view = form_view
        layout = QHBoxLayout(form_view)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)

        self.pages = QStackedWidget()
        self.navigation = QListWidget()
        self.navigation.setObjectName("settingsNavigation")
        self.navigation.setItemDelegate(_SettingsNavDelegate(self.navigation))
        self.navigation.setSpacing(3)
        self.navigation.addItems(["General", "Editor", "Terminal", "AI & Usage", "Agent Safety"])
        self.navigation.setFixedWidth(200)
        self.navigation.currentRowChanged.connect(self._on_nav_changed)
        layout.addWidget(self.navigation)

        content = QVBoxLayout()
        content.setSpacing(14)
        content.addWidget(self.pages, 1)

        self._current_page_idx = 0
        self._rows: list[tuple[int, QFormLayout, QWidget, str]] = []
        self._groups: list[tuple[QLabel, QFormLayout]] = []
        self._search_active = False
        self._pre_search_row = 0

        self._build_general_page()
        self._build_editor_page()
        self._build_terminal_page()
        self._build_ai_page()
        self._build_agent_page()
        if self._mcp_manager is not None:
            self._build_mcp_page()
            self.navigation.addItem("MCP Servers")

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.reset_button = QPushButton("Reset to defaults")
        self.reset_button.setProperty("secondary", True)
        self.reset_button.setToolTip(
            "Reset theme, glass, layout and editor preferences to their defaults"
        )
        self.reset_button.clicked.connect(self._reset_appearance_defaults)
        actions.addWidget(self.reset_button)
        actions.addStretch()
        self.discard_button = QPushButton("Discard")
        self.discard_button.setProperty("secondary", True)
        self.discard_button.clicked.connect(self.cancel_requested.emit)
        actions.addWidget(self.discard_button)
        self.save_button = QPushButton("Save settings")
        self.save_button.setProperty("primary", True)
        self.save_button.clicked.connect(lambda: self.settings_saved.emit(self.updated_config()))
        actions.addWidget(self.save_button)
        content.addLayout(actions)
        layout.addLayout(content, 1)
        self.body_stack.addWidget(form_view)

        # ── Settings (JSON) view ─────────────────────────────────────
        self.json_view = QWidget()
        json_layout = QVBoxLayout(self.json_view)
        json_layout.setContentsMargins(0, 0, 0, 0)
        json_layout.setSpacing(8)
        self.json_editor = QPlainTextEdit()
        self.json_editor.setObjectName("settingsJsonEditor")
        json_font = QFont("JetBrains Mono", 10)
        json_font.setStyleHint(QFont.StyleHint.Monospace)
        self.json_editor.setFont(json_font)
        json_layout.addWidget(self.json_editor, 1)
        json_actions = QHBoxLayout()
        json_actions.setSpacing(8)
        self.json_status = QLabel("")
        self.json_status.setObjectName("mutedLabel")
        self.json_status.setWordWrap(True)
        json_actions.addWidget(self.json_status, 1)
        self.json_format_button = QPushButton("Format")
        self.json_format_button.setProperty("secondary", True)
        self.json_format_button.clicked.connect(self._format_json)
        json_actions.addWidget(self.json_format_button)
        self.json_apply_button = QPushButton("Apply to form")
        self.json_apply_button.setProperty("secondary", True)
        self.json_apply_button.clicked.connect(lambda: self._apply_json())
        json_actions.addWidget(self.json_apply_button)
        self.json_save_button = QPushButton("Save settings")
        self.json_save_button.setProperty("primary", True)
        self.json_save_button.clicked.connect(self._save_json)
        json_actions.addWidget(self.json_save_button)
        json_layout.addLayout(json_actions)
        self.body_stack.addWidget(self.json_view)
        self.body_stack.setCurrentWidget(form_view)

        self.navigation.setCurrentRow(0)

    def _on_nav_changed(self, row: int) -> None:
        self.pages.setCurrentIndex(row)
        page = self.pages.currentWidget()
        if page is not None and getattr(self, "_motion_enabled", True):
            fade_in(page, 160)

    def _add_page(self, title: str, description: str) -> tuple[QWidget, QVBoxLayout]:
        self._current_page_idx = self.pages.count()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setObjectName("settingsScroll")

        page = QFrame()
        page.setObjectName("settingsPage")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(4, 2, 8, 8)
        outer.setSpacing(12)

        icon_name = {
            "General": "settings",
            "Editor": "file",
            "Terminal": "terminal",
            "AI & Usage": "models",
            "Agent Safety": "shield",
            "MCP Servers": "extensions",
        }.get(title, "settings")
        hero = QHBoxLayout()
        hero.setContentsMargins(0, 0, 0, 0)
        hero.setSpacing(12)
        emblem = AuroraEmblem(icon_name, None, size=46, parent=page)
        emblem.set_animated(False)
        hero.addWidget(emblem, 0, Qt.AlignmentFlag.AlignVCenter)
        if not hasattr(self, "_page_emblems"):
            self._page_emblems: list = []
        self._page_emblems.append(emblem)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        heading = GradientTextLabel(title, None, pixel_size=19, parent=page)
        heading.setObjectName("settingsHeading")
        if not hasattr(self, "_page_headings"):
            self._page_headings: list = []
        self._page_headings.append(heading)
        text_col.addWidget(heading)
        summary = QLabel(description)
        summary.setWordWrap(True)
        summary.setObjectName("mutedLabel")
        text_col.addWidget(summary)
        hero.addLayout(text_col, 1)
        outer.addLayout(hero)

        card = GlassSection(parent=page)
        card_layout = card.body_layout
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(8)
        outer.addWidget(card)
        outer.addStretch(1)

        scroll.setWidget(page)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._page_shades = getattr(self, "_page_shades", [])
        self._page_shades.append(ScrollEdgeShade(scroll))
        self.pages.addWidget(scroll)
        return page, card_layout

    def apply_tokens(self, tokens: dict | None = None, animated: bool | None = None) -> None:
        """Re-tint the page hero and category emblems for the active theme."""
        if animated is not None:
            self._motion_enabled = bool(animated)
        header = getattr(self, "page_header", None)
        if header is not None and hasattr(header, "apply_tokens"):
            header.apply_tokens(tokens, animated)
        for emblem in getattr(self, "_page_emblems", []):
            emblem.set_tokens(tokens)
        for heading in getattr(self, "_page_headings", []):
            heading.set_tokens(tokens)
        for section in self.findChildren(GlassSection):
            section.set_tokens(tokens)
            if animated is not None:
                section.set_motion_enabled(animated)

    def _group(self, layout: QVBoxLayout, title: str) -> QFormLayout:
        """Start a titled group of settings rows inside the page card."""
        heading = QLabel(title)
        heading.setObjectName("settingsGroupTitle")
        layout.addWidget(heading)
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        layout.addLayout(form)
        self._groups.append((heading, form))
        return form

    def _form_row(self, form: QFormLayout, label_text: str, field: QWidget, keywords: str = "") -> QLabel:
        """Add a searchable settings row (label + control)."""
        label = QLabel(label_text)
        label.setObjectName("settingLabel")
        label.setWordWrap(True)
        form.addRow(label, field)
        self._rows.append((self._current_page_idx, form, label, f"{label_text} {keywords}".lower()))
        return label

    def _toggle_row(self, form: QFormLayout, label_text: str, toggle: QCheckBox, keywords: str = "") -> QLabel:
        """Boolean setting: the row label names it, the box stays a bare toggle."""
        detail = toggle.text().strip()
        toggle.setText("")
        toggle.setAccessibleName(label_text)
        if detail and not toggle.toolTip():
            toggle.setToolTip(detail)
        return self._form_row(form, label_text, toggle, keywords)

    def _apply_search(self, text: str) -> None:
        """Filter settings rows and categories by a plain substring query."""
        if not hasattr(self, "navigation"):
            return
        query = text.strip().lower()
        if query:
            if not self._search_active:
                self._pre_search_row = self.navigation.currentRow()
                self._search_active = True
        elif self._search_active:
            self._search_active = False
        matched_pages: set[int] = set()
        shown: dict[int, bool] = {}
        for page_idx, form, label, keywords in self._rows:
            visible = not query or query in keywords
            shown[id(label)] = visible
            try:
                form.setRowVisible(label, visible)
            except Exception:
                pass
            if visible:
                matched_pages.add(page_idx)
        for heading, form in self._groups:
            labels = [label for _page, row_form, label, _kw in self._rows if row_form is form]
            heading.setVisible(any(shown.get(id(label)) for label in labels))
        for index in range(self.navigation.count()):
            item = self.navigation.item(index)
            title_match = bool(query) and query in item.text().lower()
            item.setHidden(bool(query) and not (index in matched_pages or title_match))
        if query:
            for index in range(self.navigation.count()):
                if not self.navigation.item(index).isHidden():
                    if self.navigation.currentRow() != index:
                        self.navigation.setCurrentRow(index)
                    break
        elif 0 <= self._pre_search_row < self.navigation.count():
            self.navigation.setCurrentRow(self._pre_search_row)

    # -- JSON view -----------------------------------------------------------
    def _config_json(self) -> str:
        return json.dumps(
            self.updated_config().model_dump(mode="json"),
            indent=2,
            ensure_ascii=False,
            default=str,
        )

    def show_json_view(self, show: bool = True) -> None:
        self.json_toggle.setChecked(bool(show))

    def _toggle_json_view(self, checked: bool) -> None:
        if checked:
            self.json_editor.setPlainText(self._config_json())
            self.json_status.setText("Edit the JSON, then Apply to form or Save settings.")
            self.body_stack.setCurrentWidget(self.json_view)
            self.json_toggle.setToolTip("Back to Settings UI")
            return
        if self._apply_json(show_status=False):
            self.body_stack.setCurrentWidget(self._form_view)
            self.json_toggle.setToolTip("Open Settings (JSON)")
        else:
            self.json_toggle.blockSignals(True)
            self.json_toggle.setChecked(True)
            self.json_toggle.blockSignals(False)

    def _format_json(self) -> None:
        try:
            data = json.loads(self.json_editor.toPlainText())
        except Exception as exc:
            self.json_status.setText(f"Invalid JSON: {exc}")
            return
        self.json_editor.setPlainText(json.dumps(data, indent=2, ensure_ascii=False))
        self.json_status.setText("Formatted.")

    def _apply_json(self, show_status: bool = True) -> bool:
        try:
            data = json.loads(self.json_editor.toPlainText())
            config = AppConfig.model_validate(data)
        except Exception as exc:
            self.json_status.setText(f"Invalid JSON: {exc}")
            return False
        self.load_config(config)
        if show_status:
            self.json_status.setText("Applied to the settings form — Save settings to persist.")
        return True

    def _save_json(self) -> None:
        if self._apply_json(show_status=False):
            self.settings_saved.emit(self.updated_config())

    def _build_general_page(self) -> None:
        _, layout = self._add_page("General", "Appearance and local application preferences.")
        look = self._group(layout, "Look")
        self.theme = QComboBox(self)
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("Light", "light")
        self.theme.addItem("Cyber", "cyber")
        self.theme.addItem("System", "system")
        self.theme.addItem("Cursor", "cursor")
        self.theme.addItem("Aurora", "aurora")
        self.theme.addItem("KALI Glass", "kali")
        self.theme.addItem("Nord", "nord")
        self.theme.addItem("Solar", "solar")
        self.theme.addItem("Sakura", "sakura")
        self.theme.addItem("Obsidian", "obsidian")
        self.theme.hide()
        self.theme_picker = ThemePicker("dark", self)
        self.theme_picker.currentChanged.connect(self._on_theme_picked)
        self.theme_picker.hovered.connect(self._preview_theme_hover)
        self.theme.currentIndexChanged.connect(self._sync_theme_picker)
        self._form_row(
            look,
            "Theme",
            self.theme_picker,
            "appearance color dark light cyber aurora system cursor swatch preview",
        )
        from aura.ui.theme.palettes import ACCENT_PRESETS

        self.accent_color = QComboBox(self)
        for _key, (hex_value, label) in ACCENT_PRESETS.items():
            self.accent_color.addItem(label, hex_value)
        self.accent_color.hide()
        self.accent_picker = AccentPicker("default", self)
        self.accent_picker.currentChanged.connect(self._on_accent_picked)
        self.accent_picker.hovered.connect(self._preview_accent_hover)
        self.accent_color.currentIndexChanged.connect(self._sync_accent_picker)
        self._form_row(
            look,
            "Accent color",
            self.accent_picker,
            "appearance accent color tint blue violet cyan emerald rose amber swatch",
        )
        self.ambient_background = QCheckBox("Ambient canvas background")
        self._toggle_row(
            look,
            "Background",
            self.ambient_background,
            "appearance background ambient gradient canvas glow",
        )
        self.glass_effects = QCheckBox("Glass effects (translucent chrome)")
        self._toggle_row(
            look,
            "Glass",
            self.glass_effects,
            "appearance glass glassmorphic translucent blur frosted depth",
        )
        self.reduce_motion = QCheckBox("Reduce motion")
        self._toggle_row(
            look,
            "Motion",
            self.reduce_motion,
            "appearance motion animation transitions",
        )
        self.depth_level = QComboBox(self)
        self.depth_level.addItem("Subtle", "subtle")
        self.depth_level.addItem("Balanced", "balanced")
        self.depth_level.addItem("Cinematic", "cinematic")
        self._form_row(
            look,
            "3D depth",
            self.depth_level,
            "appearance depth 3d ambient parallax cinematic subtle motion glow",
        )
        self.depth_preview = DepthPreview(str(self.theme.currentData() or "dark"), 1.0, self)
        self._form_row(
            look,
            "Depth preview",
            self.depth_preview,
            "appearance depth 3d preview ambient stage room",
        )
        self.depth_level.currentIndexChanged.connect(self._sync_depth_preview)
        self.reduce_motion.toggled.connect(self._sync_depth_preview)
        self.depth_preview.clicked.connect(self._cycle_depth_level)
        arrange = self._group(layout, "Window layout")
        self.sidebar_position = QComboBox()
        self.sidebar_position.addItem("Left", "left")
        self.sidebar_position.addItem("Right", "right")
        self._form_row(
            arrange,
            "Side bar position",
            self.sidebar_position,
            "appearance layout sidebar explorer left right",
        )
        self.panel_position = QComboBox()
        self.panel_position.addItem("Bottom", "bottom")
        self.panel_position.addItem("Right", "right")
        self.panel_position.addItem("Top", "top")
        self._form_row(
            arrange,
            "Panel position",
            self.panel_position,
            "appearance layout panel terminal bottom right",
        )
        self.activity_bar_position = QComboBox()
        self.activity_bar_position.addItem("Left", "left")
        self.activity_bar_position.addItem("Right", "right")
        self.activity_bar_position.addItem("Hidden", "hidden")
        self._form_row(
            arrange,
            "Activity bar position",
            self.activity_bar_position,
            "appearance layout activity rail left right hidden",
        )
        self.ui_density = QComboBox()
        self.ui_density.addItem("Comfortable", "comfortable")
        self.ui_density.addItem("Compact", "compact")
        self._form_row(
            arrange,
            "Interface density",
            self.ui_density,
            "appearance layout density compact comfortable",
        )

    def _on_theme_picked(self, key: str) -> None:
        """Swatch click: drive the hidden combo so save/load logic is unchanged."""
        index = self.theme.findData(key)
        if index >= 0 and index != self.theme.currentIndex():
            self.theme.setCurrentIndex(index)
            self._sync_theme_picker()

    def _sync_theme_picker(self, _index: int = 0) -> None:
        picker = getattr(self, "theme_picker", None)
        if picker is not None:
            picker.set_current(str(self.theme.currentData() or "dark"))
        self._sync_depth_preview()

    def _cycle_depth_level(self) -> None:
        count = self.depth_level.count()
        if count > 0:
            self.depth_level.setCurrentIndex((self.depth_level.currentIndex() + 1) % count)

    def _preview_theme_hover(self, key: str) -> None:
        """Preview a hovered theme swatch in the depth card without selecting it."""
        preview = getattr(self, "depth_preview", None)
        if preview is None:
            return
        theme = key or str(self.theme.currentData() or "dark")
        preview.set_theme(theme)

    def _preview_accent_hover(self, key: str) -> None:
        """Preview a hovered accent chip on the depth card without selecting it."""
        preview = getattr(self, "depth_preview", None)
        picker = getattr(self, "accent_picker", None)
        if preview is None or picker is None:
            return
        preview.set_accent(picker.hex_for(key or picker.current()))

    def _sync_depth_preview(self, *_args) -> None:
        preview = getattr(self, "depth_preview", None)
        if preview is None:
            return
        level = str(self.depth_level.currentData() or "balanced")
        scale = {"subtle": 0.55, "balanced": 1.0, "cinematic": 1.35}.get(level, 1.0)
        preview.set_theme(str(self.theme.currentData() or "dark"))
        accent_picker = getattr(self, "accent_picker", None)
        if accent_picker is not None:
            preview.set_accent(accent_picker.hex_for(accent_picker.current()))
        preview.set_depth_scale(scale)
        reduce_box = getattr(self, "reduce_motion", None)
        preview.set_animated(not (reduce_box is not None and reduce_box.isChecked()))

    def _on_accent_picked(self, key: str) -> None:
        """Accent chip click: drive the hidden combo that holds the hex value."""
        picker = getattr(self, "accent_picker", None)
        if picker is None:
            return
        hex_value = picker.hex_for(key)
        index = self.accent_color.findData(hex_value)
        if index >= 0 and index != self.accent_color.currentIndex():
            self.accent_color.setCurrentIndex(index)
            self._sync_accent_picker()

    def _sync_accent_picker(self, _index: int = 0) -> None:
        picker = getattr(self, "accent_picker", None)
        if picker is not None:
            picker.set_current(str(self.accent_color.currentData() or ""))

    def _build_editor_page(self) -> None:
        _, layout = self._add_page("Editor", "Text appearance and editing behavior.")
        self.editor_font = QFontComboBox()
        self.editor_font_size = QSpinBox()
        self.editor_font_size.setRange(8, 32)
        self.tab_width = QSpinBox()
        self.tab_width.setRange(1, 8)
        self.word_wrap = QCheckBox("Wrap long lines")
        self.format_on_save = QCheckBox("Format document on save")
        self.trim_whitespace_on_save = QCheckBox("Trim trailing whitespace on save")
        self.insert_final_newline_on_save = QCheckBox("Insert final newline on save")
        self.render_whitespace = QCheckBox("Render whitespace")
        self.rulers = QCheckBox("Show column rulers")
        self.indent_guides = QCheckBox("Show indent guides")
        self.auto_closing_brackets = QCheckBox("Auto close brackets and quotes")
        self.bracket_colorization = QCheckBox("Colorize bracket pairs")
        self.minimap = QCheckBox("Show minimap")
        self.diff_overview_rail = QCheckBox("Show diff change rail")
        self.line_numbers = QCheckBox("Show line numbers")

        typography = self._group(layout, "Typography")
        self._form_row(typography, "Font family", self.editor_font, "editor font typography")
        self._form_row(typography, "Font size", self.editor_font_size, "editor font size zoom")
        self._form_row(typography, "Tab width", self.tab_width, "editor indentation tab spaces")

        display = self._group(layout, "Editor display")
        self._toggle_row(display, "Line numbers", self.line_numbers, "editor line numbers gutter")
        self._toggle_row(display, "Minimap", self.minimap, "editor minimap")
        self._toggle_row(
            display,
            "Diff change rail",
            self.diff_overview_rail,
            "diff overview rail changes gutter",
        )
        self._toggle_row(display, "Indent guides", self.indent_guides, "editor indent guides")
        self._toggle_row(display, "Column rulers", self.rulers, "editor column rulers")
        self._toggle_row(display, "Render whitespace", self.render_whitespace, "editor render whitespace spaces tabs")

        editing = self._group(layout, "Editing")
        self._toggle_row(editing, "Wrap long lines", self.word_wrap, "editor word wrap line")
        self._toggle_row(
            editing,
            "Auto close brackets",
            self.auto_closing_brackets,
            "editor auto closing brackets quotes",
        )
        self._toggle_row(
            editing,
            "Bracket colorization",
            self.bracket_colorization,
            "editor bracket pair colorization",
        )

        saving = self._group(layout, "On save")
        self._toggle_row(saving, "Format on save", self.format_on_save, "editor format document save")
        self._toggle_row(
            saving,
            "Trim whitespace on save",
            self.trim_whitespace_on_save,
            "editor trim trailing whitespace save",
        )
        self._toggle_row(
            saving,
            "Insert final newline on save",
            self.insert_final_newline_on_save,
            "editor final newline save",
        )

    @staticmethod
    def _parse_terminal_profiles(text: str) -> list[dict[str, str]]:
        profiles: list[dict[str, str]] = []
        for chunk in text.replace("\n", ";").split(";"):
            if "=" not in chunk:
                continue
            name, command = chunk.split("=", 1)
            name = name.strip()
            command = command.strip()
            if name and command:
                profiles.append({"name": name, "command": command})
        return profiles

    def _build_terminal_page(self) -> None:
        _, layout = self._add_page("Terminal", "Configure the shell and terminal text.")
        shell = self._group(layout, "Shell")
        self.terminal_shell = QLineEdit()
        self.terminal_shell.setPlaceholderText("Use the system default shell")
        self.terminal_font = QFontComboBox()
        self.terminal_font_size = QSpinBox()
        self.terminal_font_size.setRange(8, 32)
        self.terminal_profiles = QLineEdit()
        self.terminal_profiles.setPlaceholderText("Name=command; Name2=command")
        self._form_row(shell, "Shell executable", self.terminal_shell, "terminal shell bash powershell")
        self._form_row(shell, "Custom profiles", self.terminal_profiles, "terminal profiles dropdown")
        text = self._group(layout, "Terminal text")
        self._form_row(text, "Font family", self.terminal_font, "terminal font typography")
        self._form_row(text, "Font size", self.terminal_font_size, "terminal font size")

    def _build_ai_page(self) -> None:
        _, layout = self._add_page("AI & Usage", "Choose a model and adjust its response behavior.")
        model = self._group(layout, "Model")
        self.model_summary = QLabel()
        self.model_summary.setWordWrap(True)
        self.configure_model_button = QPushButton("Configure model...")
        self.configure_model_button.setProperty("secondary", True)
        self.configure_model_button.clicked.connect(self.model_requested.emit)
        self._form_row(model, "Active model", self.model_summary, "ai model provider active")
        self._form_row(model, "Configure model", self.configure_model_button, "ai model provider api key")

        local = self._group(layout, "Local models")
        self.local_only = QCheckBox("Local-only mode (block remote providers/endpoints)")
        self._toggle_row(
            local,
            "Local-only mode",
            self.local_only,
            "ai local only block remote providers endpoints",
        )

        self.lean_local_tools = QCheckBox(
            "Lean tool profile for local models (fewer tool schemas, faster cold starts)"
        )
        self.lean_local_tools.setToolTip(
            "Limits the compact local agent to read, list, search, and git diff tools "
            "so the first prompt prefills faster on slow machines."
        )
        self._toggle_row(
            local,
            "Lean tool profile",
            self.lean_local_tools,
            "local models tool schemas cold starts lean",
        )

        self.allow_model_checks = QCheckBox(
            "Allow the agent to run detected project checks (pytest / npm test)"
        )
        self.allow_model_checks.setToolTip(
            "When off, ide_run_checks is removed from the agent's tool allowlist."
        )
        self._toggle_row(
            local,
            "Agent check runner",
            self.allow_model_checks,
            "agent run checks tests pytest npm model tool",
        )

        self.warn_unverified_local_model = QCheckBox(
            "Warn when the selected local model is not verified for tool calling"
        )
        self.warn_unverified_local_model.setToolTip(
            "Shows the model capability warning before starting local agent tasks."
        )
        self._toggle_row(
            local,
            "Warn on unverified model",
            self.warn_unverified_local_model,
            "warn unverified local model tool calling capability",
        )

        self.allow_unverified_tool_models = QCheckBox(
            "Allow unverified local models for tool-dependent tasks"
        )
        self.allow_unverified_tool_models.setToolTip(
            "Skip the per-task acknowledgement prompt. Models marked unsupported or unreliable "
            "may still fail to execute tools."
        )
        self._toggle_row(
            local,
            "Allow unverified tool models",
            self.allow_unverified_tool_models,
            "allow unverified local models tool dependent tasks",
        )

        sampling = self._group(layout, "Sampling")
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self._form_row(sampling, "Temperature", self.temperature, "ai sampling temperature creativity")

        budget = self._group(layout, "Session budget")
        self.budget_enabled = QCheckBox("Warn when session cost reaches")
        self.session_budget = QDoubleSpinBox()
        self.session_budget.setRange(0.01, 1000.0)
        self.session_budget.setSingleStep(0.5)
        self.budget_enabled.toggled.connect(self.session_budget.setEnabled)
        budget_row = QWidget()
        budget_row.setObjectName("settingsBudgetRow")
        budget_layout = QHBoxLayout(budget_row)
        budget_layout.setContentsMargins(0, 0, 0, 0)
        budget_layout.setSpacing(8)
        budget_layout.addWidget(self.budget_enabled)
        budget_layout.addWidget(self.session_budget)
        budget_unit = QLabel("USD")
        budget_unit.setObjectName("settingsUnit")
        budget_layout.addWidget(budget_unit)
        budget_layout.addStretch(1)
        self._form_row(
            budget,
            "Session cost cap",
            budget_row,
            "ai budget cost warn session spend usd limit",
        )

        roles = self._group(layout, "Role overrides")
        self.role_coding = QLineEdit()
        self.role_coding.setPlaceholderText("Optional model for coding agent")
        self.role_fast = QLineEdit()
        self.role_fast.setPlaceholderText("Optional fast assistant model")
        self.role_review = QLineEdit()
        self.role_review.setPlaceholderText("Optional code review model")
        self.role_prompt = QLineEdit()
        self.role_prompt.setPlaceholderText("Optional prompt enhancement model")
        self.role_docs = QLineEdit()
        self.role_docs.setPlaceholderText("Optional documentation model")
        self._form_row(roles, "Coding agent model", self.role_coding, "ai role model coding")
        self._form_row(roles, "Fast assistant model", self.role_fast, "ai role model fast assistant")
        self._form_row(roles, "Code review model", self.role_review, "ai role model review")
        self._form_row(roles, "Prompt enhancement model", self.role_prompt, "ai role model prompt enhancement")
        self._form_row(roles, "Documentation model", self.role_docs, "ai role model documentation docs")

    def _build_agent_page(self) -> None:
        _, layout = self._add_page(
            "Agent Safety",
            "Control how the local agent handles edits, commands, and other tool actions.",
        )
        approval = self._group(layout, "Approval policy")
        self.permission_mode = QComboBox()
        for mode in MODES:
            self.permission_mode.addItem(MODE_LABELS[mode], mode)
        self.permission_description = QLabel()
        self.permission_description.setObjectName("mutedLabel")
        self.permission_description.setWordWrap(True)
        self.permission_mode.currentIndexChanged.connect(self._update_permission_description)
        self._form_row(approval, "Execution mode", self.permission_mode, "agent safety approval permission mode")
        approval.addRow("", self.permission_description)

    def _build_mcp_page(self) -> None:
        _, layout = self._add_page(
            "MCP Servers",
            "Connect external Model Context Protocol tool servers. Kilo ACP exposes tools "
            "as <server>_<tool>; list only explicitly allowed read-only tool names below. "
            "Wildcards are rejected and write/edit permissions are never added.",
        )
        servers = self._group(layout, "Servers")
        from aura.ui.widgets.sidebar_3d import CompactRowDelegate

        self.mcp_server_list = QListWidget()
        self.mcp_server_list.setObjectName("mcpServerList")
        self.mcp_server_list.setMouseTracking(True)
        self.mcp_server_list.setItemDelegate(
            CompactRowDelegate(self.mcp_server_list, radius=10.0)
        )
        self.mcp_server_list.setMinimumHeight(132)
        self.mcp_server_list.setMaximumHeight(208)
        self.mcp_server_list.currentRowChanged.connect(self._load_mcp_form)
        servers.addRow(self.mcp_server_list)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.mcp_add_btn = QPushButton("Add / update")
        self.mcp_add_btn.setProperty("primary", True)
        self.mcp_add_btn.setToolTip("Add a new server, or overwrite the selected one with the form values")
        self.mcp_add_btn.clicked.connect(self._mcp_add_or_update)
        btn_row.addWidget(self.mcp_add_btn)
        self.mcp_remove_btn = QPushButton("Remove")
        self.mcp_remove_btn.setProperty("secondary", True)
        self.mcp_remove_btn.clicked.connect(self._mcp_remove)
        btn_row.addWidget(self.mcp_remove_btn)
        self.mcp_test_btn = QPushButton("Test connection")
        self.mcp_test_btn.setProperty("secondary", True)
        self.mcp_test_btn.clicked.connect(self._mcp_test)
        btn_row.addWidget(self.mcp_test_btn)
        self.mcp_refresh_btn = QPushButton("Reload list")
        self.mcp_refresh_btn.setProperty("secondary", True)
        self.mcp_refresh_btn.clicked.connect(self.refresh_mcp_servers)
        btn_row.addWidget(self.mcp_refresh_btn)
        btn_row.addStretch()
        servers.addRow(btn_row)

        details = self._group(layout, "Server details")
        self.mcp_name = QLineEdit()
        self.mcp_name.setPlaceholderText("my-server (used in tool names)")
        self.mcp_command = QLineEdit()
        self.mcp_command.setPlaceholderText("npx / python / path to executable")
        self.mcp_args = QLineEdit()
        self.mcp_args.setPlaceholderText("Arguments separated by spaces")
        self.mcp_env = QLineEdit()
        self.mcp_env.setPlaceholderText("KEY=VALUE, KEY2=VALUE2 (optional)")
        self.mcp_read_only_tools = QLineEdit()
        self.mcp_read_only_tools.setPlaceholderText(
            "Explicit read-only tool names for Kilo, e.g. read_file_a, read_file_b"
        )
        self.mcp_enabled = QCheckBox("Enabled")
        self.mcp_enabled.setChecked(True)
        self.mcp_trusted = QCheckBox("Trusted (run its tools without per-call approval)")
        self._form_row(details, "Name", self.mcp_name, "mcp server name tool prefix")
        self._form_row(details, "Command", self.mcp_command, "mcp server command executable")
        self._form_row(details, "Arguments", self.mcp_args, "mcp server arguments args")
        self._form_row(details, "Environment", self.mcp_env, "mcp server environment env variables")
        self._form_row(
            details,
            "Read-only tools",
            self.mcp_read_only_tools,
            "mcp server read only tools allowlist",
        )
        self._toggle_row(details, "Enabled", self.mcp_enabled, "mcp server enabled active")
        self._toggle_row(
            details,
            "Trusted",
            self.mcp_trusted,
            "mcp server trusted approval per call",
        )

        self.mcp_status = QLabel()
        self.mcp_status.setObjectName("mutedLabel")
        self.mcp_status.setWordWrap(True)
        layout.addWidget(self.mcp_status)

    # -- MCP page actions ----------------------------------------------------
    def refresh_mcp_servers(self) -> None:
        if self._mcp_manager is None:
            return
        current = self._selected_mcp_name()
        self.mcp_server_list.clear()
        status = self._mcp_manager.status()
        for cfg in self._mcp_manager.servers():
            flags = []
            if not cfg.enabled:
                flags.append("disabled")
            if cfg.trusted:
                flags.append("trusted")
            state = status.get(cfg.name, "disconnected")
            flag_text = f" ({', '.join(flags)})" if flags else ""
            self.mcp_server_list.addItem(f"{cfg.name} — {cfg.command} [{state}]{flag_text}")
        if current:
            for row in range(self.mcp_server_list.count()):
                if self.mcp_server_list.item(row).text().split(" — ")[0] == current:
                    self.mcp_server_list.setCurrentRow(row)
                    break

    def _selected_mcp_name(self) -> str:
        item = self.mcp_server_list.currentItem()
        if item is None:
            return ""
        return item.text().split(" — ")[0].strip()

    def _form_config(self):
        from aura.integrations.mcp_client import MCPServerConfig

        env: dict[str, str] = {}
        for pair in self.mcp_env.text().replace(",", " ").split():
            if "=" in pair:
                key, value = pair.split("=", 1)
                env[key.strip()] = value.strip()
        return MCPServerConfig(
            name=self.mcp_name.text().strip(),
            command=self.mcp_command.text().strip(),
            args=self.mcp_args.text().split(),
            env=env,
            enabled=self.mcp_enabled.isChecked(),
            trusted=self.mcp_trusted.isChecked(),
            read_only_tools=[
                item.strip()
                for item in self.mcp_read_only_tools.text().replace(",", " ").split()
                if item.strip()
            ],
        )

    def _load_mcp_form(self, row: int) -> None:
        if self._mcp_manager is None or row < 0:
            return
        cfgs = self._mcp_manager.servers()
        if row >= len(cfgs):
            return
        cfg = cfgs[row]
        self.mcp_name.setText(cfg.name)
        self.mcp_command.setText(cfg.command)
        self.mcp_args.setText(" ".join(cfg.args))
        self.mcp_env.setText(", ".join(f"{k}={v}" for k, v in cfg.env.items()))
        self.mcp_read_only_tools.setText(", ".join(cfg.read_only_tools))
        self.mcp_enabled.setChecked(cfg.enabled)
        self.mcp_trusted.setChecked(cfg.trusted)

    def _mcp_add_or_update(self) -> None:
        if self._mcp_manager is None:
            return
        cfg = self._form_config()
        if not cfg.name or not cfg.command:
            self.mcp_status.setText("Name and command are required.")
            return
        try:
            self._mcp_manager.add_server(cfg)
        except ValueError as exc:
            self.mcp_status.setText(f"Not saved: {exc}")
            return
        self.refresh_mcp_servers()
        self.mcp_status.setText(
            f"Saved '{cfg.name}' settings (not verified yet). "
            "Use Test connection to check the server; /mcp reload reconnects in chat."
        )

    def _mcp_remove(self) -> None:
        if self._mcp_manager is None:
            return
        name = self._selected_mcp_name()
        if name and self._mcp_manager.remove_server(name):
            self.refresh_mcp_servers()
            self.mcp_status.setText(f"Removed '{name}'.")
        else:
            self.mcp_status.setText("Select a server in the list to remove it.")

    def _mcp_test(self) -> None:
        if self._mcp_manager is None:
            return
        name = self._selected_mcp_name()
        if not name:
            self.mcp_status.setText("Select a server in the list to test it.")
            return
        cfg = self._form_config()
        if cfg.name == name and cfg.command:
            # Test the form values, not just the saved config.
            try:
                self._mcp_manager.add_server(cfg)
            except ValueError as exc:
                self.mcp_status.setText(f"Not saved: {exc}")
                return
        self.mcp_status.setText(f"Connecting to '{name}' ...")
        result = self._mcp_manager.connect(name)
        self.refresh_mcp_servers()
        self.mcp_status.setText(result)

    def _reset_appearance_defaults(self) -> None:
        """Reset non-secret preferences to defaults (saved only on Save settings)."""
        defaults = AppConfig()
        config = self.updated_config()
        config.theme = defaults.theme
        config.accent_color = defaults.accent_color
        config.ambient_background = defaults.ambient_background
        config.depth_level = defaults.depth_level
        config.glass_effects = defaults.glass_effects
        config.reduce_motion = defaults.reduce_motion
        config.ui_density = defaults.ui_density
        config.sidebar = defaults.sidebar
        config.editor = defaults.editor
        config.terminal = defaults.terminal
        self.load_config(config)

    def load_config(self, config: AppConfig) -> None:
        self._config = config.model_copy(deep=True)
        self._select_data(self.theme, config.theme)
        self._sync_theme_picker()
        self._select_data(self.accent_color, str(getattr(config, "accent_color", "") or ""))
        self._sync_accent_picker()
        self.ambient_background.setChecked(bool(getattr(config, "ambient_background", True)))
        self.glass_effects.setChecked(bool(getattr(config, "glass_effects", True)))
        self.reduce_motion.setChecked(bool(getattr(config, "reduce_motion", False)))
        self._select_data(self.depth_level, str(getattr(config, "depth_level", "balanced") or "balanced"))
        self._sync_depth_preview()
        self._select_data(
            self.sidebar_position,
            str(getattr(getattr(config, "sidebar", None), "position", "left") or "left"),
        )
        self._select_data(
            self.panel_position,
            str(getattr(getattr(config, "sidebar", None), "panel_position", "bottom") or "bottom"),
        )
        self._select_data(
            self.activity_bar_position,
            str(getattr(getattr(config, "sidebar", None), "activity_bar_position", "left") or "left"),
        )
        self._select_data(self.ui_density, str(getattr(config, "ui_density", "comfortable") or "comfortable"))
        self.editor_font.setCurrentText(config.editor.font_family)
        self.editor_font_size.setValue(config.editor.font_size)
        self.tab_width.setValue(config.editor.tab_width)
        self.word_wrap.setChecked(config.editor.word_wrap)
        self.format_on_save.setChecked(bool(getattr(config.editor, "format_on_save", False)))
        self.trim_whitespace_on_save.setChecked(
            bool(getattr(config.editor, "trim_whitespace_on_save", False))
        )
        self.insert_final_newline_on_save.setChecked(
            bool(getattr(config.editor, "insert_final_newline_on_save", False))
        )
        self.render_whitespace.setChecked(bool(getattr(config.editor, "render_whitespace", False)))
        self.rulers.setChecked(bool(getattr(config.editor, "rulers", False)))
        self.indent_guides.setChecked(bool(getattr(config.editor, "indent_guides", True)))
        self.auto_closing_brackets.setChecked(
            bool(getattr(config.editor, "auto_closing_brackets", True))
        )
        self.bracket_colorization.setChecked(
            bool(getattr(config.editor, "bracket_colorization", True))
        )
        self.minimap.setChecked(bool(getattr(config.editor, "minimap", True)))
        self.diff_overview_rail.setChecked(
            bool(getattr(config.editor, "diff_overview_rail", True))
        )
        self.line_numbers.setChecked(bool(getattr(config.editor, "line_numbers", True)))
        self.terminal_shell.setText(config.terminal.shell)
        profiles = getattr(config.terminal, "profiles", []) or []
        self.terminal_profiles.setText(
            "; ".join(
                f"{entry.get('name', '')}={entry.get('command', '')}"
                for entry in profiles
                if isinstance(entry, dict)
            )
        )
        self.terminal_font.setCurrentText(config.terminal.font_family)
        self.terminal_font_size.setValue(config.terminal.font_size)
        self.model_summary.setText(
            f"{config.ai.provider}: {config.ai.model_name or config.ai.model_path or 'no model selected'}"
        )
        self.local_only.setChecked(bool(getattr(config.ai, "local_only", False)))
        self.lean_local_tools.setChecked(
            bool(getattr(config.ai, "lean_local_tools", False))
        )
        self.allow_model_checks.setChecked(
            bool(getattr(config.ai, "allow_model_checks", True))
        )
        self.warn_unverified_local_model.setChecked(
            bool(getattr(config.ai, "warn_unverified_local_model", True))
        )
        self.allow_unverified_tool_models.setChecked(
            bool(getattr(config.ai, "allow_unverified_tool_models", False))
        )
        self.temperature.setValue(config.ai.temperature)
        self.budget_enabled.setChecked(config.ai.session_budget_usd is not None)
        self.session_budget.setEnabled(config.ai.session_budget_usd is not None)
        self.session_budget.setValue(config.ai.session_budget_usd or 2.0)
        self.role_coding.setText(getattr(config.ai, "role_coding_agent", ""))
        self.role_fast.setText(getattr(config.ai, "role_fast_assistant", ""))
        self.role_review.setText(getattr(config.ai, "role_code_review", ""))
        self.role_prompt.setText(getattr(config.ai, "role_prompt_enhancement", ""))
        self.role_docs.setText(getattr(config.ai, "role_documentation", ""))
        self._select_data(self.permission_mode, config.approval.mode)
        self._update_permission_description()

    def updated_config(self) -> AppConfig:
        config = self._config.model_copy(deep=True)
        config.theme = str(self.theme.currentData())
        config.accent_color = str(self.accent_color.currentData() or "")
        config.ambient_background = self.ambient_background.isChecked()
        config.glass_effects = self.glass_effects.isChecked()
        config.reduce_motion = self.reduce_motion.isChecked()
        config.depth_level = str(self.depth_level.currentData() or "balanced")
        config.sidebar.position = str(self.sidebar_position.currentData() or "left")
        config.sidebar.panel_position = str(self.panel_position.currentData() or "bottom")
        config.sidebar.activity_bar_position = str(self.activity_bar_position.currentData() or "left")
        config.ui_density = str(self.ui_density.currentData() or "comfortable")
        config.editor.font_family = self.editor_font.currentText()
        config.editor.font_size = self.editor_font_size.value()
        config.editor.tab_width = self.tab_width.value()
        config.editor.word_wrap = self.word_wrap.isChecked()
        config.editor.format_on_save = self.format_on_save.isChecked()
        config.editor.trim_whitespace_on_save = self.trim_whitespace_on_save.isChecked()
        config.editor.insert_final_newline_on_save = self.insert_final_newline_on_save.isChecked()
        config.editor.render_whitespace = self.render_whitespace.isChecked()
        config.editor.rulers = self.rulers.isChecked()
        config.editor.indent_guides = self.indent_guides.isChecked()
        config.editor.auto_closing_brackets = self.auto_closing_brackets.isChecked()
        config.editor.bracket_colorization = self.bracket_colorization.isChecked()
        config.editor.minimap = self.minimap.isChecked()
        config.editor.diff_overview_rail = self.diff_overview_rail.isChecked()
        config.editor.line_numbers = self.line_numbers.isChecked()
        config.terminal.shell = self.terminal_shell.text().strip()
        config.terminal.profiles = self._parse_terminal_profiles(
            self.terminal_profiles.text()
        )
        config.terminal.font_family = self.terminal_font.currentText()
        config.terminal.font_size = self.terminal_font_size.value()
        config.ai.local_only = self.local_only.isChecked()
        config.ai.lean_local_tools = self.lean_local_tools.isChecked()
        config.ai.allow_model_checks = self.allow_model_checks.isChecked()
        config.ai.warn_unverified_local_model = self.warn_unverified_local_model.isChecked()
        config.ai.allow_unverified_tool_models = self.allow_unverified_tool_models.isChecked()
        config.ai.temperature = self.temperature.value()
        config.ai.session_budget_usd = self.session_budget.value() if self.budget_enabled.isChecked() else None
        config.ai.role_coding_agent = self.role_coding.text().strip()
        config.ai.role_fast_assistant = self.role_fast.text().strip()
        config.ai.role_code_review = self.role_review.text().strip()
        config.ai.role_prompt_enhancement = self.role_prompt.text().strip()
        config.ai.role_documentation = self.role_docs.text().strip()
        config.approval.mode = str(self.permission_mode.currentData())
        return config

    @staticmethod
    def _select_data(combo: QComboBox, value: str) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    def _update_permission_description(self) -> None:
        mode = str(self.permission_mode.currentData() or "supervised")
        self.permission_description.setText(describe(mode))
