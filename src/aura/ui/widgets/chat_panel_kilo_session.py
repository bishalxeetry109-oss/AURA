"""ChatPanel Kilo session mixin: discovery, connect handshake, sessions, mode entry."""

from __future__ import annotations

import os
from pathlib import Path

from aura.ui.widgets.chat_panel_ui import _esc
from aura.ui.widgets.chat_workers import KiloDiscoveryWorker, _KiloControlWorker


class ChatPanelKiloSessionMixin:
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
            # Temperature/context/keep-alive write into the project Kilo config
            # for the next local task, so the parameter bar stays available.
            self.params_btn.setVisible(True)
            self._params_bar.setVisible(self.params_btn.isChecked())
        self._update_route_chip()
        self._update_placeholder()
        self._refresh_kilo_session_choices()
        self._start_kilo_discovery()

    def _prewarm_kilo_client(self) -> bool:
        """Start the Kilo ACP handshake ahead of the first send.

        The first prompt otherwise pays the process start + initialize +
        session setup cost (~8-35 s). Prewarming runs the same connect worker
        used by a send, so a prompt sent during warmup is held and resumed by
        ``_on_kilo_connect_ready``.
        """
        kilo_cfg = getattr(self.state.config_service.config, "kilo", None)
        if not bool(getattr(kilo_cfg, "prewarm", True)):
            return False
        if os.environ.get("PYTEST_CURRENT_TEST") and not getattr(
            self, "_kilo_prewarm_force", False
        ):
            return False
        if getattr(self, "_kilo_shutting_down", False) or self.is_running():
            return False
        if self._kilo_connect_worker is not None or self._kilo_acp_client is not None:
            return False
        root = self.state.workspace.root
        if root is None:
            return False
        try:
            model_id = self._routed_kilo_model_id()
            if model_id:
                self._sync_kilo_project_config(Path(root), model_id)
        except Exception:
            pass
        try:
            binary = str(self.state.config_service.config.kilo.binary or "kilo")
        except Exception:
            binary = "kilo"
        from aura.integrations.kilo_acp import KiloACPClient
        from aura.ui.widgets.chat_workers import _KiloConnectWorker

        client = KiloACPClient(binary=binary)
        self._kilo_acp_client = client
        # The prewarmed process was started from the config we just synced;
        # remember its fingerprint so the first send reuses it instead of
        # cycling the ACP client and paying the whole handshake again.
        self._kilo_client_config_fingerprint = self._kilo_config_fingerprint(Path(root))
        worker = _KiloConnectWorker(client, str(root), self)
        cwd = str(root)
        self._kilo_prewarm_cwd = cwd
        worker.prepare = lambda: client.ensure_session("", cwd)
        worker.connected.connect(
            lambda _ready, w=worker: self._on_kilo_connect_ready(_ready, w)
        )
        worker.failed.connect(
            lambda err, w=worker: self._on_kilo_connect_failed(err, w)
        )
        worker.finished.connect(worker.deleteLater)
        self._kilo_connect_worker = worker
        worker.start()
        return True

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

    def _on_kilo_connect_ready(self, _client: object, worker: object | None = None) -> None:
        if worker is not None and getattr(self, "_kilo_connect_worker", None) is not worker:
            return
        self._kilo_connect_worker = None
        self._mark_turn_span("connected")
        self._adopt_prepared_kilo_session(worker)
        pending = self._kilo_connect_pending
        self._kilo_connect_pending = None
        self.send_btn.setEnabled(True)
        if pending is None:
            return
        text, status, display_title, deferred = pending
        # Config and client were already prepared for this send; re-writing
        # them now trips Kilo's own config normalisation and needlessly
        # discards the freshly connected client.
        self._kilo_skip_config_sync = True
        try:
            self._start_kilo_task(text, status, display_title=display_title, deferred=deferred)
        finally:
            self._kilo_skip_config_sync = False

    def _adopt_prepared_kilo_session(self, worker: object | None) -> None:
        """Reuse the session created during prewarm so the first send skips session/new."""
        prepared = getattr(worker, "prepared", None)
        if not isinstance(prepared, dict) or self._kilo_session_id:
            return
        session_id = str(prepared.get("sessionId") or prepared.get("id") or "")
        cwd = str(getattr(self, "_kilo_prewarm_cwd", "") or "")
        root = str(self.state.workspace.root or "")
        if not session_id or not cwd or cwd != root:
            return
        self._kilo_session_id = session_id
        self._kilo_session_cwd = cwd

    def _on_kilo_connect_failed(self, err: str, worker: object | None = None) -> None:
        if worker is not None and getattr(self, "_kilo_connect_worker", None) is not worker:
            return
        self._kilo_connect_worker = None
        pending = self._kilo_connect_pending
        self._kilo_connect_pending = None
        self._kilo_acp_client = None
        self._release_coordinator_task(state="failed")
        self._kilo_task_id = ""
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

    def _cleanup_kilo_discovery(self) -> None:
        self._kilo_discovery_worker = None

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
        close_all = getattr(self, "_kilo_close_all_action", None)
        if close_all is not None:
            open_records = [
                r
                for r in getattr(self, "_kilo_saved_records", [])
                if getattr(r, "status", "idle") != "closed"
            ]
            close_all.setEnabled(
                bool(
                    self._kilo_acp_client is not None
                    and self._kilo_acp_client.initialized
                    and caps
                    and caps.close_session
                    and not self.is_running()
                    and self._kilo_control_worker is None
                    and open_records
                )
            )

    def close_all_kilo_sessions(self) -> None:
        client = self._kilo_acp_client
        if not client or self._kilo_control_worker is not None or self.is_running():
            return
        ids = [
            r.session_id
            for r in getattr(self, "_kilo_saved_records", [])
            if getattr(r, "status", "idle") != "closed" and getattr(r, "session_id", "")
        ]
        if not ids:
            self._set_status("No open Kilo sessions")
            return
        self._kilo_close_queue = ids
        self._set_status(f"Closing {len(ids)} Kilo session{'s' if len(ids) != 1 else ''}…")
        self._start_next_kilo_close()

    def _start_next_kilo_close(self) -> None:
        client = self._kilo_acp_client
        queue = list(getattr(self, "_kilo_close_queue", []))
        if client is None or not queue or self._kilo_control_worker is not None:
            return
        sid = queue.pop(0)
        self._kilo_close_queue = queue
        worker = _KiloControlWorker(
            "close_all",
            lambda target=sid: (client.close_session(target), target)[1],
            self,
        )
        worker.completed.connect(self._on_kilo_control_ok)
        worker.failed.connect(self._on_kilo_control_failed)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(self._cleanup_kilo_control)
        worker.finished.connect(self._after_kilo_close_finished)
        self._kilo_control_worker = worker
        worker.start()

    def _after_kilo_close_finished(self) -> None:
        if getattr(self, "_kilo_close_queue", None):
            self._start_next_kilo_close()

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
