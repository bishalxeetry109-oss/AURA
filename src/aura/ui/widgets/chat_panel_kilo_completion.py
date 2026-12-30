"""ChatPanel Kilo completion mixin: cleanup, finalization, checkpoints, shutdown."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from aura.storage.checkpoints import CheckpointManager
from aura.ui.widgets.chat_panel_kilo import _detach_running_worker
from aura.ui.widgets.chat_panel_ui import _esc
from aura.ui.widgets.chat_workers import KiloDiscoveryWorker


class ChatPanelKiloCompletionMixin:
    def _finish_task(self, state: str, detail: str = "") -> None:
        self._release_coordinator_task(state={"Completed": "completed", "Stopped": "cancelled"}.get(state, "failed"))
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

    def _cleanup_kilo_worker(self) -> None:
        if self._kilo_worker is not None:
            self._kilo_worker = None
            self._sync_kilo_session_actions()
        self._release_coordinator_task()
        steer = str(getattr(self, "_kilo_steer_prompt", "") or "").strip()
        if steer:
            self._kilo_steer_prompt = ""
            self._cancel_requested = False
            self._set_status("Applying steer instruction...")
            try:
                full_prompt = self._compose_prompt_with_attachments(steer)
            except Exception:
                full_prompt = steer
            self._route_prompt(steer, full_prompt)
            return
        self._dequeue_next()
        if getattr(self, "_kilo_rearm_warm_after_turn", False):
            self._kilo_rearm_warm_after_turn = False
            if not self.is_running():
                self._maybe_start_kilo_prefix_warm()

    def _release_coordinator_task(self, state: str = "completed") -> None:
        coordinator = getattr(self.state, "agent_coordinator", None)
        task_id = self._kilo_task_id
        if coordinator is None or not task_id:
            return
        try:
            coordinator.unregister_task(task_id, state=state)
        except Exception:
            pass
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
        verify = getattr(self, "_verify_pending_native_changes", None)
        if callable(verify):
            try:
                verify()
            except Exception:
                pass
        task_root = str(getattr(self, "_kilo_task_cwd", "") or "") or (
            str(self.state.workspace.root) if self.state.workspace.root is not None else ""
        )
        if not self._kilo_task_id or not task_root:
            return
        try:
            records = self._change_tracker.finalize_task(
                self._kilo_task_id,
                Path(task_root),
                kilo_session_id=self._kilo_session_id,
                project_id=self._kilo_project_id,
            )
            # The reconciliation already knows exactly which files this turn
            # touched; reuse it so the checkpoint step avoids a git subprocess.
            self._turn_changed_files = [record.file_path for record in records]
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
        """Create a checkpoint for the files changed in the current turn."""
        if self.state.workspace.root is None:
            return
        try:
            root = Path(self.state.workspace.root)
            recorded = getattr(self, "_turn_changed_files", None)
            self._turn_changed_files = None
            if recorded is not None:
                changed_files = [str(path) for path in recorded if str(path)]
            else:
                # Direct callers (e.g. legacy callbacks) keep the git fallback.
                import subprocess

                result = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=root, capture_output=True, text=True, timeout=5
                )
                if result.returncode != 0:
                    return
                changed_files = []
                for line in result.stdout.splitlines():
                    path = line[3:].strip()
                    if " -> " in path:
                        path = path.split(" -> ", 1)[1]
                    if path:
                        changed_files.append(path)
            if not changed_files:
                return

            # Create checkpoint using CheckpointManager (under the state dir)
            storage = getattr(self.state, "storage", None)
            storage_path = getattr(storage, "path", None) if storage is not None else None
            data_dir = Path(storage_path).parent if storage_path else (root / ".aura")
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
            self._append_session_message(
                "checkpoint",
                label,
                meta={
                    "checkpoint_id": checkpoint_id,
                    "file_count": len(changed_files),
                    "timestamp": time.time(),
                },
            )

            self._append_html(
                f"<i style='color:{self._tokens['success']}'>Checkpoint created: {_esc(label)}</i><br>"
            )
        except Exception:
            # Silently ignore checkpoint errors - they're non-critical
            pass
    def _shutdown_kilo_client(self) -> None:
        self._kilo_shutting_down = True
        gateway = getattr(self, "_kilo_ollama_gateway", None)
        self._kilo_ollama_gateway = None
        if gateway is not None:
            try:
                gateway.stop()
            except Exception:
                pass
        try:
            task_id = str(getattr(self, "_kilo_task_id", "") or "")
            registry = self._acp_session_registry()
            if task_id:
                registry.invalidate_task_sessions(task_id, "application shutdown")
            else:
                registry.shutdown()
        except Exception:
            pass
        discovery = self._kilo_discovery_worker
        if discovery is None:
            for child in self.findChildren(KiloDiscoveryWorker):
                if child.isRunning():
                    discovery = child
                    break
        if discovery is not None and discovery.isRunning():
            if not discovery.wait(6000):
                _detach_running_worker(discovery)
        self._kilo_discovery_worker = None
        for extra_worker in (self._kilo_control_worker,):
            if extra_worker is not None and extra_worker.isRunning():
                extra_worker.wait(3000)
        worker = self._kilo_worker
        if worker is not None and worker.isRunning():
            worker.cancel()
            if not worker.wait(6000):
                if worker.client is not None:
                    worker.client.shutdown()
                self._kilo.cancel_current()
                worker.wait(2000)
        connect_worker = self._kilo_connect_worker
        if connect_worker is not None and connect_worker.isRunning():
            if not connect_worker.wait(3000):
                client = self._kilo_acp_client
                if client is not None:
                    try:
                        client.shutdown()
                    except Exception:
                        pass
                connect_worker.wait(2000)
        self._kilo_connect_worker = None
        client = self._kilo_acp_client
        self._kilo_acp_client = None
        if client is not None:
            client.shutdown()
        coordinator = getattr(self.state, "agent_coordinator", None)
        if coordinator is not None:
            try:
                self._release_coordinator_task("cancelled")
            except Exception:
                pass
        self._set_agent_phase("idle")
