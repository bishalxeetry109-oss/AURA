"""Background workers for the chat panel: verification, agents, symbol/embedding
indexing and the Kilo ACP worker.

Split out of ``chat_panel.py`` (which re-exports these names for backwards
compatibility). No panel/widget code lives here: workers talk to the GUI only
through signals.
"""
from __future__ import annotations

import os
import shlex
import subprocess
import threading
import time
from collections.abc import Callable

from aura.ai.providers.ollama import OllamaProvider
from aura.core.permissions import decide_kilo_permission, is_blocked, kilo_command_text
from aura.integrations.kilo_acp import (
    ACPEvent,
    AgentMessageDelta,
    AgentThoughtDelta,
    KiloACPClient,
    KiloACPError,
    KiloACPPromptTimeout,
    PermissionRequest,
    PromptTimeoutPolicy,
    ToolCallComplete,
    ToolCallStart,
    ToolCallUpdate,
    ToolFailure,
    send_prompt_with_policy,
)
from aura.integrations.kilo_cli import KiloCLI, KiloStatus
from aura.ui.qt import (
    QObject,
    QRunnable,
    QThread,
    Signal,
)


class _VerifyWorker(QThread):
    """Runs auto-verify checks off the GUI thread.

    Accepts one command for backward compatibility, or an ordered ``steps``
    list of ``(command, targets, label)`` checks for mixed-language changes.
    Uses the warm test daemon for pytest steps when available and falls back
    to a cold subprocess otherwise.
    """

    finished_with_result = Signal(int, str, str)  # exit code, command, output tail

    def __init__(
        self,
        command: str,
        cwd: str,
        targets: list[str] | None = None,
        use_daemon: bool = True,
        steps: list[tuple[str, list[str], str]] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._command = command
        self._cwd = cwd
        self._targets = targets or []
        self._use_daemon = use_daemon
        self._steps = [(str(c), list(t or []), str(label)) for c, t, label in (steps or [])] or None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def _run_step(self, command: str, targets: list[str], label: str) -> tuple[int, str]:
        if self._cancelled:
            return -999, "[verify cancelled]"
        if targets and self._use_daemon and label in ("", "pytest"):
            try:
                from aura.core.test_daemon import get_daemon

                code, output = get_daemon().run(targets, self._cwd)
                if code != -1:
                    return code, output
            except Exception:
                pass
        try:
            argv = shlex.split(command, posix=os.name != "nt")
            proc = subprocess.Popen(
                argv,
                cwd=self._cwd or None,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            deadline = time.monotonic() + 600
            while proc.poll() is None:
                if self._cancelled or time.monotonic() > deadline:
                    proc.kill()
                    break
                time.sleep(0.05)
            out, err = proc.communicate()
            output = (out or "") + (("\n" + err) if err else "")
            code = -999 if self._cancelled else proc.returncode
            return code, output
        except (OSError, ValueError) as exc:
            return -1, f"{type(exc).__name__}: {exc}"

    def run(self) -> None:  # noqa: D102 (QThread API)
        if self._steps:
            steps = self._steps
        else:
            label = "pytest" if self._targets else ""
            steps = [(self._command, self._targets, label)]
        code, parts, labels = 0, [], []
        for command, targets, label in steps:
            code, output = self._run_step(command, targets, label)
            if output:
                parts.append(output)
            labels.append(label or command)
            if code != 0:
                break
        if self._cancelled:
            code = -999
        combined = "\n\n".join(parts)
        if self._cancelled and "[verify cancelled]" not in combined:
            combined = (combined + "\n[verify cancelled]").strip()
        display = steps[0][0] if len(steps) == 1 else " + ".join(labels or [self._command])
        self.finished_with_result.emit(code, display, combined[-20000:])
class _BackgroundAgentWorker(QThread):
    """Runs ``kilo run`` in its own process for a parallel background agent.

    Each worker owns a private ``KiloCLI`` instance, so concurrent runs never
    share a subprocess or an ACP session — true parallelism alongside the
    main chat agent.
    """

    line = Signal(str)
    finished_run = Signal(int)
    failed = Signal(str)

    def __init__(
        self,
        prompt: str,
        *,
        model: str,
        cwd: str,
        auto_approve: bool,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cli = KiloCLI()
        self._prompt = prompt
        self._model = model
        self._cwd = cwd
        self._auto_approve = auto_approve
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self._cli.terminate_current()

    def run(self) -> None:  # noqa: D102 (QThread API)
        try:
            code = self._cli.run_stream(
                self._prompt,
                model=self._model,
                cwd=self._cwd or None,
                auto_approve=self._auto_approve,
                on_line=self.line.emit,
                cancelled=lambda: self._cancelled,
            )
            self.finished_run.emit(code)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")
ACTIVE_INDEX_WORKERS: dict[int, str] = {}
_ACTIVE_INDEX_LOCK = threading.Lock()


def _track_index_worker(worker: object, label: str) -> None:
    with _ACTIVE_INDEX_LOCK:
        ACTIVE_INDEX_WORKERS[id(worker)] = label


def _untrack_index_worker(worker: object) -> None:
    with _ACTIVE_INDEX_LOCK:
        ACTIVE_INDEX_WORKERS.pop(id(worker), None)


class _SymbolIndexSignals(QObject):
    ready = Signal(object)
class _SymbolIndexWorker(QRunnable):
    """Builds/refreshes the symbol index off the GUI thread."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self.signals = _SymbolIndexSignals()
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    def run(self) -> None:
        if self._cancelled.is_set():
            return
        index = None
        _track_index_worker(self, f"symbol:{self._root}")
        try:
            from aura.core.config import data_dir
            from aura.core.symbol_index import SymbolIndex

            index = SymbolIndex(data_dir() / "symbols.db")
            index.index_merkle(self._root)
        except Exception:
            index = None
        finally:
            _untrack_index_worker(self)
        if not self._cancelled.is_set():
            try:
                self.signals.ready.emit(index)
            except RuntimeError:
                pass
class _EmbeddingIndexSignals(QObject):
    ready = Signal(object)
class _EmbeddingIndexWorker(QRunnable):
    """Builds/refreshes the embedding cache off the GUI thread."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self._root = root
        self.signals = _EmbeddingIndexSignals()
        self._cancelled = threading.Event()

    def cancel(self) -> None:
        self._cancelled.set()

    def run(self) -> None:
        if self._cancelled.is_set():
            return
        cache = None
        _track_index_worker(self, f"embedding:{self._root}")
        try:
            from aura.core.config import AppConfig, data_dir
            from aura.core.embedding_cache import get_embedding_cache

            cfg = AppConfig()
            embed_model = getattr(cfg.ai, "embed_model", "") or ""
            chunk_lines = getattr(cfg.ai, "embed_chunk_lines", 40) or 40
            cache = get_embedding_cache(
                self._root,
                model=embed_model,
                chunk_lines=chunk_lines,
                data_dir=data_dir(),
            )
            cache.index_project(self._root)
        except Exception:
            cache = None
        finally:
            _untrack_index_worker(self)
        if self._cancelled.is_set():
            return
        try:
            try:
                self.signals.ready.emit(cache)
            except RuntimeError:
                pass
        except RuntimeError:
            pass  # panel (signal source) was deleted while indexing
class _GitStripWorkerSignals(QObject):
    done = Signal(object)
    failed = Signal(object, str)


class _GitStripStatusWorker(QRunnable):
    """Reads Git strip status off the GUI thread without mutating the repo."""

    def __init__(self, root: str, generation: int) -> None:
        super().__init__()
        self._root = root
        self._generation = generation
        self.signals = _GitStripWorkerSignals()

    def run(self) -> None:  # noqa: D102 (Qt API)
        payload = {"root": self._root, "generation": self._generation}
        try:
            from aura.integrations.git import GitAdapter

            adapter = GitAdapter(self._root)
            status = adapter.status()
            if status.branch == "(not a git repository)":
                payload["is_repo"] = False
                try:
                    self.signals.done.emit(payload)
                except RuntimeError:
                    pass
                return
            payload.update(
                {
                    "is_repo": True,
                    "branch": status.branch or "HEAD",
                    "dirty": len(status.entries),
                }
            )
            try:
                self.signals.done.emit(payload)
            except RuntimeError:
                pass
        except Exception as exc:
            try:
                self.signals.failed.emit(
                    payload, f"{type(exc).__name__}: {exc}"
                )
            except RuntimeError:
                pass


class KiloWorker(QObject):
    """Runs one Kilo turn without blocking the GUI thread.

    Uses a plain threading.Thread instead of QThread: on Windows, QThread
    + subprocess.Popen hangs on send_prompt (the child's stdout pipe never
    delivers data to the transport's read loop). threading.Thread avoids
    that conflict while still keeping signals QueuedConnection to the GUI.
    """

    line = Signal(str)
    event = Signal(object)
    status = Signal(str)
    runtime_info = Signal(object)
    client_ready = Signal(object)
    session_ready = Signal(str, str, object)
    prompt_started = Signal()
    permission_requested = Signal(object)
    permission_decided = Signal(object, str)
    finished_ok = Signal(int, str, str)
    failed = Signal(str)
    phase = Signal(str)
    finished = Signal()

    def __init__(
        self,
        cli: KiloCLI,
        client: KiloACPClient | None,
        prompt: str,
        model: str,
        cwd: str,
        session_id: str = "",
        replay_history: bool = False,
        mode: str = "",
        auto_approve: bool = False,
        approval_mode: str = "",
        approval_auto_tools: tuple[str, ...] = (),
        approval_deny_patterns: tuple[str, ...] | None = None,
        legacy: bool = False,
        deferred: object | None = None,
        raw_prompt: str = "",
        event_sink: Callable[[ACPEvent], None] | None = None,
        mcp_servers: list[dict] | None = None,
        coordinator: object | None = None,
        task_id: str = "",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.cli = cli
        self.client = client
        self.coordinator = coordinator
        self.task_id = task_id
        self._phase = "idle" 
        self.prompt = prompt
        self.model = model
        self.cwd = cwd
        self.session_id = session_id
        self.replay_history = replay_history
        self.mode = mode
        self.auto_approve = auto_approve
        self.approval_mode = approval_mode
        self.approval_auto_tools = tuple(approval_auto_tools or ())
        self.approval_deny_patterns = list(approval_deny_patterns) if approval_deny_patterns else None
        self.legacy = legacy
        self.deferred = deferred
        self.raw_prompt = raw_prompt or prompt
        self.event_sink = event_sink
        self.mcp_servers = list(mcp_servers or [])
        self._cancelled = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Launch the worker on a daemon thread (QThread.start() equivalent).

        Kept for callers/tests that expect the QThread-style API. The thread
        is a plain Python thread because QThread+subprocess hangs on Windows.
        """
        if self._thread is not None and self._thread.is_alive():
            return
        self._register_with_coordinator()
        self._thread = threading.Thread(target=self.run, daemon=True, name="kilo-worker")
        self._thread.start()

    def _register_with_coordinator(self) -> None:
        if self.coordinator is None or not self.task_id:
            return
        try:
            self.coordinator.register_task(
                self.task_id,
                session_id=self.session_id,
                cwd=self.cwd,
                model=self.model,
            )
        except Exception:
            pass

    def _release_coordinator(self, *, state: str = "completed") -> None:
        if self.coordinator is None or not self.task_id:
            return
        try:
            self.coordinator.unregister_task(self.task_id, state=state)
        except Exception:
            pass

    def isRunning(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout: int | None = None) -> bool:
        if self._thread is None:
            return True
        return self._thread.join(timeout) is None

    def cancel(self) -> None:
        self._cancelled = True
        if self.coordinator is not None and self.task_id:
            try:
                self.coordinator.set_task_state(self.task_id, "cancelling")
            except Exception:
                pass
        if self.legacy:
            self.cli.cancel_current()
        elif self.client is not None:
            self.client.cancel_prompt()

    def resolve_permission(self, request_id: int | str, option_id: str | None) -> None:
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        self.client.resolve_permission(request_id, option_id)

    def _set_phase(self, phase: str) -> None:
        self._phase = phase
        try:
            self.phase.emit(phase)
        except RuntimeError:
            pass

    def _forward_event(self, event: ACPEvent) -> None:
        if isinstance(event, PermissionRequest):
            self._set_phase("waiting_for_permission")
            return
        if isinstance(event, AgentThoughtDelta) or isinstance(event, AgentMessageDelta):
            if self._phase != "generating":
                self._set_phase("generating")
        elif isinstance(event, (ToolCallStart, ToolCallUpdate, ToolCallComplete, ToolFailure)):
            self._set_phase("executing_tool")
        self.event.emit(event)

    def _request_permission(self, request: PermissionRequest) -> None:
        # Per-command policy first (config approval mode), then the legacy
        # all-or-nothing auto-approve checkbox, otherwise ask the user.
        decision = "ask"
        if self.approval_mode:
            decision = decide_kilo_permission(
                self.approval_mode,
                request.tool_call,
                auto_approve_tools=self.approval_auto_tools,
                deny_patterns=self.approval_deny_patterns,
            )
        elif self.auto_approve:
            blocked_text = kilo_command_text(request.tool_call) or request.title
            decision = "deny" if is_blocked(blocked_text, self.approval_deny_patterns) else "allow"

        if decision == "ask":
            self.permission_requested.emit(request)
            return

        preferred = ("allow_once", "allow_always") if decision == "allow" else ("reject_once", "reject_always")
        option = next(
            (item for kind in preferred if (item := next((o for o in request.options if o.kind == kind), None))),
            None,
        )
        selected = option.option_id if option is not None else None
        if self.client is None:
            raise RuntimeError("Kilo ACP client is not available for the permission response")
        if option is None:
            # No suitable option offered: fall back to asking the user.
            self.permission_requested.emit(request)
            return
        self.client.resolve_permission(request.request_id, selected)
        verb = "Auto-approved" if decision == "allow" else "Auto-denied"
        self.status.emit(f"{verb} ({decision}): {request.title}")
        self.permission_decided.emit(request, selected or "")

    def run(self) -> None:
        self._register_with_coordinator()
        task_outcome = "failed"
        try:
            if self.legacy:
                code = self.cli.run_stream(
                    self.prompt,
                    model=self.model,
                    cwd=self.cwd or None,
                    auto_approve=self.auto_approve,
                    on_line=self.line.emit,
                    cancelled=lambda: self._cancelled,
                )
                task_outcome = "cancelled" if self._cancelled else "completed"
                self.finished_ok.emit(code, "", f"legacy CLI exit code {code}")
                return
            client = self.client or KiloACPClient()
            self.client = client
            client.on_event = self.event_sink or self._forward_event
            client.on_permission = self._request_permission
            if not client.connected:
                self._set_phase("connecting")
                client.connect(self.cwd)
            if not client.initialized:
                self._set_phase("initializing")
            capabilities = client.get_capabilities() if client.initialized else client.initialize()
            auth_result = client.get_auth_status() if capabilities.auth_status else None
            auth_status = client.auth_status
            if auth_result is not None and auth_status == "unknown":
                auth_status = "status returned"
            self.runtime_info.emit(
                {
                    "version": capabilities.runtime_version,
                    "protocol_version": capabilities.protocol_version,
                    "auth_status": auth_status,
                    "auth_methods": capabilities.auth_methods,
                }
            )
            self.client_ready.emit(client)
            if self._cancelled:
                task_outcome = "cancelled"
                self.finished_ok.emit(1, self.session_id, "cancelled")
                return
            self._set_phase("preparing_session")
            if self.model.startswith("ollama/"):
                self._prepare_local_model(self.model)
            if self.session_id:
                requested_session_id = self.session_id
                try:
                    session = client.ensure_session(
                        self.session_id,
                        self.cwd,
                        replay_events=self.replay_history,
                        mcp_servers=self.mcp_servers,
                    )
                except Exception as exc:
                    raise KiloACPError(
                        f"Could not restore Kilo session {self.session_id}: {type(exc).__name__}: {exc}"
                    ) from exc
                active_session_id = str(session.get("sessionId", "")) or self.session_id
                if active_session_id != requested_session_id:
                    self.status.emit(
                        f"Session recovery: {requested_session_id} could not be restored; "
                        f"started a replacement session {active_session_id}."
                    )
            else:
                session = client.create_session(self.cwd, mcp_servers=self.mcp_servers)
                active_session_id = str(session.get("sessionId", ""))
            if self.model:
                self._set_phase("selecting_model")
                try:
                    session = client.set_model(active_session_id, self.model)
                except Exception as exc:
                    raise KiloACPError(
                        f"Could not select model {self.model}: {exc}. Pick an available "
                        "model in the model selector or verify the local Ollama model is installed."
                    ) from exc
                selected_getter = getattr(client, "selected_model", None)
                selected = (
                    str(selected_getter(active_session_id) or "")
                    if callable(selected_getter)
                    else ""
                )
                if selected and selected != self.model:
                    raise KiloACPError(
                        f"Kilo kept model {selected} instead of the selected model "
                        f"{self.model}; refusing to run with the wrong model."
                    )
            if self.mode:
                _modes, current_mode, _models, _cm = KiloACPClient.extract_session_options(
                    session if isinstance(session, dict) else {}
                )
                if self.mode != current_mode:
                    self._set_phase("selecting_mode")
                    try:
                        session = client.set_mode(active_session_id, self.mode)
                    except Exception as exc:
                        self.status.emit(f"Kilo mode '{self.mode}' was not applied: {exc}")
            self.session_ready.emit(
                active_session_id,
                capabilities.runtime_version,
                session,
            )
            if self._cancelled:
                task_outcome = "cancelled"
                self.finished_ok.emit(1, active_session_id, "cancelled")
                return
            if self.deferred is not None:
                # Enhancement overlapped with the session setup above; swap the
                # raw prompt tail for the rewrite before dispatching (bounded
                # wait, falls back to the raw prompt on timeout/failure).
                self.prompt = self.deferred.apply_to(self.prompt, self.raw_prompt)
            self._set_phase("preparing_context")
            self.prompt_started.emit()
            self._set_phase("waiting_for_first_response")
            result = send_prompt_with_policy(
                client,
                active_session_id,
                self.prompt,
                policy=(
                    PromptTimeoutPolicy.local_agent()
                    if str(self.model or "").startswith("ollama/")
                    else PromptTimeoutPolicy.agent()
                ),
            )
            self._set_phase("cancelled" if result.stop_reason == "cancelled" else "completed")
            task_outcome = (
                "cancelled"
                if (self._cancelled or result.stop_reason == "cancelled")
                else "completed"
            )
            self.finished_ok.emit(result.exit_code, result.session_id, result.stop_reason)
        except Exception as exc:
            if isinstance(exc, KiloACPPromptTimeout):
                task_outcome = "timeout"
                self._set_phase("timed_out")
            elif self._cancelled:
                task_outcome = "cancelled"
                self._set_phase("cancelled")
            else:
                task_outcome = "failed"
                self._set_phase("failed")
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        finally:
            if self.client is not None:
                # on_event stays owned by the panel: control calls such as
                # session replay must stream their events through the same sink.
                self.client.on_permission = None
            self._release_coordinator(state=task_outcome)
            self.finished.emit()

    def _prepare_local_model(self, model: str) -> None:
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            target = model.removeprefix("ollama/")
            manager = OllamaRuntimeManager()
            active_models: set[str] = set()
            if self.coordinator is not None:
                try:
                    active_models = self.coordinator.active_models()
                except Exception:
                    active_models = set()
            plan = manager.release_idle_models(target, active_models=active_models, unload=True)
            if self.client is not None:
                self.client.note_resource_plan(plan)
            if plan.get("conflict_models"):
                self.status.emit(
                    "Model resource conflict: "
                    + ", ".join(plan["conflict_models"])
                    + " is in active inference and was not unloaded."
                )
            if plan.get("unloaded"):
                self.status.emit(
                    "Unloaded idle local model(s) to free memory: " + ", ".join(plan["unloaded"])
                )
        except Exception as exc:
            self.status.emit(f"Local model inspection skipped: {type(exc).__name__}: {exc}")
class KiloDiscoveryWorker(QThread):
    """Runs Kilo availability/model probes outside the Qt GUI thread."""

    completed = Signal(object, object, object, str)

    def __init__(self, cli: KiloCLI, *, include_all_models: bool = True, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cli = cli
        self.include_all_models = include_all_models
        self.extra_models: list[str] = []

    def run(self) -> None:
        try:
            status = self.cli.status(timeout=15)
            models = self.cli.free_models(timeout=10) if status.available else []
            self.extra_models = []
            if status.available and self.include_all_models:
                try:
                    all_models = self.cli.available_models(timeout=10)
                    known = set(models)
                    self.extra_models = [m for m in all_models if m not in known and not m.startswith("ollama/")]
                except Exception:
                    self.extra_models = []
            ollama_error = ""
            ollama_models: list[str] = []
            try:
                from aura.ai.http_pool import run_async

                available = run_async(OllamaProvider().list_models())
                ollama_models = [f"ollama/{model.id}" for model in available]
            except Exception as exc:
                ollama_error = f"{type(exc).__name__}: {exc}"
            self.completed.emit(status, models, ollama_models, ollama_error)
        except Exception as exc:
            self.completed.emit(
                KiloStatus(False, error=f"{type(exc).__name__}: {exc}"),
                [],
                [],
                "",
            )
class _KiloConnectWorker(QThread):
    """Establish and initialize the Kilo ACP connection off the GUI thread.

    ``connect`` spawns the Kilo subprocess and ``initialize`` performs a
    blocking JSON-RPC handshake bounded by ``KiloACPClient.startup_timeout``.
    Both used to run on the GUI thread, so the window froze on every cold send.
    The transport is Future/thread based, so driving the client from a worker
    thread is safe.
    """

    connected = Signal(object)
    failed = Signal(str)

    def __init__(self, client, cwd: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._client = client
        self._cwd = cwd

    def run(self) -> None:
        try:
            if not self._client.connected:
                self._client.connect(self._cwd)
            if not self._client.initialized:
                self._client.initialize()
        except Exception as exc:
            try:
                self._client.shutdown()
            except Exception:
                pass
            self.failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.connected.emit(self._client)


class _KiloControlWorker(QThread):
    """Executes non-prompt ACP control calls (fork/close/set_mode) off the UI thread."""

    completed = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, action: str, fn, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.action = action
        self.fn = fn

    def run(self) -> None:
        try:
            result = self.fn()
            self.completed.emit(self.action, result)
        except Exception as exc:
            self.failed.emit(self.action, f"{type(exc).__name__}: {exc}")
