"""Settings workspace for application preferences."""
from __future__ import annotations

from aura.core.config import AppConfig
from aura.core.permissions import MODE_LABELS, MODES, describe
from aura.ui.qt import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFontComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
    Signal,
)


class SettingsWorkspace(QWidget):
    settings_saved = Signal(object)
    cancel_requested = Signal()
    model_requested = Signal()

    def __init__(
        self,
        config: AppConfig,
        parent: QWidget | None = None,
        mcp_manager=None,
    ) -> None:
        super().__init__(parent)
        self._config = config.model_copy(deep=True)
        self._mcp_manager = mcp_manager
        self._build_ui()
        self.load_config(config)
        if mcp_manager is not None:
            self.refresh_mcp_servers()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(20)

        self.pages = QStackedWidget()
        self.navigation = QListWidget()
        self.navigation.setObjectName("settingsNavigation")
        self.navigation.addItems(["General", "Editor", "Terminal", "AI & Usage", "Agent Safety"])
        self.navigation.setFixedWidth(180)
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        layout.addWidget(self.navigation)

        content = QVBoxLayout()
        content.setSpacing(14)
        content.addWidget(self.pages, 1)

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

        self.navigation.setCurrentRow(0)

    def _add_page(self, title: str, description: str) -> tuple[QWidget, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        page = QFrame()
        page.setObjectName("settingsPage")
        outer = QVBoxLayout(page)
        outer.setContentsMargins(4, 2, 10, 12)
        outer.setSpacing(12)

        heading = QLabel(title)
        heading.setObjectName("settingsHeading")
        outer.addWidget(heading)
        summary = QLabel(description)
        summary.setWordWrap(True)
        summary.setObjectName("mutedLabel")
        outer.addWidget(summary)

        card = QFrame()
        card.setObjectName("settingsCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)
        outer.addWidget(card)
        outer.addStretch(1)

        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        return page, card_layout

    def _build_general_page(self) -> None:
        _, layout = self._add_page("General", "Appearance and local application preferences.")
        form = QFormLayout()
        form.setSpacing(10)
        self.theme = QComboBox()
        self.theme.addItem("Dark", "dark")
        self.theme.addItem("Light", "light")
        self.theme.addItem("Cyber", "cyber")
        self.theme.addItem("System", "system")
        self.theme.addItem("Cursor", "cursor")
        form.addRow("Theme", self.theme)
        layout.addLayout(form)

    def _build_editor_page(self) -> None:
        _, layout = self._add_page("Editor", "Text appearance and editing behavior.")
        form = QFormLayout()
        form.setSpacing(10)
        self.editor_font = QFontComboBox()
        self.editor_font_size = QSpinBox()
        self.editor_font_size.setRange(8, 32)
        self.tab_width = QSpinBox()
        self.tab_width.setRange(1, 8)
        self.word_wrap = QCheckBox("Wrap long lines")
        form.addRow("Font family", self.editor_font)
        form.addRow("Font size", self.editor_font_size)
        form.addRow("Tab width", self.tab_width)
        form.addRow("", self.word_wrap)
        layout.addLayout(form)

    def _build_terminal_page(self) -> None:
        _, layout = self._add_page("Terminal", "Configure the shell and terminal text.")
        form = QFormLayout()
        form.setSpacing(10)
        self.terminal_shell = QLineEdit()
        self.terminal_shell.setPlaceholderText("Use the system default shell")
        self.terminal_font = QFontComboBox()
        self.terminal_font_size = QSpinBox()
        self.terminal_font_size.setRange(8, 32)
        form.addRow("Shell executable", self.terminal_shell)
        form.addRow("Font family", self.terminal_font)
        form.addRow("Font size", self.terminal_font_size)
        layout.addLayout(form)

    def _build_ai_page(self) -> None:
        _, layout = self._add_page("AI & Usage", "Choose a model and adjust its response behavior.")
        form = QFormLayout()
        form.setSpacing(10)
        self.model_summary = QLabel()
        self.model_summary.setWordWrap(True)
        self.configure_model_button = QPushButton("Configure model...")
        self.configure_model_button.setProperty("secondary", True)
        self.configure_model_button.clicked.connect(self.model_requested.emit)
        form.addRow("Active model", self.model_summary)
        form.addRow("", self.configure_model_button)

        self.local_only = QCheckBox("Local-only mode (block remote providers/endpoints)")
        form.addRow("", self.local_only)

        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        form.addRow("Temperature", self.temperature)

        self.budget_enabled = QCheckBox("Warn when session cost reaches")
        self.session_budget = QDoubleSpinBox()
        self.session_budget.setRange(0.01, 1000.0)
        self.session_budget.setSingleStep(0.5)
        self.budget_enabled.toggled.connect(self.session_budget.setEnabled)
        budget_row = QHBoxLayout()
        budget_row.setSpacing(8)
        budget_row.addWidget(self.budget_enabled)
        budget_row.addWidget(self.session_budget)
        budget_row.addWidget(QLabel("USD"))
        budget_row.addStretch()
        layout.addLayout(form)
        layout.addLayout(budget_row)

        roles = QFormLayout()
        roles.setSpacing(10)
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
        roles.addRow("Coding agent model", self.role_coding)
        roles.addRow("Fast assistant model", self.role_fast)
        roles.addRow("Code review model", self.role_review)
        roles.addRow("Prompt enhancement model", self.role_prompt)
        roles.addRow("Documentation model", self.role_docs)
        layout.addLayout(roles)

    def _build_agent_page(self) -> None:
        _, layout = self._add_page(
            "Agent Safety",
            "Control how the local agent handles edits, commands, and other tool actions.",
        )
        form = QFormLayout()
        form.setSpacing(10)
        self.permission_mode = QComboBox()
        for mode in MODES:
            self.permission_mode.addItem(MODE_LABELS[mode], mode)
        self.permission_description = QLabel()
        self.permission_description.setObjectName("mutedLabel")
        self.permission_description.setWordWrap(True)
        self.permission_mode.currentIndexChanged.connect(self._update_permission_description)
        form.addRow("Execution mode", self.permission_mode)
        form.addRow("", self.permission_description)
        layout.addLayout(form)

    def _build_mcp_page(self) -> None:
        _, layout = self._add_page(
            "MCP Servers",
            "Connect external Model Context Protocol tool servers. Their tools are "
            "offered to the agent as mcp_<server>_<tool>; untrusted servers ask for "
            "approval before each call.",
        )
        self.mcp_server_list = QListWidget()
        self.mcp_server_list.setObjectName("settingsNavigation")
        self.mcp_server_list.currentRowChanged.connect(self._load_mcp_form)
        layout.addWidget(self.mcp_server_list, 1)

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
        layout.addLayout(btn_row)

        form = QFormLayout()
        form.setSpacing(8)
        self.mcp_name = QLineEdit()
        self.mcp_name.setPlaceholderText("my-server (used in tool names)")
        self.mcp_command = QLineEdit()
        self.mcp_command.setPlaceholderText("npx / python / path to executable")
        self.mcp_args = QLineEdit()
        self.mcp_args.setPlaceholderText("Arguments separated by spaces")
        self.mcp_env = QLineEdit()
        self.mcp_env.setPlaceholderText("KEY=VALUE, KEY2=VALUE2 (optional)")
        self.mcp_enabled = QCheckBox("Enabled")
        self.mcp_enabled.setChecked(True)
        self.mcp_trusted = QCheckBox("Trusted (run its tools without per-call approval)")
        form.addRow("Name", self.mcp_name)
        form.addRow("Command", self.mcp_command)
        form.addRow("Arguments", self.mcp_args)
        form.addRow("Environment", self.mcp_env)
        form.addRow("", self.mcp_enabled)
        form.addRow("", self.mcp_trusted)
        layout.addLayout(form)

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
        self.mcp_enabled.setChecked(cfg.enabled)
        self.mcp_trusted.setChecked(cfg.trusted)

    def _mcp_add_or_update(self) -> None:
        if self._mcp_manager is None:
            return
        cfg = self._form_config()
        if not cfg.name or not cfg.command:
            self.mcp_status.setText("Name and command are required.")
            return
        self._mcp_manager.add_server(cfg)
        self.refresh_mcp_servers()
        self.mcp_status.setText(f"Saved '{cfg.name}'. Use Test connection to verify and /mcp reload in chat.")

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
            self._mcp_manager.add_server(cfg)
        self.mcp_status.setText(f"Connecting to '{name}' ...")
        result = self._mcp_manager.connect(name)
        self.refresh_mcp_servers()
        self.mcp_status.setText(result)

    def load_config(self, config: AppConfig) -> None:
        self._config = config.model_copy(deep=True)
        self._select_data(self.theme, config.theme)
        self.editor_font.setCurrentText(config.editor.font_family)
        self.editor_font_size.setValue(config.editor.font_size)
        self.tab_width.setValue(config.editor.tab_width)
        self.word_wrap.setChecked(config.editor.word_wrap)
        self.terminal_shell.setText(config.terminal.shell)
        self.terminal_font.setCurrentText(config.terminal.font_family)
        self.terminal_font_size.setValue(config.terminal.font_size)
        self.model_summary.setText(
            f"{config.ai.provider}: {config.ai.model_name or config.ai.model_path or 'no model selected'}"
        )
        self.local_only.setChecked(bool(getattr(config.ai, "local_only", False)))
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
        config.editor.font_family = self.editor_font.currentText()
        config.editor.font_size = self.editor_font_size.value()
        config.editor.tab_width = self.tab_width.value()
        config.editor.word_wrap = self.word_wrap.isChecked()
        config.terminal.shell = self.terminal_shell.text().strip()
        config.terminal.font_family = self.terminal_font.currentText()
        config.terminal.font_size = self.terminal_font_size.value()
        config.ai.local_only = self.local_only.isChecked()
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
