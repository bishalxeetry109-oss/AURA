"""Shared httpx client pooling for local AI providers.

Providers used to build a fresh ``httpx.AsyncClient`` per request, which
re-does the TCP handshake on every agent step and never reuses connections
— noticeable with parallel subagents hammering the same Ollama endpoint.

Clients are cached per (event loop, base_url, timeout): pooling works
within one agent task (the running loop is stable across steps), and
entries die with the loop, so a new ``asyncio.run()`` task never reuses
sockets bound to a dead selector.
"""
from __future__ import annotations

import asyncio
import weakref

import httpx

# One entry per live event loop; the loop itself is the weak key.
_clients: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()

_LIMITS = httpx.Limits(
    max_connections=16,
    max_keepalive_connections=8,
    keepalive_expiry=600.0,
)


async def close_loop_clients() -> None:
    """Close every pooled client bound to the running loop.

    Entries are keyed by event loop; a caller that drives one request with
    ``asyncio.run()`` creates a fresh loop, so without this the sockets of the
    dead loop are only released at GC (``ResourceWarning: unclosed transport``).
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    per_loop = _clients.pop(loop, None)
    if not per_loop:
        return
    for client in per_loop.values():
        try:
            await client.aclose()
        except Exception:
            pass


def run_async(coro):
    """``asyncio.run`` that also closes this loop's pooled HTTP clients.

    Use for one-shot calls from a worker thread: the loop only lives for this
    call, so its connection pool must not outlive it.
    """

    async def _wrapped():
        try:
            return await coro
        finally:
            await close_loop_clients()

    wrapped = _wrapped()
    try:
        return asyncio.run(wrapped)
    except BaseException:
        wrapped.close()
        coro.close()
        raise


def get_client(base_url: str, timeout: float) -> httpx.AsyncClient:
    """Return a pooled AsyncClient for this loop + endpoint.

    Falls back to an un-pooled client if the running loop cannot be
    weak-referenced.
    """
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return httpx.AsyncClient(timeout=timeout, limits=_LIMITS)
    try:
        per_loop = _clients.get(loop)
    except TypeError:
        return httpx.AsyncClient(timeout=timeout, limits=_LIMITS)
    if per_loop is None:
        per_loop = {}
        _clients[loop] = per_loop
    key = (base_url.rstrip("/"), round(timeout))
    client = per_loop.get(key)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(timeout=timeout, limits=_LIMITS)
        per_loop[key] = client
    return client
