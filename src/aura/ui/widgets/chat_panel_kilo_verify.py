"""ChatPanel Kilo verify mixin: auto-verify loop, failure prompts, verify events."""

from __future__ import annotations

from aura.core.targeted_tests import targeted_verify_commands
from aura.core.verify_loop import (
    compact_failures,
    failure_signature,
    git_changed_paths,
    model_check_failure,
    next_verify_action,
)
from aura.ui.widgets.chat_workers import _VerifyWorker


class ChatPanelKiloVerifyMixin:
    def _auto_verify_settings(self) -> tuple[bool, int]:
        ai = self.state.config_service.config.ai
        autonomous = self._autonomous_enabled()
        enabled = bool(getattr(ai, "auto_verify", True)) or autonomous
        max_retries = max(0, int(getattr(ai, "auto_verify_max_retries", 3) or 0))
        if autonomous:
            max_retries = max(max_retries, 3)
        return enabled, max_retries

    def _model_check_failure_since(self, started_at: float, root) -> tuple[int, str, str] | None:
        """Read the model-run check snapshot and return a failure from this turn."""
        if started_at <= 0:
            return None
        try:
            import json
    
            from aura.core.config import data_dir
            from aura.integrations.ide_context_server import check_results_path

            path = check_results_path(
                data_dir(),
                root,
                scope=str(getattr(self, "_kilo_task_id", "") or ""),
            )
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return model_check_failure(payload, root, since=started_at)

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
            model_failure = self._model_check_failure_since(
                float(getattr(self, "_kilo_turn_started_at", 0.0) or 0.0), root
            )
            if model_failure is not None:
                exit_code, label, output = model_failure
                self._verify_running = True
                self._on_verify_finished(exit_code, label, output)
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
            verify_steps = targeted_verify_commands(changed, root)
            if not verify_steps:
                # Nothing testable changed; the full-suite fallback would
                # exceed the verify timeout and report a bogus failure.
                self._set_status("Auto-verify: no targeted tests for changed files")
                return
            self._verify_running = True
            self._set_status(
                "Auto-verify: running targeted tests..."
                if len(verify_steps) == 1
                else f"Auto-verify: running {len(verify_steps)} targeted checks..."
            )
            use_daemon = bool(
                getattr(self.state.config_service.config.ai, "test_daemon", True)
            )
            self._last_verify_steps = list(verify_steps)
            self._last_verify_root = str(root)
            worker = _VerifyWorker(
                verify_steps[0][0],
                str(root),
                targets=verify_steps[0][1],
                use_daemon=use_daemon,
                steps=verify_steps,
                parent=self,
            )
            worker.finished_with_result.connect(self._on_verify_finished)
            worker.finished.connect(worker.deleteLater)
            self._verify_worker = worker
            worker.start()
        except Exception:
            self._verify_running = False

    def _on_verify_finished(self, exit_code: int, command: str, output: str) -> None:
        self._verify_running = False
        if exit_code == -999:
            return
        try:
            self._last_verify_result = {
                "command": str(command or ""),
                "exit_code": int(exit_code),
                "ok": int(exit_code) == 0,
                "output": str(output or "")[:4000],
            }
        except Exception:
            pass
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
                self._append_session_message(
                    "verification",
                    str(command or "verification"),
                    meta={"exit_code": int(exit_code), "ok": True, "output": str(output or "")[:2000]},
                )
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
                self._append_session_message(
                    "verification",
                    str(command or "verification"),
                    meta={"exit_code": int(exit_code), "ok": False, "output": str(output or "")[:2000]},
                )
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

    def _on_verification_rerun(self) -> None:
        """Re-run the last verification command (or discover targets again)."""
        if getattr(self, "_verify_running", False) or self.is_running():
            return
        root = self.state.workspace.root
        result = getattr(self, "_last_verify_result", None) or {}
        command = str(result.get("command") or "").strip()
        steps = getattr(self, "_last_verify_steps", None) or []
        same_root = root is not None and str(root) == str(getattr(self, "_last_verify_root", ""))
        if command and root is not None:
            self._verify_running = True
            self._set_status("Re-running verification...")
            worker = _VerifyWorker(
                steps[0][0] if steps and same_root else command,
                str(root),
                targets=steps[0][1] if steps and same_root else [],
                use_daemon=bool(getattr(self.state.config_service.config.ai, "test_daemon", True)),
                steps=steps if steps and same_root else None,
                parent=self,
            )
            worker.finished_with_result.connect(self._on_verify_finished)
            worker.finished.connect(worker.deleteLater)
            self._verify_worker = worker
            worker.start()
            return
        self._verify_retries = 0
        self._verify_last_signature = ""
        self._maybe_auto_verify(0, False)
