"""Shared httpx pool helper tests."""
from __future__ import annotations

import asyncio
import gc
import warnings

import pytest

from aura.ai.http_pool import run_async


async def _value() -> int:
    return 42


def test_run_async_returns_value() -> None:
    assert run_async(_value()) == 42


def test_run_async_closes_coroutines_when_a_loop_is_already_running() -> None:
    async def outer() -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            with pytest.raises(RuntimeError):
                run_async(_value())
            gc.collect()
        assert not [item for item in caught if "never awaited" in str(item.message)]

    asyncio.run(outer())
