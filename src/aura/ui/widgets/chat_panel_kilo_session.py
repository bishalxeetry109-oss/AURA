"""ChatPanel Kilo session mixin: discovery, connect handshake, sessions, mode entry."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from aura.ui.qt import QApplication, QObject, Qt, QTimer, Signal
from aura.ui.widgets.chat_panel_ui import _esc
from aura.ui.widgets.chat_workers import (
    KiloDiscoveryWorker,
    _KiloControlWorker,
    _KiloPrefixWarmWorker,
)

_KILO_EVICTION_WATCH_INTERVAL_MS = 30_000
_KILO_MODEL_PROBE_FRESH_SECONDS = 10.0
_KILO_MODEL_PROBE_TIMEOUT_MS = 2500
_KILO_COMPACTION_MIN_TOKENS = 3000
_KILO_COMPACTION_DROP_RATIO = 0.6


class _ModelEvictionRelay(QObject):
    """Carries the off-thread /api/ps answer back to the GUI thread."""

    checked = Signal(bool)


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
            self._maybe_start_kilo_prefix_warm()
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

    def _maybe_start_kilo_prefix_warm(self) -> None:
        """Warm Ollama's KV prefix with Kilo's system prompt and tool schema.

        Without this the first user turn of a session pays the full ~4k-token
        prefill; a discarded ACP session with a one-word prompt populates the
        cache so the real turn starts from the warm prefix instead.
        """
        if getattr(self, "_kilo_shutting_down", False) or self.is_running():
            return
        if os.environ.get("PYTEST_CURRENT_TEST") and not getattr(
            self, "_kilo_prewarm_force", False
        ):
            return
        if getattr(self, "_kilo_prefix_warm_worker", None) is not None:
            return
        if getattr(self, "_kilo_connect_worker", None) is not None:
            return
        client = getattr(self, "_kilo_acp_client", None)
        if client is None or not getattr(client, "initialized", False):
            return
        try:
            model_id = str(self._routed_kilo_model_id() or "")
        except Exception:
            return
        if not model_id.startswith("ollama/"):
            return
        root = self.state.workspace.root
        if root is None:
            return
        try:
            mode = str(self._kilo_mode_id() or "")
        except Exception:
            mode = ""
        worker = _KiloPrefixWarmWorker(
            client, str(root), model_id, mode=mode, parent=self
        )
        worker.finished.connect(self._on_kilo_prefix_warm_finished)
        self._kilo_prefix_warm_worker = worker
        self._kilo_prefix_warm_model = model_id
        self._kilo_prefix_warm_mode = mode
        self._kilo_prefix_warm_cwd = str(root)
        self._kilo_prefix_warm_started_at = time.monotonic()
        self._kilo_status_before_warm = str(getattr(self, "_status_text", "") or "")
        try:
            self._set_status(self._kilo_warming_status_text())
            timer = QTimer(self)
            timer.setInterval(1000)
            timer.timeout.connect(self._update_kilo_warming_status)
            timer.start()
            self._kilo_warm_status_timer = timer
        except Exception:
            pass
        worker.start()
        self._ensure_kilo_eviction_watch()

    def _kilo_warming_status_text(self) -> str:
        started = float(getattr(self, "_kilo_prefix_warm_started_at", 0.0) or 0.0)
        elapsed = int(time.monotonic() - started) if started else 0
        return "Warming local model..." if elapsed < 1 else f"Warming local model... {elapsed}s"

    def _update_kilo_warming_status(self) -> None:
        if str(getattr(self, "_status_text", "") or "").startswith("Warming local model"):
            try:
                self._set_status(self._kilo_warming_status_text())
            except Exception:
                pass

    def _kilo_prefix_warm_ttl_seconds(self) -> float:
        """How long the warmed prefix survives: Ollama's model keep-alive."""
        try:
            config = getattr(self.state, "config_service", None)
            ai = getattr(getattr(config, "config", None), "ai", None)
            raw = str(getattr(ai, "ollama_keep_alive", "1h") or "1h").strip().lower()
        except Exception:
            raw = "1h"
        if not raw or raw in {"-1", "forever"}:
            return 0.0
        unit = raw[-1] if raw[-1].isalpha() else "s"
        try:
            value = float(raw[:-1] if raw[-1].isalpha() else raw)
        except ValueError:
            return 0.0
        factor = {"s": 1.0, "m": 60.0, "h": 3600.0}.get(unit, 0.0)
        if factor <= 0 or value <= 0:
            return 0.0
        return value * factor

    def _on_kilo_app_state_changed(self, state: object) -> None:
        """Re-warm the prefix after the app was away past the keep-alive window.

        Ollama unloads the model (and its KV prefix cache) once keep-alive
        expires, so a turn after a long break would pay the cold prefill again.
        """
        now = time.monotonic()
        if state != Qt.ApplicationState.ApplicationActive:
            if not getattr(self, "_kilo_app_inactive_at", 0.0):
                self._kilo_app_inactive_at = now
            return
        inactive_at = float(getattr(self, "_kilo_app_inactive_at", 0.0) or 0.0)
        self._kilo_app_inactive_at = 0.0
        if not inactive_at:
            return
        ttl = self._kilo_prefix_warm_ttl_seconds()
        if ttl <= 0 or (now - inactive_at) < ttl:
            return
        self._maybe_start_kilo_prefix_warm()

    def _on_kilo_prefix_warm_finished(self) -> None:
        self._kilo_prefix_warm_worker = None
        self._kilo_model_loaded_at = time.monotonic()
        timer = getattr(self, "_kilo_warm_status_timer", None)
        self._kilo_warm_status_timer = None
        if timer is not None:
            try:
                timer.stop()
                timer.deleteLater()
            except Exception:
                pass
        previous_status = str(getattr(self, "_kilo_status_before_warm", "") or "")
        self._kilo_status_before_warm = ""
        pending = getattr(self, "_kilo_prefix_warm_pending", None)
        if pending is not None:
            self._kilo_prefix_warm_pending = None
            text, status, display_title, deferred = pending
            self._start_kilo_task(
                text, status, display_title=display_title, deferred=deferred
            )
            return
        if str(getattr(self, "_status_text", "") or "").startswith("Warming local model"):
            try:
                self._set_status(previous_status or "Ready")
            except Exception:
                pass
        try:
            model_id = str(self._routed_kilo_model_id() or "")
            mode = str(self._kilo_mode_id() or "")
        except Exception:
            return
        root = self.state.workspace.root
        if not model_id:
            return
        if (
            model_id != getattr(self, "_kilo_prefix_warm_model", "")
            or mode != getattr(self, "_kilo_prefix_warm_mode", "")
            or str(root or "") != getattr(self, "_kilo_prefix_warm_cwd", "")
        ):
            self._maybe_start_kilo_prefix_warm()

    def _ensure_kilo_eviction_watch(self) -> None:
        """Start the idle guard that re-warms after Ollama drops the model."""
        if getattr(self, "_kilo_evict_watch_timer", None) is not None:
            return
        relay = _ModelEvictionRelay(self)
        relay.checked.connect(self._on_kilo_eviction_checked)
        self._kilo_evict_relay = relay
        try:
            timer = QTimer(self)
            timer.setInterval(_KILO_EVICTION_WATCH_INTERVAL_MS)
            timer.timeout.connect(self._check_kilo_model_eviction)
            timer.start()
            self._kilo_evict_watch_timer = timer
        except Exception:
            pass

    def _check_kilo_model_eviction(self) -> None:
        """Ask Ollama whether the warmed model is still loaded (off the GUI thread)."""
        if getattr(self, "_kilo_shutting_down", False) or self.is_running():
            return
        if getattr(self, "_kilo_prefix_warm_worker", None) is not None:
            return
        if getattr(self, "_kilo_evict_check_thread", None) is not None:
            return
        client = getattr(self, "_kilo_acp_client", None)
        if client is None or not getattr(client, "initialized", False):
            return
        try:
            if QApplication.instance().applicationState() != Qt.ApplicationState.ApplicationActive:
                return
        except Exception:
            pass
        try:
            model_id = str(self._routed_kilo_model_id() or "")
        except Exception:
            return
        if not model_id.startswith("ollama/"):
            return
        thread = threading.Thread(
            target=self._probe_kilo_model_eviction,
            args=(model_id, self._ollama_base_url()),
            daemon=True,
            name="kilo-evict-watch",
        )
        self._kilo_evict_check_thread = thread
        thread.start()

    def _probe_kilo_model_eviction(self, model_id: str, base_url: str) -> None:
        loaded = True
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            profile = OllamaRuntimeManager(base_url).runtime_profile(model_id)
            loaded = bool(profile.get("model_loaded"))
            observed = profile.get("observed_context")
            expected = profile.get("expected_context")
            if loaded and isinstance(observed, int) and isinstance(expected, int) and observed != expected:
                loaded = False
        except Exception:
            loaded = True
        relay = getattr(self, "_kilo_evict_relay", None)
        if relay is not None:
            try:
                relay.checked.emit(loaded)
            except RuntimeError:
                pass

    def _on_kilo_eviction_checked(self, loaded: bool) -> None:
        self._kilo_evict_check_thread = None
        if loaded:
            self._kilo_model_loaded_at = time.monotonic()
            if getattr(self, "_kilo_send_probe_pending", None) is not None:
                self._resume_pending_kilo_send()
            return
        self._kilo_model_loaded_at = 0.0
        pending = getattr(self, "_kilo_send_probe_pending", None)
        if pending is not None:
            self._kilo_send_probe_pending = None
            self._kilo_prefix_warm_pending = pending
        self._maybe_start_kilo_prefix_warm()
        if pending is not None and getattr(self, "_kilo_prefix_warm_worker", None) is None:
            # The warm could not start (guard or no client): never strand the send.
            self._kilo_prefix_warm_pending = None
            self._kilo_send_probe_bypass = True
            try:
                text, status, display_title, deferred = pending
                self._start_kilo_task(
                    text, status, display_title=display_title, deferred=deferred
                )
            finally:
                self._kilo_send_probe_bypass = False

    def _needs_kilo_send_probe(self) -> bool:
        """True when the local model's residency has not been confirmed recently."""
        if os.environ.get("PYTEST_CURRENT_TEST") and not getattr(
            self, "_kilo_send_probe_force", False
        ):
            return False
        client = getattr(self, "_kilo_acp_client", None)
        if client is None or not getattr(client, "initialized", False):
            return False
        try:
            model_id = str(self._routed_kilo_model_id() or "")
        except Exception:
            return False
        if not model_id.startswith("ollama/"):
            return False
        confirmed = float(getattr(self, "_kilo_model_loaded_at", 0.0) or 0.0)
        return (time.monotonic() - confirmed) >= _KILO_MODEL_PROBE_FRESH_SECONDS

    def _park_kilo_send_for_probe(
        self, text: str, status: object, display_title: str | None, deferred: object | None
    ) -> None:
        """Hold a send behind a fast /api/ps check so an evicted model is re-warmed first."""
        shown = (display_title or text).strip()
        if getattr(self, "_kilo_send_probe_pending", None) is not None:
            self.input.setPlainText(shown)
            self._set_status("Checking local model...")
            return
        self._kilo_send_probe_pending = (text, status, display_title, deferred)
        self.input.clear()
        self.send_btn.setEnabled(False)
        self._set_status("Checking local model...")
        self._ensure_kilo_eviction_watch()
        try:
            model_id = str(self._routed_kilo_model_id() or "")
            base_url = self._ollama_base_url()
        except Exception:
            self._resume_pending_kilo_send()
            return
        thread = threading.Thread(
            target=self._probe_kilo_model_eviction,
            args=(model_id, base_url),
            daemon=True,
            name="kilo-send-probe",
        )
        self._kilo_evict_check_thread = thread
        thread.start()
        try:
            QTimer.singleShot(_KILO_MODEL_PROBE_TIMEOUT_MS, self._flush_stalled_kilo_send_probe)
        except Exception:
            pass

    def _flush_stalled_kilo_send_probe(self) -> None:
        if getattr(self, "_kilo_send_probe_pending", None) is None:
            return
        self._resume_pending_kilo_send()

    def _resume_pending_kilo_send(self) -> None:
        pending = getattr(self, "_kilo_send_probe_pending", None)
        if pending is None:
            return
        self._kilo_send_probe_pending = None
        text, status, display_title, deferred = pending
        self._kilo_send_probe_bypass = True
        try:
            self._start_kilo_task(
                text, status, display_title=display_title, deferred=deferred
            )
        finally:
            self._kilo_send_probe_bypass = False

    def _note_kilo_context_usage(self, used: int, size: int) -> None:
        """Record context usage and flag the prefix warm when compaction drops it."""
        previous = getattr(self, "_kilo_context_usage", (0, 0))
        prev_used = int(previous[0] or 0) if isinstance(previous, (tuple, list)) else 0
        self._kilo_context_usage = (used, size)
        if (
            prev_used >= _KILO_COMPACTION_MIN_TOKENS
            and used <= prev_used * _KILO_COMPACTION_DROP_RATIO
        ):
            self._kilo_rearm_warm_after_turn = True

    def _record_kilo_gateway_telemetry(self) -> None:
        """Persist new gateway turn timings to the rolling JSONL log."""
        gateway = getattr(self, "_kilo_ollama_gateway", None)
        if gateway is None:
            return
        try:
            history = gateway.history()
        except Exception:
            return
        last = float(getattr(self, "_kilo_gateway_logged_at", 0.0) or 0.0)
        fresh = [
            record
            for record in history
            if float(record.get("started_at") or 0.0) > last
        ]
        if not fresh:
            return
        self._kilo_gateway_logged_at = float(fresh[-1].get("started_at") or last)
        try:
            from aura.core.agent_turn_log import append_turn_records, format_turn_summary
            from aura.core.config import data_dir

            append_turn_records(data_dir() / "agent-turns.jsonl", fresh)
            self._kilo_last_turn_summary = format_turn_summary(fresh[-1])
            self.status_label.setToolTip(self._active_model_tooltip())
        except Exception:
            pass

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
