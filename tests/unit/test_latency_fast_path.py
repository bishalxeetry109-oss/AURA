"""Latency fast-path tests: connection pooling and model keep-alive.

The Ollama link used to open a fresh TCP connection per request and let
Ollama unload the model after 5 minutes idle — both add seconds to agent
steps. The pool reuses clients per event loop; the keep-alive default
keeps the model resident between steps.
"""
from __future__ import annotations

import asyncio

from aura.ai.http_pool import get_client
from aura.ai.model_manager import ModelManager
from aura.ai.providers.ollama import OllamaProvider
from aura.core.config import AppConfig


def test_pool_reuses_client_within_one_loop() -> None:
    async def _check() -> None:
        p = OllamaProvider()
        c1 = get_client(p.base_url, 120.0)
        c2 = get_client(p.base_url, 120.0)
        assert c1 is c2
        # Different timeout bucket -> separate client, same loop.
        c3 = get_client(p.base_url, 30.0)
        assert c3 is not c1

    asyncio.run(_check())


def test_pool_new_loop_gets_fresh_client() -> None:
    clients: list[object] = []

    async def _grab() -> None:
        clients.append(get_client("http://127.0.0.1:11434", 120.0))

    asyncio.run(_grab())
    asyncio.run(_grab())
    assert clients[0] is not clients[1]


def test_chat_default_keep_alive_keeps_model_resident() -> None:
    captured: dict = {}

    class _FakeProvider(OllamaProvider):
        async def chat(self, messages, **kwargs):
            captured.update(kwargs)
            return
            yield  # pragma: no cover - makes this an async generator

    mm = ModelManager(AppConfig())
    _fake = _FakeProvider()
    mm.get_provider = lambda: _fake  # type: ignore[method-assign, assignment]

    async def _run() -> None:
        async for _ in mm.chat([]):
            pass

    asyncio.run(_run())
    assert captured.get("keep_alive") == "30m"


def test_chat_explicit_keep_alive_wins() -> None:
    captured: dict = {}

    class _FakeProvider(OllamaProvider):
        async def chat(self, messages, **kwargs):
            captured.update(kwargs)
            return
            yield  # pragma: no cover

    mm = ModelManager(AppConfig())
    _fake = _FakeProvider()
    mm.get_provider = lambda: _fake  # type: ignore[method-assign, assignment]

    async def _run() -> None:
        async for _ in mm.chat([], keep_alive="0"):
            pass

    asyncio.run(_run())
    assert captured.get("keep_alive") == "0"
