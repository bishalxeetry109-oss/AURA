"""ChatPanel Kilo task mixin: coding-task and Kilo ACP task start."""

from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from pathlib import Path

from aura.integrations.kilo_acp import KiloACPClient
from aura.integrations.kilo_cli import KiloStatus
from aura.storage.db import TaskRecord
from aura.ui.qt import QFileDialog, QMessageBox
from aura.ui.theme.tokens import active_tokens
from aura.ui.widgets.chat_panel_ui import _esc
from aura.ui.widgets.chat_workers import KiloWorker


class ChatPanelKiloTaskMixin:
    def _start_coding_task(
        self,
        *,
        root,
        title: str,
        request_summary: str,
        conversation_id: str = "",
    ) -> None:
        from aura.core.coding_tasks import CodingTaskState

        try:
            service = self._coding_task_service()
            task = service.create_task(
                task_id=str(getattr(self, "_kilo_task_id", "") or ""),
                workspace_root=str(root),
                conversation_id=conversation_id,
                session_id=str(getattr(self, "_kilo_session_id", "") or ""),
                title=title,
                request_summary=request_summary,
            )
            if task.state is CodingTaskState.CREATED:
                service.transition(task.task_id, CodingTaskState.QUEUED)
                service.transition(task.task_id, CodingTaskState.INSPECTING)
            self._update_coding_task_label(task.state.value)
        except Exception:
            pass

    def _start_kilo_task(
        self,
        text: str,
        status: KiloStatus,
        *,
        display_title: str | None = None,
        deferred: object | None = None,
        proposal_retry: bool = False,
    ) -> None:
        if getattr(self, "_kilo_shutting_down", False):
            self._set_status("Shutting down")
            return
        client = self._kilo_acp_client
        if (client is None or not client.initialized) and self._kilo_connect_worker is not None:
            # A handshake is already in flight: keep this prompt in the box
            # instead of printing a second banner and overwriting the pending send.
            self.input.setPlainText((display_title or text).strip())
            self._set_status("Connecting to Kilo...")
            return
        if not proposal_retry:
            self._proposal_retry_attempted = False
            self._proposal_retry_available = False
            self._proposal_retry_prompt = ""
            self._proposal_lifecycle_state = "generating"
        shown_title = (display_title or text).strip()
        self._last_prompt = shown_title
        self._kilo_turn_started_at = time.time()
        self._kilo_last_error = ""
        self._kilo_timeout_stage = ""
        self._kilo_prompt_budget = {}
        self._kilo_resource_plan = {}
        self._kilo_assistant_json_warnings = 0
        self._kilo_tool_execution_result = ""
        self._kilo_files_inspected = []
        self._kilo_structured_tool_support = ""
        self._kilo_final_outcome = ""
        self._kilo_last_permission = ""
        self._kilo_tool_schema_count = 0
        self._kilo_tool_schema_tokens = 0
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
        if (
            selected_model.startswith("ollama/")
            and not proposal_retry
            and not getattr(self, "_kilo_skip_config_sync", False)
        ):
            try:
                from aura.ai.model_compatibility import (
                    capability_gate,
                    prompt_requires_tools,
                    selection_warning,
                )

                cap, cap_state = self._kilo_model_capability_record(selected_model)
                cfg_ai = self.state.config_service.config.ai
                warning = selection_warning(
                    selected_model,
                    capability_state=cap_state,
                    failure_reason=str(getattr(cap, "failure_reason", "") or ""),
                )
                if warning and bool(getattr(cfg_ai, "warn_unverified_local_model", True)):
                    self._append_html(
                        f"<i style='color:{self._tokens['warning']}'>{_esc(warning)}</i><br>"
                    )
                decision = capability_gate(
                    selected_model,
                    state=cap_state,
                    requires_tools=prompt_requires_tools(shown_title),
                    allow_unverified=bool(
                        getattr(cfg_ai, "allow_unverified_tool_models", False)
                    ),
                    failure_reason=str(getattr(cap, "failure_reason", "") or ""),
                )
                if decision.requires_acknowledgement and not self._acknowledge_local_model_tools(
                    decision.warning or warning, shown_title
                ):
                    self.input.setPlainText(shown_title)
                    self.send_btn.setEnabled(True)
                    self._set_status("Model not verified for tools")
                    return
            except Exception:
                pass
        continuation_context = getattr(self, "_continuation_context", None)
        if (
            continuation_context
            and getattr(self, "_continuation_task_id", "") == str(getattr(self, "_kilo_task_id", "") or "")
        ):
            try:
                from aura.core.acp_session_registry import continuation_context_prefix

                prefix = continuation_context_prefix(continuation_context)
                if prefix:
                    text = prefix + "\n\nUser continuation request:\n" + text
            except Exception:
                pass
            self._continuation_context = None
        if not proposal_retry:
            text = self._apply_mode_contract(text)
        try:
            text, self._kilo_prompt_budget = self._fit_prompt_to_budget(
                text, shown_title, selected_model
            )
        except Exception as exc:
            self._append_html(
                f"<i style='color:{self._tokens['warning']}'>{_esc(str(exc))}</i><br>"
            )
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            self._set_status("Prompt exceeds context budget")
            return
        if self._kilo_prompt_budget.get("warnings"):
            self._append_html(
                f"<i style='color:{self._tokens['text_muted']}'>"
                f"{_esc(self._kilo_prompt_budget['warnings'][0])}</i><br>"
            )
        if selected_model.startswith("ollama/"):
            wanted = selected_model.removeprefix("ollama/")
            if self._needs_ollama_probe(wanted):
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
        if root is None and not proposal_retry:
            chosen = QFileDialog.getExistingDirectory(
                self, "Open a Project Folder", str(Path.home())
            )
            if chosen:
                self.open_workspace_requested.emit(chosen)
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
        try:
            root_ok = Path(root).is_dir()
        except OSError:
            root_ok = False
        if not root_ok:
            self._append_html(
                f"<i style='color:{self._tokens['error']}'>The active workspace is no longer "
                "available, so nothing was sent. Open a valid folder and try again.</i><br>"
            )
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            self._set_status("Workspace unavailable")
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
            warn_color = str(active_tokens().get("warning") or "#d8a54a")
            self._append_html(
                f"<i style='color:{warn_color}'>auto-approve enabled: Kilo will run file and command tools "
                "without per-action approval. Working directory: "
                f"{_esc(str(root))}.</i><br>"
            )
        coordinator = getattr(self.state, "agent_coordinator", None)
        if not proposal_retry:
            self._release_coordinator_task()
            self._kilo_task_id = uuid.uuid4().hex[:12]
            if coordinator is not None:
                try:
                    coordinator.cancel_helpers_by_role("ghost_text")
                except Exception:
                    pass
                try:
                    coordinator.register_task(
                        self._kilo_task_id,
                        session_id=self._kilo_session_id,
                        cwd=str(root),
                        model=selected_model,
                    )
                except Exception:
                    pass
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
            self._start_coding_task(
                root=root,
                title=shown_title,
                request_summary=text,
                conversation_id=ide_session_id,
            )
        if self._kilo_session_root != str(root):
            self._refresh_kilo_session_choices()
        self.input.clear()
        self.plan_card.setVisible(False)
        self._active_thought = None
        self._active_assistant = None
        self._active_trace = None
        if getattr(self, "_active_fanout", None) is not None:
            self._active_fanout.clear()
            self._active_fanout.setVisible(False)
        self._kilo_running_tools = {}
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
        task = self._coding_task_service().get(str(getattr(self, "_kilo_task_id", "") or ""))
        if task is not None:
            self._update_coding_task_label(task.state.value)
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
        if selected_model.startswith("ollama/"):
            unloaded = self._unload_other_ollama_models(selected_model.removeprefix("ollama/"))
            if unloaded:
                self._append_html(
                    f"<i style='color:{self._tokens['text_muted']}'>"
                    f"Unloaded other Ollama models to free memory: {_esc(', '.join(unloaded))}</i><br>"
                )
        if not getattr(self, "_kilo_skip_config_sync", False):
            try:
                config_note = self._ensure_kilo_ollama_config(root, selected_model)
                if config_note or selected_model.startswith("ollama/"):
                    # The local model is picked in the UI; keep the project Kilo
                    # config in sync so ACP can resolve the model and receives a
                    # compact local-agent prompt that fits a small context.
                    config_note = self._write_kilo_ollama_config(root, selected_model) or config_note
                policy_note = self._ensure_reviewed_kilo_agent(root)
                if policy_note:
                    config_note = f"{config_note}; {policy_note}" if config_note else policy_note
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
            self._refresh_kilo_client_for_config(root)
        else:
            self._kilo_client_config_fingerprint = self._kilo_config_fingerprint(root)

        # Connect + initialize off the GUI thread. The handshake blocks for up
        # to KiloACPClient.startup_timeout and used to freeze the whole window
        # on a cold send; ACPTransport is Future/thread based, so the client can
        # be driven from a worker thread. This send resumes from
        # _on_kilo_connect_ready once the connection is initialized.
        if self._kilo_acp_client is None:
            try:
                binary = str(self.state.config_service.config.kilo.binary or "kilo")
            except Exception:
                binary = "kilo"
            self._kilo_acp_client = KiloACPClient(binary=binary)
        if not self._kilo_acp_client.initialized:
            from aura.ui.widgets.chat_workers import _KiloConnectWorker

            self._kilo_connect_pending = (text, status, display_title, deferred)
            self.input.clear()
            self.send_btn.setEnabled(False)
            self._set_agent_phase("connecting")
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
            mode=self._kilo_mode_id(),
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
            coordinator=coordinator,
            task_id=self._kilo_task_id,
            parent=self,
        )
        worker.line.connect(self._on_kilo_line)
        worker.session_ready.connect(self._on_kilo_session_ready)
        worker.runtime_info.connect(self._on_kilo_runtime_info)
        worker.client_ready.connect(self._on_kilo_client_ready)
        worker.prompt_started.connect(self._on_kilo_prompt_started)
        worker.phase.connect(self._set_agent_phase)
        worker.status.connect(self._on_kilo_status)
        worker.permission_requested.connect(self._on_kilo_permission)
        worker.permission_decided.connect(self._on_kilo_permission_decided)
        worker.finished_ok.connect(self._on_kilo_done)
        worker.failed.connect(self._on_kilo_failed)
        worker.finished.connect(self._cleanup_kilo_worker)
        worker.finished.connect(worker.deleteLater)
        self._kilo_worker = worker
        self._register_kilo_session(worker, root, selected_model)
        self.send_btn.setEnabled(False)
        worker.start()
