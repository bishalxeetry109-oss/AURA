from __future__ import annotations

import os

import pytest

from aura.integrations.kilo_cli import KiloCLI, KiloStatus


def pytest_collection_modifyitems(config, items):
    """Keep xdist-sensitive Qt tests out of parallel workers.

    CI and local ``-n auto`` runs execute the ``serial_qt`` lane separately.
    """
    if not os.environ.get("PYTEST_XDIST_WORKER"):
        return
    skip = pytest.mark.skip(reason="serial_qt runs in the dedicated serial lane")
    for item in items:
        if "serial_qt" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _stub_kilo_discovery(monkeypatch):
    monkeypatch.setattr(
        KiloCLI,
        "status",
        lambda self, timeout=15.0: KiloStatus(
            True, path="kilo", version="test", acp_supported=True
        ),
    )
    monkeypatch.setattr(KiloCLI, "free_models", lambda self, timeout=30.0: [])
    monkeypatch.setattr(KiloCLI, "available_models", lambda self, timeout=30.0: [])
