"""Provider factory and model manager."""
from __future__ import annotations

import asyncio
import ipaddress
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from aura.ai.base import ChatMessage, ModelInfo, StreamChunk
from aura.ai.model_catalog import (
    CATALOG,
    default_context_for,
    fits_hardware,
    is_installed,
    parse_model_memory_gb,
    recommend_profiles,
)
from aura.ai.providers.anthropic import AnthropicProvider
from aura.ai.providers.ollama import OllamaProvider
from aura.ai.providers.ollama_openai import OllamaOpenAICompatProvider
from aura.ai.providers.openai_compat import OpenAICompatibleProvider
from aura.core.config import AppConfig
from aura.core.hardware import HardwareSnapshot


@dataclass
class ProviderConfig:
    provider: str
    base_url: str
    api_key: str
    model: str


@dataclass
class ModelState:
    """Availability + loading state for a local model on this machine."""

    model_id: str
    installed: bool = False
    availability: str = "unknown"  # installed/missing/unknown
    loading: bool = False
    loaded: bool = False
    fit_status: str = "unknown"
    estimated_memory_gb: float | None = None
    context_length: int = 16384
    tool_calling_validated: bool = False
    notes: list[str] | None = None


class ModelConnectionError(RuntimeError):
    """A provider endpoint could not be reached."""


class ModelManager:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._secret_store: Any = None

    def _get_secret_store(self):
        """Lazy load the secret store."""
        if self._secret_store is None:
            from aura.core.secrets import SecretStore
            self._secret_store = SecretStore()
        return self._secret_store

    def _provider_config(self) -> ProviderConfig:
        ai = self.config.ai
        provider = (ai.provider or "ollama").lower()
        base_url = ai.base_url or ""
        api_key = ai.api_key or ""

        # Local-only mode: block remote providers/endpoints.
        if getattr(ai, "local_only", False):
            local_providers = {"ollama", "ollama_v1", "llamacpp", "openai_compatible"}
            if provider not in local_providers:
                raise ModelConnectionError(
                    f"Local-only mode is enabled; provider '{provider}' is blocked. "
                    "Use Ollama or a local OpenAI-compatible server."
                )
            if base_url and not self._is_local_url(base_url):
                raise ModelConnectionError(
                    f"Local-only mode is enabled; remote base URL blocked: {base_url}"
                )

        # Try to get API key from keyring if not in config
        if not api_key and provider not in ("ollama", "ollama_v1", "llamacpp"):
            store = self._get_secret_store()
            keyring_key = store.get(provider)
            if keyring_key:
                api_key = keyring_key

        model = ai.model_name or ai.model_path or ""
        if provider == "ollama":
            base_url = base_url or "http://127.0.0.1:11434"
            model = model or "qwen2.5-coder:3b"
        elif provider == "ollama_v1":
            base_url = base_url or "http://127.0.0.1:11434/v1"
            model = model or "qwen3-coder:30b"
        elif provider == "ollama_cloud":
            base_url = base_url or "https://ollama.com/v1"
            model = model or "qwen2.5-coder:3b"
        elif provider == "llamacpp":
            base_url = base_url or "http://127.0.0.1:8080/v1"
            model = model or "local-model"
        elif provider == "anthropic":
            base_url = base_url or "https://api.anthropic.com"
        elif provider == "openai":
            base_url = base_url or "https://api.openai.com/v1"
        elif provider == "gemini":
            base_url = base_url or "https://generativelanguage.googleapis.com/v1beta/openai/"
            model = model or "gemini-2.0-flash-exp"
        elif provider == "groq":
            base_url = base_url or "https://api.groq.com/openai/v1"
            model = model or "llama-3.3-70b-versatile"
        elif provider == "openrouter":
            base_url = base_url or "https://openrouter.ai/api/v1"
            model = model or "anthropic/claude-3.5-sonnet"
        return ProviderConfig(provider=provider, base_url=base_url, api_key=api_key, model=model)

    def get_provider(self):
        pc = self._provider_config()
        if pc.provider == "ollama":
            # If user configured /v1 endpoint, use OpenAI-compatible transport.
            if pc.base_url.rstrip("/").endswith("/v1"):
                return OllamaOpenAICompatProvider(base_url=pc.base_url)
            return OllamaProvider(base_url=pc.base_url)
        if pc.provider == "ollama_v1":
            return OllamaOpenAICompatProvider(base_url=pc.base_url)
        if pc.provider == "ollama_cloud":
            return OpenAICompatibleProvider(base_url=pc.base_url, api_key=pc.api_key)
        if pc.provider == "anthropic":
            return AnthropicProvider(base_url=pc.base_url, api_key=pc.api_key)
        # llamacpp, openai, gemini, groq, openrouter, openai_compatible all use OpenAI-compatible API
        return OpenAICompatibleProvider(base_url=pc.base_url, api_key=pc.api_key)

    def get_model(self, role: str = "") -> str:
        """Return model for a role, falling back to active model."""
        role_map = {
            "coding_agent": "role_coding_agent",
            "fast_assistant": "role_fast_assistant",
            "code_review": "role_code_review",
            "prompt_enhancement": "role_prompt_enhancement",
            "documentation": "role_documentation",
        }
        ai = self.config.ai
        attr = role_map.get(role or "")
        if attr:
            value = str(getattr(ai, attr, "") or "").strip()
            if value:
                return value
        return self._provider_config().model

    def suggest_ollama_model(
        self,
        installed: list[str],
        hardware: HardwareSnapshot | None = None,
    ) -> str:
        """Pick a conservative default from installed Ollama models.

        Installed models always win over downloads. When hardware is supplied,
        models that do not fit comfortably alongside Windows/KALI are skipped.
        """
        if not installed:
            return ""
        lower = {m.lower().removeprefix("ollama/"): m for m in installed}
        unique_installed = list(dict.fromkeys(installed))
        if hardware is not None:
            candidates = [
                item
                for item in recommend_profiles(
                    hardware,
                    config=self.config,
                    installed_models=unique_installed,
                )
                if item.get("installed")
            ]
            compatible = [c for c in candidates if c["fit_status"] == "compatible"]
            for item in compatible:
                model_id = item["id"].lower()
                if model_id in lower:
                    return lower[model_id]
                for key, original in lower.items():
                    if ":" not in key and key == model_id.split(":")[0]:
                        return original
            if compatible:
                return str(compatible[0]["id"])
        preferred = [
            "qwen2.5-coder:7b",
            "qwen2.5-coder:3b",
            "qwen2.5-coder:1.5b",
            "qwen3-coder:30b",
            "devstral:24b",
            "llama3.2:3b",
        ]
        for candidate in preferred:
            if candidate.lower() in lower:
                return lower[candidate.lower()]
        for name in unique_installed:
            n = name.lower()
            if "coder" in n or "code" in n:
                return name
        return unique_installed[0]

    def recommend_models(
        self,
        hardware: HardwareSnapshot,
        installed: list[str] | None = None,
        *,
        config: AppConfig | None = None,
    ) -> list[dict[str, Any]]:
        """Hardware-aware model recommendations; installed models rank first."""
        return recommend_profiles(
            hardware,
            config=config or self.config,
            installed_models=installed or [],
        )

    def model_memory_estimate(self, model_id: str) -> float | None:
        for profile in CATALOG:
            if profile.id == model_id.strip().removeprefix("ollama/").lower():
                return profile.estimated_memory_gb
        return parse_model_memory_gb(model_id)

    def model_state(
        self,
        model_id: str,
        *,
        installed: list[str] | None = None,
        running_models: list[dict[str, Any]] | None = None,
        hardware: HardwareSnapshot | None = None,
    ) -> ModelState:
        """Combine catalog fit, installed availability and running/loading state."""
        clean = model_id.strip().removeprefix("ollama/")
        has_installed = is_installed(clean, installed) if installed is not None else False
        running_names: set[str] = set()
        for item in running_models or []:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("model") or "")
                if name:
                    running_names.add(name.lower().removeprefix("ollama/"))
        loaded = any(
            name == clean.lower()
            or (":" not in name and name == clean.lower().split(":")[0])
            for name in running_names
        )
        profile = next((p for p in CATALOG if p.id == clean.lower()), None)
        fit_status = "unknown"
        notes: list[str] = []
        if hardware is not None and profile is not None:
            fit_status, notes = fits_hardware(profile, hardware, config=self.config)
        return ModelState(
            model_id=clean,
            installed=has_installed if installed is not None else bool(running_names),
            availability=(
                "installed"
                if (has_installed or loaded)
                else ("missing" if installed is not None else "unknown")
            ),
            loading=loaded and not any(
                bool(item.get("size_vram")) for item in (running_models or []) if isinstance(item, dict)
            ),
            loaded=loaded,
            fit_status=fit_status,
            estimated_memory_gb=(
                profile.estimated_memory_gb if profile is not None else parse_model_memory_gb(clean)
            ),
            context_length=default_context_for(clean),
            tool_calling_validated=False,
            notes=notes,
        )

    def set_api_key(self, provider: str, api_key: str) -> bool:
        """Store an API key for a provider in the keyring.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")
            api_key: The API key to store

        Returns:
            True if stored successfully, False otherwise
        """
        store = self._get_secret_store()
        return store.set(provider, api_key)

    def get_api_key(self, provider: str) -> str | None:
        """Get the API key for a provider from the keyring.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")

        Returns:
            The API key if found, None otherwise
        """
        store = self._get_secret_store()
        return store.get(provider)

    async def list_models(self) -> list[ModelInfo]:
        return await self.get_provider().list_models()

    async def chat(
        self,
        messages: list[ChatMessage],
        *,
        model: str | None = None,
        role: str | None = None,
        temperature: float | None = None,
        tools: list[dict[str, Any]] | None = None,
        stream: bool = True,
        options: dict[str, Any] | None = None,
        keep_alive: str | int | None = None,
        think: bool | None = None,
        format: str | dict[str, Any] | None = None,
        cancel=None,
    ) -> AsyncIterator[StreamChunk]:
        pc = self._provider_config()
        provider = self.get_provider()
        use_model = model or (self.get_model(role) if role else pc.model)
        temp = self.config.ai.temperature if temperature is None else temperature
        kwargs: dict[str, Any] = {
            "model": use_model,
            "temperature": temp,
            "tools": tools,
            "stream": stream,
        }
        if isinstance(provider, (OllamaProvider, OllamaOpenAICompatProvider)):
            merged_opts: dict[str, Any] = {}
            num_ctx = getattr(self.config.ai, "ollama_context_tokens", None)
            num_predict = getattr(self.config.ai, "ollama_output_tokens", None)
            from aura.core.context_budget import estimate_tokens
            from aura.core.prompt_layout import CompactedMessage, compact_history, dynamic_num_ctx

            estimated = sum(
                estimate_tokens(m.content) for m in messages if isinstance(getattr(m, "content", None), str)
            )
            if isinstance(num_ctx, int) and num_ctx > 0:
                if estimated * 3 // 2 > num_ctx:
                    num_ctx = max(num_ctx, dynamic_num_ctx(estimated))
                merged_opts["num_ctx"] = num_ctx
                if estimated > max(4096, num_ctx // 2) and len(messages) > 6:
                    compacted = compact_history(
                        [CompactedMessage(role=m.role, content=m.content) for m in messages],
                        max_tokens=max(2048, num_ctx // 2),
                    )
                    if len(compacted) == len(messages):
                        messages = [
                            type(original)(
                                role=compacted_msg.role,
                                content=compacted_msg.content,
                                name=getattr(original, "name", ""),
                                tool_call_id=getattr(original, "tool_call_id", ""),
                                tool_calls=getattr(original, "tool_calls", []) or [],
                            )
                            for original, compacted_msg in zip(messages, compacted, strict=True)
                        ]
            if isinstance(num_predict, int) and num_predict > 0:
                merged_opts["num_predict"] = num_predict
            if options:
                merged_opts.update(options)
            if merged_opts:
                kwargs["options"] = merged_opts
            # Keep the model resident between agent steps: an unload/reload
            # cycle costs far more than the request itself.
            effective_keep_alive = keep_alive
            if effective_keep_alive is None:
                configured = str(getattr(self.config.ai, "ollama_keep_alive", "") or "").strip()
                effective_keep_alive = configured or None
            if effective_keep_alive is not None:
                kwargs["keep_alive"] = effective_keep_alive
            if isinstance(provider, OllamaProvider):
                effective_think = think
                if effective_think is None:
                    effective_think = bool(getattr(self.config.ai, "chat_think", False))
                import inspect

                params = inspect.signature(provider.chat).parameters
                accepts = "think" in params or any(
                    p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
                )
                if accepts:
                    kwargs["think"] = effective_think
                if format is not None and (
                    "format" in params
                    or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
                ):
                    kwargs["format"] = format
                if cancel is not None and (
                    "cancel" in params
                    or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
                ):
                    kwargs["cancel"] = cancel
        max_attempts = max(1, int(getattr(self.config.ai, "retry_max_attempts", 3) or 3))
        base_delay = float(getattr(self.config.ai, "retry_base_delay", 1.0) or 1.0)
        fallback_model = str(getattr(self.config.ai, "fallback_model", "") or "").strip()

        models_to_try = [use_model]
        if fallback_model and fallback_model != use_model:
            models_to_try.append(fallback_model)

        last_error: Exception | None = None
        for try_model in models_to_try:
            kwargs["model"] = try_model
            for attempt in range(max_attempts):
                try:
                    async for chunk in provider.chat(messages, **kwargs):
                        yield chunk
                    return  # Success — stream fully consumed
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout) as exc:
                    last_error = exc
                    if attempt < max_attempts - 1:
                        await asyncio.sleep(base_delay * (2 ** attempt))
                        continue
                    break  # Move to next model (fallback)
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code >= 500:
                        last_error = exc
                        if attempt < max_attempts - 1:
                            await asyncio.sleep(base_delay * (2 ** attempt))
                            continue
                        break
                    # Client errors (4xx) — no retry
                    detail = self._http_error_detail(exc)
                    raise ModelConnectionError(
                        f"{pc.provider} request failed ({exc.response.status_code}) for '{try_model}'. {detail}"
                    ) from exc

        if last_error:
            if pc.provider in ("ollama", "ollama_v1") and isinstance(
                last_error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout)
            ):
                raise ModelConnectionError(
                    f"Cannot connect to {pc.provider} at {pc.base_url}. {self._ollama_help(use_model)}"
                ) from last_error
            raise last_error
        if pc.provider in ("ollama", "ollama_v1"):
            raise ModelConnectionError(
                f"Ollama model '{use_model}' unavailable at {pc.base_url}. "
                f"Pull it with `ollama pull {use_model}` or pick an installed model. "
                f"{self._ollama_help(use_model)}"
            )
        raise ModelConnectionError("Model unavailable after retries and fallback")

    @staticmethod
    def _is_local_url(url: str) -> bool:
        raw = (url or "").strip()
        if not raw:
            return False
        if "://" not in raw:
            raw = f"http://{raw}"
        try:
            host = (urlparse(raw).hostname or "").lower().rstrip(".")
        except ValueError:
            return False
        if not host:
            return False
        if host == "localhost":
            return True
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return False

    @staticmethod
    def _http_error_detail(exc: httpx.HTTPStatusError) -> str:
        try:
            data = exc.response.json()
            if isinstance(data, dict):
                for key in ("error", "message", "detail"):
                    value = data.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()[:300]
                    if isinstance(value, dict):
                        msg = value.get("message") or value.get("error")
                        if isinstance(msg, str) and msg.strip():
                            return msg.strip()[:300]
        except Exception:
            pass
        text = (exc.response.text or "").strip()
        return text[:300]

    def _ollama_help(self, model: str) -> str:
        return (
            f"Start Ollama (`ollama serve`) and ensure `{model}` is installed (`ollama pull {model}`). "
            "Use Tools > AI Model to test the connection or select an installed model. "
            "Kilo CLI is a separate agent and is not used as a fallback."
        )
