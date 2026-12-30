"""Background workers for the chat panel: Git strip, model discovery and the
Kilo ACP worker.

Split out of ``chat_panel.py`` (which re-exports these names for backwards
compatibility). No panel/widget code lives here: workers talk to the GUI only
through signals.
"""
from __future__ import annotations

import threading
from collections.abc import Callable

from aura.ai.providers.ollama import OllamaProvider
from aura.core.native_change_review import review_permission_request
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
    native_change_auto_allowed = Signal(object)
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
        coordinator: object | None = None,
        task_id: str = "",
        prepare_baseline: Callable[[], None] | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.cli = cli
        self.client = client
        self.coordinator = coordinator
        self.task_id = task_id
        self.prepare_baseline = prepare_baseline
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
        self._cancelled = False
        self._thread: threading.Thread | None = None
        self._baseline_thread: threading.Thread | None = None
        self._baseline_error: BaseException | None = None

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
        # A native file change outside the active workspace is never allowed:
        # Kilo applies its own writes, so KALI refuses those requests before
        # any approval mode or auto-approve setting can act on them.
        review = review_permission_request(request.tool_call, self.cwd)
        self.last_permission_review = review
        if review.has_outside_workspace:
            self._deny_permission(
                request,
                "KALI refused a Kilo file change outside the active workspace: "
                + "; ".join(item.path for item in review.outside_workspace),
            )
            return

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
        if decision == "allow":
            self.native_change_auto_allowed.emit(
                {
                    "request": request,
                    "review": review,
                    "mode": self.approval_mode or "auto_approve",
                }
            )

    def _deny_permission(self, request: PermissionRequest, message: str) -> None:
        option = next((o for o in request.options if o.kind in {"reject_once", "reject_always"}), None)
        if option is not None and self.client is not None:
            try:
                self.client.resolve_permission(request.request_id, option.option_id)
            except Exception:
                pass
        else:
            self.client and self.client.resolve_permission(request.request_id, None)
        self.status.emit(message)
        self.permission_decided.emit(request, option.option_id if option is not None else "")

    def _start_baseline_prepare(self) -> None:
        """Run the baseline + pre-change checkpoint alongside ACP setup.

        The preparation thread starts before connect/initialize so its ~1 s of
        filesystem work overlaps the handshake; ``_wait_for_baseline`` joins it
        before any prompt is dispatched, so Kilo still cannot write a file
        before the pre-change checkpoint exists.
        """
        if self.prepare_baseline is None or self._cancelled:
            return

        def _run() -> None:
            try:
                self.prepare_baseline()
            except BaseException as exc:  # noqa: BLE001 (re-raised on the worker)
                self._baseline_error = exc

        self._baseline_thread = threading.Thread(
            target=_run, daemon=True, name="kilo-baseline-prepare"
        )
        self._baseline_thread.start()

    def _wait_for_baseline(self) -> None:
        thread = self._baseline_thread
        if thread is None:
            return
        thread.join()
        self._baseline_thread = None
        error = self._baseline_error
        self._baseline_error = None
        if error is not None:
            raise error

    def run(self) -> None:
        self._register_with_coordinator()
        task_outcome = "failed"
        try:
            # Baseline + pre-change checkpoint overlap the ACP handshake below;
            # they are joined before any prompt is dispatched.
            self._start_baseline_prepare()
            if self.legacy:
                self._wait_for_baseline()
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
            # The auth state belongs to the long-lived ACP process: probe once
            # per connection instead of adding a round-trip to every turn.
            auth_result = (
                client.get_auth_status()
                if capabilities.auth_status and client.auth_status == "unknown"
                else None
            )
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
            self._wait_for_baseline()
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
                session = client.create_session(self.cwd)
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
class _KiloPrefixWarmWorker(QObject):
    """Populate Ollama's KV prefix cache with Kilo's system prompt and tools.

    Sends one tiny prompt through a throwaway ACP session on the long-lived
    Kilo client so the next real user turn reuses the cached prefix instead
    of paying the full multi-thousand-token prefill again. Tool permissions
    are denied, transcript events are muted and every failure is swallowed:
    a warm turn is never a task and never changes files.
    """

    finished = Signal()

    def __init__(
        self,
        client: KiloACPClient | None,
        cwd: str,
        model: str,
        mode: str = "",
        prompt: str = "Reply with exactly: OK",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.client = client
        self.cwd = cwd
        self.model = model
        self.mode = mode
        self.prompt = prompt
        self.session_id = ""
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self.run, daemon=True, name="kilo-prefix-warm"
        )
        self._thread.start()

    def isRunning(self) -> bool:  # noqa: N802 (QThread-style API)
        return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread is None:
            return True
        return self._thread.join(timeout) is None

    def _deny_permission(self, request: PermissionRequest) -> None:
        if self.client is None:
            return
        try:
            self.client.resolve_permission(request.request_id, None)
        except Exception:
            pass

    def run(self) -> None:
        client = self.client
        try:
            if client is None or not client.initialized:
                return
            session = client.create_session(self.cwd)
            if not isinstance(session, dict):
                return
            session_id = str(session.get("sessionId") or session.get("id") or "")
            if not session_id:
                return
            self.session_id = session_id
            previous_event = client.on_event
            previous_permission = client.on_permission
            client.on_event = None
            client.on_permission = self._deny_permission
            try:
                if self.model:
                    client.set_model(session_id, self.model)
                if self.mode:
                    try:
                        client.set_mode(session_id, self.mode)
                    except Exception:
                        pass
                send_prompt_with_policy(
                    client,
                    session_id,
                    self.prompt,
                    policy=PromptTimeoutPolicy.local_agent(),
                )
            finally:
                client.on_event = previous_event
                client.on_permission = previous_permission
                try:
                    client.close_session(session_id)
                except Exception:
                    pass
        except Exception:
            pass
        finally:
            try:
                self.finished.emit()
            except RuntimeError:
                pass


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
        self.prepare: Callable[[], object] | None = None
        self.prepared: object | None = None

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
        if self.prepare is not None:
            # Optional warm-up work (e.g. creating the first session) runs on
            # this worker; a failure here must not discard a healthy connection.
            try:
                self.prepared = self.prepare()
            except Exception:
                self.prepared = None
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
