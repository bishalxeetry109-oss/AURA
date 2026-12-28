"""ChatPanel Kilo background mixin: worktree agents, background runs, task finish."""
from __future__ import annotations

import re
import sqlite3
import time
import uuid
from pathlib import Path

from aura.core.targeted_tests import targeted_verify_commands
from aura.core.verify_loop import (
    compact_failures,
    failure_signature,
    git_changed_paths,
    next_verify_action,
)
from aura.core.worktree_review import collect_worktree_changes, current_head
from aura.integrations.git import GitAdapter
from aura.ui.qt import QInputDialog
from aura.ui.widgets.chat_cards import _BackgroundAgentCard
from aura.ui.widgets.chat_composer import _AUTONOMOUS_PREAMBLE
from aura.ui.widgets.chat_workers import _BackgroundAgentWorker, _VerifyWorker


class ChatPanelKiloBackgroundMixin:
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
    def _run_prompt_in_background(self, isolated: bool = True) -> None:
        """Spawn an independent ``kilo run`` process for the composer text.

        Background agents always run in a fresh isolated git worktree branch so
        they can never write directly into the user's checked-out workspace.
        The ``isolated`` argument is kept for call-site compatibility.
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

        base_ref = current_head(root)
        worktree = self._create_background_worktree(Path(root), title, run_id)
        if worktree is None:
            self._set_status("Background agents require an isolated git worktree")
            return
        cwd = str(worktree)

        card = _BackgroundAgentCard(
            title,
            worktree=str(worktree),
            parent=self.chat_body,
        )
        card.open_requested.connect(self.open_workspace_requested.emit)
        card.append_line(f"[worktree] {worktree}")
        self.input.clear()
        for attr in ("_attached_contexts", "_attachment_sources", "_attachment_digests"):
            value = getattr(self, attr, None)
            if isinstance(value, dict):
                value.clear()
            elif isinstance(value, list):
                value.clear()
        rebuild = getattr(self, "_rebuild_context_bar", None)
        if callable(rebuild):
            rebuild()
        button = getattr(self, "background_btn", None)
        if button is not None:
            button.setChecked(False)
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
            "base_ref": base_ref,
            "workspace_root": str(root),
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
        verify_steps = targeted_verify_commands(changed, cwd)
        if not verify_steps:
            self._finish_bg_run(run_id, True, "done (no targeted tests)")
            return
        card.set_status("verifying…")
        use_daemon = bool(
            getattr(self.state.config_service.config.ai, "test_daemon", True)
        )
        worker = _VerifyWorker(
            verify_steps[0][0],
            cwd,
            targets=verify_steps[0][1],
            use_daemon=use_daemon,
            steps=verify_steps,
            parent=self,
        )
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
    def _create_background_change_set(self, run_id: str, entry: dict):
        """Build a change set from a finished background worktree when possible."""
        root = entry.get("workspace_root") or self.state.workspace.root
        worktree = str(entry.get("worktree") or "")
        service = self._change_set_service()
        if not root or not worktree or service is None:
            return None
        changes = collect_worktree_changes(
            root, worktree, str(entry.get("base_ref") or "")
        )
        if not changes:
            return None
        return service.create_change_set(
            root,
            changes,
            task_id=f"bg-{run_id}",
            summary=str(entry.get("title") or "Background agent changes"),
            instruction="Changes produced by an isolated background agent.",
        )

    def _finish_bg_run(self, run_id: str, ok: bool, detail: str) -> None:
        entry = self._bg_agents.pop(run_id, None)
        if entry is None:
            return
        card = entry["card"]
        card.set_status(detail)
        card.finish(ok, detail)
        worktree = str(entry.get("worktree") or "")
        if ok and worktree:
            change_set = None
            review_error = ""
            try:
                change_set = self._create_background_change_set(run_id, entry)
            except Exception as exc:
                review_error = f"{type(exc).__name__}: {exc}"
            if change_set is not None:
                card.append_line(
                    f"[review] Change set {change_set.change_set_id} is ready for review."
                )
                try:
                    self._add_change_set_card(change_set)
                    self.change_set_proposal_ready.emit(change_set)
                except Exception:
                    pass
            elif review_error:
                card.append_line(
                    f"[review] Could not create a change set: {review_error}. "
                    f"Changes remain on branch {Path(worktree).name} ({worktree})."
                )
            else:
                card.append_line(
                    f"[review] Changes are isolated on branch {Path(worktree).name} "
                    f"({worktree}). Open the worktree to review the diff before merging."
                )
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
