"""ChatPanel Ollama mixin: server URLs, model probing and project Kilo config writes."""
from __future__ import annotations

import time
from pathlib import Path

from aura.integrations.kilo_config import (
    LOCAL_AGENT_NAME,
    KiloConfigManager,
    default_project_config_path,
)
from aura.ui.qt import Slot
from aura.ui.widgets.chat_panel_ui import _esc

_OLLAMA_PROBE_TTL_SECONDS = 60.0
# A CPU-bound Ollama can stall /api/tags for several seconds while a model
# loads, so one short request would report a working server as dead.
_OLLAMA_PROBE_TIMEOUT_SECONDS = 8.0
_OLLAMA_PROBE_CONNECT_TIMEOUT_SECONDS = 2.0
_OLLAMA_PROBE_ATTEMPTS = 3
_OLLAMA_PROBE_RETRY_DELAY_SECONDS = 0.75


class ChatPanelOllamaMixin:
    def _ollama_base_url(self) -> str:
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        base = str(getattr(ai, "base_url", "") or "").strip() or "http://127.0.0.1:11434"
        base = base.rstrip("/")
        if base.lower().endswith("/v1"):
            base = base[:-3].rstrip("/")
        return base or "http://127.0.0.1:11434"
    def _ollama_v1_base_url(self) -> str:
        upstream = self._ollama_base_url()
        try:
            from aura.integrations.ollama_tool_bridge import ensure_tool_bridge

            allowed: list[str] | None = None
            try:
                root = self.state.workspace.root
                if root is not None:
                    allowed = self._kilo_mcp_read_only_tools(root) or None
            except Exception:
                allowed = None
            num_ctx = 0
            try:
                num_ctx = int(
                    getattr(
                        self.state.config_service.config.ai,
                        "ollama_context_tokens",
                        0,
                    )
                    or 0
                )
            except Exception:
                num_ctx = 0
            return ensure_tool_bridge(
                upstream,
                native_chat=True,
                allowed_tools=allowed,
                num_ctx=num_ctx or None,
            )
        except Exception:
            return upstream.rstrip("/") + "/v1"
    def _ollama_keep_alive(self, model: str) -> None:
        """Ask Ollama to keep ``model`` resident at the configured context size."""
        try:
            import httpx

            payload: dict = {"model": model, "prompt": "", "keep_alive": "1h"}
            try:
                configured = int(
                    getattr(
                        getattr(self.state.config_service.config, "ai", None),
                        "ollama_context_tokens",
                        0,
                    )
                    or 0
                )
            except Exception:
                configured = 0
            if configured > 0:
                payload["options"] = {"num_ctx": configured}
            with httpx.Client(base_url=self._ollama_base_url(), timeout=120.0) as client:
                client.post("/api/generate", json=payload)
        except Exception:
            pass
    def _needs_ollama_probe(self, model_name: str) -> bool:
        """True when the local model list must be re-read before sending.

        Unknown models always probe. A cached list older than the TTL is
        re-read too, so an Ollama server that died after startup is reported
        instead of stalling the turn until the request timeout.
        """
        wanted = str(model_name or "").strip().lower()
        if not wanted:
            return False
        known = {n.strip().lower() for n in self._kilo_ollama_model_names}
        if wanted not in known:
            return True
        last = float(getattr(self, "_kilo_ollama_probe_at", 0.0) or 0.0)
        return (time.monotonic() - last) > _OLLAMA_PROBE_TTL_SECONDS

    def _probe_ollama_models(self, wanted: str) -> None:
        """Fetch /api/tags off the GUI thread and report via _ollama_probe_done.

        Retries with a timeout that tolerates a busy server, and starts an
        installed-but-stopped Ollama once when the port refuses connections.
        """
        try:
            import httpx

            attempts = _OLLAMA_PROBE_ATTEMPTS
            attempt = 0
            started_local = False
            last_exc: Exception = TimeoutError("Ollama probe failed")
            while attempt < attempts:
                try:
                    names = self._fetch_ollama_model_names(httpx)
                except Exception as exc:
                    last_exc = exc
                    attempt += 1
                    if not started_local and isinstance(exc, httpx.ConnectError):
                        started_local = True
                        if self._start_local_ollama():
                            attempts = max(attempts, attempt + _OLLAMA_PROBE_ATTEMPTS)
                    if attempt < attempts:
                        time.sleep(_OLLAMA_PROBE_RETRY_DELAY_SECONDS * attempt)
                    continue
                self._ollama_probe_done.emit(wanted, names)
                return
            self._ollama_probe_done.emit(wanted, last_exc)
        except Exception as exc:
            self._ollama_probe_done.emit(wanted, exc)

    def _fetch_ollama_model_names(self, httpx_mod) -> set[str]:
        timeout = httpx_mod.Timeout(
            connect=_OLLAMA_PROBE_CONNECT_TIMEOUT_SECONDS,
            read=_OLLAMA_PROBE_TIMEOUT_SECONDS,
            write=_OLLAMA_PROBE_TIMEOUT_SECONDS,
            pool=_OLLAMA_PROBE_CONNECT_TIMEOUT_SECONDS,
        )
        with httpx_mod.Client(base_url=self._ollama_base_url(), timeout=timeout) as client:
            resp = client.get("/api/tags")
            resp.raise_for_status()
            return {
                str(m.get("name"))
                for m in (resp.json() or {}).get("models", [])
                if isinstance(m, dict) and m.get("name")
            }

    def _start_local_ollama(self) -> bool:
        """Start an installed Ollama server that is not listening yet."""
        try:
            from aura.integrations.ollama_runtime import OllamaRuntimeManager

            manager = OllamaRuntimeManager(base_url=self._ollama_base_url())
            return bool(manager.start(wait_seconds=20.0).api_reachable)
        except Exception:
            return False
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
            timed_out = isinstance(result, TimeoutError) or "timed out" in str(result).lower()
            if timed_out:
                detail = (
                    f"Local Ollama at {_esc(self._ollama_base_url())} did not answer in time. "
                    "It may still be loading a model; wait a moment and send again."
                )
            else:
                detail = (
                    f"Cannot reach local Ollama at {_esc(self._ollama_base_url())}. "
                    "Start Ollama (`ollama serve`) before using a local Kilo model."
                )
            self._append_html(
                f"<pre style='color:{self._tokens['error']}'>"
                f"{detail} {_esc(str(result))}</pre>"
            )
            self._record_kilo_error(f"Ollama unreachable: {result}")
            self._set_status("Ollama unavailable")
            self.input.setPlainText(shown_title)
            self.send_btn.setEnabled(True)
            return
        names = {str(n).strip().lower() for n in result}
        self._kilo_ollama_model_names = names
        self._kilo_ollama_probe_at = time.monotonic()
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
    def _kilo_context_under_pressure(self) -> bool:
        """True when the configured window leaves too little room for every tool schema."""
        try:
            ai = getattr(self.state.config_service.config, "ai", None)
            configured = int(getattr(ai, "ollama_context_tokens", 0) or 0)
            output = int(getattr(ai, "ollama_output_tokens", 0) or 0)
        except (TypeError, ValueError):
            return False
        if configured <= 0:
            return False
        return (configured - output) < 6000

    def _kilo_mcp_ask_tools(self, root: Path | None = None) -> list[str]:
        """Task tools that require per-call user approval; only when tasks exist."""
        from aura.integrations.ide_context_server import TASK_TOOL_NAMES

        workspace = root or self.state.workspace.root
        if workspace is None:
            return []
        try:
            from aura.core.task_runner import discover_tasks

            if not discover_tasks(workspace):
                return []
        except Exception:
            return []
        return [f"kali-ide-context_{name}" for name in TASK_TOOL_NAMES]

    def _kilo_mcp_read_only_tools(self, root: Path | None = None) -> list[str]:
        """Explicit MCP tool allowlist for the compact Kilo agent; never wildcards."""
        manager = self._workspace_mcp_manager(root)
        if manager is None:
            return []
        from aura.integrations.ide_context_server import read_only_tool_names

        ai = getattr(self.state.config_service.config, "ai", None)
        tools = read_only_tool_names(
            lean=bool(getattr(ai, "lean_local_tools", False))
            or self._kilo_context_under_pressure(),
            allow_checks=bool(getattr(ai, "allow_model_checks", True)),
        )
        names: list[str] = [
            f"kali-ide-context_{tool}" for tool in tools
        ]
        try:
            from aura.integrations.proposal_tool_server import PROPOSAL_TOOL_NAMES

            names.extend(f"kali-ide-proposals_{tool}" for tool in PROPOSAL_TOOL_NAMES)
        except Exception:
            pass
        try:
            configs = manager.servers()
        except Exception:
            return []
        for cfg in configs:
            if not getattr(cfg, "enabled", True):
                continue
            if manager.is_known_unavailable(cfg.name):
                continue
            try:
                cfg_names = cfg.kilo_read_only_tool_names()
            except ValueError:
                continue
            for name in cfg_names:
                if name not in names:
                    names.append(name)
        return names

    def _consume_proposal_drafts(self, session_id: str = "") -> bool:
        """Turn pending proposal-tool drafts into a reviewable change set."""
        try:
            from aura.core.proposal_drafts import (
                build_proposal_envelope,
                clear_drafts,
                load_drafts,
            )

            root = getattr(self, "_kilo_task_cwd", "") or self.state.workspace.root
            if root is None:
                return False
            path = self._proposal_drafts_store_path()
            drafts = load_drafts(path, workspace_root=root)
            if not drafts:
                return False
            task_id = str(getattr(self, "_kilo_task_id", "") or "")
            plan = None
            if task_id:
                try:
                    plan = self._coding_plan_service().current_for_task(task_id)
                except Exception:
                    plan = None
            envelope = build_proposal_envelope(
                drafts,
                task_id=task_id,
                plan=plan,
                inspected_files=list(getattr(self, "_kilo_files_inspected", []) or []),
            )
            clear_drafts(path)
            self._handle_kilo_change_proposal(envelope, session_id)
            return True
        except Exception as exc:
            try:
                self._set_status(f"Proposal drafts failed: {exc}")
            except Exception:
                pass
            return False

    @staticmethod
    def _kilo_config_fingerprint(root: Path) -> tuple:
        """Fingerprint project config files that Kilo reads when writing agents."""
        from aura.integrations.mcp_client import project_mcp_config_path

        paths = [
            default_project_config_path(root),
            project_mcp_config_path(root),
        ]
        rows: list[tuple[str, int, int]] = []
        for path in paths:
            try:
                stat = path.stat()
                rows.append((str(path), int(stat.st_mtime_ns), int(stat.st_size)))
            except OSError:
                rows.append((str(path), -1, -1))
        return tuple(rows)

    def _refresh_kilo_client_for_config(self, root: Path) -> None:
        """Cycle the long-lived Kilo ACP process when project MCP settings change.

        Kilo loads project agent permissions and MCP tool exposure per ACP
        process. Reusing one process after an allowlist/server change kept the
        old tools visible to new sessions, so the next task must connect fresh.
        """
        fingerprint = self._kilo_config_fingerprint(root)
        if self._kilo_acp_client is None:
            self._kilo_client_config_fingerprint = fingerprint
            return
        if fingerprint == self._kilo_client_config_fingerprint:
            return
        if self._kilo_worker is not None and self._kilo_worker.isRunning():
            return
        connect_worker = self._kilo_connect_worker
        if connect_worker is not None and getattr(connect_worker, "isRunning", lambda: False)():
            return
        client = self._kilo_acp_client
        self._kilo_acp_client = None
        self._kilo_client_config_fingerprint = fingerprint
        self._kilo_session_id = ""
        self._kilo_session_cwd = ""
        self._kilo_resume_selected = False
        if client is not None:
            try:
                client.shutdown()
            except Exception:
                pass
        self._append_html(
            "<i style='color:"
            + self._tokens["text_muted"]
            + "'>Project MCP/Kilo configuration changed; the next task starts a fresh "
            "Kilo ACP session.</i><br>"
        )

    def _ensure_reviewed_kilo_agent(self, root: Path) -> str:
        """Apply the reviewed proposal-only agent policy for any model source."""
        config_path = default_project_config_path(root)
        manager = KiloConfigManager(config_path)
        allow_sidecar = config_path.suffix.lower() == ".jsonc"
        try:
            config = getattr(self.state.model_manager, "config", None)
            ai = getattr(config, "ai", None)
            output = int(getattr(ai, "ollama_output_tokens", 8192) or 8192)
        except (TypeError, ValueError):
            output = 8192
        change = manager.ensure_local_agent(
            output=output,
            mcp_read_only_tools=self._kilo_mcp_read_only_tools(root),
            mcp_ask_tools=self._kilo_mcp_ask_tools(root),
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        if not change.changed:
            return ""
        return f"Configured reviewed KALI agent policy in {change.path.name}"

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
        try:
            temperature = float(getattr(ai, "temperature", 0.2))
        except (TypeError, ValueError):
            temperature = None
        try:
            top_p = float(getattr(ai, "top_p", 1.0))
        except (TypeError, ValueError):
            top_p = None
        try:
            from aura.ai.thinking_control import agent_thinking_option

            thinking = agent_thinking_option(self._ollama_base_url(), model_name)
        except Exception:
            thinking = None
        change = manager.ensure_local_ollama(
            model=model_name,
            small_model=model_name,
            base_url=self._ollama_v1_base_url(),
            context=context,
            output=output,
            tool_call=True,
            keep_alive=keep_alive,
            thinking=thinking,
            temperature=temperature,
            top_p=top_p,
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        agent_change = manager.ensure_local_agent(
            output=output,
            mcp_read_only_tools=self._kilo_mcp_read_only_tools(root),
            mcp_ask_tools=self._kilo_mcp_ask_tools(root),
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        self._kilo_tool_schema_count = 1
        self._kilo_tool_schema_tokens = 443
        if change.changed or agent_change.changed:
            note = f"Configured Kilo Ollama model in {change.path.name}"
            if agent_change.changed:
                note += f"; added reviewed KALI agent '{LOCAL_AGENT_NAME}'"
            if change.warnings:
                note += " (" + "; ".join(change.warnings) + ")"
            return note
        return ""
    def _ensure_kilo_ollama_config(self, root: Path, model_id: str) -> str:
        """Check project Kilo config for the selected local Ollama model.

        Returns an empty string when Kilo already knows this model; otherwise a
        note describing what was missing.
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
        registered = {str(name).strip() for name in (state.get("registered_models") or [])}
        model_known = actual_model == expected_model or model_name in registered
        if model_known and actual_base == expected_base:
            return ""
        return (
            f"Local Ollama model selected ({expected_model}) but Kilo config is not configured for it. "
            f"Use Local Models > Apply to Kilo config (target: {config_path.name})."
        )
    def _unload_other_ollama_models(self, keep_model: str) -> list[str]:
        """Unload other large resident Ollama models so one model fits in RAM."""
        try:
            import httpx
        except Exception:
            return []
        try:
            timeout = httpx.Timeout(5.0, connect=1.5)
            with httpx.Client(base_url=self._ollama_base_url(), timeout=timeout) as client:
                ps = client.get("/api/ps").json()
                running = ps.get("models", []) if isinstance(ps, dict) else []
                unloaded: list[str] = []
                for entry in running:
                    if not isinstance(entry, dict):
                        continue
                    name = str(entry.get("name") or "")
                    if not name or name == keep_model:
                        continue
                    if float(entry.get("size") or 0) / (1024**3) < 1.0:
                        continue
                    client.post(
                        "/api/generate",
                        json={"model": name, "prompt": "", "keep_alive": 0},
                    )
                    unloaded.append(name)
                return unloaded
        except Exception:
            return []
