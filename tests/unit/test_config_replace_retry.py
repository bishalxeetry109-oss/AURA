"""Config save retries transient Windows file-lock errors on replace."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from aura.core import config as config_module
from aura.core.config import ConfigService


def test_save_retries_transient_permission_error_on_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = ConfigService(tmp_path / "config.json")
    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src: str, dst: str) -> None:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError(13, "Access is denied", str(dst))
        real_replace(src, dst)

    sleeps: list[float] = []
    monkeypatch.setattr(config_module.os, "replace", flaky)
    monkeypatch.setattr(config_module.time, "sleep", sleeps.append)

    service.save()

    assert calls["n"] == 3
    assert len(sleeps) == 2
    assert service.path.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_save_raises_after_repeated_permission_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = ConfigService(tmp_path / "config.json")

    def always_locked(src: str, dst: str) -> None:
        raise PermissionError(13, "Access is denied", str(dst))

    monkeypatch.setattr(config_module.os, "replace", always_locked)
    monkeypatch.setattr(config_module.time, "sleep", lambda _seconds: None)

    with pytest.raises(PermissionError):
        service.save()

    assert not list(tmp_path.glob("*.tmp"))
