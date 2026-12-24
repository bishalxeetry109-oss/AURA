"""Chat workspace: task card, streaming conversation and inline approvals."""
from __future__ import annotations

import html as html_lib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from aura.core.change_tracker import AgentChangeTracker
from aura.core.context_budget import budget_summary
from aura.core.permissions import MODE_LABELS
from aura.core.state import AppState
from aura.core.stream_batcher import FLUSH_INTERVAL_MS, StreamBatcher
from aura.integrations.git import GitAdapter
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
)
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.integrations.kilo_config import default_project_config_path
from aura.storage.db import KiloSessionRecord
from aura.ui.qt import (
    QApplication,
    QDesktopServices,
    QLabel,
    QPushButton,
    QSize,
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
from aura.ui.widgets.chat_panel_kilo import ChatPanelKiloMixin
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

def _format_token_count(count: int) -> str:
    if count >= 1000:
        return f"{count / 1000:.1f}k".replace(".0k", "k")
    return str(count)

# Mixins come BEFORE QWidget: Python resolves attribute names left to right,
# and Qt dispatches virtuals (closeEvent, resizeEvent, eventFilter, sizeHint,
# ...) through that same lookup. With QWidget first, any Qt-named handler a
# mixin defines would be silently dead code.
class ChatPanel(ChatPanelKiloMixin, ChatPanelUIMixin, QWidget):
    # Emitted after a run completes so the shell can refresh token/cost totals.
    run_finished = Signal()
    # Emitted when the chat footer's Git pill is clicked so the shell can
    # open the Git panel for the active workspace.
    open_git_requested = Signal()
    agent_changes_updated = Signal()
    agent_files_changed = Signal(object)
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
    # Left-rail view changed: "files" | "search" | "git" | "plan".
    sidebar_view_changed = Signal(str)
    # Ask the shell to open a path as the active workspace (worktree sessions).
    open_workspace_requested = Signal(str)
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
        self._fullscreen = False
        self._pre_fullscreen_sidebar_visible = True
        self._kilo_pending_prompt = ""
        self._kilo_connect_worker: object | None = None
        self._kilo_connect_pending: tuple | None = None
        self._kilo_worker: KiloWorker | None = None
        self._kilo_queue: list[dict] = []
        self._kilo_acp_client: KiloACPClient | None = None
        self._kilo_session_id = ""
        self._ide_session_id = ""
        self._ide_session_root = ""
        self._kilo_session_cwd = ""
        self._kilo_task_cwd = ""
        self._kilo_task_title = ""
        self._kilo_project_id = ""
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
        self._build_ui()
        self.state.events.workspace_opened.connect(
            lambda _root: QTimer.singleShot(0, self._refresh_git_strip)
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
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_kilo_client)
        self._populate_role_models()

    # -- construction --------------------------------------------------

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

    def _mention_file_candidates(self) -> list[str]:
        """Workspace-relative file paths for the @-mention popup (cached).

        The directory walk runs on a background thread; callers always get
        the last completed scan (or an empty list on first use) so the GUI
        thread never blocks on large workspaces.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_files_root != root:
            self._mention_files_root = root
            self._mention_files_cache = None
            self._mention_files_ts = 0.0
        now = time.monotonic()
        if self._mention_files_cache is not None and now - self._mention_files_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_files_cache
        if not self._mention_scan_pending:
            self._mention_scan_pending = True
            threading.Thread(
                target=self._scan_mention_files,
                args=(root,),
                daemon=True,
                name="mention-file-scan",
            ).start()
        return self._mention_files_cache or []

    def _scan_mention_files(self, root: Path) -> None:
        try:
            files: list[str] = []
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in _MENTION_SKIP_DIRS]
                for name in filenames:
                    rel = (Path(dirpath) / name).relative_to(root).as_posix()
                    files.append(rel)
                    if len(files) >= _MENTION_MAX_FILES:
                        break
                if len(files) >= _MENTION_MAX_FILES:
                    break
            files.sort()
            # Atomic attribute swaps; the GUI thread only reads these.
            self._mention_files_cache = files
            self._mention_files_ts = time.monotonic()
        finally:
            self._mention_scan_pending = False

    def _mention_agent_candidates(self) -> list[tuple[str, str]]:
        """Kilo subagent (name, description) pairs for the @-mention popup.

        Scans ``.kilo``/``.kilocode`` agent dirs under the workspace root plus
        the global Kilo config dir. Agent dirs are tiny, so this scans
        synchronously with the same short TTL cache as file mentions.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_agents_root != root:
            self._mention_agents_root = root
            self._mention_agents_cache = None
            self._mention_agents_ts = 0.0
        now = time.monotonic()
        if self._mention_agents_cache is not None and now - self._mention_agents_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_agents_cache
        agents = self._scan_mention_agents(root)
        self._mention_agents_cache = agents
        self._mention_agents_ts = now
        return agents

    def _scan_mention_agents(self, root: Path) -> list[tuple[str, str]]:
        agents: list[tuple[str, str]] = []
        seen: set[str] = set()
        dirs = [root / rel for rel in _MENTION_AGENT_DIRS]
        dirs.append(Path.home() / ".config" / "kilo" / "agents")
        for agent_dir in dirs:
            if not agent_dir.is_dir():
                continue
            try:
                paths = sorted(agent_dir.rglob("*.md"))
            except OSError:
                continue
            for md in paths:
                try:
                    name = md.relative_to(agent_dir).with_suffix("").as_posix()
                except (OSError, ValueError):
                    name = md.stem
                if not name or name in seen:
                    continue
                seen.add(name)
                agents.append((name, _agent_file_description(md)))
                if len(agents) >= _MENTION_MAX_AGENTS:
                    return agents
        return agents

    def _attach_mentioned_file(self, rel_path: str) -> None:
        """Attach the content of an @-mentioned workspace file to the prompt."""
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        path = Path(root) / rel_path
        try:
            raw = path.read_bytes()
        except OSError as exc:
            self._set_status(f"Cannot read {rel_path}: {exc}")
            return
        if b"\0" in raw[:8192]:
            self._set_status(f"Skipped binary file: {rel_path}")
            return
        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            self._set_status(f"Skipped empty file: {rel_path}")
            return
        self.attach_context(f"File: {rel_path}", text[:24000])

    def attach_context(self, label: str, content: str) -> None:
        clean_label = label.strip() or "Context"
        clean_body = content.strip()
        if not clean_body:
            self._set_status(f"Nothing to attach for {clean_label}")
            return
        # Deduplicate by label so clicking twice refreshes the attachment.
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != clean_label
        ]
        self._attached_contexts.append((clean_label, clean_body[:16000]))
        self._rebuild_context_bar()
        self._set_status(f"Attached: {clean_label}")

    def remove_context(self, label: str) -> None:
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != label
        ]
        self._rebuild_context_bar()

    def set_prefilled_prompt(self, text: str, *, auto_send: bool = False) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()
        if auto_send and text.strip() and not self.is_running():
            self.send_message()

    def clear_contexts(self) -> None:
        if not self._attached_contexts:
            return
        self._attached_contexts.clear()
        self._rebuild_context_bar()

    def _rebuild_context_bar(self) -> None:
        while self._context_layout.count() > 1:
            item = self._context_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        total_chars = 0
        for label, body in self._attached_contexts:
            total_chars += len(body)
            chip = QPushButton(f"{label}  ×")
            chip.setObjectName("kali-chip-3d")
            chip.setToolTip(f"{len(body)} chars attached — click to remove")
            chip.clicked.connect(lambda _=False, lbl=label: self.remove_context(lbl))
            self._context_layout.insertWidget(self._context_layout.count() - 1, chip)
        count = len(self._attached_contexts)
        if count > 1:
            clear_btn = QPushButton("Clear")
            clear_btn.setObjectName("kali-chip-3d")
            clear_btn.setToolTip("Clear all attached prompt context")
            clear_btn.clicked.connect(self.clear_contexts)
            self._context_layout.insertWidget(self._context_layout.count() - 1, clear_btn)
        if count > 0:
            est_tok = max(1, (total_chars + 3) // 4)
            self.context_btn.setText(f"@ Context ({count})")
            self.context_btn.setToolTip(
                f"{count} context item(s) attached (~{est_tok} tokens). Click to add more."
            )
        else:
            self.context_btn.setText("@ Context")
            self.context_btn.setToolTip(
                "Attach active file, selection, Git diff, or workspace context"
            )
        strip_ctx = getattr(self, "strip_context_btn", None)
        if strip_ctx is not None:
            strip_ctx.setText(f"Context ({count})" if count else "Context")
        self._context_bar.setVisible(bool(self._attached_contexts))
        self._update_budget_chip()

    def _update_budget_chip(self) -> None:
        """Refresh the context-window budget chip from live session state."""
        if not hasattr(self, "budget_chip"):
            return
        num_ctx = self.ctx_combo.currentData()
        if not isinstance(num_ctx, int) or num_ctx <= 0:
            num_ctx = 32768
        budget = budget_summary(
            attachments=[body for _, body in self._attached_contexts],
            history=[
                line
                for line in self.transcript.toPlainText().splitlines()
                if line.strip()
            ],
            draft=self.input.toPlainText(),
            num_ctx=num_ctx,
        )
        self.budget_chip.setText(
            f"~{_format_token_count(budget.total_tokens)} tok ({budget.pct}%)"
        )
        self.budget_chip.setProperty(
            "state", {"ok": "", "warn": "warn", "crit": "fail"}[budget.level]
        )
        self.budget_chip.setToolTip(
            f"Context window budget\n"
            f"Attachments: ~{budget.attachment_tokens:,} tok\n"
            f"History: ~{budget.history_tokens:,} tok\n"
            f"Draft: ~{budget.draft_tokens:,} tok\n"
            f"Window: {budget.num_ctx:,} tokens — amber at 65%, red at 85%"
        )
        self.budget_chip.style().unpolish(self.budget_chip)
        self.budget_chip.style().polish(self.budget_chip)

    # -- theme ---------------------------------------------------------
    def _apply_ui_icon(self, btn: QWidget, name: str, size: int = 16) -> None:
        """Set a themed SVG icon on a header/composer button."""
        tokens = getattr(self, "_tokens", DEFAULT_TOKENS) or DEFAULT_TOKENS
        color = str(tokens.get("text_muted") or "#8b8e96")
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

    def _populate_role_models(self) -> None:
        """Populate the per-role model selector from config role_* settings."""
        if not hasattr(self, "role_combo"):
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is None:
            return
        self.role_combo.blockSignals(True)
        self.role_combo.clear()
        self._role_models = {}
        # Default: use the active model (no role override)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.role_combo.addItem("Default model", "")
        self._role_models["Default model"] = ""
        role_map = [
            ("Coding agent", "role_coding_agent"),
            ("Fast assistant", "role_fast_assistant"),
            ("Code review", "role_code_review"),
            ("Prompt enhancement", "role_prompt_enhancement"),
            ("Documentation", "role_documentation"),
        ]
        for label, attr in role_map:
            model = str(getattr(ai, attr, "") or "").strip()
            if not model:
                continue
            self.role_combo.addItem(label, model)
            self._role_models[label] = model
        if active:
            # If active model matches a role, preselect it
            for label, m in self._role_models.items():
                if m and m == active:
                    idx = self.role_combo.findData(m)
                    if idx >= 0:
                        self.role_combo.setCurrentIndex(idx)
                    self._active_role = label
                    break
        self.role_combo.blockSignals(False)
        self.role_combo.setVisible(self.role_combo.count() > 1)

    def _on_role_changed(self, index: int) -> None:
        """Switch the Kilo model to the selected role's model."""
        if index < 0:
            return
        model_id = str(self.role_combo.itemData(index) or "").strip()
        self._active_role = str(self.role_combo.itemText(index) or "").strip()
        if not model_id:
            # Reset to default: restore the previously selected Kilo model
            return
        # Update the Kilo model selector to match the role
        if hasattr(self, "kilo_model"):
            idx = self.kilo_model.findData(model_id)
            if idx >= 0:
                self.kilo_model.blockSignals(True)
                self.kilo_model.setCurrentIndex(idx)
                self.kilo_model.blockSignals(False)
            self._update_placeholder()

    def _refresh_git_strip(self) -> None:
        """Update the workspace footer with project name and Git state."""
        if not hasattr(self, "git_pill"):
            return
        root = self.state.workspace.root
        if root is None:
            self.project_pill.setText("Local project  —")
            self.project_pill.setToolTip("Open a workspace to see its folder.")
            self.git_pill.setText("Git  —")
            self.git_pill.setToolTip("Open a Git repository to see its branch.")
            return
        name = Path(root).name or str(root)
        self.project_pill.setText(f"Local project  {name}")
        self.project_pill.setToolTip(str(root))
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                self.git_pill.setText("Git  no repo")
                self.git_pill.setToolTip(f"{root}\nNot a Git repository")
                return
            status = git.status()
            branch = status.branch or "HEAD"
            if branch.lower().startswith("no commits yet"):
                branch = branch.rsplit(" on ", 1)[-1] or "HEAD"
            dirty = len(status.entries)
            text = f"Git  {branch}"
            if dirty:
                text += f" · {dirty}"
            self.git_pill.setText(text)
            self.git_pill.setToolTip(
                f"Branch: {branch}\nDirty files: {dirty}\nClick to open the Git panel"
            )
        except Exception:
            self.git_pill.setText("Git  unavailable")
            self.git_pill.setToolTip(f"Could not read Git status for {root}")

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
            if hasattr(self, "ctx_combo"):
                ctx_val = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
                idx = self.ctx_combo.findData(ctx_val)
                if idx >= 0:
                    self.ctx_combo.setCurrentIndex(idx)
            if hasattr(self, "runtime_model_combo"):
                existing = [
                    str(self.runtime_model_combo.itemData(i) or "")
                    for i in range(self.runtime_model_combo.count())
                    if self.runtime_model_combo.itemData(i)
                ]
                self.set_runtime_models(existing)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._set_status("Ready")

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
            local_index = self.kilo_model.findData(ollama_models[0])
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

    @Slot(str, object)

    def _kilo_mcp_specs(self, root: Path | None = None) -> list[dict]:
        """MCP servers for ``session/new``: the IDE context server first, then user servers."""
        specs: list[dict] = []
        workspace = root or self.state.workspace.root
        if workspace is not None:
            specs.append(
                {
                    "name": "kali-ide-context",
                    "command": sys.executable,
                    "args": [
                        "-m",
                        "aura.integrations.ide_context_server",
                        "--root",
                        str(workspace),
                    ],
                    "env": [],
                }
            )
        manager = getattr(self.state, "mcp_manager", None)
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

    @Slot()
    def _on_kilo_prompt_started(self) -> None:
        self._render_kilo_prompt()

    def _render_kilo_prompt(self) -> None:
        if self._kilo_prompt_rendered:
            return
        if self._kilo_replay_agent_open or self._kilo_replay_user_open:
            self._append_html("<br><hr>")
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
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
        self._append_html(
            f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(self._kilo_task_title)}</pre>"
        )
        self._kilo_prompt_rendered = True

    @Slot(object)

    @Slot(object)

    def _compose_prompt_with_attachments(self, raw_text: str) -> str:
        from aura.core.prompt_layout import assemble_prompt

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

    @Slot(object)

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

    def _on_kilo_event(self, event: ACPEvent) -> None:
        if not isinstance(event, (AgentMessageDelta, AgentThoughtDelta)):
            self._flush_stream_buffer()
        if isinstance(event, AgentThoughtDelta):
            self.empty_card.setVisible(False)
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
                        state=("failed" if status in {"failed", "error"} else "running"),
                    )
                    if tool_id:
                        self._tool_cards.setdefault(tool_id, card)
                else:
                    if status == "completed":
                        card.set_done(summary)
                    elif status in {"failed", "error"}:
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
            else:
                self.transcript.append(f"{title} · {status}\n{summary}")
            phase = "done" if status == "completed" else "fail" if status in {"failed", "error"} else "run"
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

    @staticmethod

    @Slot(str, str, object)
    def _on_kilo_session_ready(
        self, session_id: str, runtime_version: str, session_data: dict
    ) -> None:
        self._kilo_session_id = session_id
        self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False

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

    @Slot(int, str, str)

    @Slot(str, str)

    @Slot(str)

    def _on_kilo_done(self, code: int, session_id: str, stop_reason: str) -> None:
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        if session_id:
            self._kilo_session_id = session_id
            self._kilo_session_cwd = self._kilo_task_cwd
        self._kilo_resume_selected = False
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        stopped = self._cancel_requested or stop_reason == "cancelled"
        state = "cancelled" if stopped else "completed" if code == 0 else "failed"
        failure_reason = (
            "Kilo ACP turn cancelled"
            if stopped
            else ""
            if state == "completed"
            else f"Kilo did not complete the turn (stop reason: {stop_reason or 'unknown'})."
        )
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
        self._maybe_title_session(session_id, shown_title=self._kilo_task_title or self._last_prompt)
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
        self._flush_stream_buffer(final=True)
        self._render_kilo_prompt_without_agent()
        self._set_saved_kilo_session_status(self._kilo_session_id, "failed")
        self._finalize_kilo_changes("failed", err[:200])
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        self._set_status("Kilo error")
        self._append_html(f"<pre>[error] {_esc(err)}</pre>")
        self._finish_task("Failed", err[:200])
        self._sync_kilo_session_actions()
        self.run_finished.emit()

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
        self._shutdown_kilo_client()
        super().closeEvent(event)

    def _set_mode_label(self, label: str) -> None:
        """Set the active agent mode, pushing it to Kilo when the mode is known."""
        self._mode_label = label
        combo = getattr(self, "kilo_mode_combo", None)
        if combo is not None and combo.count() > 0:
            for i in range(combo.count()):
                if str(combo.itemText(i) or "").strip().lower() == label.strip().lower():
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
            self._set_mode_label("Ask")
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
        manager = getattr(self.state, "mcp_manager", None)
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
        self._rebuild_context_bar()
        if self._kilo_worker is not None or self._kilo_pending_prompt:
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
            id=str(getattr(self, "_kilo_session_id", "") or ""),
            mode=SimpleNamespace(label=label),
        )

    def is_running(self) -> bool:
        return self._kilo_worker is not None

    def cancel(self) -> None:
        self._cancel_requested = True
        if self._kilo_worker is not None:
            self._kilo_worker.cancel()
        self._set_status("Cancelling...")
        self.activity.emit("wait", "Cancel requested", "Waiting for Kilo to stop")

    def load_session(self, session_id: str) -> bool:
        """Stored agent sessions were removed with the in-house runtime.

        Kilo sessions are resumed through the Kilo session selector instead.
        """
        return False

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
            else:
                stack.setVisible(
                    getattr(self, "_pre_fullscreen_sidebar_visible", True)
                    and self.sidebar_toggle.isChecked()
                )
        self.fullscreen_toggled.emit(self._fullscreen)

    def _update_strip(self) -> None:
        """Compose the chat header: title left, route · model · status right."""
        title = getattr(self, "header_title", None)
        if title is not None:
            task_title = str(getattr(self, "_kilo_task_title", "") or "").strip()
            title.setText((task_title or "New chat")[:60])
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
    def _show_streaming_indicator(self) -> None:
        self._hide_streaming_indicator()
        label = QLabel("Kilo is working…")
        label.setObjectName("kali-streaming-label")
        idx = -1
        if self._active_assistant is not None:
            idx = self.chat_layout.indexOf(self._active_assistant)
        pos = idx + 1 if idx >= 0 else max(0, self.chat_layout.count() - 1)
        self.chat_layout.insertWidget(pos, label)
        self._streaming_label = label
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _update_route_chip(self) -> None:
        """Agent pill: active backend, locality dot, and the hidden chip."""
        chip = getattr(self, "route_chip", None)
        agent_btn = getattr(self, "agent_btn", None)
        text, state, pill = "KILO · agent", "warn", "Kilo CLI  ▾"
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
        """Dynamic composer placeholder: model, agent and mode (Kilo parity)."""
        if not hasattr(self, "input"):
            return
        model = str(self.kilo_model.currentText() or "").strip()
        if not model or model == "default model":
            model = "KALI"
        agent = "Kilo CLI"
        mode = self._mode_label
        self.input.setPlaceholderText(
            f"Ask {model} ({agent} · {mode}) — @ files, / commands, Enter to send"
        )

    def _attach_dropped_files(self, paths: list) -> None:
        """Attach files dropped onto the composer (D4 drag-and-drop)."""
        for path in paths:
            self._attach_mentioned_file(str(path))
        self._update_strip()

    # -- transcript ----------------------------------------------------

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

