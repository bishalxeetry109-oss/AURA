"""Workspace file watcher: external edits incrementally re-index symbols."""
import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401

    QT_BINDING = "PySide6"
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.symbol_index import SymbolIndex
from aura.ui.main_window import _WatchIndexWorker, _WorkspaceWatcher


def _pump(qapp, timeout: float = 0.1) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)


def _search_names(db_path: Path, root: Path, query: str) -> set[str]:
    probe = SymbolIndex(db_path)
    try:
        return {s.name for s in probe.search(root, query)}
    finally:
        probe.close()


def test_watcher_reports_changed_and_new_files(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    ws = tmp_path / "ws"
    ws.mkdir()
    mod = ws / "mod.py"
    mod.write_text("x = 1\n", encoding="utf-8")

    watcher = _WorkspaceWatcher(debounce_ms=50)
    emitted: list[list[str]] = []
    watcher.files_changed.connect(emitted.append)
    watcher.watch(ws)
    try:
        mod.write_text("x = 2\n", encoding="utf-8")
        deadline = time.monotonic() + 3.0
        while not emitted and time.monotonic() < deadline:
            _pump(qapp)
        assert emitted, "watcher never reported the file change"
        assert any(str(mod) in paths for paths in emitted) or any(
            paths == [] for paths in emitted
        ), f"unexpected payload: {emitted}"
    finally:
        watcher.stop()
        watcher.deleteLater()


def test_watch_index_worker_indexes_paths_and_deletes(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    from aura.core.config import data_dir

    db = data_dir() / "symbols.db"
    ws = tmp_path / "ws"
    ws.mkdir()
    mod = ws / "mod.py"
    mod.write_text("def foo():\n    pass\n", encoding="utf-8")
    gone = ws / "gone.py"
    gone.write_text("def old():\n    pass\n", encoding="utf-8")

    index = SymbolIndex(db)
    index.index_project(ws)
    index.close()
    assert "foo" in _search_names(db, ws, "foo")
    assert "old" in _search_names(db, ws, "old")

    # External edit adds a symbol; the deleted file must drop its symbols.
    mod.write_text("def foo():\n    pass\n\ndef bar():\n    pass\n", encoding="utf-8")
    gone.unlink()

    _WatchIndexWorker(str(ws), [str(mod), str(gone)]).run()

    names = _search_names(db, ws, "")
    assert "bar" in names
    assert "old" not in names


def test_watch_index_worker_merkle_rescan(qapp, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("AURA_DATA_DIR", str(tmp_path / "data"))
    from aura.core.config import data_dir

    db = data_dir() / "symbols.db"
    ws = tmp_path / "ws"
    ws.mkdir()
    index = SymbolIndex(db)
    index.index_project(ws)
    index.close()

    (ws / "fresh.py").write_text("def baz():\n    pass\n", encoding="utf-8")

    _WatchIndexWorker(str(ws), []).run()

    assert "baz" in _search_names(db, ws, "baz")
