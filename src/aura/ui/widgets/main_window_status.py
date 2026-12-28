"""Status bar, health chip and agent status helpers for the main window."""
from __future__ import annotations

import math

from aura.ui.qt import (
    QColor,
    QLabel,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QRectF,
    QSize,
    Qt,
    QToolButton,
)
from aura.ui.widgets.file_icons import ui_icon
from aura.ui.widgets.living_chrome import ChromePointerLight, StatusAuroraLine, StatusBeacon
from aura.ui.widgets.primitives import sheen_animation, sheen_duration_for


class _StatusSheenButton(QToolButton):
    """Status-bar chip with a short diagonal sheen on pointer entry."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._sheen = 0.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen)

    def _on_sheen(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        host = self.window()
        if getattr(host, "_motion_ok", True):
            self._sheen_anim.stop()
            self._sheen_anim.setDuration(sheen_duration_for())
            self._sheen = 0.0
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._sheen_anim.stop()
        self._sheen = 0.0
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        t = self._sheen
        if t <= 0.0 or t >= 0.999:
            return
        fade = math.sin(math.pi * t)
        if fade <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(body, 7.0, 7.0)
        painter.setClipPath(path)
        band = max(18.0, body.width() * 0.26)
        x = body.left() - band + (body.width() + band * 2.0) * t
        grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
        clear = QColor(255, 255, 255, 0)
        hot = QColor(255, 255, 255, int(58 * fade))
        grad.setColorAt(0.0, clear)
        grad.setColorAt(0.5, hot)
        grad.setColorAt(1.0, clear)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(body)
        painter.end()


class _StatusChipLabel(QLabel):
    """Status-bar data chip with a short diagonal sheen on pointer entry."""

    def __init__(self, text: str = "", parent=None) -> None:
        super().__init__(text, parent)
        self._sheen = 0.0
        self._sheen_anim = sheen_animation(self)
        self._sheen_anim.valueChanged.connect(self._on_sheen)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def _on_sheen(self, value) -> None:
        self._sheen = float(value)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802 (Qt API)
        host = self.window()
        if getattr(host, "_motion_ok", True):
            self._sheen_anim.stop()
            self._sheen_anim.setDuration(sheen_duration_for())
            self._sheen = 0.0
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._sheen_anim.stop()
        self._sheen = 0.0
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        t = self._sheen
        if t <= 0.0 or t >= 0.999:
            return
        fade = math.sin(math.pi * t)
        if fade <= 0.01:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        body = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(body, 8.0, 8.0)
        painter.setClipPath(path)
        band = max(16.0, body.width() * 0.26)
        x = body.left() - band + (body.width() + band * 2.0) * t
        grad = QLinearGradient(x - band, body.top(), x + band, body.bottom())
        grad.setColorAt(0.0, QColor(255, 255, 255, 0))
        grad.setColorAt(0.5, QColor(255, 255, 255, int(50 * fade)))
        grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRect(body)
        painter.end()


class MainWindowStatusMixin:
    def _make_status_button(self, text: str, name: str, tooltip: str, callback) -> QToolButton:
        btn = _StatusSheenButton()
        btn.setObjectName(name)
        btn.setText(text)
        btn.setToolTip(tooltip)
        btn.setAccessibleName(tooltip)
        btn.setFixedHeight(22)
        btn.setAutoRaise(True)
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(callback)
        return btn

    def _on_status_message_changed(self, message: str) -> None:
        """Transient status messages replace the left indicator cluster (no overlap)."""
        for widget in getattr(self, "_status_left_widgets", []):
            try:
                widget.setVisible(not message)
            except RuntimeError:
                pass

    def _build_status_bar(self) -> None:
        """A permanent right-hand indicator for token spend.

        Uses ``QLabel`` widgets added via ``addPermanentWidget`` so transient
        ``showMessage`` calls (cursor position, save confirmations) never hide it.
        """
        self.project_label = _StatusChipLabel("No project")
        self.project_label.setObjectName("projectIndicator")
        self.project_label.setToolTip("Current workspace")

        self.index_label = _StatusChipLabel("")
        self.index_label.setObjectName("indexIndicator")
        self.index_label.setToolTip("Workspace indexing status")
        self.index_label.setVisible(False)

        self.model_label = _StatusChipLabel(self._model_status_text())
        self.model_label.setObjectName("modelIndicator")
        self.model_label.setToolTip("Active AI provider and model")

        self.usage_label = _StatusChipLabel("0 tok")
        self.usage_label.setObjectName("usageIndicator")
        self.usage_label.setToolTip("Tokens used in this session")
        self.cost_label = _StatusChipLabel("—")
        self.cost_label.setObjectName("costIndicator")
        self.cost_label.setToolTip(
            "Estimated session cost. Shows — when the model has no known price."
        )
        self.budget_label = _StatusChipLabel("")
        self.budget_label.setObjectName("budgetIndicator")
        self.budget_label.setVisible(False)

        # VS Code-style right-hand indicators: cursor position and language
        # mode stay visible instead of flashing through showMessage.
        self.cursor_label = self._make_status_button(
            "Ln –, Col –",
            "cursorIndicator",
            "Cursor position — click to go to line (Ctrl+G)",
            self._go_to_line,
        )
        self.lang_label = self._make_status_button(
            "Plain Text",
            "langIndicator",
            "Language mode of the active editor — click to change",
            self._show_language_menu,
        )

        # Qoder-style status indicators: agent state and provider health live
        # in the status bar instead of a header.
        self.agent_label = _StatusChipLabel("")
        self.agent_label.setObjectName("agentIndicator")
        self.agent_label.setToolTip("Agent status")

        # VS Code-style problem counters and language metadata. Each opens
        # the detail it describes instead of being inert chrome.
        self.problems_label = self._make_status_button(
            "\u2297 0  \u26a0 0",
            "problemsIndicator",
            "Problems in the workspace — click to open Problems",
            lambda: self._show_panel_tab("Problems"),
        )
        self.indent_label = self._make_status_button(
            "Spaces: 4",
            "indentIndicator",
            "Indentation of the active editor — click to change",
            self._show_indent_menu,
        )
        self.encoding_label = self._make_status_button(
            "UTF-8",
            "encodingIndicator",
            "File encoding — click to change",
            self._show_encoding_menu,
        )
        self.eol_label = self._make_status_button(
            "LF",
            "eolIndicator",
            "End of line sequence — click to change",
            self._show_eol_menu,
        )

        self.notification_button = QToolButton()
        self.notification_button.setObjectName("notificationButton")
        self.notification_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.notification_button.setText("Notifications")
        self.notification_button.setToolTip("Recent notifications — click to review")
        self.notification_button.setAccessibleName("Recent notifications")
        self.notification_button.clicked.connect(self._show_notifications_menu)

        self._status_icon_labels: list[tuple[QLabel, str]] = []
        self._health_state = "checking"
        self.health_chip = self._make_status_button(
            "",
            "healthChip",
            "Provider connection unknown\nClick to re-check",
            self._check_provider_health,
        )
        self.health_chip.setProperty("state", "checking")
        self.health_chip.setFixedSize(18, 18)

        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        # Web footer parity: git branch and privacy state on the left.
        self.branch_label = self._make_status_button(
            "No Git",
            "branchIndicator",
            "Current Git branch — click to switch branches",
            self._show_branch_picker,
        )
        self.privacy_label = self._make_status_button(
            "",
            "privacyIndicator",
            "Privacy routing — click to toggle local-only mode",
            self._toggle_privacy_mode,
        )
        self._update_privacy_label()
        # Left cluster (VS Code): source control + problem counters.
        self._status_left_widgets = [
            self._make_status_icon("git_branch"),
            self.branch_label,
            self.problems_label,
            self.notification_button,
        ]
        for widget in self._status_left_widgets:
            bar.addWidget(widget)
        bar.messageChanged.connect(self._on_status_message_changed)
        self._on_status_message_changed(bar.currentMessage())
        # Right cluster: privacy, project, agent, model, spend, editor meta.
        bar.addPermanentWidget(self._make_status_icon("shield"))
        bar.addPermanentWidget(self.privacy_label)
        bar.addPermanentWidget(self.project_label)
        bar.addPermanentWidget(self.index_label)
        self.status_beacon = StatusBeacon("idle", getattr(self, "_tokens", None))
        self.status_beacon.setToolTip("Agent activity")
        bar.addPermanentWidget(self.status_beacon)
        bar.addPermanentWidget(self.agent_label)
        bar.addPermanentWidget(self.model_label)
        bar.addPermanentWidget(self.budget_label)
        bar.addPermanentWidget(self.usage_label)
        bar.addPermanentWidget(self.cost_label)
        self.blame_label = self._make_status_button(
            "",
            "blameIndicator",
            "Current line blame",
            self._on_blame_clicked,
        )
        bar.addPermanentWidget(self.blame_label)
        bar.addPermanentWidget(self.cursor_label)
        bar.addPermanentWidget(self.indent_label)
        bar.addPermanentWidget(self.encoding_label)
        bar.addPermanentWidget(self.eol_label)
        bar.addPermanentWidget(self.lang_label)
        bar.addPermanentWidget(self.health_chip)
        self.status_aurora = StatusAuroraLine(getattr(self, "_tokens", None), bar)
        ChromePointerLight(bar, getattr(self, "_tokens", None))
        self.status_aurora.setGeometry(0, 0, bar.width(), 2)
        self.status_aurora.raise_()
        self.refresh_usage_indicator()
        self._refresh_status_icons()

    def _provider_display_name(self) -> str:
        """Human label for the active AI provider shown in health tooltips."""
        try:
            provider = str(self.state.config_service.config.ai.provider or "").lower()
        except Exception:
            provider = ""
        return "Ollama" if provider == "ollama" else "Provider"

    def _set_health_chip_checking(self) -> None:
        name = self._provider_display_name()
        self._set_health_chip_state("checking", "◌", f"Checking {name.lower()} connection...")

    def _set_health_chip(self, healthy: bool, detail: str = "") -> None:
        state = "healthy" if healthy else "unhealthy"
        name = self._provider_display_name()
        fallback = f"{name} connected" if healthy else f"{name} unreachable"
        tooltip = detail or fallback
        self._set_health_chip_state(state, "●", tooltip)

    _HEALTH_ICONS = {
        "checking": ("activity", "warning"),
        "healthy": ("check", "health_healthy"),
        "unhealthy": ("close", "health_unhealthy"),
    }

    def _make_status_icon(self, name: str) -> QLabel:
        """Small themed SVG icon label for the status bar."""
        lbl = QLabel()
        lbl.setObjectName("statusIcon")
        lbl.setFixedSize(16, 16)
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_icon_labels.append((lbl, name))
        return lbl

    def _refresh_status_icons(self) -> None:
        """Re-tint status-bar icons and the health chip with the theme."""
        color = str(getattr(self, "_tokens", {}).get("text_muted") or "#8b8e96")
        for lbl, name in getattr(self, "_status_icon_labels", []):
            icon = ui_icon(name, color, size=14)
            if not icon.isNull():
                lbl.setPixmap(icon.pixmap(14, 14))
        self._update_health_chip_icon()

    def _update_health_chip_icon(self) -> None:
        chip = getattr(self, "health_chip", None)
        if chip is None:
            return
        icon_name, token_key = self._HEALTH_ICONS.get(
            getattr(self, "_health_state", "checking"), ("activity", "warning")
        )
        tokens = getattr(self, "_tokens", {})
        color = str(tokens.get(token_key) or tokens.get("text_muted") or "#8b8e96")
        icon = ui_icon(icon_name, color, size=14)
        if not icon.isNull():
            chip.setIcon(icon)
            chip.setIconSize(QSize(14, 14))

    def _set_health_chip_state(self, state: str, glyph: str, tooltip: str) -> None:
        self._health_state = state
        self._update_health_chip_icon()
        self.health_chip.setProperty("state", state)
        self.health_chip.setToolTip(f"{tooltip}\nClick to re-check")
        self.health_chip.setAccessibleName(tooltip)
        self.health_chip.style().unpolish(self.health_chip)
        self.health_chip.style().polish(self.health_chip)

    _BEACON_WORKING_WORDS = (
        "work",
        "run",
        "think",
        "stream",
        "busy",
        "execut",
        "tool",
        "call",
        "plan",
        "generat",
        "verif",
        "appl",
        "code",
        "writ",
        "search",
        "reading",
        "edit",
        "prepar",
        "check",
        "solv",
        "analy",
        "connect",
        "load",
        "init",
    )
    _BEACON_ERROR_WORDS = (
        "error",
        "fail",
        "timeout",
        "timed out",
        "unavailable",
        "unreachable",
        "offline",
        "cannot",
        "rejected",
        "stopped",
        "cancel",
        "denied",
    )

    @classmethod
    def _beacon_state_for(cls, text: str) -> str:
        lowered = str(text or "").strip().lower()
        if not lowered:
            return "idle"
        if any(word in lowered for word in cls._BEACON_ERROR_WORDS):
            return "error"
        if any(word in lowered for word in cls._BEACON_WORKING_WORDS):
            return "working"
        return "idle"

    @staticmethod
    def _is_passive_agent_status(text: str) -> bool:
        """Readiness chatter from the engine never earns a status pill."""
        value = str(text or "").strip().lower()
        if not value or value in {"ready", "idle"}:
            return True
        return value.startswith("kilo ready") or value.startswith("checking kilo")

    def _set_agent_status(self, text: str) -> None:
        self.agent_label.setText(text)
        show_chip = (
            not self._is_passive_agent_status(text) and self.width() >= 1340
        )
        self.agent_label.setVisible(show_chip)
        beacon = getattr(self, "status_beacon", None)
        state = self._beacon_state_for(text)
        if beacon is not None:
            was_working = beacon.state() == "working"
            beacon.set_state(state)
            if was_working and state != "working":
                aurora = getattr(self, "status_aurora", None)
                if aurora is not None and hasattr(aurora, "pulse"):
                    aurora.pulse()
        capsule = getattr(self, "command_center", None)
        if capsule is not None and hasattr(capsule, "set_busy"):
            capsule.set_busy(state == "working")
        chip = getattr(self, "title_status_chip", None)
        if chip is not None:
            chip.setText(f"\u25cf {text}" if text else "Agent")
            chip.setToolTip(f"Agent: {text}")

    def _model_status_text(self) -> str:
        ai = self.state.config_service.config.ai
        model = ai.model_name or ai.model_path or "no model"
        local = " local-only" if getattr(ai, "local_only", False) else ""
        return f"{ai.provider} · {model}{local}"

    def _boot_provider_health_probe(self) -> None:
        """Boot-time health probe: keeps the status bar free for real messages."""
        try:
            self._check_provider_health(quiet=True)
        except TypeError:
            self._check_provider_health()

    def _check_provider_health(self, quiet: bool = False) -> None:
        """Check the provider off the GUI thread and update the health chip.

        ``quiet`` is used for the boot probe: the chip still reflects the state,
        but the status bar is left alone so it does not stomp on user messages.
        """
        self._health_check_quiet = bool(quiet)
        if self.provider_health_service.is_running:
            if not quiet:
                self.statusBar().showMessage("Provider health check is already running", 3000)
            return
        model_manager = self.state.model_manager
        if model_manager is None:
            self._on_provider_health_result(False, "AI model manager is unavailable")
            return

        self._set_health_chip_checking()
        if not quiet:
            self.statusBar().showMessage("Checking provider connection...", 3000)
        self.provider_health_service.check(model_manager.list_models)

    def _on_provider_health_result(self, healthy: bool, detail: str) -> None:
        self._set_health_chip(healthy, detail)
        if getattr(self, "_health_check_quiet", False):
            return
        status = "Provider connected" if healthy else "Provider unreachable"
        self.statusBar().showMessage(f"{status}: {detail}", 5000)
