"""ChatPanel Ollama mixin: server URLs, model probing and project Kilo config writes."""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path

from aura.integrations.kilo_config import (
    KiloConfigManager,
    default_project_config_path,
)
from aura.ui.qt import QObject, Signal, Slot
from aura.ui.widgets.chat_panel_ui import _esc


class _ModelWarmRelay(QObject):
    """Queues the prefix warm back onto the GUI thread after a model load."""

    loaded = Signal()


_OLLAMA_PROBE_TTL_SECONDS = 300.0
# A CPU-bound Ollama can stall /api/tags for several seconds while a model
# loads, so one short request would report a working server as dead.
_OLLAMA_PROBE_TIMEOUT_SECONDS = 8.0
_OLLAMA_PROBE_CONNECT_TIMEOUT_SECONDS = 2.0
_OLLAMA_PROBE_ATTEMPTS = 3
_OLLAMA_PROBE_RETRY_DELAY_SECONDS = 0.75
# Keep-alive touches an already-resident model; refreshing it every few
# minutes is enough to stop idle eviction without an extra Ollama request on
# every send.
_OLLAMA_KEEP_ALIVE_TTL_SECONDS = 300.0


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
        return self._ollama_base_url().rstrip("/") + "/v1"
    def _kilo_gateway_v1_url(
        self,
        *,
        context: int | None = None,
        keep_alive: str | None = None,
    ) -> str:
        """Return the loopback gateway URL Kilo talks to for local models.

        The gateway pins the runner context per turn and records timing; if it
        cannot start, fall back to the direct Ollama URL.
        """
        try:
            from aura.integrations.ollama_gateway import OllamaInferenceGateway

            gateway = getattr(self, "_kilo_ollama_gateway", None)
            if gateway is None:
                gateway = OllamaInferenceGateway(
                    self._ollama_base_url(),
                    context=int(context or 0),
                    keep_alive=str(keep_alive or "1h"),
                )
                self._kilo_ollama_gateway = gateway
            else:
                gateway.configure(context=context, keep_alive=keep_alive)
            gateway.ensure_started()
            return gateway.v1_url
        except Exception:
            return self._ollama_v1_base_url()
    def _ollama_keep_alive(self, model: str) -> None:
        """Ask Ollama to keep ``model`` resident without forcing a context reload.

        An empty ``/api/generate`` with no ``options`` keeps whichever context
        size the model is already loaded with. Sending a different ``num_ctx``
        than the active Kilo request makes Ollama reload the model and discard
        its KV cache, which turned the throttle back into a multi-second stall.
        """
        try:
            import httpx

            payload: dict = {"model": model, "prompt": "", "keep_alive": "1h"}
            with httpx.Client(base_url=self._ollama_base_url(), timeout=120.0) as client:
                client.post("/api/generate", json=payload)
        except Exception:
            pass
    def _request_ollama_keep_alive(self, model: str) -> None:
        """Keep a local model resident without an Ollama call on every send."""
        wanted = str(model or "").strip()
        if not wanted:
            return
        now = time.monotonic()
        stamps = self._kilo_ollama_keep_alive_at
        last = float(stamps.get(wanted, 0.0) or 0.0)
        if now - last < _OLLAMA_KEEP_ALIVE_TTL_SECONDS:
            return
        stamps[wanted] = now
        threading.Thread(
            target=self._ollama_keep_alive,
            args=(wanted,),
            daemon=True,
            name="ollama-keep-alive",
        ).start()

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

    @staticmethod
    def _kilo_config_fingerprint(root: Path) -> tuple:
        """Digest the Kilo config fields Kilo reloads per ACP process.

        Hashes the parsed semantic content instead of mtime/size so a
        formatting-only rewrite by Kilo does not recycle a warm ACP process.
        """
        path = default_project_config_path(root)
        try:
            data = KiloConfigManager(path).load()
            payload = json.dumps(
                data, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            )
        except Exception:
            try:
                payload = path.read_bytes().decode("utf-8", errors="replace")
            except OSError:
                payload = ""
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        return (str(path), digest)

    def _refresh_kilo_client_for_config(self, root: Path) -> None:
        """Cycle the long-lived Kilo ACP process when project MCP settings change.

        Kilo loads project agent permissions and MCP tool exposure per ACP
        process. Reusing one process after an allowlist/server change kept the
        old tools visible to new sessions, so the next task must connect fresh.
        """
        fingerprint = self._kilo_config_fingerprint(root)
        previous = getattr(self, "_kilo_client_config_fingerprint", None)
        if self._kilo_acp_client is None or previous is None:
            self._kilo_client_config_fingerprint = fingerprint
            return
        if fingerprint == previous:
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

    def _kilo_config_sync_key(self, root: Path, selected_model: str) -> tuple:
        """Everything that changes the generated Kilo project config."""
        config = getattr(self.state.model_manager, "config", None)
        ai = getattr(config, "ai", None)
        return (
            str(root),
            selected_model,
            self._kilo_config_fingerprint(root),
            int(getattr(ai, "ollama_context_tokens", 0) or 0),
            int(getattr(ai, "ollama_output_tokens", 0) or 0),
            str(getattr(ai, "ollama_keep_alive", "") or ""),
            getattr(ai, "temperature", None),
            getattr(ai, "top_p", None),
        )

    def _sync_kilo_project_config(self, root: Path, selected_model: str) -> str:
        """Keep project Kilo config aligned with the selected model and reviewed agent.

        Kilo reloads project config per process, so an unchanged fingerprint
        and model/settings tuple means the previous sync already wrote the
        exact same bytes. Skip the repeated parse/write cycle on every send.
        """
        key = self._kilo_config_sync_key(root, selected_model)
        cached = getattr(self, "_kilo_config_sync_cache", None)
        if cached is not None and cached[0] == key:
            return ""
        config_note = self._ensure_kilo_ollama_config(root, selected_model)
        config_note = self._write_kilo_ollama_config(root, selected_model) or config_note
        self._kilo_config_sync_cache = (self._kilo_config_sync_key(root, selected_model),)
        return config_note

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

            thinking = agent_thinking_option(
                self._ollama_base_url(), model_name, timeout=2.0
            )
        except Exception:
            thinking = None
        change = manager.ensure_local_ollama(
            model=model_name,
            small_model=model_name,
            base_url=self._kilo_gateway_v1_url(context=context, keep_alive=keep_alive),
            context=context,
            output=output,
            tool_call=True,
            keep_alive=keep_alive,
            thinking=thinking,
            temperature=temperature,
            top_p=top_p,
            allow_sidecar_for_jsonc=allow_sidecar,
        )
        permission_change = manager.ensure_native_permissions()
        tool_output_change = manager.ensure_tool_output_limits(
            allow_sidecar_for_jsonc=allow_sidecar
        )
        self._kilo_tool_schema_count = 0
        self._kilo_tool_schema_tokens = 0
        if change.changed or permission_change.changed or tool_output_change.changed:
            note = f"Configured Kilo Ollama model in {change.path.name}"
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
        expected_bases = {self._ollama_v1_base_url().rstrip("/")}
        gateway = getattr(self, "_kilo_ollama_gateway", None)
        try:
            gateway_url = gateway.v1_url.rstrip("/") if gateway is not None else ""
        except Exception:
            gateway_url = ""
        if gateway_url:
            expected_bases.add(gateway_url)
        actual_model = str(state.get("model") or "")
        actual_base = str(state.get("base_url") or "").rstrip("/")
        registered = {str(name).strip() for name in (state.get("registered_models") or [])}
        model_known = actual_model == expected_model or model_name in registered
        if model_known and actual_base in expected_bases:
            return ""
        return (
            f"Local Ollama model selected ({expected_model}) but Kilo config is not configured for it. "
            f"Use Local Models > Apply to Kilo config (target: {config_path.name})."
        )

    def _warm_selected_local_model(self, *_args) -> None:
        """Preload the newly selected local model and its agent prefix."""
        try:
            model_id = self._routed_kilo_model_id()
        except Exception:
            return
        if not model_id.startswith("ollama/"):
            return
        name = model_id.removeprefix("ollama/")
        warmed = getattr(self, "_kilo_warm_models_at", None)
        if warmed is None:
            warmed = {}
            self._kilo_warm_models_at = warmed
        now = time.monotonic()
        if now - float(warmed.get(name, 0.0) or 0.0) < _OLLAMA_PROBE_TTL_SECONDS:
            return
        warmed[name] = now
        try:
            ai = getattr(self.state.config_service.config, "ai", None)
            keep_alive = str(getattr(ai, "ollama_keep_alive", "1h") or "1h")
            num_ctx = int(getattr(ai, "ollama_context_tokens", 0) or 0) or None
        except Exception:
            keep_alive, num_ctx = "1h", None
        base_url = self._ollama_base_url()
        relay = _ModelWarmRelay(self)
        if hasattr(self, "_maybe_start_kilo_prefix_warm"):
            relay.loaded.connect(self._maybe_start_kilo_prefix_warm)

        def _warm() -> None:
            try:
                from aura.integrations.ollama_runtime import OllamaRuntimeManager

                OllamaRuntimeManager(base_url).load_model(
                    name, keep_alive=keep_alive, num_ctx=num_ctx
                )
                try:
                    from aura.ai.thinking_control import agent_thinking_option

                    agent_thinking_option(base_url, name, timeout=60.0)
                except Exception:
                    pass
            except Exception:
                pass
            finally:
                try:
                    relay.loaded.emit()
                except RuntimeError:
                    pass

        threading.Thread(
            target=_warm,
            daemon=True,
            name="ollama-warm-model",
        ).start()
