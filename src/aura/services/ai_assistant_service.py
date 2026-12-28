"""Direct-model helper requests (commit messages, inline edits, prewarming).

Kilo ACP remains the authoritative autonomous coding agent. These one-shot
Ollama calls are admitted through :class:`AgentCoordinator` so they never
duplicate in-flight inference or write to files an active Kilo task owns.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable

from aura.core.state import AppState
from aura.core.task_manager import TaskManager
from aura.services.agent_coordinator import (
    AgentCoordinator,
    CoordinatorError,
    HelperLease,
)
from aura.ui.qt import QObject, QRunnable, QThreadPool, Signal


class _CommitMsgWorkerSignals(QObject):
    done = Signal(str)
    failed = Signal(str)


class _HelperWorkerBase(QRunnable):
    def __init__(self, *, lease: HelperLease | None = None, coordinator: AgentCoordinator | None = None) -> None:
        super().__init__()
        self.lease = lease
        self.coordinator = coordinator
        self.signals = _CommitMsgWorkerSignals()

    def _cancelled(self) -> bool:
        if self.lease is not None and self.lease.cancelled.is_set():
            return True
        if self.coordinator is not None and self.lease is not None:
            return self.coordinator.helper_cancelled(self.lease.token)
        return False

    def _release(self) -> None:
        if self.lease is not None and self.coordinator is not None:
            self.coordinator.release_helper(self.lease.token, cancelled=self.lease.cancelled.is_set())
            self.lease = None


class _CommitMsgWorker(_HelperWorkerBase):
    """One-shot LLM call that turns a git diff into a commit message."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        diff_text: str,
        *,
        lease: HelperLease | None = None,
        coordinator: AgentCoordinator | None = None,
    ) -> None:
        super().__init__(lease=lease, coordinator=coordinator)
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.diff_text = diff_text

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            if self._cancelled():
                self.signals.failed.emit("cancelled")
                return
            import httpx

            prompt = (
                "Write one concise git commit message for this diff. "
                "Imperative mood, max 72 characters, no quotes. "
                "Reply with the message only.\n\n"
                + self.diff_text[:12000]
            )
            url = self.base_url.rstrip("/")
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            if url.endswith("/v1") or "/v1/" in url or "api.openai.com" in url:
                response = httpx.post(
                    f"{url}/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 60,
                    },
                    headers=headers,
                    timeout=90,
                )
                message = response.json()["choices"][0]["message"]["content"]
            else:
                response = httpx.post(
                    f"{url}/api/generate",
                    json={"model": self.model, "prompt": prompt, "stream": False},
                    timeout=120,
                )
                message = response.json().get("response", "")
            if self._cancelled():
                self.signals.failed.emit("cancelled")
                return
            self.signals.done.emit(message)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self._release()


class _InlineEditWorker(_HelperWorkerBase):
    """One-shot LLM call that applies an instruction to a code selection."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str,
        instruction: str,
        code: str,
        *,
        lease: HelperLease | None = None,
        coordinator: AgentCoordinator | None = None,
    ) -> None:
        super().__init__(lease=lease, coordinator=coordinator)
        self.base_url = base_url
        self.model = model
        self.api_key = api_key
        self.instruction = instruction
        self.code = code

    def run(self) -> None:  # noqa: N802 (Qt API)
        try:
            if self._cancelled():
                self.signals.failed.emit("cancelled")
                return
            import httpx

            prompt = (
                "Apply this instruction to the code. Return ONLY the full "
                "replacement code with no explanations and no markdown fences."
                f"\n\nInstruction: {self.instruction}\n\nCurrent code:\n{self.code[:8000]}"
            )
            url = self.base_url.rstrip("/")
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            if url.endswith("/v1") or "/v1/" in url or "api.openai.com" in url:
                response = httpx.post(
                    f"{url}/chat/completions",
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 1200,
                    },
                    headers=headers,
                    timeout=120,
                )
                result = response.json()["choices"][0]["message"]["content"]
            else:
                response = httpx.post(
                    f"{url}/api/generate",
                    json={"model": self.model, "prompt": prompt, "stream": False},
                    timeout=180,
                )
                result = response.json().get("response", "")
            cleaned = result.strip()
            if cleaned.startswith(chr(96) * 3):
                lines = cleaned.splitlines()
                if lines and lines[0].startswith(chr(96) * 3):
                    lines = lines[1:]
                if lines and lines[-1].startswith(chr(96) * 3):
                    lines = lines[:-1]
                cleaned = chr(10).join(lines)
            if self._cancelled():
                self.signals.failed.emit("cancelled")
                return
            self.signals.done.emit(cleaned)
        except Exception as exc:
            self.signals.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self._release()


class _PrewarmWorker(QRunnable):
    """Silent Ollama load (keep_alive=-1) so the first prompt skips model load."""

    def __init__(self, base_url: str, model: str) -> None:
        super().__init__()
        self._base_url = base_url
        self._model = model

    def run(self) -> None:
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            OllamaRuntimeManager(self._base_url).load_model(self._model, keep_alive="-1")
        except Exception:
            pass


class AIAssistantService(QObject):
    """Coordinates small direct-model calls around the coding-agent authority."""

    def __init__(
        self,
        state: AppState,
        coordinator: AgentCoordinator | None = None,
        task_manager: TaskManager | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.state = state
        self.coordinator = coordinator or getattr(state, "agent_coordinator", None) or AgentCoordinator()
        self.tasks = task_manager or TaskManager()
        self._leases: dict[str, HelperLease] = {}

    def _ai_config(self) -> tuple[str, str, str]:
        ai = self.state.config_service.config.ai
        return (
            str(getattr(ai, "base_url", "") or ""),
            str(getattr(ai, "model_name", "") or ""),
            str(getattr(ai, "api_key", "") or ""),
        )

    def _admit(
        self,
        role: str,
        *,
        key: str = "",
        target_files: list[str] | tuple[str, ...] = (),
    ) -> HelperLease:
        lease = self.coordinator.acquire_helper(role, key=key, target_files=target_files)
        self._leases[lease.token] = lease
        return lease

    def generate_commit_message(
        self,
        diff_text: str,
        on_done: Callable[[str], None],
        on_failed: Callable[[str], None],
    ) -> tuple[bool, str]:
        base_url, model, api_key = self._ai_config()
        if not base_url or not model:
            return False, "Configure a model first (Tools: AI Model)"
        try:
            key = "commit:" + hashlib.sha1(diff_text.encode("utf-8", errors="ignore")).hexdigest()
            lease = self._admit("commit_message", key=key)
        except CoordinatorError as exc:
            return False, str(exc)
        worker = _CommitMsgWorker(
            base_url, model, api_key, diff_text, lease=lease, coordinator=self.coordinator
        )

        def _done(message: str) -> None:
            self._leases.pop(lease.token, None)
            on_done(message)

        def _failed(error: str) -> None:
            self._leases.pop(lease.token, None)
            on_failed(error)

        worker.signals.done.connect(_done)
        worker.signals.failed.connect(_failed)
        QThreadPool.globalInstance().start(worker)
        return True, ""

    def inline_edit(
        self,
        instruction: str,
        code: str,
        *,
        target_path: str = "",
        on_done: Callable[[str], None],
        on_failed: Callable[[str], None],
    ) -> tuple[bool, str]:
        base_url, model, api_key = self._ai_config()
        if not base_url or not model:
            return False, "Configure a model first (Tools: AI Model)"
        targets = [target_path] if target_path else []
        try:
            digest = hashlib.sha1(
                f"{target_path}|{instruction}|{code}".encode("utf-8", errors="ignore")
            ).hexdigest()
            lease = self._admit("inline_edit", key=f"inline:{digest}", target_files=targets)
        except CoordinatorError as exc:
            return False, f"AI edit blocked: {exc}"
        worker = _InlineEditWorker(
            base_url, model, api_key, instruction, code, lease=lease, coordinator=self.coordinator
        )

        def _done(new_code: str) -> None:
            self._leases.pop(lease.token, None)
            on_done(new_code)

        def _failed(error: str) -> None:
            self._leases.pop(lease.token, None)
            on_failed(error)

        worker.signals.done.connect(_done)
        worker.signals.failed.connect(_failed)
        QThreadPool.globalInstance().start(worker)
        return True, ""

    def prewarm(self) -> bool:
        try:
            ai = self.state.config_service.config.ai
            if not getattr(ai, "prewarm_on_startup", True):
                return False
            kilo_model = str(self.state.config_service.config.kilo.default_model or "").strip()
            model = str(ai.model_name or "").strip() or kilo_model
            if model.startswith("ollama/"):
                model = model[len("ollama/"):]
            if not model:
                return False
            if str(ai.provider or "ollama").lower() not in {"ollama", "ollama_v1", ""}:
                return False
            base_url = str(ai.base_url or "").strip() or "http://127.0.0.1:11434"
            QThreadPool.globalInstance().start(_PrewarmWorker(base_url, model))
            return True
        except Exception:
            return False

    def cancel_all(self) -> int:
        count = self.coordinator.cancel_all_helpers()
        self._leases.clear()
        return count

    def shutdown(self) -> None:
        self.cancel_all()
        self.tasks.shutdown()
