"""Chat workspace: task card, streaming conversation and inline approvals."""
from __future__ import annotations

import html as html_lib
import json
import re
import sqlite3
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from aura.ai.agent_response import (
    ISSUE_TRUNCATED_TOOL_CALL,
    ResponseIssue,
    inspect_assistant_response,
)
from aura.core.agent_diagnostics import build_agent_diagnostics
from aura.core.change_tracker import AgentChangeTracker
from aura.core.kilo_change_proposals import (
    ProposalResponseProvenance,
    response_digest,
)
from aura.core.permissions import MODE_LABELS
from aura.core.state import AppState
from aura.core.stream_batcher import FLUSH_INTERVAL_MS, StreamBatcher
from aura.integrations.kilo_acp import (
    ACPEvent,
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    PermissionRequest,
    PlanUpdate,
    RuntimeErrorEvent,
    SessionStatus,
    SessionUpdate,
    TaskCancelled,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
    UsageUpdate,
)
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.integrations.kilo_config import default_project_config_path
from aura.storage.db import KiloSessionRecord
from aura.ui.motion import single_shot
from aura.ui.qt import (
    QApplication,
    QDesktopServices,
    QEvent,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSize,
    Qt,
    QTextEdit,
    QTimer,
    QUrl,
    QWidget,
    Signal,
    Slot,
)
from aura.ui.theme.tokens import DARK as DEFAULT_TOKENS
from aura.ui.widgets.chat_cards import (  # Card widgets, split out of this module.
    _PLAN_STEP_ICONS,  # noqa: F401 - re-exported for callers
    _BackgroundAgentCard,  # noqa: F401 - re-exported for callers
    _CheckpointChipBar,  # noqa: F401 - re-exported for callers
    _CodeBlock,  # noqa: F401 - re-exported for callers
    _ExecutionTrace,  # noqa: F401 - re-exported for callers
    _MessageBubble,  # noqa: F401 - re-exported for callers
    _plan_step_icon,  # noqa: F401 - re-exported for callers
    _PlanCard,  # noqa: F401 - re-exported for callers
    _SubagentFanOutCard,  # noqa: F401 - re-exported for callers
    _ThoughtCard,  # noqa: F401 - re-exported for callers
    _ToolCard,  # noqa: F401 - re-exported for callers
    _VerificationGateCard,  # noqa: F401 - re-exported for callers
)
from aura.ui.widgets.chat_composer import (  # Composer widget, split out of this module.
    _AUTONOMOUS_PREAMBLE,  # noqa: F401 - re-exported for callers
    _MENTION_AGENT_DIRS,  # noqa: F401 - re-exported for callers
    _MENTION_CACHE_SECONDS,  # noqa: F401 - re-exported for callers
    _MENTION_MAX_AGENTS,  # noqa: F401 - re-exported for callers
    _MENTION_MAX_FILES,  # noqa: F401 - re-exported for callers
    _MENTION_QUICK_CONTEXTS,  # noqa: F401 - re-exported for callers
    _MENTION_SKIP_DIRS,  # noqa: F401 - re-exported for callers
    _MENTION_TOKEN_RE,  # noqa: F401 - re-exported for callers
    _SLASH_TOKEN_RE,  # noqa: F401 - re-exported for callers
    _agent_file_description,  # noqa: F401 - re-exported for callers
    _TaskInput,  # noqa: F401 - re-exported for callers
)
from aura.ui.widgets.chat_panel_changesets import ChatPanelChangeSetMixin
from aura.ui.widgets.chat_panel_context import ChatPanelContextMixin
from aura.ui.widgets.chat_panel_coordination import ChatPanelCoordinationMixin
from aura.ui.widgets.chat_panel_git import ChatPanelGitMixin
from aura.ui.widgets.chat_panel_kilo import ChatPanelKiloMixin
from aura.ui.widgets.chat_panel_kilo_background import ChatPanelKiloBackgroundMixin
from aura.ui.widgets.chat_panel_kilo_completion import ChatPanelKiloCompletionMixin
from aura.ui.widgets.chat_panel_kilo_memory import ChatPanelKiloMemoryMixin
from aura.ui.widgets.chat_panel_kilo_session import ChatPanelKiloSessionMixin
from aura.ui.widgets.chat_panel_kilo_task import ChatPanelKiloTaskMixin
from aura.ui.widgets.chat_panel_kilo_verify import ChatPanelKiloVerifyMixin
from aura.ui.widgets.chat_panel_mention import ChatPanelMentionMixin
from aura.ui.widgets.chat_panel_model import ChatPanelModelMixin
from aura.ui.widgets.chat_panel_ollama import ChatPanelOllamaMixin
from aura.ui.widgets.chat_panel_plans import ChatPanelPlanMixin
from aura.ui.widgets.chat_panel_proposals import ChatPanelProposalMixin
from aura.ui.widgets.chat_panel_recovery import ChatPanelRecoveryMixin
from aura.ui.widgets.chat_panel_sessions import ChatPanelSessionRegistryMixin
from aura.ui.widgets.chat_panel_ui import (
    SLASH_COMMANDS,  # noqa: F401 - re-exported for callers
    ChatPanelUIMixin,
    _esc,  # noqa: F401 - re-exported for callers
)
from aura.ui.widgets.chat_workers import (  # Background workers, split out of this module.
    KiloDiscoveryWorker,  # noqa: F401 - re-exported for callers
    KiloWorker,  # noqa: F401 - re-exported for callers
    _BackgroundAgentWorker,  # noqa: F401 - re-exported for callers
    _EmbeddingIndexSignals,  # noqa: F401 - re-exported for callers
    _EmbeddingIndexWorker,  # noqa: F401 - re-exported for callers
    _KiloControlWorker,  # noqa: F401 - re-exported for callers
    _SymbolIndexSignals,  # noqa: F401 - re-exported for callers
    _SymbolIndexWorker,  # noqa: F401 - re-exported for callers
    _VerifyWorker,  # noqa: F401 - re-exported for callers
)
from aura.ui.widgets.file_icons import ui_icon

# Quick context entries offered by the @-mention popup: (id, label).

# Prepended to user prompts when Autonomous run is enabled: mirrors the
# inspect -> implement -> verify loop the auto-verify gate already drives.

# Kilo custom-agent locations scanned for @-mentions (relative to workspace
# root, plus the global config dir appended at scan time).

# Mixins come BEFORE QWidget: Python resolves attribute names left to right,
# and Qt dispatches virtuals (closeEvent, resizeEvent, eventFilter, sizeHint,
# ...) through that same lookup. With QWidget first, any Qt-named handler a
# mixin defines would be silently dead code.
class ChatPanel(
    ChatPanelKiloMixin,
    ChatPanelUIMixin,
    ChatPanelContextMixin,
    ChatPanelCoordinationMixin,
    ChatPanelRecoveryMixin,
    ChatPanelSessionRegistryMixin,
    ChatPanelPlanMixin,
    ChatPanelProposalMixin,
    ChatPanelChangeSetMixin,
    ChatPanelGitMixin,
    ChatPanelModelMixin,
    ChatPanelMentionMixin,
    ChatPanelOllamaMixin,
    ChatPanelKiloTaskMixin,
    ChatPanelKiloCompletionMixin,
    ChatPanelKiloBackgroundMixin,
    ChatPanelKiloSessionMixin,
    ChatPanelKiloVerifyMixin,
    ChatPanelKiloMemoryMixin,
    QWidget,
):
    # Emitted after a run completes so the shell can refresh token/cost totals.
    run_finished = Signal()
    # Emitted when the chat footer's Git pill is clicked so the shell can
    # open the Git panel for the active workspace.
    open_git_requested = Signal()
    agent_changes_updated = Signal()
    agent_files_changed = Signal(object)
    change_set_proposal_ready = Signal(object)
    change_set_review_requested = Signal(object)
    # Real agent events for the execution timeline: (phase, title, detail).
    activity = Signal(str, str, str)
    # Short status text for the header.
    status_changed = Signal(str)
    # Editor integration signals wired by MainWindow.
    code_insert_requested = Signal(str)
    context_requested = Signal(str)
    model_selected = Signal(str)
    # Emitted when the user picks a permission mode in the chat top bar.
    permission_mode_changed = Signal(str)
    # Emitted from the "Run checks" follow-up chip after a completed turn.
    run_checks_requested = Signal()
    # Emitted by the graph pill in the selector row (Kilo-style right icons).
    spatial_map_requested = Signal()
    # ACP events from the Kilo client, whichever call produced them.
    acp_event = Signal(object)
    # Focus mode: chat asked the shell to hide its chrome (rail, status bar).
    fullscreen_toggled = Signal(bool)
    # Left-rail view changed: "chats" | "plan".
    sidebar_view_changed = Signal(str)
    # Agent rail opened (True) or collapsed (False); the shell can make room.
    sidebar_visibility_changed = Signal(bool)
    session_updated = Signal(str)
    hide_dock_requested = Signal()
    # Plan steps streamed by the agent; mirrored into the sidebar Plan page.
    plan_updated = Signal(list)
    # Ask the shell to open a path as the active workspace (worktree sessions).
    open_workspace_requested = Signal(str)
    file_open_requested = Signal(str)
    # Result of the off-thread Ollama /api/tags probe: (model, names | Exception).
    _ollama_probe_done = Signal(str, object)

    def __init__(
        self,
        state: AppState,
        parent: QWidget | None = None,
        explorer_panel: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self._explorer_panel = explorer_panel
        self._kilo_control_worker: _KiloControlWorker | None = None
        self._tokens = DEFAULT_TOKENS
        self._task_started: float | None = None
        self._pending_kilo_permission: PermissionRequest | None = None
        self._cancel_requested = False
        self._kilo = KiloCLI()
        self._kilo_discovery_worker: KiloDiscoveryWorker | None = None
        self._kilo_discovery_status: KiloStatus | None = None
        self._kilo_ollama_model_names: set[str] = set()
        self._kilo_ollama_probe_pending = False
        self._kilo_ollama_probe_payload: tuple | None = None
        self._kilo_ollama_probe_at = 0.0
        self._fullscreen = False
        self._pre_fullscreen_sidebar_visible = True
        self._kilo_pending_prompt = ""
        self._kilo_connect_worker: object | None = None
        self._kilo_connect_pending: tuple | None = None
        self._kilo_worker: KiloWorker | None = None
        self._kilo_retired_worker: KiloWorker | None = None
        self._kilo_queue: list[dict] = []
        self._kilo_acp_client: KiloACPClient | None = None
        self._kilo_session_id = ""
        self._ide_session_id = ""
        self._ide_session_root = ""
        self._kilo_session_cwd = ""
        self._kilo_task_cwd = ""
        self._kilo_task_title = ""
        self._kilo_task_phase = "idle"
        self._kilo_prompt_budget: dict = {}
        self._kilo_resource_plan: dict = {}
        self._kilo_tool_schema_count = 0
        self._kilo_tool_schema_tokens = 0
        self._kilo_assistant_json_warnings = 0
        self._kilo_tool_execution_result = ""
        self._kilo_files_inspected: list[str] = []
        self._kilo_structured_tool_support = ""
        self._kilo_final_outcome = ""
        self._kilo_last_permission = ""
        self._kilo_shutting_down = False
        self._kilo_project_id = ""
        self._last_change_set_id = ""
        self._last_change_set_error = ""
        self._proposal_lifecycle_state = "idle"
        self._proposal_retry_attempted = False
        self._proposal_retry_available = False
        self._proposal_retry_prompt = ""
        self._last_invalid_proposal_digest = ""
        self._proposal_failure_cards: list[object] = []
        self._session_digest_turns: list[tuple[str, str]] = []
        self._plan_retry_available = False
        self._plan_retry_attempted = False
        self._plan_retry_prompt = ""
        self._plan_failure_cards: list[object] = []
        self._kilo_session_root = ""
        self._kilo_runtime_version = ""
        self._kilo_resume_selected = False
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        self._kilo_tool_titles: dict[str, str] = {}
        self._kilo_models_loaded = False
        self._kilo_saved_actions: list[object] = []
        self._attached_contexts: list[tuple[str, str]] = []
        self._attachment_sources: dict[str, str] = {}
        self._attachment_digests: dict[str, str] = {}
        self._attachment_freshness_provider = None
        self._mention_files_cache: list[str] | None = None
        self._mention_files_ts = 0.0
        self._mention_files_root: Path | None = None
        self._mention_scan_pending = False
        self._mention_agents_cache: list[tuple[str, str]] | None = None
        self._mention_agents_ts = 0.0
        self._mention_agents_root: Path | None = None
        self._active_thought: _ThoughtCard | None = None
        self._kilo_task_id = ""
        # Parallel background agents: run_id -> state dict (worker, card, cwd,
        # verify retries). Entries persist across self-heal follow-up runs.
        self._bg_agents: dict[str, dict] = {}
        self._change_tracker = AgentChangeTracker(self.state.storage)
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._verify_turns_without_change = 0
        self._verify_max_turns_without_change = 5
        self._role_models: dict[str, str] = {}
        self._active_role: str = ""
        self._git_strip_closed = False
        self._git_strip_generation = 0
        self._git_strip_root = ""
        self._git_strip_pending = False
        self._git_strip_pending_generation = 0
        self._git_strip_pending_root = ""
        self._git_strip_worker: object | None = None
        self._git_strip_inflight_root = ""
        self._git_strip_inflight_generation = 0
        self._build_ui()
        self.state.events.workspace_opened.connect(
            lambda _root: single_shot(self, 0, self._refresh_git_strip)
        )
        self.state.events.workspace_opened.connect(
            self._on_workspace_changed_coding_tasks
        )
        self.run_finished.connect(self._refresh_git_strip)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._update_elapsed)
        self._stream_batcher = StreamBatcher()
        self._thought_batcher = StreamBatcher()
        self._stream_timer = QTimer(self)
        self._stream_timer.setInterval(FLUSH_INTERVAL_MS)
        self._stream_timer.timeout.connect(self._flush_stream_buffer)
        self._symbol_index = None
        self._symbols_indexed_at = 0.0
        self._symbol_index_worker: _SymbolIndexWorker | None = None
        self._embedding_cache = None
        self._embeddings_indexed_at = 0.0
        self._embedding_worker: _EmbeddingIndexWorker | None = None
        self._lsp_diagnostics_provider = None
        self._editor_context_provider = None
        self._unsaved_buffers_provider = None
        self._ide_state_provider = None
        self._last_verify_result = None
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_kilo_client)
            app.installEventFilter(self)
        self._populate_role_models()
        single_shot(self, 0, self.show_coding_recovery)

    # -- construction --------------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self._apply_responsive_layout()

    def eventFilter(self, obj, event) -> bool:
        if (
            obj is getattr(self, "header_title", None)
            and event.type() == QEvent.Type.MouseButtonDblClick
        ):
            self.rename_current_session()
            return True
        if (
            event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_A
            and event.modifiers() == Qt.KeyboardModifier.ControlModifier
            and isinstance(obj, QWidget)
            and not isinstance(obj, (QTextEdit, QPlainTextEdit, QLineEdit))
            and (obj is self.chat_scroll or self.chat_scroll.isAncestorOf(obj))
        ):
            if self.is_selecting_messages():
                self.select_all_messages()
            else:
                self.select_all_chat()
            return True
        if event.type() == QEvent.Type.KeyPress and isinstance(obj, QWidget):
            mods = event.modifiers()
            ctrl_only = mods == Qt.KeyboardModifier.ControlModifier
            inside_panel = obj is self or self.isAncestorOf(obj)
            if (
                inside_panel
                and self.is_selecting_messages()
                and event.key() == Qt.Key.Key_Escape
                and not isinstance(obj, (QTextEdit, QPlainTextEdit, QLineEdit))
            ):
                self.exit_message_selection()
                return True
            if inside_panel and ctrl_only and event.key() == Qt.Key.Key_F:
                self.show_chat_find()
                return True
            if (
                obj is getattr(self, "_chat_find_input", None)
                and event.key() == Qt.Key.Key_Escape
            ):
                self.hide_chat_find()
                return True
            if (
                obj is getattr(self, "_chat_find_input", None)
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and mods == Qt.KeyboardModifier.ShiftModifier
            ):
                self._chat_find_prev()
                return True
        return super().eventFilter(obj, event)

    def select_all_chat(self) -> str:
        """Select the whole conversation, matching browser Ctrl+A behavior."""
        text = self.transcript.toPlainText().strip()
        if not text:
            return ""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        for bubble in self.chat_body.findChildren(_MessageBubble):
            bubble.select_all_text()
        self._set_status("Selected all chat · copied to clipboard")
        return text

    # -- message selection -----------------------------------------------

    def _message_bubbles(self) -> list[_MessageBubble]:
        return list(self.chat_body.findChildren(_MessageBubble))

    def is_selecting_messages(self) -> bool:
        return bool(getattr(self, "_message_selecting", False))

    def toggle_message_selection(self) -> None:
        if self.is_selecting_messages():
            self.exit_message_selection()
        else:
            self.enter_message_selection()

    def enter_message_selection(self) -> None:
        self._message_selecting = True
        self._message_selection_anchor = None
        for bubble in self._message_bubbles():
            bubble.set_selectable(True)
        self._refresh_message_select_bar()

    def exit_message_selection(self) -> None:
        self._message_selecting = False
        self._message_selection_anchor = None
        for bubble in self._message_bubbles():
            bubble.set_selectable(False)
            bubble.set_selected(False)
        self._refresh_message_select_bar()

    def _on_message_clicked(self, bubble: _MessageBubble, shift: bool = False) -> None:
        if not self.is_selecting_messages():
            return
        bubbles = self._message_bubbles()
        anchor = getattr(self, "_message_selection_anchor", None)
        if shift and anchor in bubbles and bubble in bubbles:
            start = bubbles.index(anchor)
            end = bubbles.index(bubble)
            low, high = sorted((start, end))
            for item in bubbles[low : high + 1]:
                item.set_selected(True)
            self._refresh_message_select_bar()
            return
        bubble.set_selected(not bubble.is_selected())
        self._message_selection_anchor = bubble
        self._refresh_message_select_bar()

    def selected_messages(self) -> list[_MessageBubble]:
        if not self.is_selecting_messages():
            return []
        return [bubble for bubble in self._message_bubbles() if bubble.is_selected()]

    def select_all_messages(self) -> int:
        if not self.is_selecting_messages():
            self.enter_message_selection()
        bubbles = self._message_bubbles()
        for bubble in bubbles:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(bubbles)

    def select_messages_by_kind(self, kind: str) -> int:
        if not self.is_selecting_messages():
            self.enter_message_selection()
        bubbles = [bubble for bubble in self._message_bubbles() if bubble.kind == kind]
        for bubble in bubbles:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(bubbles)

    def select_found_messages(self) -> int:
        matches = list(getattr(self, "_chat_find_matches", []))
        if not matches:
            return 0
        self.enter_message_selection()
        for bubble in matches:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(matches)

    def clear_message_selection(self) -> None:
        for bubble in self._message_bubbles():
            bubble.set_selected(False)
        self._refresh_message_select_bar()

    def toggle_select_all_messages(self) -> None:
        if not self.is_selecting_messages():
            self.select_all_messages()
            return
        bubbles = self._message_bubbles()
        if bubbles and all(bubble.is_selected() for bubble in bubbles):
            self.clear_message_selection()
        else:
            self.select_all_messages()

    def _on_message_selection_toggled(self, bubble: _MessageBubble, checked: bool) -> None:
        if checked and not self.is_selecting_messages():
            self.enter_message_selection()
            self._message_selection_anchor = bubble
            return
        if self.is_selecting_messages():
            if checked:
                self._message_selection_anchor = bubble
            self._refresh_message_select_bar()

    def _refresh_message_select_bar(self) -> None:
        bar = getattr(self, "message_select_bar", None)
        if bar is None:
            return
        selecting = self.is_selecting_messages()
        bar.setVisible(selecting)
        if not selecting:
            return
        bubbles = self._message_bubbles()
        selected = [bubble for bubble in bubbles if bubble.is_selected()]
        all_selected = bool(bubbles) and len(selected) == len(bubbles)
        self._msg_select_count.setText(
            f"{len(selected)} message{'s' if len(selected) != 1 else ''} selected"
        )
        self._msg_select_all_btn.setText("Deselect all" if all_selected else "Select all")
        self._msg_select_all_btn.setEnabled(bool(bubbles))
        self._msg_copy_selected_btn.setEnabled(bool(selected))
        self._msg_export_selected_btn.setEnabled(bool(selected))

    def copy_selected_messages(self) -> str:
        selected = self.selected_messages()
        text = "\n\n".join(bubble.raw_text for bubble in selected if bubble.raw_text).strip()
        clipboard = QApplication.clipboard()
        if clipboard is not None and text:
            clipboard.setText(text)
        if selected:
            self._set_status(
                f"Copied {len(selected)} message{'s' if len(selected) != 1 else ''}"
            )
        return text

    @Slot(int)
    def _on_permission_mode_changed(self, index: int) -> None:
        self._sync_approval_chip()
        mode = self.permission_combo.currentData()
        if mode:
            self.permission_mode_changed.emit(str(mode))

    def set_permission_mode(self, mode: str) -> None:
        """Sync the chat permission selector without re-emitting the signal."""
        idx = self.permission_combo.findData(mode)
        if idx >= 0 and idx != self.permission_combo.currentIndex():
            self.permission_combo.blockSignals(True)
            self.permission_combo.setCurrentIndex(idx)
            self.permission_combo.blockSignals(False)

    def _apply_ui_icon(self, btn: QWidget, name: str, size: int = 16) -> None:
        """Set a themed SVG icon on a header/composer button."""
        tokens = getattr(self, "_tokens", DEFAULT_TOKENS) or DEFAULT_TOKENS
        color = str(tokens.get("text_muted") or "#989aa3")
        icon = ui_icon(name, color, size=size)
        if icon.isNull():
            return
        btn.setIcon(icon)
        btn.setIconSize(QSize(size, size))
        registry = self._ui_icon_buttons
        for i, (existing, _n, _s) in enumerate(registry):
            if existing is btn:
                registry[i] = (btn, name, size)
                return
        registry.append((btn, name, size))

    # -- task lifecycle ------------------------------------------------
    @Slot(int)

    def _open_project_folder(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(root)))

    def refresh_runtime_state(self) -> None:
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is not None:
            if hasattr(self, "temp_spin"):
                self.temp_spin.setValue(float(getattr(ai, "temperature", 0.2) or 0.2))
            if hasattr(self, "top_p_spin"):
                self.top_p_spin.setValue(float(getattr(ai, "top_p", 1.0) or 1.0))
            if hasattr(self, "ctx_combo"):
                ctx_val = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
                idx = self.ctx_combo.findData(ctx_val)
                if idx >= 0:
                    self.ctx_combo.setCurrentIndex(idx)
            if hasattr(self, "keep_alive_combo"):
                keep_val = str(getattr(ai, "ollama_keep_alive", "1h") or "1h")
                idx = self.keep_alive_combo.findData(keep_val)
                if idx >= 0:
                    self.keep_alive_combo.setCurrentIndex(idx)
            if hasattr(self, "lean_tools_chk"):
                self.lean_tools_chk.setChecked(bool(getattr(ai, "lean_local_tools", False)))
            if hasattr(self, "runtime_model_combo"):
                existing = [
                    str(self.runtime_model_combo.itemData(i) or "")
                    for i in range(self.runtime_model_combo.count())
                    if self.runtime_model_combo.itemData(i)
                ]
                self.set_runtime_models(existing)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._set_status("Ready")

    @staticmethod
    def _preferred_default_ollama_model(models: list[str]) -> str:
        for model in models:
            name = str(model).removeprefix("ollama/").strip().lower()
            if name.startswith("qwen3:") or name.startswith("qwen3-"):
                continue
            return str(model)
        return str(models[0]) if models else ""

    @Slot(object, object, object, str)
    def _on_kilo_discovery_complete(
        self,
        status: KiloStatus,
        models: list[str],
        ollama_models: list[str],
        ollama_error: str,
    ) -> None:
        self._kilo_discovery_status = status
        self._kilo_models_loaded = True
        self._kilo_ollama_model_names = {
            m.removeprefix("ollama/").strip().lower() for m in ollama_models if isinstance(m, str)
        }
        if self._kilo_ollama_model_names:
            self._kilo_ollama_probe_at = time.monotonic()
        if self.kilo_model.count() == 0:
            self.kilo_model.addItem("Kilo auto free", "kilo/kilo-auto/free")
        present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
        for name in models:
            if name not in present and name != "kilo/kilo-auto/free":
                present.add(name)
                self.kilo_model.addItem(name, name)
        for model_id in ollama_models:
            if model_id not in present:
                present.add(model_id)
                model_name = model_id.removeprefix("ollama/")
                self.kilo_model.addItem(f"Local Ollama · {model_name}", model_id)
        if ollama_models:
            self.set_runtime_models(ollama_models)
        extra_models = getattr(self._kilo_discovery_worker, "extra_models", []) or []
        if not self._is_local_only():
            for name in extra_models:
                if name not in present:
                    present.add(name)
                    self.kilo_model.addItem(name, name)

        # Prefer the configured local coding model when present.
        preferred = ""
        try:
            cfg = getattr(self.state.model_manager, "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
            if model:
                preferred = model if model.startswith("ollama/") else f"ollama/{model}"
        except Exception:
            preferred = ""
        if preferred:
            idx = self.kilo_model.findData(preferred)
            if idx >= 0:
                self.kilo_model.setCurrentIndex(idx)
        elif ollama_models and self.kilo_model.currentData() == "kilo/kilo-auto/free":
            fallback = self._preferred_default_ollama_model(ollama_models)
            local_index = self.kilo_model.findData(fallback)
            if local_index >= 0:
                self.kilo_model.setCurrentIndex(local_index)
        prompt = self._kilo_pending_prompt
        self._kilo_pending_prompt = ""
        if prompt:
            self.send_btn.setEnabled(True)
            if isinstance(prompt, tuple):
                payload, raw, deferred = prompt
                self._start_kilo_task(payload, status, display_title=raw, deferred=deferred)
            else:
                self._start_kilo_task(prompt, status)
        elif status.available:
            self._set_status(
                "Kilo ready"
                if not ollama_error
                else f"Kilo ready; local Ollama unavailable: {ollama_error}"
            )
        else:
            self._set_status(
                "Kilo unavailable"
                if not ollama_error
                else f"Kilo unavailable; local Ollama unavailable: {ollama_error}"
            )

    @Slot()

    def _kilo_model_id(self) -> str:
        data = self.kilo_model.currentData()
        return str(data) if data else "kilo/kilo-auto/free"

    def _kilo_mode_id(self) -> str:
        """Mode id to apply when the Kilo session is created or restored."""
        combo = getattr(self, "kilo_mode_combo", None)
        if combo is not None and combo.count() > 0:
            data = combo.currentData()
            if data:
                return str(data)
        label = str(getattr(self, "_mode_label", "") or "").strip().lower()
        if label == "review":
            return "ask"
        return label if label in {"code", "plan", "ask", "debug", "orchestrator"} else ""

    def _mode_contract_key(self) -> str:
        """Contract mode for the current selection (ASK/PLAN/DEBUG/REVIEW)."""
        label = str(getattr(self, "_mode_label", "") or "").strip().lower()
        if label == "review":
            return "review"
        combo = getattr(self, "kilo_mode_combo", None)
        if combo is not None and combo.count() > 0:
            data = str(combo.currentData() or "").strip().lower()
            text = str(combo.currentText() or "").strip().lower()
            for candidate in (data, text):
                if candidate in {"ask", "debug", "plan"}:
                    return candidate
        return label if label in {"ask", "debug", "plan"} else ""

    def _apply_mode_contract(self, text: str) -> str:
        """Prefix the prompt with the active mode's contract, if it has one."""
        key = self._mode_contract_key()
        if not key:
            return text
        from aura.core.agent_instructions import mode_request_instruction

        instruction = mode_request_instruction(key)
        return f"{instruction}\n\n{text}" if instruction else text

    @Slot(str, object)

    def _workspace_mcp_manager(self, root: Path | None = None):
        from aura.integrations.mcp_client import mcp_manager_for_workspace

        return mcp_manager_for_workspace(
            root or self.state.workspace.root,
            getattr(self.state, "mcp_manager", None),
        )

    def set_unsaved_buffers_provider(self, provider) -> None:
        """Install a callable returning {workspace-relative path: buffer text}."""
        self._unsaved_buffers_provider = provider

    def set_ide_state_provider(self, provider) -> None:
        """Install a callable returning IDE state (open editors, diagnostics, test results)."""
        self._ide_state_provider = provider

    def _write_unsaved_overlay_snapshot(self, workspace) -> str:
        """Write the unsaved-buffer snapshot the MCP server overlays on reads."""
        provider = getattr(self, "_unsaved_buffers_provider", None)
        if not callable(provider) or workspace is None:
            return ""
        try:
            files = provider() or {}
        except Exception:
            files = {}
        state_provider = getattr(self, "_ide_state_provider", None)
        state: dict = {}
        if callable(state_provider):
            try:
                extra = state_provider() or {}
                if isinstance(extra, dict):
                    state = extra
            except Exception:
                state = {}
        try:
            from aura.core.config import data_dir
            from aura.core.unsaved_overlay import write_unsaved_overlay

            return str(
                write_unsaved_overlay(data_dir(), Path(workspace), files, state=state)
            )
        except Exception:
            return ""

    def _proposal_drafts_store_path(self) -> Path:
        from aura.core.config import data_dir
        from aura.core.proposal_drafts import DRAFTS_FILENAME, proposal_drafts_path

        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return Path(data_dir()) / DRAFTS_FILENAME
        return proposal_drafts_path(data_dir(), task_id)

    def _check_results_store_path(self, workspace: Path) -> Path:
        from aura.core.config import data_dir
        from aura.integrations.ide_context_server import check_results_path

        return check_results_path(
            data_dir(),
            workspace,
            scope=str(getattr(self, "_kilo_task_id", "") or ""),
        )

    def _request_active_check_cancel(self) -> bool:
        """Signal the task-scoped MCP check runner to stop its active process."""
        try:
            root = getattr(self, "_kilo_task_cwd", "") or self.state.workspace.root
            if not root:
                return False
            from aura.integrations.ide_context_server import CHECK_CANCEL_FILENAME

            target = self._check_results_store_path(Path(root)).with_name(
                CHECK_CANCEL_FILENAME
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("cancel", encoding="utf-8")
            return True
        except OSError:
            return False

    def _kilo_mcp_specs(self, root: Path | None = None) -> list[dict]:
        """MCP servers for ``session/new``: the IDE context server first, then user servers."""
        specs: list[dict] = []
        workspace = root or self.state.workspace.root
        if workspace is not None:
            server_args = [
                "-m",
                "aura.integrations.ide_context_server",
                "--root",
                str(workspace),
            ]
            overlay_path = self._write_unsaved_overlay_snapshot(workspace)
            if overlay_path:
                server_args.extend(["--overlay", overlay_path])
            server_args.extend(
                ["--results", str(self._check_results_store_path(workspace))]
            )
            specs.append(
                {
                    "name": "kali-ide-context",
                    "command": sys.executable,
                    "args": server_args,
                    "env": [],
                }
            )

            proposal_args = [
                "-m",
                "aura.integrations.proposal_tool_server",
                "--root",
                str(workspace),
                "--drafts",
                str(self._proposal_drafts_store_path()),
                "--session",
                str(getattr(self, "_kilo_session_id", "") or getattr(self, "_kilo_task_id", "") or ""),
            ]
            specs.append(
                {
                    "name": "kali-ide-proposals",
                    "command": sys.executable,
                    "args": proposal_args,
                    "env": [],
                }
            )
        manager = self._workspace_mcp_manager(workspace)
        if manager is None:
            return specs
        seen = {"kali-ide-context"}
        try:
            configs = manager.servers()
        except Exception:
            return specs
        for cfg in configs:
            if not getattr(cfg, "enabled", True):
                continue
            if manager.is_known_unavailable(cfg.name):
                continue
            try:
                spec = cfg.to_acp_spec()
            except Exception:
                continue
            name = str(spec.get("name") or "")
            if not name or name in seen:
                continue
            seen.add(name)
            specs.append(spec)
        return specs

    def _setup_kilo_ollama_from_chat(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(self.state.model_manager, "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "qwen2.5-coder:3b").strip()
            model_id = model if model.startswith("ollama/") else f"ollama/{model}"
        try:
            note = self._write_kilo_ollama_config(root, str(model_id))
            config_path = default_project_config_path(root)
            msg = note or f"Kilo Ollama config already up to date ({config_path.name})."
            self._set_status("Kilo+Ollama configured")
            self._append_html(f"<i style='color:{self._tokens['text_muted']}'>{_esc(msg)}</i><br>")
        except Exception as exc:
            self._record_kilo_error(f"Kilo config failed: {exc}")
            self._set_status("Kilo config failed")
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"{_esc(f'Kilo config failed: {type(exc).__name__}: {exc}')}</pre>"
            )

    def _test_kilo_ollama_from_chat(self) -> None:
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a project first")
            return
        model_id = self._kilo_model_id()
        if not str(model_id).startswith("ollama/"):
            cfg = getattr(self.state.model_manager, "config", None)
            ai = getattr(cfg, "ai", None)
            model = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "qwen2.5-coder:3b").strip()
            model_id = model if model.startswith("ollama/") else f"ollama/{model}"
        model_name = str(model_id).removeprefix("ollama/")
        if self._kilo_control_worker is not None:
            self._set_status("Kilo control task already running")
            return
        self._set_status("Testing Kilo+Ollama...")
        self.setup_kilo_ollama_btn.setEnabled(False)
        self.test_kilo_ollama_btn.setEnabled(False)
        worker = _KiloControlWorker(
            "kilo_ollama_test",
            lambda: self._run_kilo_ollama_test(root, str(model_id), model_name),
            self,
        )
        worker.completed.connect(self._on_kilo_ollama_test_done)
        worker.failed.connect(self._on_kilo_ollama_test_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    def _run_kilo_ollama_test(self, root: Path, model_id: str, model_name: str) -> str:
        """Blocking Ollama probe + ACP handshake; runs on a worker thread."""
        import httpx

        with httpx.Client(base_url=self._ollama_base_url(), timeout=3.0) as client:
            resp = client.get("/api/tags")
            resp.raise_for_status()
            names = {
                m.get("name")
                for m in (resp.json() or {}).get("models", [])
                if isinstance(m, dict)
            }
        if model_name not in names:
            raise RuntimeError(f"Model '{model_name}' is not installed. Run `ollama pull {model_name}`.")

        config_note = self._write_kilo_ollama_config(root, model_id)
        config_path = default_project_config_path(root)
        acp = KiloACPClient()
        try:
            acp.connect(str(root))
            caps = acp.initialize()
            session = acp.create_session(str(root))
            sid = session.get("sessionId")
            model_set = "ok"
            try:
                acp.set_model(str(sid), str(model_id))
            except Exception as exc:
                model_set = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                acp.shutdown()
            except Exception:
                pass
        msg = (
            f"Kilo+Ollama OK. ACP v{caps.runtime_version} (protocol {caps.protocol_version}), "
            f"session {sid}, model set: {model_set}. Config: {config_path.name}."
        )
        if config_note:
            msg += f" {config_note}"
        return msg

    @Slot(str, object)
    def _on_kilo_ollama_test_done(self, _action: str, result: object) -> None:
        self.setup_kilo_ollama_btn.setEnabled(True)
        self.test_kilo_ollama_btn.setEnabled(True)
        msg = str(result)
        self._set_status("Kilo+Ollama OK")
        self._append_html(f"<i style='color:{self._tokens['success']}'>{_esc(msg)}</i><br>")

    @Slot(str, str)
    def _on_kilo_ollama_test_failed(self, _action: str, err: str) -> None:
        self.setup_kilo_ollama_btn.setEnabled(True)
        self.test_kilo_ollama_btn.setEnabled(True)
        self._record_kilo_error(f"Kilo+Ollama test failed: {err}")
        self._set_status("Kilo+Ollama failed")
        self._append_html(
            f"<pre style='color:{self._tokens['error']}'>"
            f"{_esc(f'Kilo+Ollama test failed: {err}')}</pre>"
        )

    def _rebuild_kilo_session_menu_items(self, records: list[KiloSessionRecord], selected_id: str) -> None:
        self._kilo_saved_records = list(records)
        for act in self._kilo_saved_actions:
            self._agent_menu.removeAction(act)
        self._kilo_saved_actions.clear()
        self._kilo_new_session_action.setChecked(not selected_id)
        from aura.ui.qt import QAction
        for record in records[:10]:
            title = (record.title or "Untitled Kilo session")[:42]
            act = QAction(title, self._agent_menu)
            act.setCheckable(True)
            act.setChecked(record.session_id == selected_id)
            sid = record.session_id
            act.triggered.connect(lambda _=False, target=sid: self._select_kilo_session_by_id(target))
            self._agent_menu.insertAction(self._kilo_sessions_anchor, act)
            self._kilo_saved_actions.append(act)

    def close_kilo_session(self) -> None:
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        if not client or not sid or self._kilo_control_worker is not None:
            return
        self._set_status("Closing Kilo session…")
        worker = _KiloControlWorker("close", lambda: (client.close_session(sid), sid)[1], self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    @Slot(int)
    def _on_kilo_mode_changed(self, index: int) -> None:
        if index < 0:
            return
        mode_id = str(self.kilo_mode_combo.itemData(index) or "")
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        if not mode_id or not client or not sid or self.is_running() or self._kilo_control_worker is not None:
            return
        worker = _KiloControlWorker("set_mode", lambda: client.set_mode(sid, mode_id), self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()

    @Slot(str, object)
    def _on_kilo_control_ok(self, action: str, result: object) -> None:
        if action == "fork" and isinstance(result, dict):
            new_sid = str(result.get("sessionId") or "")
            if new_sid:
                self._kilo_session_id = new_sid
                self._kilo_resume_selected = False
                if self.state.storage is not None and self._kilo_project_id:
                    self.state.storage.save_kilo_session(
                        KiloSessionRecord(
                            session_id=new_sid,
                            project_id=self._kilo_project_id,
                            project_root=str(self.state.workspace.root or ""),
                            protocol_version=1,
                            runtime_version=self._kilo_runtime_version,
                            title=f"Fork · {self._kilo_task_title[:60] or new_sid[:8]}",
                            selected_model=self._kilo_model_id(),
                            status="active",
                        )
                    )
                self._refresh_kilo_session_choices(new_sid)
                self._set_status(f"Forked Kilo session {new_sid[:8]}")
        elif action == "close":
            closed_id = str(result or "")
            if closed_id and self.state.storage is not None:
                self.state.storage.update_kilo_session_status(closed_id, "closed")
            self._kilo_session_id = ""
            self._kilo_resume_selected = False
            self._refresh_kilo_session_choices("")
            self._set_status("Closed Kilo session")
        elif action == "close_all":
            closed_id = str(result or "")
            if closed_id and self.state.storage is not None:
                self.state.storage.update_kilo_session_status(closed_id, "closed")
            if closed_id and closed_id == self._kilo_session_id:
                self._kilo_session_id = ""
                self._kilo_resume_selected = False
            if not getattr(self, "_kilo_close_queue", None):
                self._refresh_kilo_session_choices("")
                self._set_status("Closed all Kilo sessions")
        elif action == "set_mode":
            self._set_status(f"Kilo mode: {self.kilo_mode_combo.currentText()}")
        self._sync_kilo_session_actions()

    @Slot(str, str)
    def _on_kilo_control_failed(self, action: str, err: str) -> None:
        self._set_status(f"Kilo {action} failed")
        self.activity.emit("fail", f"Kilo {action} failed", err[:160])

    @Slot()

    def _refresh_kilo_session_choices(self, selected_id: str = "") -> None:
        storage = self.state.storage
        root = self.state.workspace.root
        self.kilo_session_combo.blockSignals(True)
        self.kilo_session_combo.clear()
        self.kilo_session_combo.addItem("New Kilo session", "")
        self._kilo_project_id = ""
        if storage is None or root is None:
            self._kilo_session_root = str(root) if root is not None else ""
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            self._rebuild_kilo_session_menu_items([], "")
            self._sync_kilo_session_actions()
            return
        try:
            self._kilo_session_root = str(root)
            self._kilo_project_id = storage.get_or_create_project_id(str(root))
            records = storage.list_kilo_sessions(self._kilo_project_id)
        except (OSError, sqlite3.Error) as exc:
            self.kilo_session_combo.setEnabled(False)
            self.kilo_session_combo.blockSignals(False)
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )
            return
        self.kilo_session_combo.setEnabled(True)
        for record in records:
            title = record.title or "Untitled Kilo session"
            self.kilo_session_combo.addItem(title, record.session_id)
        index = self.kilo_session_combo.findData(selected_id) if selected_id else 0
        self.kilo_session_combo.setCurrentIndex(max(index, 0))
        self.kilo_session_combo.blockSignals(False)
        self._rebuild_kilo_session_menu_items(records, selected_id)
        self._sync_kilo_session_actions()

    @Slot(int)
    def _on_kilo_session_selected(self, index: int) -> None:
        if index < 0:
            return
        session_id = str(self.kilo_session_combo.itemData(index) or "")
        root = self.state.workspace.root
        if not session_id or root is None:
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self._sync_kilo_session_actions()
            return
        self._kilo_session_id = session_id
        self._kilo_session_cwd = str(root)
        self._kilo_resume_selected = True
        self._sync_kilo_session_actions()
        self._set_status("Kilo session selected")

    @Slot(object)
    def _on_kilo_client_ready(self, client: KiloACPClient) -> None:
        self._kilo_acp_client = client
        self._sync_kilo_session_actions()

    @Slot(object)
    def _on_kilo_runtime_info(self, info: dict) -> None:
        version = str(info.get("version", ""))
        self._kilo_runtime_version = version
        auth_status = str(info.get("auth_status", "unknown"))
        auth_methods = info.get("auth_methods", ())
        hint = ""
        terminal_auth = any(
            getattr(method, "kind", "").lower() == "terminal" for method in auth_methods
        )
        if auth_status == "unauthenticated":
            hint = "Run `kilo auth login` in a terminal, then retry."
        elif auth_status == "unknown" and terminal_auth:
            hint = "Use `kilo auth login` in a terminal if Kilo reports that authentication is required."
        label = f"Kilo {version or 'connected'} · ACP v1 · Auth: {auth_status}"
        self._set_status(label)
        self.status_label.setToolTip(hint or "Authentication is only reported when Kilo exposes its status.")

    @Slot(str)
    def _on_kilo_status(self, status: str) -> None:
        self._append_html(f"<pre>[Kilo] {_esc(status)}</pre>")

    @Slot(str)
    def _set_agent_phase(self, phase: str) -> None:
        labels = {
            "connecting": "Connecting to Kilo…",
            "initializing": "Initializing Kilo…",
            "preparing_session": "Preparing Kilo session…",
            "selecting_model": "Selecting model…",
            "selecting_mode": "Selecting mode…",
            "loading_model": "Loading model…",
            "preparing_context": "Preparing context…",
            "waiting_for_first_response": "Waiting for first response…",
            "generating": "Generating…",
            "executing_tool": "Executing tool…",
            "waiting_for_permission": "Waiting for permission…",
            "recovering_session": "Recovering session…",
            "cancelling": "Cancelling…",
            "completed": "Completed",
            "failed": "Failed",
            "timed_out": "Timed out",
            "cancelled": "Cancelled",
            "idle": "Idle",
        }
        self._kilo_task_phase = phase or "idle"
        label = labels.get(self._kilo_task_phase, self._kilo_task_phase)
        if self._kilo_task_phase not in {"idle"}:
            self._set_status(label)
        streaming = getattr(self, "_streaming_label", None)
        if streaming is not None and self._kilo_task_phase not in {
            "completed",
            "failed",
            "timed_out",
            "cancelled",
            "idle",
        }:
            streaming.setText(label)
            streaming.setVisible(True)

    @Slot()
    def _on_kilo_prompt_started(self) -> None:
        if self._kilo_task_belongs_to_other_workspace():
            return
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                self._acp_session_registry().mark_prompt_running(registration_id)
            except Exception:
                pass
        self._record_kilo_registry_event("PromptStarted")
        if getattr(self, "_proposal_lifecycle_state", "") == "generating":
            self._set_proposal_lifecycle("waiting_for_response")
        self._render_kilo_prompt()

    def _render_kilo_prompt(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        prompt_text = str(self._kilo_task_title or "").strip()
        if prompt_text:
            self._append_session_message("user", prompt_text)
            self._add_bubble("You", prompt_text, kind="user")
        self._append_html("<b>Kilo</b><br>")
        self._kilo_replay_agent_open = True
        self._kilo_prompt_rendered = True
        # Re-bottom the optimistic indicator below the prompt bubbles.
        self._show_streaming_indicator()

    def _render_kilo_prompt_without_agent(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        prompt_text = str(self._kilo_task_title or "").strip()
        if prompt_text:
            self._append_session_message("user", prompt_text)
            self._add_bubble("You", prompt_text, kind="user")
        self._append_html("<b>Kilo</b><br>")
        self._kilo_prompt_rendered = True

    @Slot(object)

    @Slot(object)

    def _compose_prompt_with_attachments(self, raw_text: str) -> str:
        from aura.core.prompt_layout import assemble_prompt

        self._refresh_stale_attachments()
        static: list[tuple[str, str]] = []
        dynamic: list[tuple[str, str]] = []
        root = self._project_memory_root()
        store = self._symbol_store_ready(root)
        if store is not None and root:
            try:
                repo_map = store.repo_map(root, raw_text, limit=20)
            except Exception:
                repo_map = ""
            if repo_map:
                static.append(("repo-map", repo_map))
        cache = self._embedding_store_ready(root)
        if cache is not None and root:
            try:
                snippets = cache.repo_map_snippet(root, raw_text, limit=12)
            except Exception:
                snippets = ""
            if snippets:
                static.append(("semantic-chunks", snippets))
        static.extend(
            (label, f"```\n{body}\n```")
            for label, body in sorted(self._attached_contexts, key=lambda kv: kv[0])
        )
        editor_context = self._editor_context_for_prompt()
        if editor_context:
            static.append(("editor-context", f"```\n{editor_context}\n```"))
        diagnostics = self._auto_diagnostics_context(raw_text)
        if diagnostics:
            static.append(("diagnostics", f"```\n{diagnostics}\n```"))
        git_context = self._git_context_for_prompt()
        if git_context:
            static.append(("git-context", f"```\n{git_context}\n```"))
        digest = self._session_digest_block()
        if digest:
            static.append(("session-digest", f"```\n{digest}\n```"))
        return assemble_prompt(static, dynamic, user_text=raw_text)

    def _send_kilo(
        self,
        text: str,
        *,
        full_prompt: str | None = None,
        deferred: object | None = None,
    ) -> None:
        payload = full_prompt if full_prompt is not None else text
        status = self._kilo_discovery_status
        if status is None:
            if self._kilo_pending_prompt:
                # Kilo discovery is still running with one prompt already
                # waiting on it. Queue this one instead of dropping it: the
                # existing queue runs it after the current turn finishes.
                self._kilo_queue.append(
                    {"text": text, "full_prompt": payload, "deferred": deferred}
                )
                self._update_queue_label()
                self.input.clear()
                self._set_status("Queued")
                return
            self._kilo_pending_prompt = (payload, text, deferred)
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._start_kilo_discovery()
            return
        self._start_kilo_task(payload, status, display_title=text, deferred=deferred)

    @Slot(str)
    def _on_kilo_line(self, line: str) -> None:
        self._append_html(
            f"<pre style='white-space:pre-wrap;color:{self._tokens['text']}'>{_esc(line)}</pre>"
        )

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

    @Slot()
    def _flush_stream_buffer(self, *, final: bool = False) -> None:
        now_ms = time.monotonic() * 1000.0
        thought_text = self._thought_batcher.take(now_ms=now_ms)
        if thought_text and self._active_thought is not None:
            self._active_thought.append_thought(thought_text)
        text = self._stream_batcher.take(now_ms=now_ms)
        if text and self._active_assistant is not None:
            self._active_assistant.append_text(text)
            cursor = self.transcript.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            cursor.insertText(text)
            self.transcript.setTextCursor(cursor)
        if text or thought_text:
            self._scroll_chat_to_bottom()
        if final:
            self._stream_timer.stop()
            if self._active_assistant is not None and getattr(self._active_assistant, "kind", "") == "assistant":
                self._active_assistant.set_text(self._active_assistant.raw_text, final=True)

    def _record_kilo_inspected_paths(self, event: ACPEvent) -> None:
        if not isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete)):
            return
        try:
            from aura.services.agent_coordinator import extract_event_paths
        except Exception:
            return
        raw_paths = extract_event_paths(event)
        if not raw_paths:
            return
        root = self.state.workspace.root
        root_path = Path(root).resolve() if root is not None else None
        for raw in raw_paths:
            try:
                candidate = Path(raw)
                if candidate.is_absolute() and root_path is not None:
                    rel = candidate.resolve().relative_to(root_path).as_posix()
                else:
                    rel = candidate.as_posix().lstrip("./")
            except Exception:
                continue
            if rel and rel not in self._kilo_files_inspected:
                self._kilo_files_inspected.append(rel)

    def _on_kilo_event(self, event: ACPEvent) -> None:
        if self._kilo_task_belongs_to_other_workspace():
            return
        if isinstance(event, UsageUpdate):
            self._kilo_context_usage = (int(event.used or 0), int(event.size or 0))
            self._update_strip()
            return
        self._record_kilo_inspected_paths(event)
        self._advance_coding_task_from_event(event)
        if isinstance(event, (AgentMessageDelta, AgentThoughtDelta)):
            if getattr(self, "_kilo_task_phase", "") not in {"generating", "executing_tool"}:
                self._set_agent_phase("generating")
        elif isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            self._set_agent_phase("executing_tool")
        if not isinstance(event, (AgentMessageDelta, AgentThoughtDelta)):
            self._flush_stream_buffer()
        if isinstance(event, AgentThoughtDelta):
            self._dismiss_empty_state()
            if self._active_thought is None:
                card = _ThoughtCard(parent=self.chat_body)
                self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
                self._active_thought = card
            flushed = self._thought_batcher.append(event.text, now_ms=time.monotonic() * 1000.0)
            if flushed:
                self._active_thought.append_thought(flushed)
                self._scroll_chat_to_bottom()
            if not self._stream_timer.isActive():
                self._stream_timer.start()
            return
        if isinstance(event, AgentMessageDelta):
            if event.replayed and self._kilo_replay_user_open:
                self._kilo_replay_user_open = False
            if event.replayed and not self._kilo_replay_agent_open:
                self._kilo_replay_agent_open = True
            # Hide before creating the bubble so it doesn't land below the
            # optimistic indicator.
            self._hide_streaming_indicator()
            if self._active_assistant is None or getattr(self._active_assistant, "kind", "") != "assistant":
                self._active_assistant = self._add_bubble("Kilo", "", kind="assistant")
            flushed = self._stream_batcher.append(event.text, now_ms=time.monotonic() * 1000.0)
            if flushed:
                self._active_assistant.append_text(flushed)
                cursor = self.transcript.textCursor()
                cursor.movePosition(cursor.MoveOperation.End)
                cursor.insertText(flushed)
                self.transcript.setTextCursor(cursor)
                self._scroll_chat_to_bottom()
            if not self._stream_timer.isActive():
                self._stream_timer.start()
            return
        if isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            tool_id = event.tool_call_id
            title = event.title or self._kilo_tool_titles.get(tool_id) or "Kilo tool"
            if isinstance(event, ToolFailure):
                self._kilo_tool_execution_result = f"failed: {title}"
            elif isinstance(event, ToolCallComplete):
                self._kilo_tool_execution_result = f"completed: {title}"
            elif isinstance(event, ToolCallStart):
                self._kilo_tool_execution_result = f"started: {title}"
                self._kilo_structured_tool_support = "verified (ACP tool event)"
            if tool_id:
                self._kilo_tool_titles[tool_id] = title
            if isinstance(event, ToolCallStart):
                status = "started"
                detail = event.raw_input
                # Track running tools for fan-out detection
                if not hasattr(self, "_kilo_running_tools"):
                    self._kilo_running_tools = {}
                self._kilo_running_tools[tool_id] = {"title": title, "start_time": time.monotonic()}
                # Check for fan-out: multiple concurrent tool calls
                if len(self._kilo_running_tools) >= 2:
                    self._ensure_fanout()
                    self._active_fanout.add_subagent(tool_id, title, "running")
            elif isinstance(event, ToolCallUpdate):
                status = event.status
                detail = event.raw_output if event.raw_output is not None else event.raw_input
            elif isinstance(event, ToolCallComplete):
                status = "completed"
                detail = event.raw_output
                # Remove from running tools
                if hasattr(self, "_kilo_running_tools"):
                    if tool_id in self._kilo_running_tools:
                        del self._kilo_running_tools[tool_id]
                if self._active_fanout:
                    self._active_fanout.add_subagent(tool_id, title, "completed")
            else:
                status = "failed"
                detail = event.message
                if hasattr(self, "_kilo_running_tools"):
                    if tool_id in self._kilo_running_tools:
                        del self._kilo_running_tools[tool_id]
                if self._active_fanout:
                    self._active_fanout.add_subagent(tool_id, title, "failed")

            # Render file edits/diffs directly in chat when payload includes them.
            self._ensure_trace()
            payload = detail if isinstance(detail, dict) else None
            if payload is None and isinstance(getattr(event, "raw_input", None), dict):
                payload = event.raw_input
            rendered = False
            if isinstance(payload, dict):
                path = str(payload.get("path") or payload.get("file") or payload.get("filePath") or "")
                old = payload.get("old_text")
                new = payload.get("new_text")
                if old is None and isinstance(payload.get("diff"), dict):
                    old = payload["diff"].get("before")
                    new = payload["diff"].get("after")
                if isinstance(old, str) and isinstance(new, str):
                    label = path or title
                    self._add_diff_card(f"{label} · {status}", old, new)
                    rendered = True
                elif isinstance(payload.get("content"), str) and path and status in {"started", "completed"}:
                    self._add_code_card(f"{path} · {status}", str(payload.get("content")))
                    rendered = True

            summary = (
                json.dumps(detail, ensure_ascii=False, default=str)[:500]
                if detail is not None
                else ""
            )
            if not rendered:
                # Optimistic: one card per tool, transitions running -> done/failed.
                if not hasattr(self, "_tool_cards"):
                    self._tool_cards = {}
                key = tool_id or title
                card = self._tool_cards.get(key)
                if card is None:
                    card = self._ensure_tool_card(
                        key,
                        title,
                        summary,
                        state=("failed" if status in {"failed", "error", "cancelled"} else "running"),
                    )
                    if tool_id:
                        self._tool_cards.setdefault(tool_id, card)
                else:
                    if status == "completed":
                        card.set_done(summary)
                    elif status in {"failed", "error", "cancelled"}:
                        card.set_failed(summary)
                    else:
                        card.set_running(summary)
                if status in {"completed", "failed", "error"} and summary:
                    # Surface the tool output in the transcript exactly once.
                    key = tool_id or title
                    if not hasattr(self, "_tool_terminal"):
                        self._tool_terminal = set()
                    if key not in self._tool_terminal:
                        self.transcript.moveCursor(self.transcript.textCursor().MoveOperation.End)
                        self.transcript.insertPlainText(f"{summary}\n")
                        self._tool_terminal.add(key)
                if status in {"completed", "failed", "error", "cancelled"}:
                    self._record_tool_card(
                        tool_id or title,
                        title,
                        summary,
                        ok=status == "completed",
                    )
            else:
                self.transcript.append(f"{title} · {status}\n{summary}")
            phase = "done" if status == "completed" else "fail" if status in {"failed", "error", "cancelled"} else "run"
            self.activity.emit(phase, title, summary[:160])
            self._set_status(f"Kilo: {title}")
            return
        if isinstance(event, PlanUpdate):
            self.plan_card.set_steps(event.steps)
            self.update_plan_sidebar(event.steps)
            plan = "; ".join(
                str(item.get("content", ""))
                for item in event.steps
                if item.get("content")
            )
            if plan:
                self.activity.emit("run", "Kilo plan", plan[:200])
                self.transcript.append(f"[plan] {plan[:800]}")
            return
        if isinstance(event, SessionUpdate):
            if event.replayed and event.update_kind == "user_message_chunk":
                content = event.data.get("content")
                text = self._content_text(content)
                if text:
                    if self._kilo_replay_agent_open:
                        self._append_html("<br><hr>")
                        self._kilo_replay_agent_open = False
                    if not self._kilo_replay_user_open:
                        self._append_html("<b>You</b><br>")
                        self._kilo_replay_user_open = True
                    cursor = self.transcript.textCursor()
                    cursor.movePosition(cursor.MoveOperation.End)
                    cursor.insertText(text)
                    self.transcript.setTextCursor(cursor)
                    self.transcript.ensureCursorVisible()
            return
        if isinstance(event, SessionStatus):
            self._set_status(f"Kilo session: {event.status}")
            return
        if isinstance(event, RuntimeErrorEvent):
            self._append_html(
                f"<pre>[Kilo ACP error] {_esc(event.error.message)}</pre>"
            )
            return
        if isinstance(event, TaskCancelled):
            self._set_status("Kilo cancellation received")

    @Slot(str, str, object)
    def _on_kilo_session_ready(
        self, session_id: str, runtime_version: str, session_data: dict
    ) -> None:
        if self._kilo_task_belongs_to_other_workspace():
            return
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                registry = self._acp_session_registry()
                registry.attach_acp_session(registration_id, session_id)
                registry.mark_ready(registration_id, runtime_confirmed=True)
            except Exception:
                pass
        self._kilo_session_id = session_id
        self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if task_id:
            try:
                self._coding_task_service().link_session(
                    task_id,
                    session_id,
                    workspace_root=self._kilo_task_cwd or None,
                )
            except Exception:
                pass

        # Populate dynamic ACP mode & model options advertised by Kilo.
        modes, current_mode, acp_models, _current_model = KiloACPClient.extract_session_options(
            session_data if isinstance(session_data, dict) else {}
        )
        self.kilo_mode_combo.blockSignals(True)
        self.kilo_mode_combo.clear()
        for mode_id, mode_label in modes:
            self.kilo_mode_combo.addItem(mode_label, mode_id)
        if current_mode:
            midx = self.kilo_mode_combo.findData(current_mode)
            if midx >= 0:
                self.kilo_mode_combo.setCurrentIndex(midx)
        self.kilo_mode_combo.blockSignals(False)
        self.kilo_mode_combo.setVisible(self.kilo_mode_combo.count() > 0)

        if acp_models and not self._is_local_only():
            present = {self.kilo_model.itemData(i) for i in range(self.kilo_model.count())}
            for model_id, model_label in acp_models:
                if model_id not in present:
                    present.add(model_id)
                    self.kilo_model.addItem(model_label, model_id)

        storage = self.state.storage
        if storage is None or not self._kilo_project_id:
            self._sync_kilo_session_actions()
            return
        try:
            existing = storage.get_kilo_session(session_id)
            selected_mode = current_mode
            selected_model = ""
            options = session_data.get("configOptions", [])
            if isinstance(options, list):
                for option in options:
                    if not isinstance(option, dict):
                        continue
                    if option.get("id") == "mode" and not selected_mode:
                        selected_mode = str(option.get("currentValue", ""))
                    elif option.get("id") == "model":
                        selected_model = str(option.get("currentValue", ""))
            storage.save_kilo_session(
                KiloSessionRecord(
                    session_id=session_id,
                    project_id=self._kilo_project_id,
                    project_root=self._kilo_task_cwd,
                    protocol_version=1,
                    runtime_version=runtime_version,
                    title=(
                        existing.title
                        if existing is not None and existing.title
                        else self._kilo_task_title[:100]
                    ),
                    created_at=existing.created_at if existing is not None else 0.0,
                    selected_mode=selected_mode or (
                        existing.selected_mode if existing is not None else ""
                    ),
                    selected_model=self._kilo_model_id() or selected_model,
                    status="active",
                )
            )
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    def _on_kilo_permission(self, request: PermissionRequest) -> None:
        """Render Kilo ACP permission options inline without blocking the UI thread."""
        if self._kilo_task_belongs_to_other_workspace():
            worker = getattr(self, "_kilo_worker", None)
            if worker is not None:
                try:
                    worker.resolve_permission(request.request_id, None)
                except Exception:
                    pass
            return
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                self._acp_session_registry().mark_waiting_for_permission(registration_id)
            except Exception:
                pass
        self._record_kilo_registry_event("PermissionRequested")
        self._set_agent_phase("waiting_for_permission")
        self.activity.emit("wait", "Kilo requests permission", request.title)
        self._pending_kilo_permission = request
        call = request.tool_call
        detail = call.get("rawInput", call.get("content", ""))
        detail_text = json.dumps(detail, indent=2, ensure_ascii=False, default=str) if detail else ""

        self.approval_heading.setText(f"Kilo permission · {request.title}")
        self.approval_detail.setText(
            "Kilo is asking to perform an operation (handled under Kilo's process permissions)."
            + (f"\n{detail_text[:800]}" if detail_text else "")
        )

        # Show diff when Kilo provides old/new text in rawInput.
        if (
            isinstance(detail, dict)
            and isinstance(detail.get("old_text"), str)
            and isinstance(detail.get("new_text"), str)
        ):
            self.approval_diff.set_diff(detail["old_text"], detail["new_text"])
            self.approval_diff.setVisible(True)
        else:
            self.approval_diff.setVisible(False)

        while self._kilo_approval_layout.count() > 1:
            item = self._kilo_approval_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        if request.options:
            for option in request.options:
                btn = QPushButton(option.name or option.kind or "Choose")
                btn.setObjectName("kali-btn-secondary-3d")
                if option.kind in {"allow_once", "allow_always"}:
                    btn.setProperty("primary", True)
                    btn.setObjectName("kali-btn-primary-3d")
                else:
                    btn.setProperty("danger", True)
                    btn.setObjectName("kali-btn-danger-3d")
                btn.clicked.connect(
                    lambda _=False, opt=option: self._resolve_kilo_permission_inline(opt)
                )
                self._kilo_approval_layout.insertWidget(self._kilo_approval_layout.count() - 1, btn)
        else:
            cancel_btn = QPushButton("Dismiss")
            cancel_btn.setProperty("danger", True)
            cancel_btn.setObjectName("kali-btn-danger-3d")
            cancel_btn.clicked.connect(lambda: self._resolve_kilo_permission_inline(None))
            self._kilo_approval_layout.insertWidget(0, cancel_btn)

        self._kilo_approval_bar.setVisible(True)
        self.approval_card.setVisible(True)
        self._set_status(f"Kilo awaiting permission: {request.title}")

    @Slot(object, str)
    def _on_kilo_permission_decided(
        self, request: PermissionRequest, option_id: str
    ) -> None:
        selected = next(
            (option for option in request.options if option.option_id == option_id),
            None,
        )
        self._kilo_last_permission = (
            f"{option_id} ({selected.kind})" if selected is not None else (option_id or "cancelled")
        )
        self._audit_kilo_permission(request, selected)

    def _autonomous_enabled(self) -> bool:
        chk = getattr(self, "kilo_autonomous", None)
        return bool(chk is not None and chk.isChecked())

    def _persist_composer_toggle(self, key: str, value: bool) -> None:
        """Best-effort: remember composer toggles across launches."""
        try:
            setattr(self.state.config_service.config.ai, key, bool(value))
            self.state.config_service.save()
        except Exception:
            pass

    def _persist_ai_setting(self, key: str, value) -> None:
        """Best-effort: remember a runtime parameter so the next Kilo task writes it."""
        try:
            setattr(self.state.config_service.config.ai, key, value)
            self.state.config_service.save()
        except Exception:
            pass

    @Slot(int, str, str)
    def _on_kilo_done(self, code: int, session_id: str, stop_reason: str) -> None:
        if self._kilo_task_belongs_to_other_workspace():
            self._discard_retired_kilo_turn(session_id)
            return
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        if self._kilo_files_inspected:
            refs = ", ".join(self._kilo_files_inspected[:20])
            if len(self._kilo_files_inspected) > 20:
                refs += f" (+{len(self._kilo_files_inspected) - 20} more)"
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>"
                f"Files inspected: {_esc(refs)}</i><br>"
            )
            try:
                from aura.ui.widgets.chat_cards import _FilesInspectedCard

                bubble = self._add_bubble("Activity", "", kind="tool")
                card = _FilesInspectedCard(
                    list(self._kilo_files_inspected), parent=self.chat_body
                )
                card.open_requested.connect(self.file_open_requested.emit)
                bubble.add_widget(card)
            except Exception:
                pass
        known_session_id = self._kilo_session_id
        if session_id and (not known_session_id or session_id == known_session_id):
            self._kilo_session_id = session_id
            self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        stopped = self._cancel_requested or stop_reason == "cancelled"
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                self._acp_session_registry().mark_prompt_completed(
                    registration_id, cancelled=stopped
                )
            except Exception:
                pass
        self._record_kilo_registry_event(
            "PromptCompleted", type("Event", (), {"session_id": session_id})()
        )
        self._set_agent_phase("cancelled" if stopped else "completed" if code == 0 else "failed")
        state = "cancelled" if stopped else "completed" if code == 0 else "failed"
        self._kilo_final_outcome = state
        failure_reason = (
            "Kilo ACP turn cancelled"
            if stopped
            else ""
            if state == "completed"
            else f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'})."
        )
        response_text = ""
        if state == "completed":
            active = self._active_assistant
            response_text = (
                str(getattr(active, "raw_text", "") or "")
                if active is not None and getattr(active, "kind", "") == "assistant"
                else ""
            )
            self._record_turn_digest(response_text)
            issues = inspect_assistant_response(response_text)
            blocking = [issue for issue in issues if issue.kind != ISSUE_TRUNCATED_TOOL_CALL]
            if issues:
                self._report_response_issues(issues)
            if blocking:
                state = "failed"
                failure_reason = blocking[0].message
                code = code or 1
            if state == "completed" and response_text:
                if (
                    known_session_id
                    and session_id
                    and session_id != known_session_id
                ):
                    self._report_proposal_failure(
                        "Response rejected",
                        "Proposal response belongs to a different ACP session; "
                        "no proposal was created.",
                        retry=False,
                    )
                else:
                    provenance = ProposalResponseProvenance(
                        session_id=session_id or self._kilo_session_id,
                        task_id=self._kilo_task_id,
                        workspace_root=self._kilo_task_cwd
                        or str(self.state.workspace.root or ""),
                        conversation_id=self._ide_session_id or self._kilo_project_id,
                        response_sha256=response_digest(response_text),
                    )
                    if "kali_implementation_plan" in response_text:
                        self._handle_kilo_plan(
                            response_text,
                            session_id,
                            provenance=provenance,
                        )
                    else:
                        self._handle_kilo_change_proposal(
                            response_text,
                            session_id,
                            provenance=provenance,
                        )
            elif stopped:
                self._set_proposal_lifecycle("cancelled")
            elif state == "failed":
                self._set_proposal_lifecycle("failed")
            else:
                self._set_proposal_lifecycle("idle")
        else:
            self._set_proposal_lifecycle("cancelled" if stopped else "failed")
        if stopped:
            self._cancel_coding_task("cancelled by user")
        elif code != 0 or state == "failed":
            self._fail_coding_task(failure_reason or "Kilo turn failed")
        if state == "completed" and response_text:
            self._append_session_message("assistant", response_text)
        if state == "completed" and "kali_change_proposal" not in response_text:
            self._consume_proposal_drafts(session_id)
        self._finalize_kilo_changes(state, failure_reason)
        # Create a checkpoint for this turn's changes (for rollback)
        self._create_turn_checkpoint(state)
        self._set_saved_kilo_session_status(session_id, state)
        if stopped:
            self._set_status("Stopped")
            self._finish_task("Stopped", "Kilo ACP turn cancelled")
        elif code == 0:
            self._set_status("Ready")
            self._finish_task("Completed", f"Kilo stop reason: {stop_reason}")
        else:
            self._set_status("Kilo failed")
            self._finish_task(
                "Failed",
                f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'}).",
            )
        self._sync_kilo_session_actions()
        self._maybe_auto_verify(code, stopped)
        self._maybe_title_session(
            session_id,
            shown_title=self._kilo_task_title or getattr(self, "_last_prompt", ""),
        )
        self.run_finished.emit()

    def _apply_session_title(self, session_id: str, title: str) -> None:
        if not title:
            return
        try:
            self.state.storage.rename_session(session_id, title)
        except Exception:
            return
        self._refresh_kilo_session_choices()
        if getattr(self, "header_title", None) is not None and self._kilo_session_id == session_id:
            self.header_title.setText(title)

    @Slot(str)
    def _on_kilo_failed(self, err: str) -> None:
        if self._kilo_task_belongs_to_other_workspace():
            self._discard_retired_kilo_turn(
                str(getattr(self, "_kilo_session_id", "") or "")
            )
            return
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                registry = self._acp_session_registry()
                self._record_kilo_registry_event("PromptFailed")
                client = getattr(self, "_kilo_acp_client", None)
                if client is None or not getattr(client, "connected", False):
                    registry.mark_process_exit(registration_id, reason=err[:200])
                else:
                    registry.invalidate(registration_id, err[:200])
            except Exception:
                pass
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        self._set_saved_kilo_session_status(self._kilo_session_id, "failed")
        self._finalize_kilo_changes("failed", err[:200])
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self._fail_coding_task(err[:500])
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        self._kilo_last_error = err
        self._kilo_final_outcome = "failed"
        timeout_match = re.search(r"timed out \(([a-z_]+)\)", err)
        self._kilo_timeout_stage = timeout_match.group(1) if timeout_match else ""
        self._proposal_retry_available = False
        self._proposal_retry_prompt = ""
        self._set_proposal_lifecycle(
            "timeout" if self._kilo_timeout_stage else "failed"
        )
        self._set_agent_phase("timed_out" if self._kilo_timeout_stage else "failed")
        self._set_status("Kilo timeout" if self._kilo_timeout_stage else "Kilo error")
        self._append_html(f"<pre>[error] {_esc(err)}</pre>")
        self._finish_task("Failed", err[:200])
        self._sync_kilo_session_actions()
        self.run_finished.emit()

    def _report_response_issues(self, issues: list[ResponseIssue]) -> None:
        for issue in issues:
            self._append_html(
                f"<pre>[agent response] {_esc(issue.message)}</pre>"
            )
            if issue.kind in {"malformed_tool_call", "invalid_tool_arguments", "truncated_tool_call"}:
                self._kilo_assistant_json_warnings += 1
                self._kilo_structured_tool_support = "failed (assistant JSON, not executed)"
        self.activity.emit("warn", "Agent response issue", issues[0].message[:160])

    def _mcp_diagnostics(self) -> dict:
        root = self.state.workspace.root
        manager = self._workspace_mcp_manager(root)
        if manager is None:
            return {
                "settings_configured": False,
                "server_connected": False,
                "custom_tools_exposed": [],
                "tool_permission_configured": False,
                "live_acp_tool_events_verified": False,
            }
        try:
            configs = manager.servers()
            status = manager.status()
        except Exception:
            configs, status = [], {}
        exposed = self._kilo_mcp_read_only_tools(root)
        connected = any(value == "connected" for value in status.values())
        permission_configured = False
        if root is not None and exposed:
            try:
                from aura.integrations.kilo_config import (
                    KiloConfigManager,
                    default_project_config_path,
                )

                agent_cfg = KiloConfigManager(
                    default_project_config_path(root)
                ).inspect_local_agent()
                permission_configured = all(
                    agent_cfg["tools"].get(name) is True
                    and agent_cfg["permission"].get(name) == "allow"
                    for name in exposed
                )
            except Exception:
                permission_configured = False
        live_verified = str(getattr(self, "_kilo_structured_tool_support", "")).startswith(
            "verified"
        )
        return {
            "settings_configured": bool(configs),
            "server_connected": connected,
            "custom_tools_exposed": exposed,
            "tool_permission_configured": permission_configured,
            "live_acp_tool_events_verified": live_verified,
        }

    def agent_diagnostics(self):
        active = self._active_assistant
        response_text = (
            str(getattr(active, "raw_text", "") or "")
            if active is not None and getattr(active, "kind", "") == "assistant"
            else ""
        )
        running = self._kilo_worker is not None
        return build_agent_diagnostics(
            client=getattr(self, "_kilo_acp_client", None),
            coordinator=getattr(self.state, "agent_coordinator", None),
            session_id=self._kilo_session_id,
            task_title=self._kilo_task_title if running else "",
            selected_model=self._kilo_model_id(),
            task_phase=(
                getattr(self, "_kilo_task_phase", "idle")
                if running
                else ("idle" if not getattr(self, "_kilo_task_phase", "") else self._kilo_task_phase)
            ),
            prompt_budget=getattr(self, "_kilo_prompt_budget", {}),
            resource_plan=getattr(self, "_kilo_resource_plan", {}),
            mcp=self._mcp_diagnostics(),
            tool_schema_count=getattr(self, "_kilo_tool_schema_count", 0),
            tool_schema_tokens_estimated=getattr(self, "_kilo_tool_schema_tokens", 0),
            structured_tool_call_support=getattr(self, "_kilo_structured_tool_support", ""),
            assistant_json_warning_count=getattr(self, "_kilo_assistant_json_warnings", 0),
            tool_execution_result=getattr(self, "_kilo_tool_execution_result", ""),
            permission_decision=getattr(self, "_kilo_last_permission", ""),
            final_task_outcome=getattr(self, "_kilo_final_outcome", ""),
            task_started_at=self._task_started if running else None,
            last_response_text=response_text,
            pending_permissions=1 if getattr(self, "_pending_kilo_permission", None) is not None else 0,
            timeout_stage=getattr(self, "_kilo_timeout_stage", ""),
            last_error=getattr(self, "_kilo_last_error", ""),
            cancelling=bool(getattr(self, "_cancel_requested", False)),
        )

    def copy_agent_diagnostics(self) -> str:
        report = self.agent_diagnostics().report()
        QApplication.clipboard().setText(report)
        self._set_status("Agent diagnostics copied")
        return report

    @Slot()

    def _update_queue_label(self) -> None:
        count = len(self._kilo_queue)
        if count > 0:
            self.task_queue_label.setText(f"{count} queued")
            self.task_queue_label.setVisible(True)
        else:
            self.task_queue_label.setVisible(False)

    def _set_saved_kilo_session_status(self, session_id: str, status: str) -> None:
        storage = self.state.storage
        if storage is None or not session_id:
            return
        try:
            storage.update_kilo_session_status(session_id, status)
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt API)
        self._kilo_shutting_down = True
        self._shutdown_git_refresh()
        self._shutdown_kilo_client()
        self.shutdown_coding_workflow()
        for worker in (self._symbol_index_worker, self._embedding_worker):
            cancel = getattr(worker, "cancel", None)
            if callable(cancel):
                try:
                    cancel()
                except Exception:
                    pass
        super().closeEvent(event)

    def _set_mode_label(self, label: str) -> None:
        """Set the active agent mode, pushing it to Kilo when the mode is known."""
        self._mode_label = label
        combo = getattr(self, "kilo_mode_combo", None)
        wanted = label.strip().lower()
        if wanted == "review":
            wanted = "ask"
        if combo is not None and combo.count() > 0:
            for i in range(combo.count()):
                if str(combo.itemText(i) or "").strip().lower() == wanted:
                    combo.setCurrentIndex(i)
                    break
        self._update_placeholder()

    def _handle_slash_command(self, raw_text: str) -> bool:
        parts = raw_text.strip().split(None, 1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""
        if cmd == "/kilo":
            self.input.clear()
            self._set_status("Kilo CLI is the active agent")
            return True
        if cmd in {"/code", "/plan", "/ask", "/debug"}:
            label = cmd[1:].capitalize()
            self._set_mode_label(label)
            if arg:
                self.input.setPlainText(arg)
                return False
            self.input.clear()
            self._set_status(f"Mode: {label}")
            return True
        if cmd == "/review":
            self._set_mode_label("Review")
            self.context_requested.emit("git_diff")
            self.input.setPlainText(arg or "Review the current uncommitted Git diff by severity.")
            return False
        if cmd == "/diff":
            self.input.clear()
            self.context_requested.emit("git_diff")
            return True
        if cmd == "/context":
            self.input.clear()
            self.context_requested.emit("workspace")
            return True
        if cmd in {"/new", "/clear"}:
            self.input.clear()
            self.clear_chat()
            return True
        if cmd == "/fork":
            self.input.clear()
            self.fork_local_session()
            return True
        if cmd == "/memory":
            self.input.clear()
            self._show_project_memory()
            return True
        if cmd == "/diagnostics":
            self.input.clear()
            report = self.copy_agent_diagnostics()
            self._append_html(
                f"<pre style='white-space:pre-wrap'>{_esc(report)}</pre>"
            )
            return True
        if cmd == "/forget":
            self.input.clear()
            self._forget_project_memory(arg)
            return True
        if cmd == "/mcp":
            self.input.clear()
            self._show_mcp_status(arg)
            return True
        if cmd == "/help":
            self.input.clear()
            self._add_bubble(
                "System",
                "Slash commands: /kilo, /code, /plan, /ask, /debug, /review, /diff, "
                "/context, /memory, /forget, /mcp, /new, /fork, /clear. "
                "Type / in the composer for autocomplete.",
                kind="tool",
            )
            return True
        return False

    def _show_mcp_status(self, arg: str) -> None:
        manager = self._workspace_mcp_manager()
        if manager is None:
            self._add_bubble("System", "No MCP manager configured.", kind="tool")
            return
        if arg.strip() == "reload":
            statuses = manager.connect_all()
            self._add_bubble("System", "MCP reconnect:\n" + "\n".join(statuses), kind="tool")
            return
        cfgs = manager.servers()
        if not cfgs:
            self._add_bubble(
                "System",
                f"No MCP servers configured. Edit {manager.config_path} and run /mcp reload.",
                kind="tool",
            )
            return
        status = manager.status()
        lines = ["MCP servers:"]
        for cfg in cfgs:
            flags = []
            if not cfg.enabled:
                flags.append("disabled")
            if cfg.trusted:
                flags.append("trusted")
            suffix = f" ({', '.join(flags)})" if flags else ""
            lines.append(f"- {cfg.name}: {status.get(cfg.name, 'disconnected')}{suffix}")
        tools = manager.tools()
        lines.append(f"Tools available: {len(tools)}")
        for tool in tools[:15]:
            lines.append(f"  - {tool.qualified_name}")
        if len(tools) > 15:
            lines.append(f"  ... and {len(tools) - 15} more")
        self._add_bubble("System", "\n".join(lines), kind="tool")

    def _show_project_memory(self) -> None:
        storage = self.state.storage
        root = self._project_memory_root()
        if storage is None or not root:
            self._add_bubble(
                "System", "Project memory needs a workspace and local storage.", kind="tool"
            )
            return
        rows = storage.project_memory(root)
        if not rows:
            self._add_bubble(
                "System", "No project facts stored yet. Run a scan or teach me a convention.", kind="tool"
            )
            return
        lines = []
        for rec in rows[:20]:
            tag = "learned" if rec.source == "learned" else rec.kind
            lines.append(f"[{tag}] {rec.content}")
        if len(rows) > 20:
            lines.append(f"... and {len(rows) - 20} more")
        self._add_bubble("System", "\n".join(lines), kind="tool")

    def send_message(self) -> None:
        raw_text = self.input.toPlainText().strip()
        if not raw_text:
            return
        self._chat_follow_tail = True
        # A user-initiated send starts a fresh auto-verify budget.
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._verify_turns_without_change = 0
        if raw_text.startswith("/"):
            if self._handle_slash_command(raw_text):
                return
            raw_text = self.input.toPlainText().strip()
            if not raw_text:
                return
        self.followup_bar.setVisible(False)
        full_prompt = self._compose_prompt_with_attachments(raw_text)
        if self._autonomous_enabled():
            full_prompt = _AUTONOMOUS_PREAMBLE + full_prompt
        self._attached_contexts.clear()
        self._attachment_sources.clear()
        self._attachment_digests.clear()
        self._rebuild_context_bar()
        if (
            self._kilo_worker is not None
            or self._kilo_connect_worker is not None
            or self._kilo_pending_prompt
        ):
            # Queue the message; it will run after the current task finishes.
            self._kilo_queue.append(
                {"text": raw_text, "full_prompt": full_prompt, "deferred": None}
            )
            self._update_queue_label()
            self.input.clear()
            self._set_status("Queued")
            return
        self._route_prompt(raw_text, full_prompt)

    def _route_prompt(
        self,
        raw_text: str,
        full_prompt: str,
        deferred: object | None = None,
        tools_enabled: bool | None = None,
    ) -> None:
        self._send_kilo(raw_text, full_prompt=full_prompt, deferred=deferred)

    @property
    def session(self) -> SimpleNamespace:
        """Shell-facing view of the active chat session.

        The in-house agent session was removed with the runtime; expose the
        active Kilo session id and the current permission mode label under
        the shape the context sidebar still expects (``.id``, ``.mode.label``).
        """
        combo = getattr(self, "permission_combo", None)
        mode = combo.currentData() if combo is not None else ""
        label = str(MODE_LABELS.get(mode, mode or ""))
        return SimpleNamespace(
            id=str(
                getattr(self, "_ide_session_id", "")
                or getattr(self, "_kilo_session_id", "")
                or ""
            ),
            mode=SimpleNamespace(label=label),
        )

    def is_running(self) -> bool:
        return self._kilo_worker is not None

    def cancel(self) -> None:
        self._cancel_requested = True
        self._set_agent_phase("cancelling")
        self._request_active_check_cancel()
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if task_id:
            try:
                service = self._coding_task_service()
                task = service.get(task_id)
                if task is not None:
                    task = service.cancel(task.task_id, "cancelled by user")
                    self._update_coding_task_label(task.state.value)
            except Exception:
                pass
        if self._kilo_worker is not None:
            self._kilo_worker.cancel()
        self._set_status("Cancelling...")
        self.activity.emit("wait", "Cancel requested", "Waiting for Kilo to stop")

    def _append_session_message(self, role: str, content: str, *, meta: dict | None = None) -> None:
        """Persist one conversation turn to the active agent SessionRecord."""
        text = str(content or "").strip()
        if not text:
            return
        storage = getattr(self.state, "storage", None)
        root = getattr(getattr(self.state, "workspace", None), "root", None)
        if storage is None or root is None:
            return
        session_id = self._ensure_ide_session(root, title=text if role == "user" else "")
        if not session_id:
            return
        try:
            record = storage.load_session(session_id)
        except Exception:
            return
        if record is None:
            return
        messages = list(record.messages or [])
        entry = {"role": role, "content": text}
        if meta:
            entry.update(meta)
        messages.append(entry)
        record.messages = messages
        record.mode = "kilo"
        if role == "user" and (not record.title or record.title == "Kilo chat"):
            record.title = " ".join(text.split())[:80]
        try:
            storage.save_session(record)
        except Exception:
            pass
        self.session_updated.emit(session_id)

    def load_session(self, session_id: str) -> bool:
        """Restore a saved agent session back into the chat feed."""
        if not session_id or self._kilo_worker is not None:
            return False
        storage = getattr(self.state, "storage", None)
        if storage is None:
            return False
        try:
            record = storage.load_session(session_id)
        except Exception:
            return False
        if record is None:
            return False
        messages = [m for m in (record.messages or []) if isinstance(m, dict)]
        if not messages:
            return False
        renderable = any(
            str(message.get("role", "")).lower() in {"user", "human", "assistant", "ai", "tool"}
            and bool(self._content_text(message.get("content")).strip())
            for message in messages
        )
        if not renderable:
            return False
        self.clear_chat()
        self._ide_session_id = session_id
        self._ide_session_root = str(record.workspace_root or "")
        self._kilo_task_title = str(record.title or "Saved chat")
        self._kilo_prompt_rendered = True
        self._dismiss_empty_state()
        rendered = 0
        for message in messages:
            role = str(message.get("role", "")).lower()
            content = self._content_text(message.get("content"))
            if not content.strip():
                continue
            if role in {"user", "human"}:
                self._add_bubble("You", content, kind="user")
            elif role in {"assistant", "ai"}:
                self._add_bubble("Kilo", content, kind="assistant")
            elif role == "tool":
                title = str(message.get("title") or "").strip()
                detail = str(message.get("detail") or "").strip()
                if title:
                    self._add_tool_row(
                        title,
                        detail,
                        ok=bool(message.get("ok", True)),
                        persist=False,
                    )
                else:
                    self._add_bubble("Tool", content, kind="tool")
            else:
                continue
            rendered += 1
        if rendered == 0:
            return False
        self._update_strip()
        self._set_status("Session loaded")
        self.session_updated.emit(session_id)
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return True

    def _set_status(self, text: str) -> None:
        tip = self._active_model_tooltip()
        shown = text
        if text.lower() == "ready" and tip:
            shown = f"Ready · {tip}"
        self._status_text = text
        self.status_label.setText(shown)
        self.status_label.setToolTip(tip)
        self.status_changed.emit(text)
        self._update_strip()

    def _stop_all_bg_agents(self) -> None:
        """Cancel every running background agent (worker + verify step)."""
        running = [
            rid
            for rid, entry in self._bg_agents.items()
            if self._bg_agent_running(entry)
        ]
        if not running:
            self._set_status("No background agents running")
            return
        for rid in running:
            self._cancel_bg_agent(rid)
        self._set_status(f"Stopping {len(running)} background agent(s)")

    def _cancel_bg_agent(self, run_id: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        worker = entry.get("worker")
        if worker is not None:
            worker.cancel()
        verify_worker = entry.get("verify_worker")
        if verify_worker is not None:
            verify_worker.cancel()
        entry["card"].set_status("cancelling…")

    # -- sidebar views (VS Code activity-bar style) ------------------------

    def _set_fullscreen(self, on: bool) -> None:
        """Focus mode: the conversation takes the whole window.

        Hides the sessions/plan rail inside the panel and asks the shell to hide
        the navigation rail and status bar via ``fullscreen_toggled``.
        """
        self._fullscreen = bool(on)
        stack = getattr(self, "sidebar_stack", None)
        if stack is not None:
            if on:
                self._pre_fullscreen_sidebar_visible = stack.isVisible()
                stack.setVisible(False)
                if self._pre_fullscreen_sidebar_visible:
                    self.sidebar_visibility_changed.emit(False)
            else:
                stack.setVisible(
                    getattr(self, "_pre_fullscreen_sidebar_visible", True)
                    and self.sidebar_toggle.isChecked()
                )
                if stack.isVisible():
                    self.sidebar_visibility_changed.emit(True)
        self.fullscreen_toggled.emit(self._fullscreen)

    def rename_current_session(self) -> None:
        """Rename the saved chat behind the header title (double-click)."""
        session_id = str(getattr(self, "_ide_session_id", "") or "")
        storage = getattr(self.state, "storage", None)
        if not session_id or storage is None:
            self._set_status("Send a message first to name this chat")
            return
        try:
            record = storage.load_session(session_id)
        except Exception:
            record = None
        if record is None:
            self._set_status("This chat is not saved yet")
            return
        name, ok = QInputDialog.getText(
            self, "Rename Chat", "Chat title:", text=record.title or ""
        )
        if not ok or not name.strip():
            return
        try:
            storage.rename_session(session_id, name.strip())
        except Exception:
            self._set_status("Could not rename chat")
            return
        self._kilo_task_title = name.strip()
        self._update_strip()
        self.session_updated.emit(session_id)
        self._set_status("Renamed chat")

    def _update_strip(self) -> None:
        """Compose the chat header: title left, route · model · status right."""
        title = getattr(self, "header_title", None)
        if title is not None:
            task_title = str(getattr(self, "_kilo_task_title", "") or "").strip()
            title.setText((task_title or "New chat")[:60])
        dot = getattr(self, "header_status_dot", None)
        if dot is not None:
            busy = bool(self.is_running())
            state = "busy" if busy else "idle"
            if dot.property("state") != state:
                dot.setProperty("state", state)
                style = dot.style()
                if style is not None:
                    style.unpolish(dot)
                    style.polish(dot)
                dot.update()
            dot.setToolTip("Agent working…" if busy else "Agent idle")
        label = getattr(self, "strip_label", None)
        if label is None:
            return
        parts = ["Kilo CLI"]
        model = self.kilo_model.currentText().strip()
        if model:
            parts.append(model)
        bg = sum(
            1
            for s in getattr(self, "_bg_agents", {}).values()
            if self._bg_agent_running(s)
        )
        if bg:
            parts.append(f"{bg} agent{'s' if bg > 1 else ''} running")
        status = self._kilo_discovery_status
        if status is not None and not status.available:
            parts.append("Kilo CLI missing")
        usage = getattr(self, "_kilo_context_usage", None)
        if usage and usage[1] > 0:
            used, size = usage
            parts.append(f"ctx {used / 1000:.1f}k/{size / 1000:.0f}k")
        text = str(getattr(self, "_status_text", "") or "")
        low = text.lower()
        if text and low != "ready" and not low.startswith("kilo ") and not low.startswith("checking kilo"):
            parts.append(text)
        label.setText("  ·  ".join(parts))

    def _update_elapsed(self) -> None:
        if self._task_started is None:
            return
        self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")

    # -- per-turn execution trace (D5/G8) --------------------------------

    def _on_fanout_subagent_selected(self, subagent_id: str) -> None:
        """Handle subagent selection from fan-out card."""
        self._set_status(f"Subagent selected: {subagent_id}")
        # Could expand subagent details in a modal or side panel

        # Could open a diff view modal

        # Trigger checkpoint restore
        # This would need integration with the checkpoint manager

    # -- streaming indicator (D5/G9) --------------------------------------
    def _streaming_status_text(self) -> str:
        labels = {
            "connecting": "Connecting to Kilo",
            "initializing": "Initializing Kilo",
            "preparing_session": "Preparing Kilo session",
            "selecting_model": "Selecting model",
            "selecting_mode": "Selecting mode",
            "loading_model": "Loading model",
            "preparing_context": "Preparing context",
            "waiting_for_first_response": "Waiting for first response",
            "generating": "Generating",
            "executing_tool": "Executing tool",
            "waiting_for_permission": "Waiting for permission",
            "recovering_session": "Recovering session",
            "cancelling": "Cancelling",
        }
        phase = str(getattr(self, "_kilo_task_phase", "") or "")
        if phase in {"", "idle"}:
            if self._task_started is None:
                return "Kilo is working…"
            base = "Kilo is working"
        else:
            base = labels.get(phase, "Kilo is working")
        dots = "." * ((int(getattr(self, "_streaming_dots", 0)) % 3) + 1)
        if self._task_started is None:
            return base + dots
        elapsed = max(0, int(time.monotonic() - self._task_started))
        duration = f"{elapsed // 60}m {elapsed % 60:02d}s" if elapsed >= 60 else f"{elapsed}s"
        return f"{base}{dots}  {duration}"

    def _show_streaming_indicator(self) -> None:
        self._hide_streaming_indicator()
        self._streaming_dots = 0
        label = QLabel(self._streaming_status_text())
        label.setObjectName("kali-streaming-label")
        idx = -1
        if self._active_assistant is not None:
            idx = self.chat_layout.indexOf(self._active_assistant)
        pos = idx + 1 if idx >= 0 else max(0, self.chat_layout.count() - 1)
        self.chat_layout.insertWidget(pos, label)
        self._streaming_label = label

        def _pulse() -> None:
            current = getattr(self, "_streaming_label", None)
            if current is None:
                return
            self._streaming_dots = (self._streaming_dots + 1) % 3
            current.setText(self._streaming_status_text())

        timer = QTimer(self)
        timer.setInterval(420)
        timer.timeout.connect(_pulse)
        timer.start()
        self._streaming_pulse_timer = timer
        single_shot(self, 0, self._scroll_chat_to_bottom)

    def _update_route_chip(self) -> None:
        """Agent pill: active backend, locality dot, and the hidden chip."""
        chip = getattr(self, "route_chip", None)
        agent_btn = getattr(self, "agent_btn", None)
        text, state, pill = "KILO · agent", "warn", "Kilo CLI"
        if chip is not None:
            chip.setText(text)
            chip.setProperty("state", state)
            style = chip.style()
            style.unpolish(chip)
            style.polish(chip)
        if agent_btn is not None:
            agent_btn.setText(pill)
            agent_btn.setProperty("state", state)
            style = agent_btn.style()
            style.unpolish(agent_btn)
            style.polish(agent_btn)
        self._update_strip()

    def _update_placeholder(self) -> None:
        """Dynamic composer placeholder: short, model-aware call to action."""
        if not hasattr(self, "input"):
            return
        model = str(self.kilo_model.currentText() or "").strip()
        if not model or model == "default model":
            model = "KALI"
        model = model.split("·")[-1].strip() or model
        if len(model) > 24:
            model = model[:21].rstrip() + "…"
        self.input.setPlaceholderText(f"Ask {model} to build, fix, or explain…")

    def _attach_dropped_files(self, paths: list) -> None:
        """Attach files dropped onto the composer (D4 drag-and-drop)."""
        for path in paths:
            self._attach_mentioned_file(str(path))
        self._update_strip()

    # -- transcript ----------------------------------------------------

    def _change_set_service(self):
        service = getattr(self.state, "change_set_service", None)
        if service is None:
            proposal_service = getattr(self.state, "change_proposal_service", None)
            if proposal_service is not None:
                service = getattr(
                    getattr(proposal_service, "application_boundary", None),
                    "change_set_service",
                    None,
                )
        return service

    def _set_proposal_lifecycle(self, state: str, *, status_text: str = "") -> None:
        self._proposal_lifecycle_state = state
        if status_text:
            self._set_status(status_text)

    def _coding_task_service(self):
        service = getattr(self.state, "coding_task_service", None)
        if service is None:
            from aura.core.coding_tasks import CodingTaskService

            service = CodingTaskService()
            self.state.coding_task_service = service
        return service

    def _coding_plan_service(self):
        service = getattr(self.state, "coding_plan_service", None)
        if service is None:
            from aura.core.coding_plans import CodingPlanService

            service = CodingPlanService()
            self.state.coding_plan_service = service
        return service

    def _coding_task_label(self, state: str) -> str:
        return {
            "created": "Preparing coding task…",
            "queued": "Queued",
            "inspecting": "Inspecting workspace",
            "planning": "Analyzing request",
            "plan_generating": "Preparing implementation plan",
            "plan_validating": "Validating plan",
            "waiting_for_plan_review": "Waiting for your plan review",
            "plan_accepted": "Plan accepted",
            "plan_rejected": "Plan rejected",
            "plan_revision_requested": "Plan revision requested",
            "generating_changes": "Generating code proposal",
            "validating_proposal": "Validating proposal",
            "waiting_for_review": "Waiting for your review",
            "waiting_for_approval": "Waiting for your review",
            "applying": "Applying approved changes",
            "verifying": "Verifying changes",
            "completed": "Completed",
            "rejected": "Rejected",
            "cancelled": "Cancelled",
            "failed": "Failed",
            "recovery_required": "Recovery required",
        }.get(str(state or ""), "")

    def _update_coding_task_label(self, state: str) -> None:
        label = getattr(self, "coding_task_label", None)
        if label is None:
            return
        text = self._coding_task_label(state)
        label.setText(text)
        label.setVisible(bool(text) and self.task_card.isVisible())

    def _advance_coding_task(
        self,
        state: str,
        *,
        workspace_root: str | None = None,
        reason: str = "",
        allow_create: bool = False,
    ):
        from aura.core.coding_tasks import (
            CodingTaskState,
            CodingTaskWorkspaceMismatch,
        )

        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return None
        service = self._coding_task_service()
        task = service.get(task_id)
        if task is None:
            if not allow_create:
                return None
            root = workspace_root or str(self.state.workspace.root or "")
            if not root:
                return None
            task = service.create_task(
                task_id=task_id,
                workspace_root=root,
                conversation_id=str(
                    getattr(self, "_ide_session_id", "")
                    or getattr(self, "_kilo_project_id", "")
                    or ""
                ),
                session_id=str(getattr(self, "_kilo_session_id", "") or ""),
                title=str(getattr(self, "_kilo_task_title", "") or ""),
                request_summary=str(getattr(self, "_last_prompt", "") or ""),
            )
        try:
            task = service.transition(
                task.task_id,
                CodingTaskState(state),
                workspace_root=workspace_root,
                reason=reason,
            )
        except (CodingTaskWorkspaceMismatch, Exception):
            return task
        self._update_coding_task_label(task.state.value)
        return task

    def _ensure_coding_task_validating(self, workspace_root: str):
        from aura.core.coding_tasks import CodingTaskState

        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        service = self._coding_task_service()
        task = service.get(task_id) if task_id else None
        if task is None:
            if not task_id or not workspace_root:
                return None
            task = service.create_task(
                task_id=task_id,
                workspace_root=workspace_root,
                conversation_id=str(
                    getattr(self, "_ide_session_id", "")
                    or getattr(self, "_kilo_project_id", "")
                    or ""
                ),
                session_id=str(getattr(self, "_kilo_session_id", "") or ""),
                title=str(getattr(self, "_kilo_task_title", "") or ""),
                request_summary=str(getattr(self, "_last_prompt", "") or ""),
            )
        chain = (
            CodingTaskState.CREATED,
            CodingTaskState.QUEUED,
            CodingTaskState.INSPECTING,
            CodingTaskState.PLANNING,
            CodingTaskState.GENERATING_CHANGES,
            CodingTaskState.VALIDATING_PROPOSAL,
        )
        try:
            while task.state in chain:
                index = chain.index(task.state)
                if index >= len(chain) - 1:
                    break
                task = service.transition(
                    task.task_id,
                    chain[index + 1],
                    workspace_root=workspace_root,
                )
            if task.state is CodingTaskState.PLAN_ACCEPTED:
                task = service.transition(
                    task.task_id,
                    CodingTaskState.GENERATING_CHANGES,
                    workspace_root=workspace_root,
                )
                task = service.transition(
                    task.task_id,
                    CodingTaskState.VALIDATING_PROPOSAL,
                    workspace_root=workspace_root,
                )
            self._update_coding_task_label(task.state.value)
        except Exception:
            pass
        return task

    def _cancel_coding_task(self, reason: str) -> None:
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return
        try:
            service = self._coding_task_service()
            task = service.get(task_id)
            if task is not None:
                task = service.cancel(task.task_id, reason)
                self._update_coding_task_label(task.state.value)
        except Exception:
            pass

    def _fail_coding_task(self, reason: str) -> None:
        task_id = str(getattr(self, "_kilo_task_id", "") or "")
        if not task_id:
            return
        try:
            service = self._coding_task_service()
            task = service.get(task_id)
            if task is not None:
                task = service.fail(task.task_id, reason)
                self._update_coding_task_label(task.state.value)
        except Exception:
            pass

    def _workspace_root_text(self) -> str:
        workspace = getattr(self.state, "workspace", None)
        root = getattr(workspace, "root", None)
        return str(root) if root is not None else ""

    def _kilo_task_belongs_to_other_workspace(self) -> bool:
        """True when the tracked Kilo turn or worker belongs to another workspace."""
        worker = getattr(self, "_kilo_worker", None)
        retired = getattr(self, "_kilo_retired_worker", None)
        if worker is not None and retired is worker:
            return True
        if retired is None:
            return False
        # The retired worker has been cleaned up; a late callback can still be
        # matched to it by comparing the task workspace with the current root.
        task_cwd = str(getattr(self, "_kilo_task_cwd", "") or "").strip()
        root = self._workspace_root_text().strip()
        if not task_cwd or not root:
            return False
        try:
            return Path(task_cwd).resolve() != Path(root).resolve()
        except OSError:
            return task_cwd != root

    def _discard_retired_kilo_turn(self, session_id: str = "") -> None:
        """Finish UI bookkeeping for a Kilo turn retired by a workspace switch."""
        try:
            self._flush_stream_buffer(final=True)
        except Exception:
            pass
        try:
            self._timer.stop()
        except Exception:
            pass
        try:
            self._hide_streaming_indicator()
        except Exception:
            pass
        self._pending_kilo_permission = None
        try:
            self.approval_card.setVisible(False)
            self._kilo_approval_bar.setVisible(False)
            self.cancel_btn.setVisible(False)
            self.cancel_btn.setEnabled(False)
            self.send_btn.setEnabled(True)
        except Exception:
            pass
        if session_id:
            self._set_saved_kilo_session_status(session_id, "cancelled")
        registration_id = str(getattr(self, "_kilo_registration_id", "") or "")
        if registration_id:
            try:
                self._acp_session_registry().mark_prompt_completed(
                    registration_id, cancelled=True
                )
            except Exception:
                pass
        self._set_agent_phase("cancelled")
        self._set_status("Workspace changed — previous task cancelled")
        self.run_finished.emit()

    def _on_workspace_changed_coding_tasks(self, root: object) -> None:
        new_root = str(root or "").strip()
        worker = getattr(self, "_kilo_worker", None)
        if worker is not None:
            # Retire the in-flight turn from the previous workspace: cancel it
            # and make sure no late event can touch the new workspace's chat.
            self._kilo_retired_worker = worker
            try:
                worker.cancel()
            except Exception:
                pass
            try:
                task_id = str(getattr(self, "_kilo_task_id", "") or "")
                if task_id:
                    service = self._coding_task_service()
                    task = service.get(task_id)
                    if task is not None and task.state.value not in {
                        "cancelled",
                        "failed",
                        "completed",
                    }:
                        service.cancel(task.task_id, "workspace changed")
            except Exception:
                pass
        else:
            self._kilo_retired_worker = None

        # Prompts and attached context composed for the old workspace must not leak.
        try:
            self._session_digest_turns = []
            self._kilo_queue.clear()
            self._update_queue_label()
        except Exception:
            pass
        try:
            self.clear_contexts()
        except Exception:
            pass
        self._kilo_pending_prompt = ""
        self._kilo_connect_pending = None
        self._pending_kilo_permission = None
        try:
            self.approval_card.setVisible(False)
            self._kilo_approval_bar.setVisible(False)
        except Exception:
            pass
        if worker is None:
            self.task_card.setVisible(False)
            self._kilo_task_id = ""
            self._kilo_task_cwd = ""
            self._kilo_task_title = ""
            self._kilo_registration_id = ""
            self._kilo_files_inspected = []
            try:
                self._set_agent_phase("idle")
                self._set_status("Ready")
            except Exception:
                pass

        # Invalidate the previous workspace's chat-to-ACP session association.
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_resume_selected = False
        try:
            self._refresh_kilo_session_choices("")
        except Exception:
            pass
        try:
            self._sync_kilo_session_actions()
        except Exception:
            pass

        try:
            self._acp_session_registry().invalidate_for_workspace_change(new_root)
        except Exception:
            pass
        try:
            coordinator = getattr(self.state, "agent_coordinator", None)
            if coordinator is not None:
                coordinator.invalidate_workspace_switch(new_root)
        except Exception:
            pass
        try:
            self._coding_task_service().invalidate_workspace_change(new_root)
            self._coding_plan_service().invalidate_workspace_change(new_root)
            change_sets = getattr(self.state, "change_set_service", None)
            invalidate_change_sets = getattr(
                change_sets, "invalidate_workspace_change", None
            )
            if callable(invalidate_change_sets):
                invalidate_change_sets(new_root)
            task_id = str(getattr(self, "_kilo_task_id", "") or "")
            task = self._coding_task_service().get(task_id) if task_id else None
            if task is not None:
                self._update_coding_task_label(task.state.value)
                plan = self._coding_plan_service().current_for_task(task.task_id)
                if plan is not None:
                    self._refresh_plan_card(plan)
        except Exception:
            pass

    def _sync_coding_task_from_change_set(self, change_set) -> None:
        service = self._coding_task_service()
        change_set_id = str(getattr(change_set, "change_set_id", "") or "")
        try:
            self._coding_plan_service().sync_steps_from_change_set(change_set)
        except Exception:
            pass
        try:
            task = service.sync_from_change_set(change_set)
        except Exception:
            task = service.get_by_change_set(change_set_id)
        if task is not None and task.task_id == str(getattr(self, "_kilo_task_id", "") or ""):
            self._update_coding_task_label(task.state.value)

    def _append_html(self, html: str) -> None:
        # Compatibility path for Kilo/legacy rich fragments: render as plain text bubble.
        text = re.sub(r"<br\s*/?>", "\n", html)
        text = re.sub(r"<[^>]+>", "", text)
        text = html_lib.unescape(text).strip()
        if not text:
            return
        kind = "assistant"
        author = "System"
        lower = text.lower()
        if lower.startswith("you\n"):
            kind, author, text = "user", "You", text[4:].lstrip()
        elif lower.startswith("kali\n"):
            kind, author, text = "assistant", "KALI", text[5:].lstrip()
        elif lower.startswith("kilo\n"):
            kind, author, text = "assistant", "Kilo", text[5:].lstrip()
        elif lower.startswith("[error]") or lower.startswith("[kilo acp error]"):
            kind, author = "error", "Error"
        elif lower.startswith("[") or lower.startswith("→"):
            kind, author = "tool", "Activity"
        self._add_bubble(author, text, kind=kind)

