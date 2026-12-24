"""ChatPanel UI-construction and rendering mixin: widget tree, bubbles, cards, sidebars."""
from __future__ import annotations

from pathlib import Path

from aura.core.permissions import MODE_LABELS
from aura.core.virtual_file_overlay import VirtualFileOverlay
from aura.ui.qt import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    Qt,
    QTextEdit,
    QTimer,
    QToolButton,
    QVBoxLayout,
    QWidget,
    Slot,
)
from aura.ui.widgets.chat_cards import (
    _CheckpointChipBar,
    _CodeBlock,
    _ExecutionTrace,
    _MessageBubble,
    _plan_step_icon,
    _PlanCard,
    _SubagentFanOutCard,
    _ToolCard,
    _VerificationGateCard,
)
from aura.ui.widgets.chat_composer import _TaskInput
from aura.ui.widgets.diff_view import DiffView
from aura.ui.widgets.file_icons import ui_icon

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
    ("/clear", "Clear messages in the current chat session"),
    ("/help", "Show slash command reference"),
]
def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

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

        self._sidebar_view = "files"
        self._pre_plan_view = "files"
        self._explorer_page = None
        if self._explorer_panel is not None:
            self._explorer_panel.setMinimumWidth(240)
            # The shell's activity bar owns view switching; hide the inner
            # tab row inside the explorer panel itself.
            set_inner_tabs = getattr(self._explorer_panel, "set_view_tabs_visible", None)
            if callable(set_inner_tabs):
                set_inner_tabs(False)
            self._explorer_page = self._explorer_panel

        # -- stacked views ---------------------------------------------------
        self.sidebar_pages = QStackedWidget()
        self.sidebar_pages.setObjectName("kiloSidebarPages")
        sidebar_layout.addWidget(self.sidebar_pages, 1)

        # Sessions list has no activity icon (session browsing lives in the
        # History workspace) but stays a stacked page so select_sidebar_view
        # can still reach it programmatically.
        self.sessions_sidebar = SessionsSidebar()
        self.sessions_sidebar.setMinimumWidth(240)
        self.sidebar_pages.addWidget(self.sessions_sidebar)  # chats (no icon)

        if self._explorer_page is not None:
            self.sidebar_pages.addWidget(self._explorer_page)  # files/search/git

        self.plan_sidebar = self._build_plan_sidebar()
        self.plan_sidebar.setMinimumWidth(240)
        self.sidebar_pages.addWidget(self.plan_sidebar)  # plan

        self._select_sidebar_view("files" if self._explorer_page is not None else "plan")

        outer.addWidget(self.sidebar_stack)
        self.acp_event.connect(self._on_kilo_event)
        self._ollama_probe_done.connect(self._on_ollama_probe_done)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        outer.addWidget(body, 1)

        # ── Chat header: sidebar toggle + title left, route/status right ──
        # Qoder-style slim header bar; selectors live in the pill row
        # under the composer.
        top_bar = QFrame()
        top_bar.setObjectName("chatHeaderBar")
        top_bar.setFixedHeight(36)
        strip_lay = QHBoxLayout(top_bar)
        strip_lay.setContentsMargins(8, 0, 12, 0)
        strip_lay.setSpacing(6)

        self.sidebar_toggle = QToolButton()
        self.sidebar_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.sidebar_toggle, "menu")
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle.setToolTip("Toggle sidebar")
        self.sidebar_toggle.toggled.connect(self._toggle_sessions_sidebar)
        self.sidebar_toggle.setChecked(True)
        strip_lay.addWidget(self.sidebar_toggle)

        # Plan sidebar toggle
        self.plan_toggle = QToolButton()
        self.plan_toggle.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.plan_toggle, "plan")
        self.plan_toggle.setCheckable(True)
        self.plan_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plan_toggle.setToolTip("Toggle plan sidebar")
        self.plan_toggle.toggled.connect(self._toggle_plan_sidebar)
        strip_lay.addWidget(self.plan_toggle)

        self.header_title = QLabel("New chat")
        self.header_title.setObjectName("chatHeaderTitle")
        self.header_title.setToolTip("Current conversation")
        strip_lay.addWidget(self.header_title)

        strip_lay.addStretch(1)

        self.strip_label = QLabel("")
        self.strip_label.setObjectName("kali-strip-label")
        strip_lay.addWidget(self.strip_label)

        self.strip_help_btn = QToolButton()
        self.strip_help_btn.setObjectName("kali-strip-btn")
        self.strip_help_btn.setText("/help")
        self.strip_help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.strip_help_btn.setToolTip("Show slash command reference")
        self.strip_help_btn.clicked.connect(lambda: self._handle_slash_command("/help"))
        strip_lay.addWidget(self.strip_help_btn)

        self.strip_context_btn = QToolButton()
        self.strip_context_btn.setObjectName("kali-strip-btn")
        self.strip_context_btn.setText("Context (0)")
        self.strip_context_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.strip_context_btn.setToolTip("Attach context (active file, selection, Git diff, workspace)")
        self.strip_context_btn.clicked.connect(lambda: self.context_btn.showMenu())
        strip_lay.addWidget(self.strip_context_btn)

        self.expand_btn = QToolButton()
        self.expand_btn.setObjectName("kali-strip-btn")
        self._apply_ui_icon(self.expand_btn, "expand")
        self.expand_btn.setCheckable(True)
        self.expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.expand_btn.setToolTip("Focus mode — hide sidebar, rail and status bar")
        self.expand_btn.toggled.connect(self._set_fullscreen)
        strip_lay.addWidget(self.expand_btn)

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
        self._apply_ui_icon(self.agent_btn, "activity")
        self.agent_btn.setText("Hybrid Auto  ▾")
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
        self._action_bg_agent = self._agent_menu.addAction("Run prompt in background agent")
        self._action_bg_agent.setToolTip(
            "Run the composer text as an independent `kilo run` process in "
            "parallel with the main chat agent. Shows a live card you can stop."
        )
        self._action_bg_agent.triggered.connect(self._run_prompt_in_background)
        self._action_bg_worktree = self._agent_menu.addAction(
            "Run prompt in background worktree"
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

        self._agent_menu.addSeparator()
        session_hdr = self._agent_menu.addAction("── Session Utilities ──")
        session_hdr.setEnabled(False)
        self._fork_local_action = self._agent_menu.addAction("Fork KALI session")
        self._fork_local_action.triggered.connect(self.fork_local_session)
        self._export_md_action = self._agent_menu.addAction("Export conversation (.md)…")
        self._export_md_action.triggered.connect(self.export_markdown)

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
        self._apply_ui_icon(self.project_pill, "folder")
        self.project_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_pill.setToolTip("Open the local project folder")
        self.project_pill.clicked.connect(self._open_project_folder)
        footer_lay.addWidget(self.project_pill)

        footer_lay.addStretch(1)

        self.git_pill = QToolButton()
        self.git_pill.setObjectName("chatFooterPill")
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
        p_lay.addStretch(1)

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

        # ── Task card + Live Plan card ────────────────────────────────
        # Result cards span the full chat width so diffs, traces and
        # plans use the whole canvas.
        self.task_card = self._build_task_card()
        self.task_card.setVisible(False)
        layout.addWidget(self.task_card)

        self.plan_card = _PlanCard()
        self.plan_card.setVisible(False)
        self.plan_card.execute_requested.connect(self._execute_active_plan)
        layout.addWidget(self.plan_card)

        # ── Message feed ──────────────────────────────────────────────
        # Full-width: the feed spans the entire chat canvas.
        self.chat_scroll = QScrollArea()
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setMinimumHeight(220)
        self.chat_scroll.setObjectName("kali-well-3d")
        self.chat_body = QWidget()
        self.chat_body.setObjectName("kali-chat-canvas")
        self.chat_layout = QVBoxLayout(self.chat_body)
        self.chat_layout.setContentsMargins(16, 14, 16, 14)
        self.chat_layout.setSpacing(10)
        self.chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_body)
        layout.addWidget(self.chat_scroll, 1)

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
            chip.setToolTip(prompt)
            chip.clicked.connect(lambda _checked=False, p=prompt: self.set_prefilled_prompt(p))
            followup_layout.addWidget(chip)
        checks_chip = QPushButton("Run checks")
        checks_chip.setObjectName("kali-btn-secondary-3d")
        checks_chip.setProperty("secondary", True)
        checks_chip.setToolTip("Run the TypeScript check preset in the Checks panel")
        checks_chip.clicked.connect(self.run_checks_requested.emit)
        followup_layout.addWidget(checks_chip)
        self._fix_verification_btn = QPushButton("Fix verification failures")
        self._fix_verification_btn.setObjectName("kali-btn-secondary-3d")
        self._fix_verification_btn.setProperty("secondary", True)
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
        self.followup_bar.setMaximumWidth(920)
        layout.addWidget(self.followup_bar, 0, Qt.AlignmentFlag.AlignHCenter)

        composer_wrapper = QWidget()
        composer_wrapper.setObjectName("chatComposerWrapper")
        composer_wrapper.setMaximumWidth(920)
        wrapper_layout = QVBoxLayout(composer_wrapper)
        wrapper_layout.setContentsMargins(12, 4, 12, 10)
        wrapper_layout.setSpacing(0)

        composer = QFrame()
        composer.setObjectName("chatComposer")
        composer_layout = QVBoxLayout(composer)
        composer_layout.setContentsMargins(10, 8, 10, 8)
        composer_layout.setSpacing(6)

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
        self.input.setMaximumHeight(144)
        self.input.setMinimumHeight(48)
        self.input.submit_requested.connect(self.send_message)
        self.input.attach_slash_commands(SLASH_COMMANDS, self._handle_slash_command)
        self.input.set_file_provider(self._mention_file_candidates)
        self.input.set_agent_provider(self._mention_agent_candidates)
        self.input.quick_context_requested.connect(self.context_requested.emit)
        self.input.mention_file_requested.connect(self._attach_mentioned_file)
        self.input.files_dropped.connect(self._attach_dropped_files)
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
        ctx_menu.addAction("Attach Git diff", lambda: self.context_requested.emit("git_diff"))
        ctx_menu.addAction("Attach workspace overview", lambda: self.context_requested.emit("workspace"))
        ctx_menu.addAction("Attach Kilo rules / AGENTS.md", lambda: self.context_requested.emit("kilo_rules"))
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
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setVisible(False)
        primary_row.addWidget(self.cancel_btn)

        self.send_btn = QPushButton()
        self.send_btn.setObjectName("kali-btn-send")
        self._apply_ui_icon(self.send_btn, "send", size=18)
        self.send_btn.setFixedSize(32, 32)
        self.send_btn.setToolTip("Send (Enter)")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self.send_message)
        primary_row.addWidget(self.send_btn)

        composer_layout.addLayout(primary_row)

        # Secondary composer controls: model/route/role/params/export and
        # conversation actions. Kept behind the details button so the
        # default composer stays calm.
        self.details_panel = QWidget()
        self.details_panel.setObjectName("chatDetailsPanel")
        self.details_panel.setMaximumWidth(920)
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
            "Queue the next message as a parallel background agent task "
            "instead of the main conversation"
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
        wrapper_layout.addWidget(self.workspace_footer)

        layout.addWidget(composer_wrapper, 0, Qt.AlignmentFlag.AlignHCenter)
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
        empty_row.addStretch(1)
        empty_row.addWidget(self.empty_card, 1)
        empty_row.addStretch(1)
        self.chat_layout.insertLayout(0, empty_row)
    def _build_empty_state_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 22, 20, 20)
        layout.setSpacing(12)

        hero = QLabel("What can I help you build?")
        hero.setObjectName("kali-text-hero")
        hero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hero)

        self.empty_state = QLabel(
            "Describe a task and Kilo will plan, edit, and verify it in your workspace.\n"
            "Attach files with @ Context or pick a quick start below."
        )
        self.empty_state.setObjectName("kali-text-muted")
        self.empty_state.setWordWrap(True)
        self.empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty_state)

        starters_row1 = QHBoxLayout()
        starters_row1.setSpacing(8)
        starters_row2 = QHBoxLayout()
        starters_row2.setSpacing(8)
        starter_specs = [
            ("Explain active file", "explain_file", "file", starters_row1),
            ("Review Git diff", "review_diff", "git_branch", starters_row1),
            ("Find bugs & run tests", "run_tests", "check", starters_row2),
            ("Refactor & document", "refactor_docs", "activity", starters_row2),
        ]
        for label, kind, icon_name, target_row in starter_specs:
            btn = QPushButton(label)
            btn.setObjectName("kali-btn-secondary-3d")
            self._apply_ui_icon(btn, icon_name)
            btn.clicked.connect(lambda _=False, k=kind: self._trigger_starter(k))
            target_row.addWidget(btn)
        layout.addLayout(starters_row1)
        layout.addLayout(starters_row2)

        hints = QHBoxLayout()
        hints.setSpacing(8)
        hints.addStretch(1)
        for text in ("Enter  Send", "Shift+Enter  Newline", "Ctrl+K  Commands"):
            chip = QLabel(text)
            chip.setObjectName("kali-chip-3d")
            chip.setProperty("state", "idle")
            hints.addWidget(chip)
        hints.addStretch(1)
        layout.addLayout(hints)
        return card
    def _build_task_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        dot = QLabel("")
        dot.setObjectName("kali-chip-3d")
        dot.setFixedSize(16, 16)
        dot_icon = ui_icon("activity", "#d29922", size=12)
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
        return card
    def _build_approval_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("kali-card-3d")
        card.setProperty("state", "warning")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(8)
        warn = QLabel("")
        warn.setObjectName("kali-chip-3d")
        warn.setProperty("state", "warn")
        warn.setFixedSize(18, 18)
        warn_icon = ui_icon("alert", "#d29922", size=14)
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
        color = str(tokens.get("text_muted") or "#8b8e96")
        for btn, name, size in getattr(self, "_ui_icon_buttons", []):
            icon = ui_icon(name, color, size=size)
            if not icon.isNull():
                btn.setIcon(icon)
        self.approval_diff.apply_theme(tokens)
        for view in self.findChildren(DiffView):
            view.apply_theme(tokens)
        for bubble in self.findChildren(_MessageBubble):
            bubble._tokens = tokens
            if bubble.kind == "assistant" and bubble.raw_text:
                bubble.set_text(bubble.raw_text)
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
            return
        while self.chat_layout.count() > 1:
            item = self.chat_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    child = sub.takeAt(0)
                    child_widget = child.widget()
                    if child_widget is not None:
                        child_widget.deleteLater()
        self._insert_empty_card()
        self.transcript.clear()
        self._active_assistant = None
        self._active_thought = None
        self._active_trace = None
        self._streaming_label = None
        self.plan_card.setVisible(False)
        self.task_card.setVisible(False)
        self.approval_card.setVisible(False)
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
        self._set_status("Ready")
    def _toggle_sessions_sidebar(self, checked: bool) -> None:
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            stack.setVisible(checked and not getattr(self, "_fullscreen", False))
            return
        sidebar = getattr(self, "sessions_sidebar", None)
        if sidebar is not None:
            sidebar.setVisible(checked and not getattr(self, "_fullscreen", False))
    def _toggle_plan_sidebar(self, checked: bool) -> None:
        if not hasattr(self, "plan_sidebar"):
            return
        if checked:
            self._select_sidebar_view("plan")
        else:
            self._select_sidebar_view(getattr(self, "_pre_plan_view", "files"))
    def _select_sidebar_view(self, view: str) -> None:
        """Switch the left-rail view: chats | files | search | git | plan."""
        if view in ("files", "search", "git") and self._explorer_page is None:
            view = "plan"
        if view == "chats":
            self.sidebar_pages.setCurrentWidget(self.sessions_sidebar)
            self._sidebar_view = "chats"
        elif view in ("files", "search", "git"):
            switch = getattr(self._explorer_page, "switch_tab", None)
            if callable(switch):
                switch(view)
            self.sidebar_pages.setCurrentWidget(self._explorer_page)
            self._sidebar_view = view
        elif view == "plan" and hasattr(self, "plan_sidebar"):
            if self._sidebar_view != "plan":
                self._pre_plan_view = self._sidebar_view
            self.sidebar_pages.setCurrentWidget(self.plan_sidebar)
            self._sidebar_view = "plan"
        else:
            # Unknown/legacy views (e.g. "chats") fall back to the default.
            fallback = "files" if self._explorer_page is not None else "plan"
            if fallback != view or view != self._sidebar_view:
                self._select_sidebar_view(fallback)
                return

        plan_toggle = getattr(self, "plan_toggle", None)
        if plan_toggle is not None:
            plan_toggle.blockSignals(True)
            plan_toggle.setChecked(self._sidebar_view == "plan")
            plan_toggle.blockSignals(False)

        # Choosing a view implies the rail should be visible.
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None and not stack.isVisible():
            stack.setVisible(True)
            sidebar_toggle = getattr(self, "sidebar_toggle", None)
            if sidebar_toggle is not None and not sidebar_toggle.isChecked():
                sidebar_toggle.blockSignals(True)
                sidebar_toggle.setChecked(True)
                sidebar_toggle.blockSignals(False)

        self.sidebar_view_changed.emit(self._sidebar_view)
    def select_sidebar_view(self, view: str) -> None:
        """Public entry point used by the shell (palette, rail, shortcuts)."""
        self._select_sidebar_view(view)
    def current_sidebar_view(self) -> str:
        return getattr(self, "_sidebar_view", "files")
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
        title = QLabel("Plan")
        title.setObjectName("kali-text-strong")
        header.addWidget(title)
        header.addStretch(1)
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
        layout.addWidget(scroll, 1)

        # Execute plan button
        self.plan_execute_btn = QPushButton("Execute Plan")
        self.plan_execute_btn.setObjectName("kali-btn-primary-3d")
        self.plan_execute_btn.setToolTip("Switch to Code mode and execute this plan step by step")
        self.plan_execute_btn.clicked.connect(self._execute_active_plan)
        self.plan_execute_btn.setVisible(False)
        layout.addWidget(self.plan_execute_btn)

        return container
    def update_plan_sidebar(self, steps: list[dict]) -> None:
        """Update the plan sidebar with new steps from PlanUpdate event."""
        if not hasattr(self, "plan_steps_layout"):
            return
        while self.plan_steps_layout.count():
            item = self.plan_steps_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        done_count = 0
        for i, step in enumerate(steps):
            content = str(step.get("content") or step.get("title") or step.get("text") or "").strip()
            if not content:
                continue
            status = str(step.get("status", "pending")).lower()
            if status in {"completed", "done"}:
                done_count += 1

            row = QFrame()
            row.setObjectName("planStepRow")
            row.setProperty("state", status)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(6, 4, 6, 4)
            row_layout.setSpacing(6)

            num_label = QLabel(f"{i+1}.")
            num_label.setObjectName("kali-text-muted")
            num_label.setFixedWidth(20)
            row_layout.addWidget(num_label)

            glyph_label = QLabel("")
            glyph_label.setObjectName("kali-chip-3d")
            glyph_label.setProperty("state", status)
            glyph_label.setFixedSize(18, 18)
            step_icon = _plan_step_icon(status)
            if not step_icon.isNull():
                glyph_label.setPixmap(step_icon.pixmap(14, 14))
            row_layout.addWidget(glyph_label)

            content_label = QLabel(content)
            content_label.setWordWrap(True)
            content_label.setObjectName("kali-text")
            row_layout.addWidget(content_label, 1)

            self.plan_steps_layout.addWidget(row)

        total = self.plan_steps_layout.count() - 1  # -1 for stretch
        if total > 0:
            self.plan_execute_btn.setVisible(True)
        else:
            self.plan_execute_btn.setVisible(False)
    def _ensure_trace(self) -> _ExecutionTrace:
        """The active turn's execution trace, created lazily after the bubble."""
        if self._active_trace is not None:
            return self._active_trace
        self.empty_card.setVisible(False)
        trace = _ExecutionTrace(parent=self.chat_body)
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, trace)
        self._active_trace = trace
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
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
            return self._active_fanout
        self.empty_card.setVisible(False)
        fanout = _SubagentFanOutCard(parent=self.chat_body)
        # Insert after the active assistant bubble
        idx = self.chat_layout.count() - 1
        if self._active_assistant is not None:
            bubble_idx = self.chat_layout.indexOf(self._active_assistant)
            if bubble_idx >= 0:
                idx = bubble_idx + 1
        self.chat_layout.insertWidget(idx, fanout)
        self._active_fanout = fanout
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return fanout
    def _on_checkpoint_diff(self, checkpoint_id: str) -> None:
        """Show diff for selected checkpoint."""
        self._set_status(f"Showing diff for checkpoint {checkpoint_id}")
    def _on_checkpoint_restore(self, checkpoint_id: str) -> None:
        """Restore selected checkpoint."""
        self._set_status(f"Restoring checkpoint {checkpoint_id}...")
    def _hide_streaming_indicator(self) -> None:
        label = getattr(self, "_streaming_label", None)
        if label is not None:
            self.chat_layout.removeWidget(label)
            label.deleteLater()
        self._streaming_label = None
    def _scroll_chat_to_bottom(self) -> None:
        bar = self.chat_scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
    def _add_bubble(self, author: str, body: str, *, kind: str = "assistant") -> _MessageBubble:
        self.empty_card.setVisible(False)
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
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, bubble)
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        if body:
            prefix = f"{author}: " if author else ""
            self.transcript.insertPlainText(f"{prefix}{body}\n")
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return bubble
    def _add_tool_row(self, title: str, detail: str = "", *, ok: bool = True) -> _ToolCard:
        self.empty_card.setVisible(False)
        state = "done" if ok else "fail"
        card = _ToolCard(title, detail, state=state, parent=self.chat_body)
        if self._active_trace is not None:
            self._active_trace.add_event(card)
        else:
            self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
        self.transcript.insertPlainText(f"{title}\n{detail}\n" if detail else f"{title}\n")
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return card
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
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
            self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
            self.transcript.insertPlainText(f"{title}\n")
            self._tool_cards[tool_id] = card
            QTimer.singleShot(0, self._scroll_chat_to_bottom)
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
        bubble = self._add_bubble("Code", title, kind="assistant")
        block = _CodeBlock(title, text[:12000], parent=bubble)
        block.insert_requested.connect(self.code_insert_requested.emit)
        bubble.add_widget(block)
        self._route_to_trace(bubble)
        return bubble
