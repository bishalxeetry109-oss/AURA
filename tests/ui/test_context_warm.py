"""Context pre-fetch: symbol/embedding indexes build off the GUI thread."""
import time

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def _pump(qapp, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


def test_embedding_store_ready_returns_immediately_and_indexes_async(
    qapp, app_state, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "mod.py").write_text("def foo():\n    pass\n", encoding="utf-8")

    panel = ChatPanel(app_state)
    started = time.monotonic()
    panel._embedding_store_ready(str(tmp_path))
    elapsed = time.monotonic() - started

    # First call must not run index_project on the GUI thread.
    assert elapsed < 1.0
    assert panel._embedding_worker is not None

    # The worker finishes and caches the store; a fresh call returns it.
    _pump(qapp)
    assert panel._embedding_cache is not None
    assert panel._embeddings_indexed_at > 0
    assert panel._embedding_store_ready(str(tmp_path)) is panel._embedding_cache
    panel.close()


def test_warm_context_indexes_starts_both_workers(
    qapp, app_state, tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "mod.py").write_text("x = 1\n", encoding="utf-8")

    panel = ChatPanel(app_state)
    panel.warm_context_indexes(str(tmp_path))

    assert panel._symbol_index_worker is not None or panel._symbol_index is not None
    assert panel._embedding_worker is not None or panel._embedding_cache is not None

    _pump(qapp)
    assert panel._symbol_index is not None
    assert panel._embedding_cache is not None
    panel.close()
