"""ChatPanel agent/session mixin: Kilo task runs, background agents, verify loops."""
from __future__ import annotations

import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from aura.core.targeted_tests import derive_targeted_tests, targeted_pytest_command
from aura.core.verify_loop import compact_failures, failure_signature, git_changed_paths, next_verify_action
from aura.integrations.git import GitAdapter
from aura.integrations.kilo_acp import ACPEvent, ACPOption, KiloACPClient, PermissionRequest
from aura.integrations.kilo_cli import KiloStatus
from aura.integrations.kilo_config import KiloConfigManager, default_project_config_path
from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import SessionRecord, TaskRecord
from aura.ui.qt import (
    QInputDialog,
    QMessageBox,
    QThreadPool,
    Slot,
)
from aura.ui.widgets.chat_cards import _BackgroundAgentCard
from aura.ui.widgets.chat_composer import _AUTONOMOUS_PREAMBLE
from aura.ui.widgets.chat_panel_ui import (  # shared helpers
    _esc,
)
from aura.ui.widgets.chat_workers import (
    KiloDiscoveryWorker,
    KiloWorker,
    _BackgroundAgentWorker,
    _EmbeddingIndexWorker,
    _KiloControlWorker,
    _SymbolIndexWorker,
    _VerifyWorker,
)


class ChatPanelKiloMixin:
    def _trigger_starter(self, kind: str) -> None:
        prompts = {
            "explain_file": (
                "active_file", "Explain how the attached file works, its key abstractions, and any edge cases."
            ),
            "review_diff": (
                "git_diff", "Review the current uncommitted Git diff for bugs, regressions, and missing tests."
            ),
            "run_tests": (
                "workspace", "Inspect the project structure, run the relevant test suite, and diagnose any failures."
            ),
            "refactor_docs": ("active_file", "Suggest clean refactors and add clear docstrings for the attached file."),
        }
        ctx_kind, text = prompts.get(kind, ("", ""))
        if ctx_kind:
            self.context_requested.emit(ctx_kind)
        if text:
            self.input.setPlainText(text)
            self.input.setFocus()
    @Slot(int)
    def _on_runtime_model_changed(self, index: int) -> None:
        if index < 0:
            return
        model_id = str(self.runtime_model_combo.itemData(index) or "").strip()
        if not model_id:
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        if ai is not None and str(getattr(ai, "model_name", "") or "") != model_id:
            ai.model_name = model_id
            ai.model_path = model_id
            self.model_selected.emit(model_id)
        self.status_label.setToolTip(self._active_model_tooltip())
        self._update_placeholder()
    def set_runtime_models(self, models: list[str]) -> None:
        """Populate the quick runtime model switcher without dropping active config."""
        if not hasattr(self, "runtime_model_combo"):
            return
        cfg = getattr(self.state.model_manager, "config", None)
        ai = getattr(cfg, "ai", None)
        active = str(getattr(ai, "model_name", "") or getattr(ai, "model_path", "") or "").strip()
        self.runtime_model_combo.blockSignals(True)
        self.runtime_model_combo.clear()
        seen: set[str] = set()
        if active:
            self.runtime_model_combo.addItem(active, active)
            seen.add(active)
        for m in models:
            clean = str(m).removeprefix("ollama/").strip()
            if clean and clean not in seen:
                seen.add(clean)
                self.runtime_model_combo.addItem(clean, clean)
        if not seen:
            self.runtime_model_combo.addItem("default model", "")
        if active:
            idx = self.runtime_model_combo.findData(active)
            if idx >= 0:
                self.runtime_model_combo.setCurrentIndex(idx)
        self.runtime_model_combo.blockSignals(False)
    def _commit_agent_changes(self) -> None:
        """Stage and commit all agent change-tracker records."""
        root = self.state.workspace.root
        if root is None:
            self._set_status("No workspace open")
            return
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                self._set_status("Not a git repository")
                return
            # Stage all agent-tracked changes
            records = self._change_tracker.list_changes()
            if not records:
                self._set_status("No agent changes to commit")
                return
            paths = [str(root / r.file_path) for r in records if r.file_path]
            if paths:
                git.stage(paths)
            # Commit with a conventional message
            msg = f"chore: agent changes ({len(records)} file(s))"
            short_hash = git.commit(msg)
            self._set_status(f"Committed agent changes: {short_hash}")
            self._refresh_git_strip()
            self.refresh()
            self.changes_changed.emit()
        except Exception as exc:
            self._set_status(f"Commit failed: {exc}")
    def fork_local_session(self) -> None:
        if self.is_running():
            return
        client = self._kilo_acp_client
        if client is None or not self._kilo_session_id:
            self._set_status("Nothing to fork")
            return
        root = self.state.workspace.root
        cwd = str(root) if root else str(Path.cwd())
        try:
            forked = client.fork_session(self._kilo_session_id, cwd)
        except Exception as exc:
            self._set_status(f"Fork failed: {exc}")
            return
        new_id = str(forked.get("sessionId") or forked.get("id") or "")
        if not new_id:
            self._set_status("Nothing to fork")
            return
        self._kilo_session_id = new_id
        self._set_status(f"Forked session {new_id[:8]}")
        self.activity.emit("info", "Session forked", new_id[:8])
    def _is_local_only(self) -> bool:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        return bool(getattr(ai, "local_only", False))
    def _enter_kilo_mode(self) -> None:
        """Kilo CLI is the only agent backend; reveal its controls once."""
        self.kilo_model.setVisible(True)
        self.kilo_mode_combo.setVisible(self.kilo_mode_combo.count() > 0)
        self.kilo_session_combo.setVisible(True)
        self.kilo_auto_approve.setVisible(True)
        if hasattr(self, "setup_kilo_ollama_btn"):
            self.setup_kilo_ollama_btn.setVisible(True)
        if hasattr(self, "test_kilo_ollama_btn"):
            self.test_kilo_ollama_btn.setVisible(True)
        if hasattr(self, "runtime_model_combo"):
            self.runtime_model_combo.setVisible(False)
        if hasattr(self, "params_btn"):
            self.params_btn.setVisible(False)
            self._params_bar.setVisible(False)
        self._update_route_chip()
        self._update_placeholder()
        self._refresh_kilo_session_choices()
        self._start_kilo_discovery()
    def _start_kilo_discovery(self) -> None:
        if self._kilo_discovery_status is not None or self._kilo_discovery_worker is not None:
            return
        self._set_status("Checking Kilo installation...")
        worker = KiloDiscoveryWorker(
            self._kilo,
            include_all_models=not self._is_local_only(),
            parent=self,
        )
        worker.completed.connect(self._on_kilo_discovery_complete)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_discovery)
        self._kilo_discovery_worker = worker
        worker.start()
    @Slot(object)
    def _on_kilo_connect_ready(self, _client: object) -> None:
        self._kilo_connect_worker = None
        pending = self._kilo_connect_pending
        self._kilo_connect_pending = None
        self.send_btn.setEnabled(True)
        if pending is None:
            return
        text, status, display_title, deferred = pending
        self._start_kilo_task(text, status, display_title=display_title, deferred=deferred)

    @Slot(str)
    def _on_kilo_connect_failed(self, err: str) -> None:
        self._kilo_connect_worker = None
        pending = self._kilo_connect_pending
        self._kilo_connect_pending = None
        self._kilo_acp_client = None
        self.send_btn.setEnabled(True)
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setEnabled(False)
        self._append_html(
            f"<i style='color:{self._tokens['error']}'>"
            f"{_esc(f'Kilo ACP connection failed: {err}')}</i><br>"
        )
        if pending is not None:
            text, _status, display_title, _deferred = pending
            self.input.setPlainText((display_title or text).strip())
        self._set_status("Kilo connection failed")

    @Slot()
    def _cleanup_kilo_discovery(self) -> None:
        self._kilo_discovery_worker = None
    def _ollama_base_url(self) -> str:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        base = str(getattr(ai, "base_url", "") or "").strip() or "http://127.0.0.1:11434"
        base = base.rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        return base or "http://127.0.0.1:11434"
    def _ollama_v1_base_url(self) -> str:
        return self._ollama_base_url().rstrip("/") + "/v1"
    def _ollama_keep_alive(self, model: str) -> None:
        """Ask Ollama to keep ``model`` resident for an hour. Best-effort."""
        try:
            import httpx

            with httpx.Client(base_url=self._ollama_base_url(), timeout=5.0) as client:
                client.post(
                    "/api/generate",
                    json={"model": model, "prompt": "", "keep_alive": "1h"},
                )
        except Exception:
            pass
    def _probe_ollama_models(self, wanted: str) -> None:
        """Fetch /api/tags off the GUI thread and report via _ollama_probe_done."""
        try:
            import httpx

            with httpx.Client(base_url=self._ollama_base_url(), timeout=3.0) as client:
                resp = client.get("/api/tags")
                resp.raise_for_status()
                names = {
                    str(m.get("name"))
                    for m in (resp.json() or {}).get("models", [])
                    if isinstance(m, dict) and m.get("name")
                }
            self._ollama_probe_done.emit(wanted, names)
        except Exception as exc:
            self._ollama_probe_done.emit(wanted, exc)
    @Slot(str, object)
    def _on_ollama_probe_done(self, wanted: str, result: object) -> None:
        self._kilo_ollama_probe_pending = False
        payload = self._kilo_ollama_probe_payload
        self._kilo_ollama_probe_payload = None
        if payload is None:
            return
        text, status, display_title, deferred = payload
        shown_title = (display_title or text).strip()
        if isinstance(result, Exception):
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"Cannot reach local Ollama at {_esc(self._ollama_base_url())}. "
                f"Start Ollama (`ollama serve`) before using a local Kilo model. {_esc(str(result))}</pre>"
            )
            self._record_kilo_error(f"Ollama unreachable: {result}")
            self._set_status("Ollama unavailable")
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            return
        names = {str(n).strip().lower() for n in result}
        self._kilo_ollama_model_names = names
        if wanted.strip().lower() not in names:
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"Local Ollama model '{_esc(wanted)}' is not installed. "
                f"Run `ollama pull {_esc(wanted)}` or pick an installed model.</pre>"
            )
            self._record_kilo_error(f"Ollama model not installed: {wanted}")
            self._set_status("Ollama model missing")
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            return
        self._start_kilo_task(text, status, display_title=display_title, deferred=deferred)
    def _write_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Write/update project Kilo config for a local Ollama model."""
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        allow_sidecar = config_path.suffix.lower() == ".jsonc"
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        context = int(getattr(ai, "ollama_context_tokens", 32768) or 32768)
        output = int(getattr(ai, "ollama_output_tokens", 8192) or 8192)
        keep_alive = str(getattr(ai, "ollama_keep_alive", "30m") or "30m")
        change = manager.ensure_local_ollama(
            model=model_name,
            small_model=model_name,
            base_url=self._ollama_v1_base_url(),
            context=context,
            output=output,
            tool_call=True,
            keep_alive=keep_alive,
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        if change.changed:
            note = f"Configured Kilo Ollama model in {change.path.name}"
            if change.warnings:
                note += " (" + "; ".join(change.warnings) + ")"
            return note
        return ""
    def _ensure_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Check project Kilo config for the selected local Ollama model.

        Safety: does not write config automatically. User must apply changes from
        Local Models / Model Settings.
        """
        if not model_id.startswith("ollama/"):
            return ""
        model_name = model_id.removeprefix("ollama/")
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        try:
            state = manager.inspect_local_ollama()
        except Exception:
            state = {}
        expected_model = f"ollama/{model_name}"
        expected_base = self._ollama_v1_base_url().rstrip("/")
        actual_model = str(state.get("model") or "")
        actual_base = str(state.get("base_url") or "").rstrip("/")
        if actual_model == expected_model and actual_base == expected_base:
            return ""
        return (
            f"Local Ollama model selected ({expected_model}) but Kilo config is not configured for it. "
            f"Use Local Models > Apply to Kilo config (target: {config_path.name})."
        )
    def _select_kilo_session_by_id(self, session_id: str) -> None:
        idx = self.kilo_session_combo.findData(session_id)
        if idx >= 0:
            self.kilo_session_combo.setCurrentIndex(idx)
    def _sync_kilo_session_actions(self) -> None:
        can_control = bool(
            self._kilo_session_id
            and self._kilo_acp_client is not None
            and self._kilo_acp_client.initialized
            and not self.is_running()
        )
        caps = self._kilo_acp_client.capabilities if self._kilo_acp_client else None
        self._kilo_fork_action.setEnabled(bool(can_control and caps and caps.fork_session))
        self._kilo_close_action.setEnabled(bool(can_control and caps and caps.close_session))
    def fork_kilo_session(self) -> None:
        client = self._kilo_acp_client
        sid = self._kilo_session_id
        root = self.state.workspace.root
        if not client or not sid or root is None or self._kilo_control_worker is not None:
            return
        self._set_status("Forking Kilo session…")
        worker = _KiloControlWorker("fork", lambda: client.fork_session(sid, str(root)), self)
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        self._kilo_control_worker = worker
        worker.start()
    @Slot()
    def _cleanup_kilo_control(self) -> None:
        self._kilo_control_worker = None
    def _symbol_store_ready(self, root: str):
        if not root:
            return None
        if self._symbol_index is not None and time.monotonic() - self._symbols_indexed_at <= 30.0:
            return self._symbol_index
        if self._symbol_index_worker is None:
            worker = _SymbolIndexWorker(root)
            worker.signals.ready.connect(self._on_symbol_index_ready)
            self._symbol_index_worker = worker
            QThreadPool.globalInstance().start(worker)
        return self._symbol_index if time.monotonic() - self._symbols_indexed_at <= 30.0 else None
    @Slot(object)
    def _on_symbol_index_ready(self, index) -> None:
        self._symbol_index_worker = None
        if index is not None:
            self._symbol_index = index
            self._symbols_indexed_at = time.monotonic()
    @Slot(object)
    def _on_embedding_index_ready(self, cache) -> None:
        self._embedding_worker = None
        if cache is not None:
            self._embedding_cache = cache
            self._embeddings_indexed_at = time.monotonic()
    def warm_context_indexes(self, root: str) -> None:
        """Pre-build symbol + embedding indexes in the background.

        Called on workspace open so the first agent turn doesn't pay the
        indexing latency inside prompt composition.
        """
        if not root:
            return
        try:
            self._symbol_store_ready(root)
        except Exception:
            pass
        try:
            self._embedding_store_ready(root)
        except Exception:
            pass
    def _embedding_store_ready(self, root: str):
        """Return the embedding cache; refresh it off-thread when stale.

        Never blocks the GUI thread: a stale (or missing) cache is returned
        immediately while a worker rebuilds it in the background.
        """
        if not root:
            return None
        fresh = (
            self._embedding_cache is not None
            and time.monotonic() - self._embeddings_indexed_at <= 30.0
        )
        if fresh:
            return self._embedding_cache
        if self._embedding_worker is None:
            worker = _EmbeddingIndexWorker(root)
            worker.signals.ready.connect(self._on_embedding_index_ready)
            self._embedding_worker = worker
            QThreadPool.globalInstance().start(worker)
        return self._embedding_cache
    def _start_kilo_task(
        self,
        text: str,
        status: KiloStatus,
        *,
        display_title: str | None = None,
        deferred: object | None = None,
    ) -> None:
        shown_title = (display_title or text).strip()
        self._last_prompt = shown_title
        if not status.available:
            self._set_status("Kilo unavailable")
            self._append_html(
                f"<b>Kilo</b><br><pre>{_esc(status.error or 'Kilo CLI could not start.')}"
                "\nInstall or repair Kilo, then retry. KALI does not install or sign in to Kilo.</pre>"
            )
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            return

        selected_model = self._kilo_model_id()
        if selected_model.startswith("ollama/"):
            wanted = selected_model.removeprefix("ollama/")
            known = {n.strip().lower() for n in self._kilo_ollama_model_names}
            if wanted.strip().lower() not in known:
                # Cache miss: probe /api/tags off the GUI thread, then resume
                # this send from _on_ollama_probe_done.
                if self._kilo_ollama_probe_pending:
                    self.input.setPlainText(shown_title)
                    self._set_status("Checking Ollama models...")
                    return
                self._kilo_ollama_probe_pending = True
                self._kilo_ollama_probe_payload = (text, status, display_title, deferred)
                self.input.clear()
                self.send_btn.setEnabled(False)
                self._set_status("Checking Ollama models...")
                threading.Thread(
                    target=self._probe_ollama_models,
                    args=(wanted,),
                    daemon=True,
                    name="ollama-model-probe",
                ).start()
                return
            # Keep the model resident so mid-task eviction can't force a
            # multi-second reload. Fire-and-forget: never block the send path.
            threading.Thread(
                target=self._ollama_keep_alive,
                args=(wanted,),
                daemon=True,
                name="ollama-keep-alive",
            ).start()
        root = self.state.workspace.root
        if root is None:
            # Kilo always runs against a working directory, so without one the
            # turn cannot start. Say so in the transcript instead of returning
            # silently, and put the prompt back so the text is not lost.
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>No project is open, so there is no "
                "working directory for Kilo to run in. Open a folder first "
                "(the folder button in the sidebar), then send this message again. "
                "Nothing was sent.</i><br>"
            )
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            self._set_status("Open a project first")
            return
        project_id = ""
        if self.state.storage is not None:
            try:
                project_id = self.state.storage.get_or_create_project_id(str(root))
            except (OSError, sqlite3.Error):
                project_id = ""
        self._kilo_project_id = project_id
        use_legacy = not status.acp_supported
        if use_legacy:
            answer = QMessageBox.warning(
                self,
                "ACP is unavailable",
                f"Kilo {status.version} does not expose ACP. Continue with the legacy text runner?\n\n"
                "Legacy mode cannot show structured tool events or route per-action ACP permission "
                "requests through KALI. Kilo still runs with its own process permissions.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.input.setPlainText(shown_title)
                return
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self.kilo_session_combo.setCurrentIndex(0)
        if self.kilo_auto_approve.isChecked() and not getattr(self, "_auto_approve_warned", False):
            self._auto_approve_warned = True
            self._append_html(
                "<i style='color:#e0a300'>auto-approve enabled: Kilo will run file and command tools "
                "without per-action approval. Working directory: "
                f"{_esc(str(root))}.</i><br>"
            )
        self._kilo_task_id = uuid.uuid4().hex[:12]
        ide_session_id = self._ensure_ide_session(root, title=shown_title)
        if self.state.storage is not None and ide_session_id:
            now = time.time()
            self.state.storage.save_task(
                TaskRecord(
                    id=self._kilo_task_id,
                    session_id=ide_session_id,
                    workspace_root=str(root),
                    title=shown_title[:200],
                    description=text,
                    state="running",
                    mode="kilo",
                    started_at=now,
                    updated_at=now,
                )
            )
        self._change_tracker.start_task(
            root,
            task_id=self._kilo_task_id,
            kilo_session_id=self._kilo_session_id,
            project_id=project_id,
        )
        if self._kilo_session_root != str(root):
            self._refresh_kilo_session_choices()
        self.input.clear()
        self.plan_card.setVisible(False)
        self._active_thought = None
        self._active_assistant = None
        self._active_trace = None
        self._active_fanout = None
        self._verification_gate = None
        self._checkpoint_bar = None
        self._tool_cards = {}
        self._tool_terminal = set()
        if use_legacy:
            self._hide_streaming_indicator()
        else:
            # Optimistic placeholder: "Kilo is working…" row on frame 1 while
            # the ACP session spins up, before the first event arrives.
            self._show_streaming_indicator()
        self.task_card.setVisible(True)
        self._cancel_requested = False
        self.task_title.setText(shown_title)
        self.task_state.setText("Running")
        self.task_state.setProperty("state", "busy")
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        self._task_started = time.monotonic()
        self.task_meta.setText("0s")
        self._timer.start()
        self._kilo_tool_titles.clear()
        self._kilo_task_cwd = str(root)
        self._kilo_task_title = shown_title
        self._kilo_replay_agent_open = False
        self._kilo_replay_user_open = False
        self._kilo_prompt_rendered = False
        if use_legacy:
            self._append_html(
                f"<b>You</b><br><pre style='white-space:pre-wrap'>{_esc(shown_title)}</pre>"
            )
            self._kilo_prompt_rendered = True
        interface = "Kilo CLI (legacy text)" if use_legacy else "Kilo ACP"
        self._append_html(
            f"<b>{interface}</b> v{_esc(status.version)} — {_esc(self._kilo_model_id())}<br>"
        )
        self.cancel_btn.setVisible(True)
        self.cancel_btn.setEnabled(True)
        self._set_status("Kilo CLI running..." if use_legacy else "Kilo ACP running...")
        self.activity.emit("start", "Kilo task started", self._kilo_model_id())

        session_id = (
            self._kilo_session_id
            if self._kilo_session_cwd == self._kilo_task_cwd
            else ""
        )
        replay_history = bool(session_id and self._kilo_resume_selected and not use_legacy)
        if replay_history:
            self.transcript.clear()
            self._kilo_replay_agent_open = False
            self._kilo_replay_user_open = False
        selected_model = self._kilo_model_id()
        try:
            config_note = self._ensure_kilo_ollama_config(root, selected_model)
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>"
                f"{_esc(f'Kilo config check failed: {type(exc).__name__}: {exc}')}</i><br>"
            )
            config_note = ""
        if config_note:
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>{_esc(config_note)}</i><br>"
            )

        # Connect + initialize off the GUI thread. The handshake blocks for up
        # to KiloACPClient.startup_timeout and used to freeze the whole window
        # on a cold send; ACPTransport is Future/thread based, so the client can
        # be driven from a worker thread. This send resumes from
        # _on_kilo_connect_ready once the connection is initialized.
        if self._kilo_acp_client is None:
            self._kilo_acp_client = KiloACPClient()
        if not self._kilo_acp_client.initialized:
            if self._kilo_connect_worker is not None:
                # A handshake is already in flight: keep this prompt in the box.
                self.input.setPlainText(shown_title)
                self._set_status("Connecting to Kilo...")
                return
            from aura.ui.widgets.chat_workers import _KiloConnectWorker

            self._kilo_connect_pending = (text, status, display_title, deferred)
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._set_status("Connecting to Kilo...")
            worker = _KiloConnectWorker(self._kilo_acp_client, str(root), self)
            worker.connected.connect(self._on_kilo_connect_ready)
            worker.failed.connect(self._on_kilo_connect_failed)
            worker.finished.connect(worker.deleteLater)
            self._kilo_connect_worker = worker
            worker.start()
            return

        worker = KiloWorker(
            self._kilo,
            self._kilo_acp_client,
            text,
            selected_model,
            str(root),
            session_id=session_id,
            replay_history=replay_history,
            auto_approve=self.kilo_auto_approve.isChecked(),
            approval_mode=(
                ""
                if self.kilo_auto_approve.isChecked()
                else str(getattr(getattr(self.state.config_service.config, "approval", None), "mode", "") or "")
            ),
            approval_auto_tools=tuple(
                getattr(getattr(self.state.config_service.config, "approval", None), "auto_approve_tools", ()) or ()
            ),
            approval_deny_patterns=tuple(
                getattr(getattr(self.state.config_service.config, "approval", None), "deny_patterns", ()) or ()
            ),
            legacy=use_legacy,
            deferred=deferred,
            raw_prompt=display_title or text,
            event_sink=self._dispatch_acp_event,
            mcp_servers=self._kilo_mcp_specs(root),
            parent=self,
        )
        worker.line.connect(self._on_kilo_line)
        worker.session_ready.connect(self._on_kilo_session_ready)
        worker.runtime_info.connect(self._on_kilo_runtime_info)
        worker.client_ready.connect(self._on_kilo_client_ready)
        worker.prompt_started.connect(self._on_kilo_prompt_started)
        worker.status.connect(self._on_kilo_status)
        worker.permission_requested.connect(self._on_kilo_permission)
        worker.permission_decided.connect(self._on_kilo_permission_decided)
        worker.finished_ok.connect(self._on_kilo_done)
        worker.failed.connect(self._on_kilo_failed)
        worker.finished.connect(self._cleanup_kilo_worker)
        worker.finished.connect(worker.deleteLater)
        self._kilo_worker = worker
        self.send_btn.setEnabled(False)
        worker.start()
    @Slot(object)
    def _dispatch_acp_event(self, event: ACPEvent) -> None:
        """Route ACP events to the GUI thread.

        The panel owns the client, so control calls (session replay, mode
        changes) stream through the same sink as a prompt turn. Permission
        requests are answered via the client's on_permission hook and never
        reach this sink.
        """
        if isinstance(event, PermissionRequest):
            return
        self.acp_event.emit(event)
    def _resolve_kilo_permission_inline(self, selected_option: ACPOption | None) -> None:
        request = self._pending_kilo_permission
        if request is None:
            return
        self._pending_kilo_permission = None
        self.approval_card.setVisible(False)
        self._kilo_approval_bar.setVisible(False)

        selected_id = selected_option.option_id if selected_option is not None else None
        worker = self._kilo_worker
        if worker is not None:
            try:
                worker.resolve_permission(request.request_id, selected_id)
            except RuntimeError as exc:
                self._append_html(f"<pre>[permission response error] {_esc(str(exc))}</pre>")
        self._audit_kilo_permission(request, selected_option)
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        self.activity.emit(
            "run" if approved else "fail",
            "Kilo permission answered",
            "Approved" if approved else "Denied",
        )
        self._set_status("Kilo running..." if approved else "Kilo permission denied")
    def _ensure_ide_session(self, root: Path, title: str = "") -> str:
        """Backing ``sessions`` row that owns Kilo tasks/audit for this workspace."""
        storage = self.state.storage
        if storage is None:
            return ""
        if (
            self._ide_session_id
            and self._ide_session_root == str(root)
            and storage.load_session(self._ide_session_id) is not None
        ):
            return self._ide_session_id
        record = SessionRecord(
            id=f"sess-{uuid.uuid4().hex[:12]}",
            workspace_root=str(root),
            mode="kilo",
            messages=[],
            updated_at=time.time(),
            title=title or "Kilo chat",
        )
        try:
            storage.save_session(record)
        except (OSError, sqlite3.Error):
            return ""
        self._ide_session_id = record.id
        self._ide_session_root = str(root)
        return record.id
    def _audit_kilo_permission(
        self, request: PermissionRequest, selected_option: ACPOption | None
    ) -> None:
        storage = self.state.storage
        root = Path(self._kilo_task_cwd) if self._kilo_task_cwd else self.state.workspace.root
        session_id = self._ide_session_id or (self._ensure_ide_session(root) if root else "")
        if storage is None or not session_id:
            self._append_html("<pre>[audit] No local storage is configured for this decision.</pre>")
            return
        approved = selected_option is not None and selected_option.kind in {
            "allow_once",
            "allow_always",
        }
        args = {
            "operation": request.operation,
            "tool_call_id": str(request.tool_call.get("toolCallId", "")),
        }
        result = {
            "decision": "approved" if approved else "denied",
            "option_id": selected_option.option_id if selected_option is not None else None,
        }
        try:
            storage.log_audit(session_id, "kilo_permission", args, result, approved)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(f"<pre>[audit error] {_esc(str(exc))}</pre>")
    def _auto_verify_settings(self) -> tuple[bool, int]:
        ai = self.state.config_service.config.ai
        autonomous = self._autonomous_enabled()
        enabled = bool(getattr(ai, "auto_verify", True)) or autonomous
        max_retries = max(0, int(getattr(ai, "auto_verify_max_retries", 3) or 0))
        if autonomous:
            max_retries = max(max_retries, 3)
        return enabled, max_retries
    def _maybe_auto_verify(self, code: int, stopped: bool) -> None:
        """After a completed Kilo turn with changes, run targeted tests.

        Failures trigger one compact auto follow-up (bounded by
        ``ai.auto_verify_max_retries`` and an identical-failure guard);
        see ``aura.core.verify_loop``. Never raises into the done handler.
        """
        try:
            if stopped or code != 0 or getattr(self, "_verify_running", False):
                return
            enabled, max_retries = self._auto_verify_settings()
            if not enabled or max_retries <= 0:
                return
            root = self.state.workspace.root
            if root is None:
                return
            # Scope verification to this task's changes when tracked; git
            # status is only a fallback (it also sees unrelated WIP).
            changed: list[str] = []
            try:
                records = self._change_tracker.list_changes(self._kilo_task_id or None)
                changed = [str(r.file_path) for r in records if getattr(r, "file_path", "")]
            except Exception:
                changed = []
            if not changed:
                changed = git_changed_paths(root)
            if not changed:
                self._verify_turns_without_change += 1
                if self._verify_turns_without_change >= self._verify_max_turns_without_change:
                    self._set_status("Auto-verify stalled: no changes detected")
                    self._verify_turns_without_change = 0
                return
            self._verify_turns_without_change = 0
            targets = derive_targeted_tests(changed, root)
            if not targets:
                # Nothing testable changed; the full-suite fallback would
                # exceed the verify timeout and report a bogus failure.
                self._set_status("Auto-verify: no targeted tests for changed files")
                return
            command = targeted_pytest_command(changed, root)
            self._verify_running = True
            self._set_status("Auto-verify: running targeted tests...")
            use_daemon = bool(
                getattr(self.state.config_service.config.ai, "test_daemon", True)
            )
            worker = _VerifyWorker(
                command, str(root), targets=targets, use_daemon=use_daemon, parent=self
            )
            worker.finished_with_result.connect(self._on_verify_finished)
            worker.finished.connect(worker.deleteLater)
            self._verify_worker = worker
            worker.start()
        except Exception:
            self._verify_running = False
    def set_lsp_diagnostics_provider(self, provider) -> None:
        """Install a callable returning live LSP diagnostics text (or '')."""
        self._lsp_diagnostics_provider = provider
    def _collect_lsp_diagnostics(self) -> str:
        provider = getattr(self, "_lsp_diagnostics_provider", None)
        if not callable(provider):
            return ""
        try:
            return str(provider() or "")
        except Exception:
            return ""
    @Slot(int, str, str)
    def _on_verify_finished(self, exit_code: int, command: str, output: str) -> None:
        self._verify_running = False
        if exit_code == -999:
            return
        try:
            _enabled, max_retries = self._auto_verify_settings()
            signature = failure_signature(output)
            retries_used = int(getattr(self, "_verify_retries", 0) or 0)
            action, reason = next_verify_action(
                exit_code=exit_code,
                retries_used=retries_used,
                max_retries=max_retries,
                signature=signature,
                last_signature=str(getattr(self, "_verify_last_signature", "") or ""),
            )
            if action == "pass":
                self._fix_verification_btn.setVisible(False)
                self._set_status("Auto-verify passed")
                # Update verification gate card
                if self._verification_gate:
                    self._verification_gate.set_result(True, exit_code, output, command)
                return
            compact = compact_failures(output)
            from aura.core.diagnostics import format_diagnostics, parse_diagnostics

            diag_text = format_diagnostics(parse_diagnostics(compact))
            if diag_text:
                compact = compact + "\n\nDiagnostics:\n" + diag_text
            lsp_text = self._collect_lsp_diagnostics()
            if lsp_text:
                compact = compact + "\n\nLSP diagnostics (open editors):\n" + lsp_text
            self._append_html(
                f"<pre>[auto-verify] {command} exited {exit_code}. "
                f"{'Retrying with Kilo...' if action == 'retry' else 'Showing manual fix.'}</pre>"
            )
            busy = self._kilo_worker is not None and self._kilo_worker.isRunning()
            if action == "stop" or busy:
                self._fix_verification_btn.setVisible(True)
                self.followup_bar.setVisible(True)
                self._set_status(reason or "Auto-verify failed")
                # Update verification gate card
                if self._verification_gate:
                    self._verification_gate.set_result(False, exit_code, output, command)
                return
            self._verify_retries = retries_used + 1
            self._verify_last_signature = signature
            # Reflection step: when approaching max retries, ask the model to
            # reason about what is blocked before the next fix attempt.
            reflection = ""
            if self._verify_retries >= max(1, max_retries - 1):
                reflection = (
                    "\n\nReflect on what is blocking progress: are you editing the "
                    "right files? Is the test target correct? Is there a "
                    "configuration or environment issue? State your plan before "
                    "making changes."
                )
            prompt = (
                "The verification gate reported failures. Fix the failing tests/lint "
                "issues below, then run the targeted tests again." + reflection + "\n\n" + compact
            )
            self._route_prompt(prompt, prompt)
        except Exception:
            self._verify_running = False
    def _maybe_title_session(self, session_id: str, *, shown_title: str = "") -> None:
        """Generate a session title after the turn completes, never mid-stream.

        Title/summary generation competes with the active reply for GPU budget;
        deferring it keeps first-token latency fast and avoids showing a half
        written title on the transcript header.
        """
        session_id = session_id or self._kilo_session_id
        if not session_id:
            return
        from aura.core.title_generation import maybe_generate_title

        maybe_generate_title(
            self.state.storage,
            session_id,
            shown_title,
            parent=self,
            on_done=lambda title: self._apply_session_title(session_id, title),
        )
    @Slot()
    def _cleanup_kilo_worker(self) -> None:
        if self._kilo_worker is not None:
            self._kilo_worker = None
            self._sync_kilo_session_actions()
        self._dequeue_next()
    def _dequeue_next(self) -> None:
        if self._kilo_worker is not None:
            return
        if not self._kilo_queue:
            self._update_queue_label()
            return
        next_task = self._kilo_queue.pop(0)
        self._update_queue_label()
        self._set_status("Running queued task")
        self._route_prompt(
            next_task["text"],
            next_task["full_prompt"],
            deferred=next_task.get("deferred"),
        )
    def _record_kilo_error(self, message: str) -> None:
        """Best-effort audit entry for Kilo-side failures; never raises."""
        storage = self.state.storage
        root = self.state.workspace.root
        session_id = self._ide_session_id or (self._ensure_ide_session(root) if root else "")
        if storage is None or not session_id:
            return
        try:
            storage.log_audit(
                session_id,
                "kilo_error",
                {"error": message[:500]},
            )
        except (OSError, sqlite3.Error):
            pass
    def _finalize_kilo_changes(
        self, task_state: str = "completed", failure_reason: str = ""
    ) -> None:
        if not self._kilo_task_id or self.state.workspace.root is None:
            return
        try:
            records = self._change_tracker.finalize_task(
                self._kilo_task_id,
                self.state.workspace.root,
                kilo_session_id=self._kilo_session_id,
                project_id=self._kilo_project_id,
            )
            storage = self.state.storage
            if storage is not None:
                task = storage.load_task(self._kilo_task_id)
                if task is not None:
                    now = time.time()
                    task.state = task_state
                    task.updated_at = now
                    task.completed_at = now
                    task.failure_reason = failure_reason
                    if task_state == "completed":
                        task.completion_summary = (
                            f"Detected {len(records)} changed file(s)."
                            if records
                            else "No filesystem changes detected."
                        )
                    elif task_state == "cancelled":
                        task.completion_summary = (
                            f"Cancelled after detecting {len(records)} changed file(s)."
                        )
                    else:
                        task.completion_summary = (
                            f"Failed after detecting {len(records)} changed file(s)."
                        )
                    storage.save_task(task)
            self.agent_changes_updated.emit()
            if records:
                self._append_html(
                    "<pre>[change review] "
                    f"Detected {len(records)} changed file(s). Open Changes to review.</pre>"
                )
                self.agent_files_changed.emit(records)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[change tracking error] {_esc(str(exc))}</pre>"
            )
    def _create_turn_checkpoint(self, task_state: str) -> None:
        """Create a git-based checkpoint for the current turn's changes."""
        if self.state.workspace.root is None:
            return
        try:
            root = Path(self.state.workspace.root)
            # Use git status to get changed files
            import subprocess
            result = subprocess.run(
                ["git", "diff", "--name-only"],
                cwd=root, capture_output=True, text=True, timeout=5
            )
            if result.returncode != 0:
                return
            changed_files = [f.strip() for f in result.stdout.splitlines() if f.strip()]
            if not changed_files:
                return

            # Create checkpoint using CheckpointManager
            data_dir = (
                self.state.storage.data_dir
                if self.state.storage
                else root / ".aura" / "checkpoints"
            )
            manager = CheckpointManager(data_dir)
            label = f"Turn: {self._kilo_task_title[:40]} ({task_state})"
            checkpoint_id = manager.create(label=label, project_root=root, files=changed_files)

            # Save metadata to storage
            if self.state.storage is not None:
                self.state.storage.save_checkpoint_meta(
                    checkpoint_id, str(root), label, len(changed_files)
                )

            # Add to checkpoint bar
            if self._checkpoint_bar:
                self._checkpoint_bar.setVisible(True)
                self._checkpoint_bar.add_checkpoint(
                    checkpoint_id, label, len(changed_files), time.time()
                )

            self._append_html(
                f"<i style='color:{self._tokens['success']}'>Checkpoint created: {_esc(label)}</i><br>"
            )
        except Exception:
            # Silently ignore checkpoint errors - they're non-critical
            pass
    def _shutdown_kilo_client(self) -> None:
        discovery = self._kilo_discovery_worker
        if discovery is not None and discovery.isRunning():
            discovery.wait(22000)
        self._kilo_discovery_worker = None
        for extra_worker in (self._kilo_control_worker,):
            if extra_worker is not None and extra_worker.isRunning():
                extra_worker.wait(5000)
        worker = self._kilo_worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            if not worker.wait(10000):
                if worker.client is not None:
                    worker.client.shutdown()
                self._kilo.cancel_current()
                worker.wait()
        client = self._kilo_acp_client
        self._kilo_acp_client = None
        if client is not None:
            client.shutdown()
    def _execute_active_plan(self) -> None:
        if self.is_running():
            return
        self._set_mode_label("Code")
        self.set_prefilled_prompt(
            "Implement the plan above step by step and verify your edits.",
            auto_send=True,
        )
    def _project_memory_root(self) -> str:
        root = getattr(self.state.workspace, "root", None)
        return str(root) if root else ""
    def _forget_project_memory(self, keyword: str) -> None:
        storage = self.state.storage
        root = self._project_memory_root()
        if storage is None or not root:
            self._add_bubble(
                "System", "Project memory needs a workspace and local storage.", kind="tool"
            )
            return
        removed = storage.forget_learned_facts(root, keyword.strip())
        self._add_bubble(
            "System",
            f"Forget {removed} learned fact(s)" + (f" matching '{keyword.strip()}'" if keyword.strip() else "") + ".",
            kind="tool",
        )
    def _new_worktree_agent_session(self) -> None:
        """Create an isolated git worktree and ask the shell to open it.

        Kilo sessions are cwd-scoped, so the worktree gets its own agent
        context, rules, and change tracking — the building block for
        parallel agent runs.
        """
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                raise RuntimeError("workspace is not a git repository")
        except Exception as exc:
            self._set_status(f"Worktree unavailable: {exc}")
            return
        name, ok = QInputDialog.getText(
            self,
            "New worktree agent session",
            "Session / branch name:",
            text="agent-task",
        )
        if not ok or not name.strip():
            return
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip()).strip("-") or "agent-task"
        target = Path(root) / ".worktrees" / slug
        try:
            git.add_worktree(target, branch=name.strip())
        except Exception as exc:
            self._set_status(f"Worktree failed: {exc}")
            return
        self._ensure_worktrees_ignored(Path(root))
        self._set_status(f"Worktree ready: .worktrees/{slug}")
        self.open_workspace_requested.emit(str(target))
    def _create_background_worktree(self, root: Path, title: str, run_id: str) -> Path | None:
        """Create an isolated ``.worktrees/bg-*`` checkout for a bg agent."""
        try:
            git = GitAdapter(str(root))
            if not git.is_repo():
                raise RuntimeError("workspace is not a git repository")
        except Exception as exc:
            self._set_status(f"Worktree unavailable: {exc}")
            return None
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", title.lower()).strip("-")[:32] or "task"
        branch = f"bg-{slug}-{run_id[:6]}"
        target = Path(root) / ".worktrees" / branch
        try:
            git.add_worktree(target, branch=branch)
        except Exception as exc:
            self._set_status(f"Worktree failed: {exc}")
            return None
        self._ensure_worktrees_ignored(Path(root))
        return target
    def _run_prompt_in_background(self, isolated: bool = False) -> None:
        """Spawn an independent ``kilo run`` process for the composer text.

        Unlike queued chat prompts this does not touch the ACP session: each
        run gets its own Kilo CLI process, so several background agents can
        work in parallel with the main chat agent. With ``isolated=True`` the
        agent runs inside a fresh git worktree branch instead of the main
        checkout.
        """
        raw_text = self.input.toPlainText().strip()
        if not raw_text:
            self._set_status("Nothing to run in background")
            return
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        run_id = uuid.uuid4().hex[:8]
        title = raw_text.splitlines()[0][:48]
        full_prompt = self._compose_prompt_with_attachments(raw_text)
        if self._autonomous_enabled():
            full_prompt = _AUTONOMOUS_PREAMBLE + full_prompt

        cwd = str(root)
        worktree: Path | None = None
        if isolated:
            worktree = self._create_background_worktree(Path(root), title, run_id)
            if worktree is None:
                return
            cwd = str(worktree)

        card = _BackgroundAgentCard(
            title,
            worktree=str(worktree) if worktree is not None else "",
            parent=self.chat_body,
        )
        card.open_requested.connect(self.open_workspace_requested.emit)
        if worktree is not None:
            card.append_line(f"[worktree] {worktree}")
        self._bg_agents[run_id] = {
            "worker": None,
            "verify_worker": None,
            "card": card,
            "cwd": cwd,
            "worktree": str(worktree) if worktree is not None else "",
            "retries": 0,
            "last_sig": "",
            "title": title,
            "prompt": full_prompt[:500],
        }
        card.cancel_requested.connect(lambda cid=run_id: self._cancel_bg_agent(cid))
        self.chat_layout.insertWidget(self.chat_layout.count() - 1, card)
        self._spawn_bg_worker(run_id, full_prompt)
        self._set_status(
            f"Background agent {run_id} started"
            + (f" in worktree {worktree.name}" if worktree is not None else "")
        )
        self._scroll_chat_to_bottom()
    def _spawn_bg_worker(self, run_id: str, prompt: str) -> None:
        """(Re)start the kilo-run worker for a background agent entry."""
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        card = entry["card"]
        worker = _BackgroundAgentWorker(
            prompt,
            model=self._kilo_model_id(),
            cwd=entry["cwd"],
            auto_approve=self.kilo_auto_approve.isChecked(),
            parent=self,
        )
        worker.line.connect(card.append_line)
        worker.finished_run.connect(
            lambda code, cid=run_id: self._on_bg_agent_done(cid, code)
        )
        worker.failed.connect(
            lambda msg, cid=run_id: self._on_bg_agent_failed(cid, msg)
        )
        worker.finished.connect(worker.deleteLater)
        entry["worker"] = worker
        worker.start()
        self._update_strip()
    @staticmethod
    def _bg_agent_running(entry: dict) -> bool:
        for key in ("worker", "verify_worker"):
            w = entry.get(key)
            running = getattr(w, "isRunning", None)
            if callable(running) and running():
                return True
        return False
    def _on_bg_agent_done(self, run_id: str, code: int) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["worker"] = None
        if code != 0:
            self._finish_bg_run(run_id, False, f"exit {code}")
            return
        self._maybe_verify_bg_run(run_id)
    def _on_bg_agent_failed(self, run_id: str, message: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["worker"] = None
        entry["card"].append_line(f"[error] {message}")
        self._finish_bg_run(run_id, False, "failed")
    def _maybe_verify_bg_run(self, run_id: str) -> None:
        """Run the targeted-test gate after a background agent finishes."""
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        card = entry["card"]
        enabled, max_retries = self._auto_verify_settings()
        if not enabled or max_retries <= 0:
            self._finish_bg_run(run_id, True, "done")
            return
        cwd = entry["cwd"]
        changed = git_changed_paths(cwd)
        if not changed:
            self._finish_bg_run(run_id, True, "done (no changes to verify)")
            return
        targets = derive_targeted_tests(changed, cwd)
        if not targets:
            self._finish_bg_run(run_id, True, "done (no targeted tests)")
            return
        command = targeted_pytest_command(changed, cwd)
        card.set_status("verifying…")
        use_daemon = bool(
            getattr(self.state.config_service.config.ai, "test_daemon", True)
        )
        worker = _VerifyWorker(command, cwd, targets=targets, use_daemon=use_daemon, parent=self)
        worker.finished_with_result.connect(
            lambda code, cmd, out, rid=run_id: self._on_bg_verify_done(rid, code, cmd, out)
        )
        worker.finished.connect(worker.deleteLater)
        entry["verify_worker"] = worker
        worker.start()
        self._update_strip()
    def _on_bg_verify_done(self, run_id: str, exit_code: int, command: str, output: str) -> None:
        entry = self._bg_agents.get(run_id)
        if entry is None:
            return
        entry["verify_worker"] = None
        self._update_strip()
        card = entry["card"]
        if exit_code == -999:
            self._finish_bg_run(run_id, False, "stopped")
            return
        if exit_code == 0:
            self._finish_bg_run(run_id, True, "done — tests pass")
            return
        _enabled, max_retries = self._auto_verify_settings()
        signature = failure_signature(output)
        action, reason = next_verify_action(
            exit_code=exit_code,
            retries_used=int(entry["retries"]),
            max_retries=max_retries,
            signature=signature,
            last_signature=str(entry["last_sig"] or ""),
        )
        if action == "stop":
            card.append_line(f"[verify] {command} failed — {reason}")
            self._finish_bg_run(run_id, False, reason or "verification failed")
            return
        entry["retries"] = int(entry["retries"]) + 1
        entry["last_sig"] = signature
        card.set_status(f"self-heal {entry['retries']}/{max_retries}…")
        prompt = (
            "A previous agent run changed files but the verification gate "
            "reported failures. Fix the failing tests, then re-run the "
            "targeted tests.\n\n" + compact_failures(output)
        )
        if self._autonomous_enabled():
            prompt = _AUTONOMOUS_PREAMBLE + prompt
        self._spawn_bg_worker(run_id, prompt)
    def _finish_bg_run(self, run_id: str, ok: bool, detail: str) -> None:
        entry = self._bg_agents.pop(run_id, None)
        if entry is None:
            return
        card = entry["card"]
        card.set_status(detail)
        card.finish(ok, detail)
        self._set_status(f"Background agent {run_id} {detail}")
        self.activity.emit(
            "done" if ok else "fail", f"Background agent {run_id}", detail[:160]
        )
        self._audit_bg_run(run_id, entry, ok, detail)
        self._update_strip()
        self._scroll_chat_to_bottom()
    def _audit_bg_run(self, run_id: str, entry: dict, ok: bool, detail: str) -> None:
        """Record a finished background agent run in the session audit log."""
        storage = self.state.storage
        cwd = str(entry.get("cwd") or "")
        if storage is None or not cwd:
            return
        session_id = self._ide_session_id
        if not session_id or self._ide_session_root != cwd:
            session_id = self._ensure_ide_session(Path(cwd))
        if not session_id:
            return
        try:
            storage.log_audit(
                session_id,
                "background_agent",
                {
                    "run_id": run_id,
                    "title": str(entry.get("title") or ""),
                    "prompt": str(entry.get("prompt") or ""),
                    "cwd": cwd,
                    "worktree": str(entry.get("worktree") or ""),
                    "retries": int(entry.get("retries") or 0),
                    "autonomous": self._autonomous_enabled(),
                },
                {"ok": ok, "detail": detail},
                approved=ok,
            )
        except (OSError, sqlite3.Error):
            pass
    @staticmethod
    def _ensure_worktrees_ignored(root: Path) -> None:
        ignore = root / ".gitignore"
        try:
            text = ignore.read_text(encoding="utf-8", errors="replace") if ignore.is_file() else ""
            if ".worktrees/" not in text.splitlines():
                with ignore.open("a", encoding="utf-8") as handle:
                    if text and not text.endswith("\n"):
                        handle.write("\n")
                    handle.write(".worktrees/\n")
        except OSError:
            pass
    def _finish_task(self, state: str, detail: str = "") -> None:
        self._timer.stop()
        self._hide_streaming_indicator()
        self._cancel_requested = False
        if self._task_started is not None:
            self.task_meta.setText(f"{int(time.monotonic() - self._task_started)}s")
        self.task_state.setText(state)
        chip_state = {"Completed": "done", "Stopped": "warn"}.get(state, "fail")
        self.task_state.setProperty("state", chip_state)
        self.task_state.style().unpolish(self.task_state)
        self.task_state.style().polish(self.task_state)
        activity_state = {"Completed": "done", "Stopped": "wait", "Failed": "fail"}.get(state, "info")
        self.activity.emit(activity_state, state, detail)
        self.followup_bar.setVisible(state == "Completed")
    def _on_verification_rerun(self) -> None:
        """Handle verification re-run request."""
        self._fix_verification_btn.click()
