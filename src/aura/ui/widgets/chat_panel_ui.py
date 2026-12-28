"""ChatPanel UI-construction and rendering mixin: widget tree, bubbles, cards, sidebars."""
from __future__ import annotations

import json
from pathlib import Path

from aura.core.permissions import MODE_LABELS
from aura.core.virtual_file_overlay import VirtualFileOverlay
from aura.ui.motion import fade_in, motion_allowed, single_shot
from aura.ui.qt import (
    QCheckBox,
    QColor,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPainter,
    QPoint,
    QPushButton,
    QRectF,
    QScrollArea,
    QSize,
    QSizePolicy,
    Qt,
    QTextEdit,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.chat_qss import CHAT_COLUMN_MAX
from aura.ui.theme.metrics import BREAKPOINTS
from aura.ui.theme.tokens import active_tokens, set_active_palette
from aura.ui.widgets.brand_mark import HoloMark
from aura.ui.widgets.chat_3d import SLAB_PAD, ChatHeaderBar, ChatSlab
from aura.ui.widgets.chat_cards import (
    _CheckpointChipBar,
    _CodeBlock,
    _ExecutionTrace,
    _MessageBubble,
    _plan_step_icon,
    _PlanCard,
    _SubagentFanOutCard,
    _ToolActivityGroup,
    _ToolCard,
    _VerificationGateCard,
    set_active_tokens,
)
from aura.ui.widgets.chat_composer import _TaskInput
from aura.ui.widgets.diff_view import DiffView
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight
from aura.ui.widgets.send_orb import DepthSendButton
from aura.ui.widgets.starter_tile import StarterTile

SLASH_COMMANDS: list[tuple[str, str]] = [
    ("/kilo", "Kilo CLI is the active agent backend"),
    ("/code", "Switch to Code mode (workspace edits + verification)"),
    ("/plan", "Switch to Plan mode (numbered file-level blueprint)"),
    ("/ask", "Switch to Ask mode (read-only Q&A and explanations)"),
    ("/debug", "Switch to Debug mode (root-cause trace and minimal fix)"),
    ("/review", "Set Code Review role and audit uncommitted Git changes"),
    ("/diff", "Attach uncommitted Git diff to prompt context"),
    ("/context", "Open workspace context inspector"),
    ("/new", "Start a fresh chat session"),
    ("/fork", "Fork the current chat session"),
    ("/memory", "Show stored project facts (scan + learned)"),
    ("/forget", "Forget learned facts: /forget [keyword]"),
    ("/mcp", "Show MCP server/tool status, /mcp reload reconnects"),
    ("/diagnostics", "Show and copy the agent diagnostics report"),
    ("/enhance", "Rewrite the request for the prompt-enhancement model"),
    ("/clear", "Clear messages in the current chat session"),
    ("/help", "Show slash command reference"),
]
def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

class _ChatMinimap(QWidget):
    """Slim overview strip of the conversation (user/assistant/tool markers)."""

    position_clicked = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chatMinimap")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Conversation overview — click to jump")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._markers: list[tuple[str, float]] = []
        self._view_top = 0.0
        self._view_ratio = 0.3

    def set_state(
        self, markers: list[tuple[str, float]], view_top: float, view_ratio: float
    ) -> None:
        self._markers = list(markers)
        self._view_top = max(0.0, min(1.0, float(view_top)))
        self._view_ratio = max(0.05, min(1.0, float(view_ratio)))
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton and self.height() > 0:
            ratio = max(0.0, min(1.0, event.position().y() / self.height()))
            self.position_clicked.emit(ratio)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tokens = active_tokens()
        accent = QColor(str(tokens.get("accent") or "#6c94f5"))
        muted = QColor(str(tokens.get("text_muted") or "#98a0b3"))
        width = float(self.width())
        height = float(self.height())
        if width <= 0 or height <= 0:
            return

        track = QColor(muted)
        track.setAlpha(38)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(QRectF(width * 0.30, 0.0, width * 0.40, height), 2.0, 2.0)

        top = self._view_top * height
        view_height = max(14.0, self._view_ratio * height)
        indicator = QColor(accent)
        indicator.setAlpha(34)
        border = QColor(accent)
        border.setAlpha(96)
        painter.setBrush(indicator)
        painter.setPen(border)
        painter.drawRoundedRect(
            QRectF(0.5, top, width - 1.0, min(view_height, height - top)), 3.0, 3.0
        )

        for kind, ratio in self._markers:
            y = max(0.0, min(height - 3.0, ratio * height))
            if kind == "user":
                color = accent
            elif kind == "assistant":
                color = QColor(str(tokens.get("text") or "#e8e9ee"))
                color.setAlpha(170)
            elif kind == "error":
                color = QColor(str(tokens.get("error") or "#ff6b6b"))
            else:
                color = QColor(muted)
                color.setAlpha(150)
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(1.0, y, width - 2.0, 2.5), 1.2, 1.2)


class ChatPanelUIMixin:
    def _build_ui(self) -> None:
        self._ui_icon_buttons: list[tuple[QWidget, str, int]] = []
        # The sessions section lives inside the chat (agent) panel as its
        # left rail, so the whole agent experience stays in one widget.
        from aura.ui.widgets.sessions_sidebar import SessionsSidebar

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Left rail (Kilo sidebar): stacked content views only. View
        # switching lives in the shell's nav rail (single VS Code-style
        # activity bar) which drives select_sidebar_view().
        from aura.ui.qt import QStackedWidget

        self.sidebar_stack = QWidget()
        self.sidebar_stack.setObjectName("kiloSidebar")
        sidebar_layout = QVBoxLayout(self.sidebar_stack)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        self._sidebar_view = "chats"
        self._pre_plan_view = "chats"
        # The shell owns the Explorer panel in its left dock, so the agent
        # rail never reparents or duplicates it. Files/Search/Git live there.
        self._explorer_page = None
        if self._explorer_panel is not None:
            # The shell's explorer dock carries the sidebar views; keep its
            # segmented view switcher visible so every sidebar view shares
            # one navigation surface.
            set_inner_tabs = getattr(self._explorer_panel, "set_view_tabs_visible", None)
            if callable(set_inner_tabs):
                set_inner_tabs(True)

        # -- stacked views ---------------------------------------------------
        self.sidebar_pages = QStackedWidget()
        self.sidebar_pages.setObjectName("kiloSidebarPages")
        sidebar_layout.addWidget(self.sidebar_pages, 1)

        # Sessions list has no activity icon (session browsing lives in the
        # History workspace) but stays a stacked page so select_sidebar_view
        # can still reach it programmatically.
        self.sessions_sidebar = SessionsSidebar()
        self.sessions_sidebar.setMinimumWidth(220)
        self.sessions_sidebar.setMaximumWidth(256)
        self.sidebar_pages.addWidget(self.sessions_sidebar)  # chats (no icon)

        self.plan_sidebar = self._build_plan_sidebar()
        self.plan_sidebar.setMinimumWidth(220)
        self.plan_sidebar.setMaximumWidth(256)
        self.sidebar_pages.addWidget(self.plan_sidebar)  # plan

        outer.addWidget(self.sidebar_stack)
        self.acp_event.connect(self._on_kilo_event)
        self._ollama_probe_done.connect(self._on_ollama_probe_done)

        body = QWidget()
        body.setMinimumWidth(0)
        body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        outer.addWidget(body, 1)

        # ── Chat header: sidebar toggle + title left, route/status right ──
        # Qoder-style slim header bar; selectors live in the pill row
        # under the composer.
        top_bar = ChatHeaderBar()
        top_bar.setObjectName("chatHeaderBar")
        self.chat_header_bar = top_bar
        top_bar.setFixedHeight(44)
        top_bar.setMinimumWidth(0)
        top_bar.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        strip_lay = QHBoxLayout(top_bar)
        strip_lay.setContentsMargins(8, 0, 12, 0)
        strip_lay.setSpacing(6)

        self.sidebar_toggle = QToolButton()
        self.sidebar_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.sidebar_toggle, "menu", size=14)
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle.setToolTip("Toggle sidebar")
        self.sidebar_toggle.setAccessibleName("Toggle chat sidebar")
        self.sidebar_toggle.toggled.connect(self._toggle_sessions_sidebar)
        self.sidebar_toggle.setChecked(True)
        strip_lay.addWidget(self.sidebar_toggle)

        # Plan sidebar toggle
        self.plan_toggle = QToolButton()
        self.plan_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.plan_toggle, "plan", size=14)
        self.plan_toggle.setCheckable(True)
        self.plan_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plan_toggle.setToolTip("Toggle plan sidebar")
        self.plan_toggle.setAccessibleName("Toggle plan sidebar")
        self.plan_toggle.toggled.connect(self._toggle_plan_sidebar)
        strip_lay.addWidget(self.plan_toggle)

        self.header_title = QLabel("New chat")
        self.header_title.setObjectName("chatHeaderTitle")
        self.header_title.setToolTip("Current conversation · double-click to rename")
        self.header_title.setMinimumWidth(0)
        self.header_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.header_title.installEventFilter(self)
        strip_lay.addWidget(self.header_title, 1)

        self.header_mode_chip = QLabel("Agent")
        self.header_mode_chip.setObjectName("chatHeaderMode")
        self.header_mode_chip.setToolTip("Active surface: agent workspace")
        self.header_mode_chip.setFixedHeight(18)
        strip_lay.addWidget(self.header_mode_chip, 0, Qt.AlignmentFlag.AlignVCenter)

        self.header_new_btn = QToolButton()
        self.header_new_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.header_new_btn, "new_file", size=14)
        self.header_new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.header_new_btn.setToolTip("New chat")
        self.header_new_btn.setAccessibleName("New chat")
        self.header_new_btn.clicked.connect(self.clear_chat)
        strip_lay.addWidget(self.header_new_btn)

        strip_lay.addStretch(0)

        self.header_status_dot = QLabel("")
        self.header_status_dot.setObjectName("chatHeaderDot")
        self.header_status_dot.setFixedSize(8, 8)
        self.header_status_dot.setProperty("state", "idle")
        self.header_status_dot.setToolTip("Agent idle")
        self.header_status_dot.setAccessibleName("Agent status")
        strip_lay.addWidget(self.header_status_dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self.strip_label = QLabel("")
        self.strip_label.setObjectName("kali-strip-label")
        strip_lay.addWidget(self.strip_label)

        self.expand_btn = QToolButton()
        self.expand_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.expand_btn, "expand", size=14)
        self.expand_btn.setCheckable(True)
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.setToolTip("Focus mode — hide sidebar, rail and status bar")
        self.expand_btn.setAccessibleName("Toggle focus mode")
        self.expand_btn.toggled.connect(self._set_fullscreen)
        strip_lay.addWidget(self.expand_btn)

        self.hide_dock_btn = QToolButton()
        self.hide_dock_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.hide_dock_btn, "close", size=14)
        self.hide_dock_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hide_dock_btn.setToolTip("Hide agent panel (Ctrl+Alt+B)")
        self.hide_dock_btn.setAccessibleName("Hide agent panel")
        self.hide_dock_btn.clicked.connect(self.hide_dock_requested.emit)
        strip_lay.addWidget(self.hide_dock_btn)

        # ── Selector row: lives under the composer (Kilo-style pills in a
        # later pass). Built now, added to the layout after the composer.
        selector_row = QFrame()
        selector_row.setObjectName("kali-selector-row")
        tbl = QHBoxLayout(selector_row)
        tbl.setContentsMargins(14, 2, 14, 4)
        tbl.setSpacing(8)

        # Agent + model selector as a single popup menu button
        self.agent_btn = QToolButton()
        self.agent_btn.setObjectName("kali-pill-btn")
        self.agent_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.agent_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._apply_ui_icon(self.agent_btn, "activity")
        self.agent_btn.setText("Hybrid Auto")
        self.agent_btn.setToolTip("Agent, model, and Kilo session options")
        self._agent_menu = QMenu(self.agent_btn)

        # Auto-approve toggle
        self._action_auto_approve = self._agent_menu.addAction("Auto-approve permissions")
        self._action_auto_approve.setCheckable(True)
        self._action_auto_approve.setToolTip(
            "Automatically approve Kilo ACP permission requests. "
            "Kilo runs tools with its own OS permissions; KALI rules do not govern them."
        )
        self._action_autonomous = self._agent_menu.addAction("Autonomous run")
        self._action_autonomous.setCheckable(True)
        self._action_autonomous.setToolTip(
            "Wrap prompts with an orient/implement/verify loop and force the "
            "auto-verify gate on. Pair with Auto-approve for fully hands-free runs."
        )
        self._action_worktree_session = self._agent_menu.addAction(
            "New worktree agent session…"
        )
        self._action_worktree_session.setToolTip(
            "Create an isolated git worktree under .worktrees/ and open it as "
            "the workspace, so a second agent run gets its own checkout."
        )
        self._action_worktree_session.triggered.connect(self._new_worktree_agent_session)
        self._action_bg_worktree = self._agent_menu.addAction(
            "Run prompt in isolated background worktree"
        )
        self._action_bg_worktree.setToolTip(
            "Run the composer text as a parallel background agent inside a "
            "new isolated git worktree branch — no file conflicts with the "
            "main checkout or other agents."
        )
        self._action_bg_worktree.triggered.connect(
            lambda _checked=False: self._run_prompt_in_background(isolated=True)
        )
        self._action_bg_stop_all = self._agent_menu.addAction(
            "Stop all background agents"
        )
        self._action_bg_stop_all.setToolTip(
            "Cancel every running background agent and its verify step."
        )
        self._action_bg_stop_all.triggered.connect(self._stop_all_bg_agents)

        # Kilo session section
        self._agent_menu.addSeparator()
        self._kilo_session_header = self._agent_menu.addAction("── Kilo Sessions ──")
        self._kilo_session_header.setEnabled(False)
        self._kilo_new_session_action = self._agent_menu.addAction("New Kilo session")
        self._kilo_new_session_action.setCheckable(True)
        self._kilo_new_session_action.setChecked(True)
        self._kilo_new_session_action.triggered.connect(
            lambda: self.kilo_session_combo.setCurrentIndex(0)
        )
        self._kilo_sessions_anchor = self._agent_menu.addSeparator()
        self._kilo_fork_action = self._agent_menu.addAction("Fork current Kilo session")
        self._kilo_fork_action.setEnabled(False)
        self._kilo_fork_action.triggered.connect(self.fork_kilo_session)
        self._kilo_close_action = self._agent_menu.addAction("Close current Kilo session")
        self._kilo_close_action.setEnabled(False)
        self._kilo_close_action.triggered.connect(self.close_kilo_session)
        self._kilo_close_all_action = self._agent_menu.addAction("Close all Kilo sessions")
        self._kilo_close_all_action.setEnabled(False)
        self._kilo_close_all_action.triggered.connect(self.close_all_kilo_sessions)

        self._agent_menu.addSeparator()
        session_hdr = self._agent_menu.addAction("── Session Utilities ──")
        session_hdr.setEnabled(False)
        self._fork_local_action = self._agent_menu.addAction("Fork KALI session")
        self._fork_local_action.triggered.connect(self.fork_local_session)
        self._select_all_chat_action = self._agent_menu.addAction("Select all conversation (Ctrl+A)")
        self._select_all_chat_action.triggered.connect(self.select_all_chat)
        self._select_messages_action = self._agent_menu.addAction("Select messages…")
        self._select_messages_action.triggered.connect(self.toggle_message_selection)
        self._export_md_action = self._agent_menu.addAction("Export conversation (.md)…")
        self._export_md_action.triggered.connect(self.export_markdown)
        self._commit_agent_action = self._agent_menu.addAction("Commit agent changes…")
        self._commit_agent_action.triggered.connect(self._commit_agent_changes)

        self.agent_btn.setMenu(self._agent_menu)

        # Kilo model selector — compact, shown only when in Kilo mode
        self.kilo_model = QComboBox()
        self.kilo_model.setObjectName("kali-pill-combo")
        self.kilo_model.setToolTip("Kilo / Ollama model")
        self.kilo_model.setVisible(False)
        self.kilo_model.setMinimumWidth(110)
        self.kilo_model.setMaximumWidth(175)
        self.kilo_model.currentIndexChanged.connect(lambda _i: self._update_placeholder())
        tbl.addWidget(self.kilo_model)

        # Dynamic Kilo ACP mode selector (populated once ACP session_ready fires)
        self.kilo_mode_combo = QComboBox()
        self.kilo_mode_combo.setObjectName("kali-pill-combo")
        self.kilo_mode_combo.setToolTip("Kilo ACP mode")
        self.kilo_mode_combo.setVisible(False)
        self.kilo_mode_combo.currentIndexChanged.connect(self._on_kilo_mode_changed)
        tbl.addWidget(self.kilo_mode_combo)

        # KALI Runtime quick Ollama/active model selector
        self.runtime_model_combo = QComboBox()
        self.runtime_model_combo.setObjectName("kali-pill-combo")
        self.runtime_model_combo.setToolTip("Active KALI runtime model")
        self.runtime_model_combo.setMinimumWidth(110)
        self.runtime_model_combo.setMaximumWidth(170)
        self.runtime_model_combo.currentIndexChanged.connect(self._on_runtime_model_changed)
        tbl.addWidget(self.runtime_model_combo)

        # Per-role model routing: select which configured role model Kilo uses.
        self.role_combo = QComboBox()
        self.role_combo.setObjectName("kali-pill-combo")
        self.role_combo.setToolTip("Model role for this conversation")
        self.role_combo.setMinimumWidth(110)
        self.role_combo.setMaximumWidth(170)
        self.role_combo.currentIndexChanged.connect(self._on_role_changed)
        tbl.addWidget(self.role_combo)
        self._role_models: dict[str, str] = {}  # role label -> model id
        self._active_role: str = ""

        # Compatibility chip — reflects stored verification records only.
        self.model_compat_chip = QLabel("")
        self.model_compat_chip.setObjectName("kali-chip-3d")
        self.model_compat_chip.setVisible(False)
        tbl.addWidget(self.model_compat_chip)
        self.runtime_model_combo.currentIndexChanged.connect(
            lambda _i: self._refresh_model_compat_chip()
        )
        self.kilo_model.currentIndexChanged.connect(
            lambda _i: self._refresh_model_compat_chip()
        )

        # Route badge — active backend and locality. Hidden: the agent pill
        # (first in the row) carries the route dot and label.
        self.route_chip = QLabel("")
        self.route_chip.setObjectName("kali-chip-3d")
        self.route_chip.setToolTip("Active backend and locality")
        self.route_chip.setVisible(False)
        tbl.addWidget(self.route_chip)

        # Context meter — prompt tokens of the last request (web kali-ctx-*)
        self.ctx_chip = QLabel("ctx —")
        self.ctx_chip.setObjectName("kali-chip-3d")
        self.ctx_chip.setToolTip("Prompt tokens sent in the most recent request")
        self.ctx_chip.setVisible(False)
        tbl.addWidget(self.ctx_chip)

        # Role and mode selectors belonged to the removed in-house agent runtime.
        # Kilo owns both: its modes arrive with the ACP session and populate
        # kilo_mode_combo above.
        self._mode_label = "Code"

        # Permission mode selector (web parity: execution mode in chat header)
        self.permission_combo = QComboBox()
        self.permission_combo.setObjectName("kali-pill-combo")
        for mode_key, mode_label in MODE_LABELS.items():
            self.permission_combo.addItem(mode_label, mode_key)
        self.permission_combo.setToolTip(
            "Execution approval mode for agent tool calls (same setting as the app header)"
        )
        # The approval chip in the composer toolbar is the visible control;
        # this combo stays as its hidden backing store / test surface.
        self.permission_combo.setVisible(False)
        self.permission_combo.currentIndexChanged.connect(self._on_permission_mode_changed)
        tbl.addWidget(self.permission_combo)

        # Workspace footer — local project and Git state shown below the
        # composer, matching the chat shell's status strip.
        self.workspace_footer = QFrame()
        self.workspace_footer.setObjectName("chatWorkspaceFooter")
        self.workspace_footer.setMinimumHeight(26)
        footer_lay = QHBoxLayout(self.workspace_footer)
        footer_lay.setContentsMargins(4, 2, 4, 2)
        footer_lay.setSpacing(2)

        self.project_pill = QToolButton()
        self.project_pill.setObjectName("chatFooterPill")
        self.project_pill.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._apply_ui_icon(self.project_pill, "folder")
        self.project_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_pill.setToolTip("Open the local project folder")
        self.project_pill.clicked.connect(self._open_project_folder)
        footer_lay.addWidget(self.project_pill)

        footer_lay.addStretch(1)

        self.git_pill = QToolButton()
        self.git_pill.setObjectName("chatFooterPill")
        self.git_pill.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._apply_ui_icon(self.git_pill, "git_branch")
        self.git_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.git_pill.setToolTip("Git branch and working-tree changes")
        self.git_pill.clicked.connect(lambda: self.open_git_requested.emit())
        footer_lay.addWidget(self.git_pill)

        self._git_refresh_timer = QTimer(self)
        self._git_refresh_timer.setInterval(10000)
        self._git_refresh_timer.timeout.connect(self._refresh_git_strip)
        self._git_refresh_timer.start()
        self._refresh_git_strip()

        # Right side of the pill row: workspace graph, export, params.
        tbl.addStretch(1)

        self.spatial_btn = QToolButton()
        self.spatial_btn.setObjectName("kali-pill-btn")
        self._apply_ui_icon(self.spatial_btn, "activity")
        self.spatial_btn.setToolTip("Open the 3D workspace architecture map")
        self.spatial_btn.clicked.connect(self.spatial_map_requested.emit)
        tbl.addWidget(self.spatial_btn)

        self.export_btn = QToolButton()
        self.export_btn.setObjectName("kali-pill-btn")
        self._apply_ui_icon(self.export_btn, "download")
        self.export_btn.setToolTip("Export this conversation as Markdown")
        self.export_btn.clicked.connect(self.export_markdown)
        tbl.addWidget(self.export_btn)

        # Runtime parameters toggle button
        self.params_btn = QToolButton()
        self.params_btn.setObjectName("kali-pill-btn")
        self.params_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._apply_ui_icon(self.params_btn, "settings")
        self.params_btn.setText("Params")
        self.params_btn.setCheckable(True)
        self.params_btn.setToolTip("Ollama runtime parameters (temperature, context, keep-alive, tools)")
        self.params_btn.toggled.connect(lambda checked: self._params_bar.setVisible(checked))
        tbl.addWidget(self.params_btn)

        self.setup_kilo_ollama_btn = QPushButton("Setup Kilo+Ollama")
        self.setup_kilo_ollama_btn.setProperty("secondary", True)
        self.setup_kilo_ollama_btn.setObjectName("kali-btn-secondary-3d")
        self.setup_kilo_ollama_btn.setToolTip("Write/update project Kilo config for the selected local Ollama model")
        self.setup_kilo_ollama_btn.clicked.connect(self._setup_kilo_ollama_from_chat)
        self.setup_kilo_ollama_btn.setVisible(False)
        tbl.addWidget(self.setup_kilo_ollama_btn)

        self.test_kilo_ollama_btn = QPushButton("Test Kilo+Ollama")
        self.test_kilo_ollama_btn.setProperty("secondary", True)
        self.test_kilo_ollama_btn.setObjectName("kali-btn-secondary-3d")
        self.test_kilo_ollama_btn.setToolTip("Test local Ollama and Kilo ACP wiring (no prompt)")
        self.test_kilo_ollama_btn.clicked.connect(self._test_kilo_ollama_from_chat)
        self.test_kilo_ollama_btn.setVisible(False)
        tbl.addWidget(self.test_kilo_ollama_btn)

        # Status chip (kept as the canonical status text store; the strip
        # label mirrors it, so the chip itself stays hidden).
        self.status_label = QLabel("Ready")
        self.status_label.setObjectName("kali-chip-3d")
        self.status_label.setProperty("state", "idle")
        self.status_label.setToolTip(self._active_model_tooltip())
        self.status_label.setVisible(False)
        tbl.addWidget(self.status_label)

        layout.addWidget(top_bar)
        self._header_pointer_light = ChromePointerLight(top_bar, active_tokens())

        self._chat_find_bar = self._build_chat_find_bar()
        layout.addWidget(self._chat_find_bar)

        self.message_select_bar = self._build_message_select_bar()
        layout.addWidget(self.message_select_bar)

        # Collapsible runtime parameter tuning bar (toggled from the
        # selector row under the composer; added to the layout there).
        self._params_bar = QFrame()
        self._params_bar.setObjectName("kali-panel-3d")
        self._params_bar.setVisible(False)
        p_lay = QHBoxLayout(self._params_bar)
        p_lay.setContentsMargins(14, 6, 14, 6)
        p_lay.setSpacing(10)

        p_lay.addWidget(QLabel("Temp"))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setDecimals(1)
        self.temp_spin.setFixedWidth(64)
        self.temp_spin.setObjectName("kali-input-3d")
        p_lay.addWidget(self.temp_spin)

        p_lay.addWidget(QLabel("Top-P"))
        self.top_p_spin = QDoubleSpinBox()
        self.top_p_spin.setRange(0.0, 1.0)
        self.top_p_spin.setSingleStep(0.05)
        self.top_p_spin.setDecimals(2)
        self.top_p_spin.setFixedWidth(64)
        self.top_p_spin.setObjectName("kali-input-3d")
        p_lay.addWidget(self.top_p_spin)

        p_lay.addWidget(QLabel("Ctx"))
        self.ctx_combo = QComboBox()
        self.ctx_combo.setObjectName("kali-input-3d")
        for ctx in (8192, 16384, 32768, 65536, 131072):
            self.ctx_combo.addItem(f"{ctx // 1024}k", ctx)
        self.ctx_combo.setCurrentIndex(2)
        p_lay.addWidget(self.ctx_combo)

        p_lay.addWidget(QLabel("Keep"))
        self.keep_alive_combo = QComboBox()
        self.keep_alive_combo.setObjectName("kali-input-3d")
        for label, val in (("5m", "5m"), ("10m", "10m"), ("30m", "30m"), ("1h", "1h"), ("Always", "-1")):
            self.keep_alive_combo.addItem(label, val)
        self.keep_alive_combo.setCurrentIndex(1)
        p_lay.addWidget(self.keep_alive_combo)

        self.tools_enabled_chk = QCheckBox("Tools")
        self.tools_enabled_chk.setChecked(True)
        self.tools_enabled_chk.setToolTip("Enable workspace & Git tool calling for KALI Runtime")
        p_lay.addWidget(self.tools_enabled_chk)

        self.lean_tools_chk = QCheckBox("Lean tools")
        self.lean_tools_chk.setChecked(
            bool(getattr(self.state.config_service.config.ai, "lean_local_tools", False))
        )
        self.lean_tools_chk.setToolTip(
            "Expose only five core read-only IDE tools to reduce local-model prefill latency"
        )
        p_lay.addWidget(self.lean_tools_chk)
        p_lay.addStretch(1)

        # Runtime parameters persist to config.ai and are written into the
        # project Kilo config for the next local-model task.
        self.temp_spin.valueChanged.connect(
            lambda v: self._persist_ai_setting("temperature", round(float(v), 2))
        )
        self.top_p_spin.valueChanged.connect(
            lambda v: self._persist_ai_setting("top_p", round(float(v), 2))
        )
        self.ctx_combo.currentIndexChanged.connect(
            lambda i: self._persist_ai_setting(
                "ollama_context_tokens", int(self.ctx_combo.itemData(i) or 16384)
            )
        )
        self.keep_alive_combo.currentIndexChanged.connect(
            lambda i: self._persist_ai_setting(
                "ollama_keep_alive", str(self.keep_alive_combo.itemData(i) or "30m")
            )
        )
        self.lean_tools_chk.toggled.connect(
            lambda checked: self._persist_ai_setting("lean_local_tools", bool(checked))
        )

        # Hidden combo widgets kept for API/test compatibility & popup menu sync
        self.kilo_session_combo = QComboBox()
        self.kilo_session_combo.setVisible(False)
        self.kilo_session_combo.addItem("New Kilo session", "")
        self.kilo_session_combo.currentIndexChanged.connect(self._on_kilo_session_selected)

        self.kilo_auto_approve = QCheckBox()
        self.kilo_auto_approve.setVisible(False)
        self._action_auto_approve.toggled.connect(self.kilo_auto_approve.setChecked)
        self.kilo_auto_approve.toggled.connect(self._action_auto_approve.setChecked)

        self.kilo_autonomous = QCheckBox()
        self.kilo_autonomous.setVisible(False)
        self._action_autonomous.toggled.connect(self.kilo_autonomous.setChecked)
        self.kilo_autonomous.toggled.connect(self._action_autonomous.setChecked)

        # Restore persisted toggle defaults, then keep config in sync.
        try:
            ai_cfg = self.state.config_service.config.ai
            self.kilo_auto_approve.setChecked(bool(getattr(ai_cfg, "auto_approve_default", False)))
            self.kilo_autonomous.setChecked(bool(getattr(ai_cfg, "autonomous_default", False)))
        except Exception:
            pass
        self.kilo_auto_approve.toggled.connect(
            lambda c: self._persist_composer_toggle("auto_approve_default", c)
        )
        self.kilo_autonomous.toggled.connect(
            lambda c: self._persist_composer_toggle("autonomous_default", c)
        )

        self.refresh_runtime_state()
        self.kilo_model.currentTextChanged.connect(lambda *_: self._update_strip())
        self.runtime_model_combo.currentTextChanged.connect(lambda *_: self._update_strip())
        self._enter_kilo_mode()
        # The shell owns the left Explorer sidebar, so the agent panel starts
        # with its nested rail collapsed; the header buttons slide it in when
        # the user wants sessions or the plan.
        self._select_sidebar_view("chats")
        self.sidebar_stack.setVisible(False)
        self.sidebar_toggle.blockSignals(True)
        self.sidebar_toggle.setChecked(False)
        self.sidebar_toggle.blockSignals(False)
        self.plan_toggle.blockSignals(True)
        self.plan_toggle.setChecked(False)
        self.plan_toggle.blockSignals(False)
        self._apply_responsive_layout()

        # ── Task card + Live Plan card ────────────────────────────────
        # Result cards span the full chat width so diffs, traces and
        # plans use the whole canvas.
        self.task_card = self._build_task_card()
        self.task_card.setVisible(False)
        layout.addWidget(self.task_card)

        self.plan_card = _PlanCard()
        self.plan_card.setVisible(False)
        self.plan_card.execute_requested.connect(self._execute_active_plan)
        self.plan_card.steps_edited.connect(self._apply_plan_steps)
        layout.addWidget(self.plan_card)

        # ── Message feed ──────────────────────────────────────────────
        # Full-width: the feed spans the entire chat canvas.
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setMinimumHeight(220)
        self.chat_scroll.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.chat_scroll.setObjectName("kali-well-3d")
        self.chat_body = QWidget()
        self.chat_body.setObjectName("kali-chat-canvas")
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(16, 14, 16, 14)
        self.chat_layout.setSpacing(10)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)
        layout.addWidget(self.chat_scroll, 1)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._chat_edge_shade = ScrollEdgeShade(self.chat_scroll)

        self._chat_minimap = _ChatMinimap(self.chat_scroll)
        self._chat_minimap.position_clicked.connect(self._jump_to_chat_ratio)
        self._chat_minimap.hide()

        self._jump_latest_btn = QPushButton("↓  Jump to latest", self.chat_scroll)
        self._jump_latest_btn.setObjectName("jumpLatestBtn")
        self._jump_latest_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._jump_latest_btn.setToolTip("Scroll to the newest message")
        self._jump_latest_btn.clicked.connect(lambda: self._scroll_chat_to_bottom(force=True))
        self._jump_latest_btn.hide()
        self._chat_follow_tail = True
        self._unseen_messages = 0
        self.chat_scroll.verticalScrollBar().valueChanged.connect(self._on_chat_scrolled)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setVisible(False)
        self._active_assistant: _MessageBubble | None = None
        self._active_trace: _ExecutionTrace | None = None
        self._active_fanout: _SubagentFanOutCard | None = None
        self._verification_gate: _VerificationGateCard | None = None
        self._checkpoint_bar: _CheckpointChipBar | None = None
        self._streaming_label: QLabel | None = None

        self._insert_empty_card()

        # ── Approval card (supports both KALI Runtime and Kilo ACP) ──
        self.approval_card = self._build_approval_card()
        self.approval_card.setVisible(False)
        layout.addWidget(self.approval_card)

        # ── Subagent Fan-Out Card ──────────────────────────────────────
        self._active_fanout = _SubagentFanOutCard(parent=self.chat_body)
        self._active_fanout.setVisible(False)
        self._active_fanout.subagent_selected.connect(self._on_fanout_subagent_selected)
        layout.addWidget(self._active_fanout)

        # ── Verification Gate Card ─────────────────────────────────────
        self._verification_gate = _VerificationGateCard(parent=self.chat_body)
        self._verification_gate.setVisible(False)
        self._verification_gate.re_run_requested.connect(self._on_verification_rerun)
        layout.addWidget(self._verification_gate)

        # ── Checkpoint Chip Bar ────────────────────────────────────────
        self._checkpoint_bar = _CheckpointChipBar(parent=self.chat_body)
        self._checkpoint_bar.setVisible(False)
        self._checkpoint_bar.checkpoint_selected.connect(self._on_checkpoint_diff)
        self._checkpoint_bar.checkpoint_restore.connect(self._on_checkpoint_restore)
        layout.addWidget(self._checkpoint_bar)

        # ── Composer ─────────────────────────────────────────────────
        # Follow-up suggestion chips (web parity: kali-followups footer).
        self.followup_bar = QWidget()
        followup_layout = QHBoxLayout(self.followup_bar)
        followup_layout.setContentsMargins(12, 4, 12, 0)
        followup_layout.setSpacing(6)
        followup_layout.addStretch(1)
        for label, prompt in (
            ("Review for edge cases", "Review the solution above for bugs, edge cases, and regressions."),
            ("Add unit tests", "Write clean unit tests covering the changes or logic discussed above."),
        ):
            chip = QPushButton(label)
            chip.setObjectName("kali-btn-secondary-3d")
            chip.setProperty("secondary", True)
            chip.setProperty("variant", "followup")
            chip.setToolTip(prompt)
            chip.clicked.connect(lambda _checked=False, p=prompt: self.set_prefilled_prompt(p))
            followup_layout.addWidget(chip)
        checks_chip = QPushButton("Run checks")
        checks_chip.setObjectName("kali-btn-secondary-3d")
        checks_chip.setProperty("secondary", True)
        checks_chip.setProperty("variant", "followup")
        checks_chip.setToolTip("Run the TypeScript check preset in the Checks panel")
        checks_chip.clicked.connect(self.run_checks_requested.emit)
        followup_layout.addWidget(checks_chip)
        self._fix_verification_btn = QPushButton("Fix verification failures")
        self._fix_verification_btn.setObjectName("kali-btn-secondary-3d")
        self._fix_verification_btn.setProperty("secondary", True)
        self._fix_verification_btn.setProperty("variant", "followup")
        self._fix_verification_btn.setToolTip(
            "The verification gate reported failing tests/lint. Ask the agent to fix them."
        )
        self._fix_verification_btn.clicked.connect(
            lambda: self.set_prefilled_prompt(
                "The verification gate reported failures. Fix the failing tests/lint "
                "issues above, then run the checks again."
            )
        )
        self._fix_verification_btn.setVisible(False)
        followup_layout.addWidget(self._fix_verification_btn)
        self.followup_bar.setVisible(False)
        self.followup_bar.setMaximumWidth(CHAT_COLUMN_MAX)
        self.followup_bar.setMinimumWidth(0)
        layout.addWidget(self.followup_bar, 0, Qt.AlignmentFlag.AlignHCenter)

        composer_wrapper = QWidget()
        self.composer_wrapper = composer_wrapper
        composer_wrapper.setObjectName("chatComposerWrapper")
        composer_wrapper.setMaximumWidth(CHAT_COLUMN_MAX)
        composer_wrapper.setMinimumWidth(0)
        composer_wrapper.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        wrapper_layout = QVBoxLayout(composer_wrapper)
        wrapper_layout.setContentsMargins(14, 4, 14, 8)
        wrapper_layout.setSpacing(0)

        composer = ChatSlab(kind="composer")
        composer.setObjectName("chatComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(
            12 + int(SLAB_PAD), 9 + int(SLAB_PAD), 10 + int(SLAB_PAD), 8 + int(SLAB_PAD)
        )
        composer_layout.setSpacing(4)

        # Attached context chip strip
        self._context_bar = QWidget()
        self._context_layout = QHBoxLayout(self._context_bar)
        self._context_layout.setContentsMargins(0, 0, 0, 0)
        self._context_layout.setSpacing(6)
        self._context_layout.addStretch(1)
        self._context_bar.setVisible(False)
        composer_layout.addWidget(self._context_bar)

        self.input = _TaskInput()
        self.input.setObjectName("kali-input-3d")
        self._update_placeholder()
        self.input.submit_requested.connect(self.send_message)
        self.input.history_navigate_requested.connect(self._navigate_prompt_history)
        self.input.attach_slash_commands(SLASH_COMMANDS, self._handle_slash_command)
        self.input.set_file_provider(self._mention_file_candidates)
        self.input.set_agent_provider(self._mention_agent_candidates)
        self.input.quick_context_requested.connect(self.context_requested.emit)
        self.input.mention_file_requested.connect(self._attach_mentioned_file)
        self.input.files_dropped.connect(self._attach_dropped_files)
        composer.setProperty("focused", "false")
        self.input.focus_changed.connect(
            lambda focused, frame=composer: self._set_composer_focus(frame, focused)
        )
        composer_layout.addWidget(self.input)

        # Primary composer row: attach, agent/model, approval mode, budget,
        # more options, stop, and send. Secondary controls live in details.
        primary_row = QHBoxLayout()
        primary_row.setContentsMargins(0, 0, 0, 0)
        primary_row.setSpacing(6)

        self.context_btn = QToolButton()
        self.context_btn.setObjectName("kali-btn-ghost-3d")
        self.context_btn.setText("@ Context")
        self.context_btn.setToolTip("Attach active file, selection, Git diff, or workspace context")
        self.context_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ctx_menu = QMenu(self.context_btn)
        ctx_menu.addAction("Attach active file", lambda: self.context_requested.emit("active_file"))
        ctx_menu.addAction("Attach editor selection", lambda: self.context_requested.emit("selection"))
        ctx_menu.addAction(
            "Attach editor context (cursor + diagnostics)",
            lambda: self.context_requested.emit("editor_context"),
        )
        ctx_menu.addAction("Attach editor diagnostics", lambda: self.context_requested.emit("diagnostics"))
        ctx_menu.addAction("Attach Git diff", lambda: self.context_requested.emit("git_diff"))
        ctx_menu.addAction("Attach workspace overview", lambda: self.context_requested.emit("workspace"))
        ctx_menu.addAction("Attach Kilo rules / AGENTS.md", lambda: self.context_requested.emit("kilo_rules"))
        ctx_menu.addSeparator()
        ctx_menu.addAction("Attach file from disk…", self._attach_files_dialog)
        self.context_btn.setMenu(ctx_menu)
        primary_row.addWidget(self.context_btn)

        # Approval chip (screenshot parity: "Standard" + lock inside the
        # composer toolbar). A view over permission_combo: clicking opens
        # the mode menu; combo changes re-sync the label.
        self.approval_chip = QToolButton()
        self.approval_chip.setObjectName("kali-pill-btn")
        self.approval_chip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.approval_chip.setToolTip("Execution approval mode for agent tool calls")
        approval_menu = QMenu(self.approval_chip)
        for mode_key, mode_label in MODE_LABELS.items():
            approval_menu.addAction(mode_label, lambda mk=str(mode_key): self.set_permission_mode(mk))
        self.approval_chip.setMenu(approval_menu)
        self.permission_combo.currentIndexChanged.connect(lambda _i: self._sync_approval_chip())
        self._sync_approval_chip()
        primary_row.addWidget(self.approval_chip)

        primary_row.addWidget(self.agent_btn)

        self.budget_chip = QLabel("")
        self.budget_chip.setObjectName("kali-chip-3d")
        self.budget_chip.setToolTip("Context window budget for the next prompt")
        primary_row.addWidget(self.budget_chip)
        self.input.textChanged.connect(self._update_budget_chip)
        self.ctx_combo.currentIndexChanged.connect(self._update_budget_chip)
        self.run_finished.connect(self._update_budget_chip)
        self._update_budget_chip()

        primary_row.addStretch(1)

        self.details_btn = QToolButton()
        self.details_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.details_btn, "settings")
        self.details_btn.setCheckable(True)
        self.details_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.details_btn.setToolTip("More composer options")
        self.details_btn.toggled.connect(self._toggle_composer_details)
        primary_row.addWidget(self.details_btn)

        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.setProperty("secondary", True)
        self.cancel_btn.setObjectName("kali-btn-stop")
        self.cancel_btn.setToolTip("Stop the running turn (Esc while reading the chat)")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setVisible(False)
        primary_row.addWidget(self.cancel_btn)

        self.send_btn = DepthSendButton()
        self.send_btn.setObjectName("kali-btn-send")
        self._apply_ui_icon(self.send_btn, "send", size=18)
        self.send_btn.setToolTip("Send (Enter)")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        self.send_btn.clicked.connect(self.send_btn.pulse)
        primary_row.addWidget(self.send_btn)

        composer_layout.addLayout(primary_row)

        # Secondary composer controls: model/route/role/params/export and
        # conversation actions. Kept behind the details button so the
        # default composer stays calm.
        self.details_panel = QWidget()
        self.details_panel.setObjectName("chatDetailsPanel")
        self.details_panel.setMaximumWidth(CHAT_COLUMN_MAX)
        details_layout = QVBoxLayout(self.details_panel)
        details_layout.setContentsMargins(12, 6, 12, 8)
        details_layout.setSpacing(6)

        details_title = QLabel("Composer settings")
        details_title.setObjectName("kali-text-muted")
        details_layout.addWidget(details_title)
        details_layout.addWidget(selector_row)
        details_layout.addWidget(self._params_bar)

        self.clear_btn = QPushButton("New chat")
        self.clear_btn.setProperty("secondary", True)
        self.clear_btn.setObjectName("kali-btn-secondary-3d")
        self.clear_btn.clicked.connect(self.clear_chat)

        self.background_btn = QPushButton("Background")
        self.background_btn.setProperty("secondary", True)
        self.background_btn.setObjectName("kali-btn-secondary-3d")
        self.background_btn.setCheckable(True)
        self.background_btn.setToolTip(
            "Send the next message as a parallel background agent in an isolated "
            "git worktree instead of the main conversation"
        )

        details_actions = QVBoxLayout()
        details_actions.setSpacing(6)
        conv_title = QLabel("Conversation")
        conv_title.setObjectName("kali-text-muted")
        details_actions.addWidget(conv_title)
        conv_row = QHBoxLayout()
        conv_row.setSpacing(6)
        conv_row.addWidget(self.clear_btn)
        conv_row.addWidget(self.background_btn)
        conv_row.addStretch(1)
        details_actions.addLayout(conv_row)
        details_layout.addLayout(details_actions)

        self.details_panel.setVisible(False)
        self._toggle_composer_details(False)

        wrapper_layout.addWidget(composer)
        wrapper_layout.addWidget(self.details_panel)
        self.composer_hint = QLabel("Enter to send · Shift+Enter newline")
        self.composer_hint.setObjectName("composerHint")
        self.composer_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        wrapper_layout.addWidget(self.composer_hint)
        wrapper_layout.addWidget(self.workspace_footer)

        layout.addWidget(composer_wrapper, 0, Qt.AlignmentFlag.AlignHCenter)
    def _build_chat_find_bar(self) -> QFrame:
        """Compact find bar for searching the visible conversation."""
        bar = QFrame()
        bar.setObjectName("chatFindBar")
        bar.setVisible(False)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(6)
        self._chat_find_input = QLineEdit()
        self._chat_find_input.setObjectName("chatFindInput")
        self._chat_find_input.setPlaceholderText("Find in conversation…")
        self._chat_find_input.setClearButtonEnabled(True)
        self._chat_find_input.textChanged.connect(self._on_chat_find_changed)
        self._chat_find_input.returnPressed.connect(self._chat_find_next)
        row.addWidget(self._chat_find_input, 1)
        self._chat_find_count = QLabel("")
        self._chat_find_count.setObjectName("chatFindCount")
        row.addWidget(self._chat_find_count)
        self._chat_find_select_btn = QToolButton()
        self._chat_find_select_btn.setObjectName("chatFindButton")
        self._chat_find_select_btn.setText("Select matches")
        self._chat_find_select_btn.setToolTip("Select every matching message for bulk copy")
        self._chat_find_select_btn.setAccessibleName("Select matching messages")
        self._chat_find_select_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_find_select_btn.setEnabled(False)
        self._chat_find_select_btn.clicked.connect(self.select_found_messages)
        row.addWidget(self._chat_find_select_btn)
        self._chat_find_prev_btn = QToolButton()
        self._chat_find_prev_btn.setObjectName("chatFindButton")
        self._apply_ui_icon(self._chat_find_prev_btn, "chevron_up", size=13)
        self._chat_find_prev_btn.setToolTip("Previous match (Shift+Enter)")
        self._chat_find_prev_btn.setAccessibleName("Previous match")
        self._chat_find_prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_find_prev_btn.clicked.connect(self._chat_find_prev)
        row.addWidget(self._chat_find_prev_btn)
        self._chat_find_next_btn = QToolButton()
        self._chat_find_next_btn.setObjectName("chatFindButton")
        self._apply_ui_icon(self._chat_find_next_btn, "chevron_down", size=13)
        self._chat_find_next_btn.setToolTip("Next match (Enter)")
        self._chat_find_next_btn.setAccessibleName("Next match")
        self._chat_find_next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_find_next_btn.clicked.connect(self._chat_find_next)
        row.addWidget(self._chat_find_next_btn)
        self._chat_find_close_btn = QToolButton()
        self._chat_find_close_btn.setObjectName("chatFindButton")
        self._apply_ui_icon(self._chat_find_close_btn, "close", size=13)
        self._chat_find_close_btn.setToolTip("Close find (Esc)")
        self._chat_find_close_btn.setAccessibleName("Close chat find")
        self._chat_find_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._chat_find_close_btn.clicked.connect(self.hide_chat_find)
        row.addWidget(self._chat_find_close_btn)
        self._chat_find_matches: list = []
        self._chat_find_index = -1
        return bar

    def _build_message_select_bar(self) -> QFrame:
        """Selection bar for picking several chat messages at once."""
        bar = QFrame()
        bar.setObjectName("chatFindBar")
        bar.setVisible(False)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 6, 12, 6)
        row.setSpacing(6)
        self._msg_select_count = QLabel("0 messages selected")
        self._msg_select_count.setObjectName("chatFindCount")
        row.addWidget(self._msg_select_count)
        row.addStretch(1)
        self._msg_select_all_btn = QToolButton()
        self._msg_select_all_btn.setObjectName("chatFindButton")
        self._msg_select_all_btn.setText("Select all")
        self._msg_select_all_btn.setToolTip("Select every message in this chat")
        self._msg_select_all_btn.setAccessibleName("Select or deselect all messages")
        self._msg_select_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._msg_select_all_btn.clicked.connect(self.toggle_select_all_messages)
        row.addWidget(self._msg_select_all_btn)
        self._msg_copy_selected_btn = QToolButton()
        self._msg_copy_selected_btn.setObjectName("chatFindButton")
        self._msg_copy_selected_btn.setText("Copy selected")
        self._msg_copy_selected_btn.setToolTip("Copy the selected messages to the clipboard")
        self._msg_copy_selected_btn.setAccessibleName("Copy selected messages")
        self._msg_copy_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._msg_copy_selected_btn.clicked.connect(self.copy_selected_messages)
        row.addWidget(self._msg_copy_selected_btn)
        self._msg_export_selected_btn = QToolButton()
        self._msg_export_selected_btn.setObjectName("chatFindButton")
        self._msg_export_selected_btn.setText("Export selected")
        self._msg_export_selected_btn.setToolTip("Write the selected messages to a Markdown file")
        self._msg_export_selected_btn.setAccessibleName("Export selected messages")
        self._msg_export_selected_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._msg_export_selected_btn.clicked.connect(self.export_selected_markdown)
        row.addWidget(self._msg_export_selected_btn)
        self._msg_select_done_btn = QToolButton()
        self._msg_select_done_btn.setObjectName("chatFindButton")
        self._msg_select_done_btn.setText("Done")
        self._msg_select_done_btn.setToolTip("Exit message selection (Esc)")
        self._msg_select_done_btn.setAccessibleName("Exit message selection")
        self._msg_select_done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._msg_select_done_btn.clicked.connect(self.exit_message_selection)
        row.addWidget(self._msg_select_done_btn)
        return bar

    def show_chat_find(self) -> None:
        bar = getattr(self, "_chat_find_bar", None)
        if bar is None:
            return
        bar.setVisible(True)
        self._chat_find_input.setFocus()
        self._chat_find_input.selectAll()
        self._on_chat_find_changed(self._chat_find_input.text())

    def hide_chat_find(self) -> None:
        bar = getattr(self, "_chat_find_bar", None)
        if bar is None:
            return
        bar.setVisible(False)
        self._chat_find_clear_highlights()
        self._chat_find_matches = []
        self._chat_find_index = -1
        self._chat_find_select_btn.setEnabled(False)
        self.input.setFocus()

    def _searchable_chat_widgets(self) -> list:
        if not hasattr(self, "chat_body"):
            return []
        return [
            widget
            for widget in self.chat_body.findChildren(QWidget)
            if callable(getattr(widget, "set_search_state", None))
            and callable(getattr(widget, "search_text", None))
        ]

    def _chat_find_clear_highlights(self) -> None:
        for widget in self._searchable_chat_widgets():
            widget.set_search_state("")

    def _on_chat_find_changed(self, text: str) -> None:
        self._chat_find_clear_highlights()
        needle = str(text or "").strip().lower()
        self._chat_find_matches = []
        self._chat_find_index = -1
        if not needle:
            self._chat_find_count.setText("")
            self._chat_find_select_btn.setEnabled(False)
            return
        for widget in self._searchable_chat_widgets():
            if needle in str(widget.search_text() or "").lower():
                self._chat_find_matches.append(widget)
        self._chat_find_select_btn.setEnabled(
            any(isinstance(match, _MessageBubble) for match in self._chat_find_matches)
        )
        if not self._chat_find_matches:
            self._chat_find_count.setText("No matches")
            return
        self._chat_find_index = 0
        self._chat_find_apply(scroll=True)

    def _chat_find_apply(self, *, scroll: bool) -> None:
        matches = getattr(self, "_chat_find_matches", [])
        index = getattr(self, "_chat_find_index", -1)
        for position, bubble in enumerate(matches):
            bubble.set_search_state("active" if position == index else "match")
        if 0 <= index < len(matches):
            self._chat_find_count.setText(f"{index + 1} of {len(matches)}")
            if scroll:
                self.chat_scroll.ensureWidgetVisible(matches[index], 0, 60)

    def _chat_find_next(self) -> None:
        matches = getattr(self, "_chat_find_matches", [])
        if not matches:
            return
        self._chat_find_index = (self._chat_find_index + 1) % len(matches)
        self._chat_find_apply(scroll=True)

    def _chat_find_prev(self) -> None:
        matches = getattr(self, "_chat_find_matches", [])
        if not matches:
            return
        self._chat_find_index = (self._chat_find_index - 1) % len(matches)
        self._chat_find_apply(scroll=True)

    def _set_composer_focus(self, frame: QFrame, focused: bool) -> None:
        """Toggle the composer focus ring via the ``focused`` dynamic property."""
        if frame is None:
            return
        frame.setProperty("focused", "true" if focused else "false")
        if isinstance(frame, ChatSlab):
            frame.set_state("focus" if focused else "")
        style = frame.style()
        style.unpolish(frame)
        style.polish(frame)
        frame.update()

    def _sync_chat_column(self) -> None:
        """Keep the conversation in one centred 780 px column."""
        if not hasattr(self, "chat_scroll") or not hasattr(self, "chat_layout"):
            return
        viewport = self.chat_scroll.viewport()
        avail = viewport.width() if viewport is not None else self.chat_scroll.width()
        if avail <= 0:
            avail = self.chat_scroll.width()
        content_max = CHAT_COLUMN_MAX - 36
        side = max(18, (avail - content_max) // 2)
        margins = self.chat_layout.contentsMargins()
        if margins.left() != side or margins.right() != side:
            self.chat_layout.setContentsMargins(side, 16, side, 16)
        wrapper = getattr(self, "composer_wrapper", None)
        if wrapper is not None:
            target = max(300, min(CHAT_COLUMN_MAX, avail - 32))
            if wrapper.width() != target:
                wrapper.setFixedWidth(target)
        followup = getattr(self, "followup_bar", None)
        if followup is not None:
            followup.setMaximumWidth(max(300, min(CHAT_COLUMN_MAX, avail - 32)))
        self._position_jump_latest()
        self._sync_chat_minimap()

    def _position_jump_latest(self) -> None:
        button = getattr(self, "_jump_latest_btn", None)
        if button is None or not button.isVisible():
            return
        button.adjustSize()
        x = (self.chat_scroll.width() - button.width()) // 2
        y = self.chat_scroll.height() - button.height() - 14
        button.move(max(0, x), max(0, y))
        button.raise_()

    def _on_chat_scrolled(self, value: int) -> None:
        button = getattr(self, "_jump_latest_btn", None)
        bar = getattr(getattr(self, "chat_scroll", None), "verticalScrollBar", lambda: None)()
        if button is None or bar is None:
            return
        self._chat_follow_tail = (bar.maximum() - value) <= 24
        if self._chat_follow_tail and getattr(self, "_unseen_messages", 0):
            self._unseen_messages = 0
            button.setText(self._jump_latest_label())
        should_show = (bar.maximum() - value) > 80
        if should_show != button.isVisible():
            button.setVisible(should_show)
            if should_show:
                self._position_jump_latest()
        self._sync_chat_minimap()

    def _jump_to_chat_ratio(self, ratio: float) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(int(max(0.0, min(1.0, float(ratio))) * bar.maximum()))

    def _sync_chat_minimap(self) -> None:
        minimap = getattr(self, "_chat_minimap", None)
        if minimap is None or not hasattr(self, "chat_body"):
            return
        viewport = self.chat_scroll.viewport()
        if viewport is None:
            return
        body = self.chat_body
        height = body.height()
        if height <= viewport.height() + 30:
            minimap.hide()
            return
        markers: list[tuple[str, float]] = []
        for bubble in body.findChildren(_MessageBubble):
            if not bubble.isVisible():
                continue
            top = bubble.mapTo(body, QPoint(0, 0)).y()
            markers.append((bubble.kind, top / height))
        for card in body.findChildren(_ToolCard):
            if not card.isVisible():
                continue
            top = card.mapTo(body, QPoint(0, 0)).y()
            markers.append(("tool", top / height))
        bar = self.chat_scroll.verticalScrollBar()
        content_height = max(1, bar.maximum() + viewport.height())
        minimap.set_state(
            markers,
            bar.value() / content_height,
            viewport.height() / content_height,
        )
        width = 10
        x = max(0, self.chat_scroll.width() - width - 8)
        minimap.setGeometry(x, 8, width, max(40, viewport.height() - 16))
        minimap.show()
        minimap.raise_()

    def _jump_latest_label(self) -> str:
        n = getattr(self, "_unseen_messages", 0)
        if n > 0:
            return f"↓  {n} new message{'s' if n != 1 else ''}"
        return "↓  Jump to latest"

    def _note_unseen_message(self, count: int = 1) -> None:
        if getattr(self, "_chat_follow_tail", True):
            return
        self._unseen_messages = getattr(self, "_unseen_messages", 0) + max(1, int(count))
        button = getattr(self, "_jump_latest_btn", None)
        if button is not None:
            button.setText(self._jump_latest_label())
            self._position_jump_latest()

    def _apply_responsive_layout(self) -> None:
        """Adapt header/composer density to the dock width (VS Code sidebar)."""
        if not hasattr(self, "strip_label"):
            return
        self._sync_chat_column()
        width = self.width()
        self._reflow_starter_grid(width)
        compact = width < BREAKPOINTS["dock_compact"]
        for widget in (
            getattr(self, "strip_label", None),
            getattr(self, "budget_chip", None),
        ):
            if widget is not None:
                widget.setVisible(not compact)
        if compact:
            for widget in (getattr(self, "approval_chip", None), getattr(self, "details_btn", None)):
                if widget is not None:
                    widget.setVisible(False)
        else:
            for widget in (getattr(self, "approval_chip", None), getattr(self, "details_btn", None)):
                if widget is not None:
                    widget.setVisible(True)
        for chip in getattr(self, "_hint_chips", []):
            chip.setVisible(width >= BREAKPOINTS["dock_hint"])
        hint = getattr(self, "composer_hint", None)
        if hint is not None:
            hint.setVisible(width >= BREAKPOINTS["dock_hint"])
        # Hide the plan toggle entirely when there is no plan rail to show.
        plan_toggle = getattr(self, "plan_toggle", None)
        if plan_toggle is not None:
            plan_toggle.setVisible(not compact)

    def _reflow_starter_grid(self, width: int) -> None:
        """Stack quick-start tiles in one column when the dock is narrow."""
        grid = getattr(self, "_starter_grid", None)
        tiles = getattr(self, "_starter_tiles", None)
        if grid is None or not tiles:
            return
        columns = 2 if width >= 400 else 1
        if getattr(self, "_starter_grid_columns", None) == columns:
            return
        for tile in tiles:
            grid.removeWidget(tile)
        for index, tile in enumerate(tiles):
            row, column = divmod(index, columns)
            grid.addWidget(tile, row, column)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1 if columns == 2 else 0)
        self._starter_grid_columns = columns
        grid.invalidate()
        grid.activate()

    def _sync_approval_chip(self) -> None:
        """Mirror the permission combo's current mode onto the composer chip."""
        chip = getattr(self, "approval_chip", None)
        if chip is None:
            return
        mode = self.permission_combo.currentData()
        chip.setText(str(MODE_LABELS.get(mode, mode or next(iter(MODE_LABELS)))))
    def _toggle_composer_details(self, checked: bool) -> None:
        """Show/hide secondary composer controls and update the trigger."""
        if not hasattr(self, "details_panel"):
            return
        self.details_panel.setVisible(checked)
        self._apply_ui_icon(self.details_btn, "check" if checked else "settings")
    def _insert_empty_card(self) -> None:
        """Add the welcome card centered as a column inside the chat feed."""
        self.empty_card = self._build_empty_state_card()
        self.empty_card.setObjectName("kali-empty-card")
        self.empty_card.setMaximumWidth(720)
        empty_row = QHBoxLayout()
        empty_row.setContentsMargins(0, 0, 0, 0)
        empty_row.addWidget(self.empty_card, 1)
        self.chat_layout.insertStretch(0, 1)
        self.chat_layout.insertLayout(1, empty_row)

    def _dismiss_empty_state(self) -> None:
        card = getattr(self, "empty_card", None)
        if card is None:
            return
        # A freshly inserted empty card is not shown until the next event-loop
        # pass, and that pass can re-show it when the layout reparents it.
        # Hide now and once more after the layout settles.
        if not card.isHidden():
            card.setVisible(False)
        self.chat_layout.setStretch(0, 0)
        single_shot(self, 0, card.hide)
    def _build_empty_state_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(22, 30, 22, 20)
        layout.setSpacing(10)

        tokens = getattr(self, "_tokens", None) or active_tokens()
        mark = HoloMark(tokens, size=68, parent=card)
        mark.setObjectName("emptyStateMark")
        mark.set_animated(motion_allowed(getattr(self, "state", None)))
        self.empty_mark = mark
        layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(2)

        from aura.ui.widgets.premium_pages import GradientTextLabel

        hero = GradientTextLabel(
            "What can I help you build?",
            tokens,
            pixel_size=17,
            align=Qt.AlignmentFlag.AlignHCenter,
        )
        hero.setWordWrap(True)
        hero.setObjectName("kali-text-hero")
        hero.set_animated(motion_allowed(getattr(self, "state", None)))
        self.empty_hero = hero
        layout.addWidget(hero, 0, Qt.AlignmentFlag.AlignHCenter)

        self.empty_state = QLabel(
            "Describe a task and the agent will plan, edit, and verify it in your "
            "workspace. Attach files with @ or pick a quick start."
        )
        self.empty_state.setObjectName("kali-text-muted")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_state)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        starters = [
            ("Explain", "Explain active file", "explain_file", "file", "Active file"),
            ("Review", "Review Git diff", "review_diff", "git_branch", "Git diff"),
            ("Fix error", "Fix this error", "fix_error", "alert", "This error"),
            ("Tests", "Generate tests", "generate_tests", "check", "New tests"),
            ("Refactor", "Refactor selection", "refactor_selection", "activity", "Selection"),
            ("Docs", "Add documentation", "add_documentation", "output", "Docstrings"),
        ]
        self._starter_tiles: list[StarterTile] = []
        motion_on = motion_allowed(getattr(self, "state", None))
        for index, (label, description, kind, icon_name, subtitle) in enumerate(starters):
            btn = StarterTile(label, icon_name, tokens, card, description=subtitle)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.setToolTip(f"Start with: {description}")
            btn.setAccessibleName(description)
            btn.set_animated(motion_on)
            btn.clicked.connect(lambda _=False, k=kind: self._trigger_starter(k))
            self._starter_tiles.append(btn)
            grid.addWidget(btn, index // 2, index % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(12)
        self._starter_grid = grid
        self._starter_grid_columns = 2
        layout.addSpacing(4)
        layout.addLayout(grid)

        self._empty_recents_widget = QWidget(card)
        recents_wrap = QVBoxLayout(self._empty_recents_widget)
        recents_wrap.setContentsMargins(0, 2, 0, 0)
        recents_wrap.setSpacing(4)
        recents_title = QLabel("Recent chats")
        recents_title.setObjectName("kali-text-muted")
        recents_wrap.addWidget(recents_title)
        self._empty_recents_layout = QHBoxLayout()
        self._empty_recents_layout.setContentsMargins(0, 0, 0, 0)
        self._empty_recents_layout.setSpacing(6)
        recents_wrap.addLayout(self._empty_recents_layout)
        self._empty_recents_widget.setVisible(False)
        layout.addWidget(self._empty_recents_widget)
        self.refresh_empty_recents()

        self._hint_chips: list[QLabel] = []
        hints = QHBoxLayout()
        hints.setSpacing(6)
        hints.addStretch(1)
        for text in ("Enter Send", "Shift+Enter Newline"):
            chip = QLabel(text)
            chip.setObjectName("kali-chip-3d")
            chip.setProperty("state", "idle")
            hints.addWidget(chip)
            self._hint_chips.append(chip)
        hints.addStretch(1)
        layout.addLayout(hints)
        return card

    def refresh_empty_recents(self) -> None:
        """Populate the empty state with up to three recent saved chats."""
        widget = getattr(self, "_empty_recents_widget", None)
        layout = getattr(self, "_empty_recents_layout", None)
        if widget is None or layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            child = item.widget()
            if child is not None:
                child.deleteLater()
        storage = getattr(self.state, "storage", None)
        root = getattr(getattr(self.state, "workspace", None), "root", None)
        if storage is None or root is None:
            widget.setVisible(False)
            return
        try:
            records = storage.list_sessions(str(root))
        except Exception:
            records = []
        recents = [
            record
            for record in records
            if not getattr(record, "archived", False) and getattr(record, "messages", None)
        ]
        recents.sort(
            key=lambda record: float(getattr(record, "updated_at", 0.0) or 0.0),
            reverse=True,
        )
        recents = recents[:3]
        if not recents:
            widget.setVisible(False)
            return
        for record in recents:
            title = str(getattr(record, "title", "") or "Untitled chat").strip()
            label = title if len(title) <= 22 else title[:21].rstrip() + "…"
            btn = QPushButton(label, widget)
            btn.setObjectName("kali-btn-secondary-3d")
            btn.setProperty("secondary", True)
            btn.setProperty("variant", "followup")
            btn.setToolTip(f"Open chat: {title}")
            btn.clicked.connect(lambda _=False, sid=record.id: self.load_session(sid))
            layout.addWidget(btn)
        layout.addStretch(1)
        widget.setVisible(True)

    def _build_task_card(self) -> QFrame:
        card = ChatSlab(kind="card")
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(
            14 + int(SLAB_PAD), 10 + int(SLAB_PAD), 14 + int(SLAB_PAD), 10 + int(SLAB_PAD)
        )
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        dot = QLabel("")
        dot.setObjectName("kali-chip-3d")
        dot.setFixedSize(16, 16)
        dot_icon = ui_icon("activity", str(self._tokens.get("warning") or "#d6a44a"), size=12)
        if not dot_icon.isNull():
            dot.setPixmap(dot_icon.pixmap(12, 12))
        top.addWidget(dot)
        self.task_title = QLabel()
        self.task_title.setObjectName("kali-text-strong")
        self.task_title.setWordWrap(True)
        top.addWidget(self.task_title, 1)
        self.task_state = QLabel("Running")
        self.task_state.setObjectName("kali-chip-3d")
        self.task_state.setProperty("state", "busy")
        top.addWidget(self.task_state)
        self.task_queue_label = QLabel()
        self.task_queue_label.setObjectName("kali-text-muted")
        self.task_queue_label.setVisible(False)
        top.addWidget(self.task_queue_label)
        layout.addLayout(top)
        self.task_meta = QLabel("0s")
        self.task_meta.setObjectName("kali-text-muted")
        layout.addWidget(self.task_meta)
        self.coding_task_label = QLabel()
        self.coding_task_label.setObjectName("kali-text-muted")
        self.coding_task_label.setVisible(False)
        layout.addWidget(self.coding_task_label)
        return card
    def _build_approval_card(self) -> QFrame:
        card = ChatSlab(kind="card")
        card.setObjectName("kali-card-3d")
        card.setProperty("state", "warning")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(
            14 + int(SLAB_PAD), 12 + int(SLAB_PAD), 14 + int(SLAB_PAD), 12 + int(SLAB_PAD)
        )
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        warn = QLabel("")
        warn.setObjectName("kali-chip-3d")
        warn.setProperty("state", "warn")
        warn.setFixedSize(18, 18)
        warn_icon = ui_icon("alert", str(self._tokens.get("warning") or "#d6a44a"), size=14)
        if not warn_icon.isNull():
            warn.setPixmap(warn_icon.pixmap(14, 14))
        top.addWidget(warn)
        self.approval_heading = QLabel("Approval required")
        self.approval_heading.setObjectName("kali-text-strong")
        top.addWidget(self.approval_heading, 1)
        layout.addLayout(top)
        self.approval_detail = QLabel()
        self.approval_detail.setWordWrap(True)
        self.approval_detail.setObjectName("kali-text-muted")
        layout.addWidget(self.approval_detail)
        self.approval_diff = DiffView()
        layout.addWidget(self.approval_diff)

        # Dynamic Kilo ACP option buttons
        self._kilo_approval_bar = QWidget()
        self._kilo_approval_layout = QHBoxLayout(self._kilo_approval_bar)
        self._kilo_approval_layout.setContentsMargins(0, 0, 0, 0)
        self._kilo_approval_layout.setSpacing(8)
        self._kilo_approval_layout.addStretch(1)
        self._kilo_approval_bar.setVisible(False)
        layout.addWidget(self._kilo_approval_bar)
        return card
    def apply_theme(self, tokens: dict) -> None:
        self._tokens = tokens
        set_active_tokens(tokens)
        set_active_palette(tokens)
        color = str(tokens.get("text_muted") or "#989aa3")
        for btn, name, size in getattr(self, "_ui_icon_buttons", []):
            icon = ui_icon(name, color, size=size)
            if not icon.isNull():
                btn.setIcon(icon)
        motion_on = motion_allowed(getattr(self, "state", None))
        mark = getattr(self, "empty_mark", None)
        if mark is not None:
            mark.set_tokens(tokens)
            mark.set_animated(motion_on)
        for tile in getattr(self, "_starter_tiles", []):
            tile.set_tokens(tokens)
            tile.set_animated(motion_on)
        hero = getattr(self, "empty_hero", None)
        if hero is not None and hasattr(hero, "set_tokens"):
            hero.set_tokens(tokens)
        send_orb = getattr(self, "send_btn", None)
        if send_orb is not None and hasattr(send_orb, "set_tokens"):
            send_orb.set_tokens(tokens)
            send_orb.set_animated(motion_on)
        self.approval_diff.apply_theme(tokens)
        for view in self.findChildren(DiffView):
            view.apply_theme(tokens)
        for bubble in self.findChildren(_MessageBubble):
            bubble.set_tokens(tokens)
            if bubble.kind == "assistant" and bubble.raw_text:
                bubble.set_text(bubble.raw_text)
        for slab in self.findChildren(ChatSlab):
            slab.set_tokens(tokens)
            slab.set_animated(motion_on)
        header_bar = getattr(self, "chat_header_bar", None)
        if header_bar is not None:
            header_bar.set_tokens(tokens)
            header_bar.set_animated(motion_on)
    def export_markdown(self) -> None:
        md = self.transcript.toPlainText().strip()
        if not md:
            self._set_status("Nothing to export")
            return
        root = self.state.workspace.root
        start = str(
            (root or Path.home()) / f"kali-session-{self._kilo_session_id[:8] or 'session'}.md"
        )
        path, _ = QFileDialog.getSaveFileName(self, "Export Conversation", start, "Markdown (*.md);;All Files (*)")
        if not path:
            return
        try:
            Path(path).write_text(md, encoding="utf-8")
            self._set_status(f"Exported {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
    def selected_messages_markdown(self) -> str:
        selected = self.selected_messages()
        if not selected:
            return ""
        return "\n\n---\n\n".join(bubble.raw_text for bubble in selected if bubble.raw_text).strip()
    def export_selected_markdown(self) -> None:
        md = self.selected_messages_markdown()
        if not md:
            self._set_status("Nothing selected")
            return
        root = getattr(getattr(self.state, "workspace", None), "root", None)
        start = str((root or Path.home()) / "kali-selection.md")
        path, _ = QFileDialog.getSaveFileName(
            self, "Export Selected Messages", start, "Markdown (*.md);;All Files (*)"
        )
        if not path:
            return
        try:
            Path(path).write_text(md, encoding="utf-8")
            self._set_status(f"Exported {len(self.selected_messages())} selected messages")
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", str(exc))
    def _active_model_tooltip(self) -> str:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        if ai is None:
            return "No model configured"
        provider = str(getattr(ai, "provider", "") or "")
        model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "")
        local_only = bool(getattr(ai, "local_only", False))
        role = str(getattr(ai, "role_coding_agent", "") or "").strip()
        parts = [f"Provider: {provider or 'unknown'}", f"Model: {model or 'none'}"]
        if role:
            parts.append(f"Coding role: {role}")
        if local_only:
            parts.append("Local-only")
        return " | ".join(parts)
    @staticmethod
    def _content_text(content: object) -> str:
        if isinstance(content, str):
            return content
        if isinstance(content, dict):
            text = content.get("text")
            return text if isinstance(text, str) else ""
        if isinstance(content, list):
            return "".join(
                item.get("text", "")
                for item in content
                if isinstance(item, dict) and isinstance(item.get("text"), str)
            )
        return ""
    @Slot(str, str)
    def _overlay(self) -> VirtualFileOverlay | None:
        """Lazily create the per-workspace virtual file overlay (RAM-first)."""
        root = self.state.workspace.root
        if not root:
            return None
        if getattr(self, "_overlay_root", None) != str(root):
            from aura.core.virtual_file_overlay import VirtualFileOverlay

            self._overlay = VirtualFileOverlay(root)
            self._overlay_root = str(root)
        return self._overlay
    def _on_diff_apply(self, file_path: str, new_content: str) -> None:
        """Apply a diff to a file via the in-memory overlay, then commit.

        Edits are staged in RAM first (instant preview/rollback); they reach
        disk only here on explicit accept. No disk I/O during preview.
        """
        if not file_path:
            return
        overlay = self._overlay()
        if overlay is None:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Cannot apply {_esc(file_path)}: no workspace root</i><br>"
            )
            return
        try:
            overlay.stage_text(file_path, new_content)
            # Commit: the Apply action is explicit accept, so flush to disk.
            if not overlay.flush(file_path):
                self._append_html(
                    f"<i style='color:{self._tokens['error']}'>Failed to apply {_esc(file_path)}</i><br>"
                )
                return
            self._append_html(
                f"<i style='color:{self._tokens['success']}'>Applied changes to {_esc(file_path)}</i><br>"
            )
            # Trigger a checkpoint for rollback
            self.checkpoint_requested.emit()
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Failed to apply {_esc(file_path)}: {_esc(str(exc))}</i><br>"
            )
    @Slot(str)
    def _on_diff_revert(self, file_path: str) -> None:
        """Revert a file to its git state."""
        if not file_path:
            return
        try:
            root = self.state.workspace.root
            if not root:
                return
            path = root / file_path
            if path.exists():
                import subprocess
                subprocess.run(["git", "checkout", "--", file_path], cwd=root, check=True, capture_output=True)
                self._append_html(
                    f"<i style='color:{self._tokens['success']}'>Reverted {_esc(file_path)} to Git state</i><br>"
                )
            else:
                self._append_html(
                    f"<i style='color:{self._tokens['warning']}'>File {_esc(file_path)} does not exist locally</i><br>"
                )
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>Failed to revert {_esc(file_path)}: {_esc(str(exc))}</i><br>"
            )
    def clear_chat(self) -> None:
        if self._kilo_worker is not None:
            self._set_status("Cancel or wait for the running turn before starting a new chat")
            return
        self._stash_composer_draft()
        self._clear_chat_layout()
        self._message_selecting = False
        self._chat_follow_tail = True
        self._unseen_messages = 0
        if hasattr(self, "_chat_minimap"):
            self._chat_minimap.hide()
        if hasattr(self, "_jump_latest_btn"):
            self._jump_latest_btn.setText(self._jump_latest_label())
        if hasattr(self, "message_select_bar"):
            self.message_select_bar.setVisible(False)
        if hasattr(self, "_chat_find_bar"):
            self._chat_find_bar.setVisible(False)
            self._chat_find_input.blockSignals(True)
            self._chat_find_input.clear()
            self._chat_find_input.blockSignals(False)
            self._chat_find_matches = []
            self._chat_find_index = -1
        self._insert_empty_card()
        self.transcript.clear()
        self._active_assistant = None
        self._active_thought = None
        self._active_trace = None
        self._active_tool_group = None
        self._persisted_tool_keys = set()
        self._tool_terminal = set()
        self._tool_cards = {}
        self._session_digest_turns = []
        self._streaming_label = None
        self._recovery_cards = {}
        self._recovery_group = None
        self._recovery_group_header = None
        self._recovery_group_body = None
        self._recovery_group_body_layout = None
        self._recovery_group_count = 0
        self.plan_card.setVisible(False)
        self.task_card.setVisible(False)
        self.approval_card.setVisible(False)
        if hasattr(self, "_kilo_approval_bar"):
            self._kilo_approval_bar.setVisible(False)
        if getattr(self, "_active_fanout", None) is not None:
            self._active_fanout.clear()
            self._active_fanout.setVisible(False)
        if getattr(self, "_verification_gate", None) is not None:
            self._verification_gate.setVisible(False)
        if getattr(self, "_checkpoint_bar", None) is not None:
            self._checkpoint_bar.clear()
            self._checkpoint_bar.setVisible(False)
        self._kilo_running_tools = {}
        self._edit_source_bubble = None
        self._last_plan_digest = ""
        self.followup_bar.setVisible(False)
        self._attached_contexts.clear()
        self._rebuild_context_bar()
        self._update_budget_chip()
        self._kilo_session_id = ""
        self._ide_session_id = ""
        self._ide_session_root = ""
        self._kilo_session_cwd = ""
        self._kilo_task_title = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self.kilo_session_combo.setCurrentIndex(0)
        self._sync_kilo_session_actions()
        self.input.clear()
        try:
            self._kilo_queue.clear()
            self._update_queue_label()
        except Exception:
            pass
        self._kilo_pending_prompt = ""
        self._pending_kilo_permission = None
        self._kilo_connect_pending = None
        self._kilo_task_id = ""
        self._kilo_task_cwd = ""
        self._kilo_registration_id = ""
        self._kilo_files_inspected = []
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._verify_turns_without_change = 0
        self._set_status("Ready")
        self.session_updated.emit("")
    def _clear_chat_layout(self) -> None:
        while self.chat_layout.count():
            item = self.chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_nested_layout(item.layout())

    def _clear_nested_layout(self, layout) -> None:
        while layout.count():
            child = layout.takeAt(0)
            widget = child.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif child.layout() is not None:
                self._clear_nested_layout(child.layout())

    def _toggle_sessions_sidebar(self, checked: bool) -> None:
        stack = getattr(self, "sidebar_stack", None)
        if stack is None:
            sidebar = getattr(self, "sessions_sidebar", None)
            if sidebar is not None:
                sidebar.setVisible(checked and not getattr(self, "_fullscreen", False))
            return
        if checked:
            self._select_sidebar_view("chats")
            return
        stack.setVisible(False)
        plan_toggle = getattr(self, "plan_toggle", None)
        if plan_toggle is not None:
            plan_toggle.blockSignals(True)
            plan_toggle.setChecked(False)
            plan_toggle.blockSignals(False)
        self.sidebar_visibility_changed.emit(False)

    def _toggle_plan_sidebar(self, checked: bool) -> None:
        if not hasattr(self, "plan_sidebar"):
            return
        if checked:
            self._select_sidebar_view("plan")
            return
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(False)
        sidebar_toggle = getattr(self, "sidebar_toggle", None)
        if sidebar_toggle is not None:
            sidebar_toggle.blockSignals(True)
            sidebar_toggle.setChecked(False)
            sidebar_toggle.blockSignals(False)
        self.sidebar_visibility_changed.emit(False)
    def _select_sidebar_view(self, view: str) -> None:
        """Switch the agent rail view: chats | plan.

        Files, Search and Git are owned by the shell's Explorer dock; legacy
        callers asking for them land on Chats instead of a second copy.
        """
        if view in ("files", "search", "git"):
            view = "chats"
        if view == "chats":
            self.sidebar_pages.setCurrentWidget(self.sessions_sidebar)
            self._sidebar_view = "chats"
        elif view == "plan" and hasattr(self, "plan_sidebar"):
            if self._sidebar_view != "plan":
                self._pre_plan_view = self._sidebar_view
            self.sidebar_pages.setCurrentWidget(self.plan_sidebar)
            self._sidebar_view = "plan"
        else:
            # Unknown/legacy views fall back to Chats.
            if view != "chats" or self._sidebar_view != "chats":
                self._select_sidebar_view("chats")
                return

        plan_toggle = getattr(self, "plan_toggle", None)
        if plan_toggle is not None:
            plan_toggle.blockSignals(True)
            plan_toggle.setChecked(self._sidebar_view == "plan")
            plan_toggle.blockSignals(False)

        # Choosing a view implies the rail should be visible.
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(True)
        sidebar_toggle = getattr(self, "sidebar_toggle", None)
        if sidebar_toggle is not None and not sidebar_toggle.isChecked():
            sidebar_toggle.blockSignals(True)
            sidebar_toggle.setChecked(True)
            sidebar_toggle.blockSignals(False)

        self.sidebar_view_changed.emit(self._sidebar_view)
        self.sidebar_visibility_changed.emit(True)
    def select_sidebar_view(self, view: str) -> None:
        """Public entry point used by the shell (palette, rail, shortcuts)."""
        self._select_sidebar_view(view)
    def current_sidebar_view(self) -> str:
        return getattr(self, "_sidebar_view", "files")
    def toggle_agent_chats(self) -> None:
        """Toggle the agent's nested Chats rail (keyboard/palette entry)."""
        stack = getattr(self, "sidebar_stack", None)
        active = stack is not None and stack.isVisible() and self._sidebar_view == "chats"
        toggle = getattr(self, "sidebar_toggle", None)
        if toggle is not None:
            toggle.setChecked(not active)
        else:
            self._toggle_sessions_sidebar(not active)
    def toggle_agent_plan(self) -> None:
        """Toggle the agent's nested Plan rail (keyboard/palette entry)."""
        if not hasattr(self, "plan_sidebar"):
            return
        stack = getattr(self, "sidebar_stack", None)
        active = stack is not None and stack.isVisible() and self._sidebar_view == "plan"
        toggle = getattr(self, "plan_toggle", None)
        if toggle is not None:
            toggle.setChecked(not active)
        else:
            self._toggle_plan_sidebar(not active)
    def _build_plan_sidebar(self) -> QWidget:
        """Build the plan sidebar widget (Qoder-style plan panel)."""
        from aura.ui.qt import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, Qt, QVBoxLayout, QWidget

        container = QWidget()
        container.setObjectName("planSidebar")
        layout = QVBoxLayout(container)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        # Header
        header = QHBoxLayout()
        header.setSpacing(6)
        header.setContentsMargins(4, 2, 4, 0)
        title = QLabel("Plan")
        title.setObjectName("planRailTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.plan_rail_progress = QLabel("")
        self.plan_rail_progress.setObjectName("planRailProgress")
        self.plan_rail_progress.setVisible(False)
        header.addWidget(self.plan_rail_progress)
        layout.addLayout(header)

        # Steps area (scrollable)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.plan_steps_widget = QWidget()
        self.plan_steps_layout = QVBoxLayout(self.plan_steps_widget)
        self.plan_steps_layout.setContentsMargins(0, 0, 0, 0)
        self.plan_steps_layout.setSpacing(4)
        self.plan_steps_layout.addStretch(1)

        scroll.setWidget(self.plan_steps_widget)
        from aura.ui.widgets.scroll_edge_shade import ScrollEdgeShade

        self._plan_scroll_shade = ScrollEdgeShade(scroll)
        layout.addWidget(scroll, 1)

        # Plan editing + execute controls
        self.plan_add_btn = QPushButton("+ Add step")
        self.plan_add_btn.setObjectName("kali-btn-secondary-3d")
        self.plan_add_btn.setToolTip("Add a plan step")
        self.plan_add_btn.clicked.connect(self._add_plan_step)
        layout.addWidget(self.plan_add_btn)

        # Execute plan button
        self.plan_execute_btn = QPushButton("Execute Plan")
        self.plan_execute_btn.setObjectName("kali-btn-primary-3d")
        self.plan_execute_btn.setToolTip("Switch to Code mode and execute this plan step by step")
        self.plan_execute_btn.clicked.connect(self._execute_active_plan)
        self.plan_execute_btn.setVisible(False)
        layout.addWidget(self.plan_execute_btn)

        return container
    def _persist_plan_steps(self, steps: list[dict]) -> None:
        digest = json.dumps(steps, sort_keys=True)
        if digest == getattr(self, "_last_plan_digest", ""):
            return
        self._last_plan_digest = digest
        self._append_session_message("plan", digest)

    def _apply_plan_steps(self, steps: list[dict]) -> None:
        cleaned = [
            dict(step)
            for step in steps
            if isinstance(step, dict)
            and str(step.get("content") or step.get("title") or "").strip()
        ]
        self.plan_card.set_steps(cleaned)
        self.update_plan_sidebar(cleaned)
        self._persist_plan_steps(cleaned)

    def _toggle_plan_step(self, index: int) -> None:
        steps = [dict(step) for step in getattr(self, "_plan_steps", [])]
        if not (0 <= index < len(steps)):
            return
        status = str(steps[index].get("status", "pending")).lower()
        steps[index]["status"] = "pending" if status in {"completed", "done"} else "completed"
        self._apply_plan_steps(steps)

    def _add_plan_step(self) -> None:
        from aura.ui.qt import QInputDialog

        text, ok = QInputDialog.getText(self, "Add Plan Step", "Step description:")
        if not ok or not text.strip():
            return
        steps = [dict(step) for step in getattr(self, "_plan_steps", [])]
        steps.append({"content": text.strip(), "status": "pending"})
        self._apply_plan_steps(steps)

    def _edit_plan_step(self, index: int) -> None:
        from aura.ui.qt import QInputDialog

        steps = [dict(step) for step in getattr(self, "_plan_steps", [])]
        if not (0 <= index < len(steps)):
            return
        text, ok = QInputDialog.getText(
            self, "Edit Plan Step", "Step description:", text=steps[index]["content"]
        )
        if not ok or not text.strip():
            return
        steps[index]["content"] = text.strip()
        self._apply_plan_steps(steps)

    def _move_plan_step(self, index: int, delta: int) -> None:
        steps = [dict(step) for step in getattr(self, "_plan_steps", [])]
        target = index + delta
        if not (0 <= index < len(steps) and 0 <= target < len(steps)):
            return
        steps[index], steps[target] = steps[target], steps[index]
        self._apply_plan_steps(steps)

    def _remove_plan_step(self, index: int) -> None:
        steps = [dict(step) for step in getattr(self, "_plan_steps", [])]
        if not (0 <= index < len(steps)):
            return
        del steps[index]
        self._apply_plan_steps(steps)

    def update_plan_sidebar(self, steps: list[dict]) -> None:
        """Update the plan sidebar with new steps from PlanUpdate event."""
        if not hasattr(self, "plan_steps_layout"):
            return
        normalized: list[dict] = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            content = str(
                step.get("content") or step.get("title") or step.get("text") or ""
            ).strip()
            if not content:
                continue
            normalized.append(
                {"content": content, "status": str(step.get("status", "pending")).lower()}
            )
        self._plan_steps = normalized
        while self.plan_steps_layout.count():
            item = self.plan_steps_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        done_count = 0
        added = 0
        for i, step in enumerate(normalized):
            content = step["content"]
            status = step["status"]
            if status in {"completed", "done"}:
                done_count += 1

            row = ChatSlab(kind="card", state=status)
            row.setObjectName("planStepRow")
            row.setProperty("state", status)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(
                6 + int(SLAB_PAD), 4 + int(SLAB_PAD), 6 + int(SLAB_PAD), 4 + int(SLAB_PAD)
            )
            row_layout.setSpacing(6)

            num_label = QLabel(f"{i+1}.")
            num_label.setObjectName("planStepNum")
            num_label.setFixedWidth(20)
            row_layout.addWidget(num_label)

            glyph_button = QToolButton(row)
            glyph_button.setObjectName("planStepToggle")
            glyph_button.setFixedSize(18, 18)
            glyph_button.setCursor(Qt.CursorShape.PointingHandCursor)
            glyph_button.setToolTip("Mark step complete or pending")
            step_icon = _plan_step_icon(status)
            if not step_icon.isNull():
                glyph_button.setIcon(step_icon)
                glyph_button.setIconSize(QSize(12, 12))
            glyph_button.clicked.connect(lambda _=False, idx=i: self._toggle_plan_step(idx))
            row_layout.addWidget(glyph_button)

            content_label = QLabel(content)
            content_label.setWordWrap(True)
            content_label.setObjectName("planStepText")
            row_layout.addWidget(content_label, 1)

            menu_btn = QToolButton(row)
            menu_btn.setObjectName("kali-strip-btn")
            menu_btn.setText("⋯")
            menu_btn.setToolTip("Edit this step")
            menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            step_menu = QMenu(menu_btn)
            step_menu.addAction(
                "Edit step…", lambda _=False, idx=i: self._edit_plan_step(idx)
            )
            step_menu.addAction(
                "Move up", lambda _=False, idx=i: self._move_plan_step(idx, -1)
            )
            step_menu.addAction(
                "Move down", lambda _=False, idx=i: self._move_plan_step(idx, 1)
            )
            step_menu.addSeparator()
            step_menu.addAction(
                "Remove step", lambda _=False, idx=i: self._remove_plan_step(idx)
            )
            menu_btn.setMenu(step_menu)
            row_layout.addWidget(menu_btn)

            self.plan_steps_layout.addWidget(row)
            added += 1

        self.plan_steps_layout.addStretch(1)
        if added > 0:
            self.plan_execute_btn.setVisible(True)
            self.plan_rail_progress.setText(f"{done_count}/{added} done")
            self.plan_rail_progress.setVisible(True)
        else:
            self.plan_execute_btn.setVisible(False)
            self.plan_rail_progress.setText("")
            self.plan_rail_progress.setVisible(False)
        self.plan_updated.emit(normalized)

    def _ensure_trace(self) -> _ExecutionTrace:
        """The active turn's execution trace, created lazily after the bubble."""
        if self._active_trace is not None:
            return self._active_trace
        self._dismiss_empty_state()
        trace = _ExecutionTrace(parent=self.chat_body)
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, trace)
        self._active_trace = trace
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return trace
    def _route_to_trace(self, widget: QWidget) -> None:
        """Move an already-inserted feed card into the active trace, if any."""
        if self._active_trace is None:
            return
        self.chat_layout.removeWidget(widget)
        self._active_trace.add_event(widget)
    def _ensure_fanout(self) -> _SubagentFanOutCard:
        """Ensure the subagent fan-out card exists and is visible."""
        if self._active_fanout is not None:
            self._active_fanout.setVisible(True)
            return self._active_fanout
        self._dismiss_empty_state()
        fanout = _SubagentFanOutCard(parent=self.chat_body)
        fanout.subagent_selected.connect(self._on_fanout_subagent_selected)
        # Insert after the active assistant bubble
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, fanout)
        self._active_fanout = fanout
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return fanout
    def _checkpoint_manager(self):
        root = getattr(getattr(self.state, "workspace", None), "root", None)
        if root is None:
            return None, None
        from aura.storage.checkpoints import CheckpointManager

        root_path = Path(root)
        storage = getattr(self.state, "storage", None)
        storage_path = getattr(storage, "path", None) if storage is not None else None
        data_dir = Path(storage_path).parent if storage_path else (root_path / ".aura")
        return CheckpointManager(Path(data_dir)), root_path

    def _on_checkpoint_diff(self, checkpoint_id: str) -> None:
        """Show diffs for every file captured by a checkpoint."""
        manager, _root = self._checkpoint_manager()
        if manager is None:
            self._set_status("Open a workspace to inspect checkpoints")
            return
        checkpoint = manager.get(checkpoint_id)
        if checkpoint is None:
            self._set_status(f"Checkpoint {checkpoint_id} not found")
            return
        shown = 0
        for entry in checkpoint.files[:20]:
            diff = manager.diff_against(checkpoint_id, entry.path)
            if diff is None:
                continue
            old, new = diff
            if old == new:
                continue
            self._add_diff_card(f"{entry.path} · checkpoint", old, new)
            shown += 1
        self._set_status(
            f"Checkpoint diff: {shown} changed file(s)"
            if shown
            else "No differences between checkpoint and current files"
        )

    def _on_checkpoint_restore(self, checkpoint_id: str) -> None:
        """Restore every file captured by a checkpoint, after confirmation."""
        manager, _root = self._checkpoint_manager()
        if manager is None:
            self._set_status("Open a workspace to restore checkpoints")
            return
        checkpoint = manager.get(checkpoint_id)
        if checkpoint is None:
            self._set_status(f"Checkpoint {checkpoint_id} not found")
            return
        answer = QMessageBox.question(
            self,
            "Restore checkpoint",
            f"Restore {len(checkpoint.files)} file(s) from '{checkpoint.label}'?\n"
            "Current edits to those files will be replaced.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        ok = manager.restore_all(checkpoint_id)
        if ok:
            self._set_status(f"Checkpoint restored: {checkpoint.label}")
            self.activity.emit("done", "Checkpoint restored", checkpoint.label)
            self.run_finished.emit()
        else:
            self._set_status(f"Restore failed for checkpoint {checkpoint.label}")
    def _hide_streaming_indicator(self) -> None:
        timer = getattr(self, "_streaming_pulse_timer", None)
        if timer is not None:
            timer.stop()
            timer.deleteLater()
            self._streaming_pulse_timer = None
        label = getattr(self, "_streaming_label", None)
        if label is not None:
            self.chat_layout.removeWidget(label)
            label.deleteLater()
        self._streaming_label = None
    def _scroll_chat_to_bottom(self, force: bool = False) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        if not force and not getattr(self, "_chat_follow_tail", True):
            return
        self._unseen_messages = 0
        button = getattr(self, "_jump_latest_btn", None)
        if button is not None:
            button.setText(self._jump_latest_label())
        bar.setValue(bar.maximum())
    def _place_tool_card(self, card: _ToolCard) -> None:
        """Group consecutive tool cards under one collapsible activity block."""
        group = getattr(self, "_active_tool_group", None)
        if group is None:
            group = _ToolActivityGroup(parent=self.chat_body)
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, group)
            self._active_tool_group = group
            self._animate_in(group)
        group.add_card(card)

    def _add_bubble(self, author: str, body: str, *, kind: str = "assistant") -> _MessageBubble:
        self._dismiss_empty_state()
        previous_group = getattr(self, "_active_tool_group", None)
        if previous_group is not None:
            previous_group.collapse()
        self._active_tool_group = None
        bubble = _MessageBubble(
            author,
            body,
            kind=kind,
            tokens=self._tokens,
            parent=self.chat_body,
        )
        bubble.code_insert_requested.connect(self.code_insert_requested.emit)
        bubble.diff_apply_requested.connect(self._on_diff_apply)
        bubble.diff_revert_requested.connect(self._on_diff_revert)
        bubble.selection_toggled.connect(
            lambda checked, b=bubble: self._on_message_selection_toggled(b, checked)
        )
        bubble.select_all_requested.connect(self.select_all_messages)
        bubble.select_kind_requested.connect(self.select_messages_by_kind)
        bubble.selection_clicked.connect(
            lambda shift, b=bubble: self._on_message_clicked(b, shift)
        )
        bubble.edit_requested.connect(lambda text, b=bubble: self._prefill_for_edit(text, source=b))
        bubble.retry_requested.connect(lambda b=bubble: self._retry_from_bubble(b))
        bubble.delete_requested.connect(lambda b=bubble: self._delete_bubble(b))
        if self.is_selecting_messages():
            bubble.set_selectable(True)
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self._animate_in(bubble)
        self._note_unseen_message()
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        if body:
            prefix = f"{author}: " if author else ""
            self.transcript.insertPlainText(f"{prefix}{body}\n")
        single_shot(self, 0, self._scroll_chat_to_bottom)
        single_shot(self, 0, self._sync_chat_minimap)
        return bubble

    def _remove_feed_from(self, widget: QWidget, *, inclusive: bool = True) -> None:
        idx = self.chat_layout.indexOf(widget)
        if idx < 0:
            return
        start = idx if inclusive else idx + 1
        for position in range(self.chat_layout.count() - 1, start - 1, -1):
            item = self.chat_layout.takeAt(position)
            child = item.widget()
            if child is not None:
                child.hide()
                child.setParent(None)
                child.deleteLater()
        self.chat_layout.addStretch(1)

    def _rebuild_transcript(self) -> None:
        self.transcript.clear()
        for bubble in self._message_bubbles():
            if not bubble.raw_text:
                continue
            author = ""
            author_label = getattr(bubble, "author", None)
            if author_label is not None:
                author = author_label.text()
            prefix = f"{author}: " if author else ""
            self.transcript.insertPlainText(f"{prefix}{bubble.raw_text}\n")

    def _previous_user_prompt_before(self, bubble: QWidget) -> str:
        idx = self.chat_layout.indexOf(bubble)
        if idx < 0:
            return ""
        for position in range(idx - 1, -1, -1):
            item = self.chat_layout.itemAt(position)
            candidate = item.widget() if item is not None else None
            if isinstance(candidate, _MessageBubble) and candidate.kind == "user":
                return candidate.raw_text
        return ""

    def _retry_from_bubble(self, bubble: QWidget) -> None:
        if self.is_running():
            self._set_status("Wait for the current turn to finish before retrying")
            return
        prompt = self._previous_user_prompt_before(bubble)
        if not prompt:
            self._set_status("No user prompt found to retry")
            return
        self._truncate_session_from_widget(bubble)
        self._remove_feed_from(bubble)
        self._rebuild_transcript()
        self.set_prefilled_prompt(prompt, auto_send=True)

    def _delete_bubble(self, bubble: QWidget) -> None:
        self._truncate_session_from_widget(bubble, remove_only=True)
        self._remove_feed_from(bubble, inclusive=True)
        self._rebuild_transcript()
        self._set_status("Message deleted")

    def _animate_in(self, widget: QWidget) -> None:
        """Short forward lift + fade-in for new chat entries."""
        config_service = getattr(getattr(self, "state", None), "config_service", None)
        if not motion_allowed(config_service):
            return
        fade_in(widget, 190, rise=9)

    def _add_tool_row(
        self,
        title: str,
        detail: str = "",
        *,
        ok: bool = True,
        persist: bool = True,
    ) -> _ToolCard:
        self._dismiss_empty_state()
        state = "done" if ok else "fail"
        card = _ToolCard(title, detail, state=state, parent=self.chat_body)
        if self._active_trace is not None:
            self._active_trace.add_event(card)
        else:
            self._place_tool_card(card)
            self._note_unseen_message()
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        self.transcript.insertPlainText(f"{title}\n{detail}\n" if detail else f"{title}\n")
        if persist:
            self._append_session_message(
                "tool",
                detail or title,
                meta={"title": title, "detail": detail, "ok": bool(ok)},
            )
        single_shot(self, 0, self._scroll_chat_to_bottom)
        single_shot(self, 0, self._sync_chat_minimap)
        return card

    def _record_tool_card(self, key: str, title: str, detail: str, *, ok: bool = True) -> None:
        """Persist a completed/failed tool card once per tool key."""
        persisted = getattr(self, "_persisted_tool_keys", None)
        if persisted is None:
            persisted = set()
            self._persisted_tool_keys = persisted
        marker = str(key or title or "")
        if not marker or marker in persisted:
            return
        persisted.add(marker)
        self._append_session_message(
            "tool",
            detail or title,
            meta={"title": title, "detail": detail, "ok": bool(ok)},
        )
    def _ensure_tool_card(
        self,
        tool_id: str,
        title: str,
        detail: str = "",
        *,
        state: str = "running",
    ) -> _ToolCard:
        """Return the card for ``tool_id``, creating it (running, optimistic).

        Start shows a running badge in place; completion calls set_done/
        set_failed to update the same card so multi-step turns don't pile up
        duplicate rows and the UI reacts on the first frame, not the last.
        """
        if not hasattr(self, "_tool_cards"):
            self._tool_cards = {}
        card = self._tool_cards.get(tool_id)
        if card is None:
            label = f"{title} · {state}"
            card = _ToolCard(label, detail, state=state, parent=self.chat_body)
            if self._active_trace is not None:
                self._active_trace.add_event(card)
            else:
                self._place_tool_card(card)
            self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
            self.transcript.insertPlainText(f"{title}\n")
            self._tool_cards[tool_id] = card
            single_shot(self, 0, self._scroll_chat_to_bottom)
        else:
            if state == "running":
                card.set_running(detail)
            elif state == "failed":
                card.set_failed(detail)
            else:
                card.set_done(detail)
        return card
    def _add_diff_card(
        self, title: str, old_text: str, new_text: str, *, file_path: str | None = None,
        on_apply: callable | None = None, on_revert: callable | None = None,
    ) -> _MessageBubble:
        bubble = self._add_bubble("Edit", title, kind="assistant")
        view = DiffView()
        view.apply_theme(self._tokens)
        view.set_diff(old_text, new_text)
        view.setMaximumHeight(260)
        bubble.add_widget(view)

        # Apply/Revert buttons row
        if file_path or on_apply or on_revert:
            from aura.ui.qt import QHBoxLayout, QPushButton, QWidget
            btn_row = QWidget()
            btn_layout = QHBoxLayout(btn_row)
            btn_layout.setContentsMargins(0, 8, 0, 0)
            btn_layout.setSpacing(8)

            if on_apply:
                apply_btn = QPushButton("Apply")
                apply_btn.setObjectName("kali-btn-primary-3d")
                apply_btn.clicked.connect(lambda: on_apply(file_path, new_text))
                btn_layout.addWidget(apply_btn)

            if on_revert:
                revert_btn = QPushButton("Revert")
                revert_btn.setObjectName("kali-btn-ghost-3d")
                revert_btn.clicked.connect(lambda: on_revert(file_path))
                btn_layout.addWidget(revert_btn)

            btn_layout.addStretch(1)
            bubble.add_widget(btn_row)

        self._route_to_trace(bubble)
        return bubble
    def _add_code_card(self, title: str, text: str) -> _MessageBubble:
        bubble = self._add_bubble("Code", "", kind="assistant")
        block = _CodeBlock(title, text[:12000], parent=bubble)
        block.insert_requested.connect(self.code_insert_requested.emit)
        bubble.add_widget(block)
        self._route_to_trace(bubble)
        return bubble
