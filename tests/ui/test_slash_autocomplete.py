"""UI tests for the slash-command autocomplete popup in the chat composer."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.widgets.chat_panel import SLASH_COMMANDS, ChatPanel


def _mode_of(panel: ChatPanel) -> str:
    return str(panel._mode_label or "")


def _await_mention_files(panel: ChatPanel, timeout: float = 5.0) -> list[str]:
    """Mention candidates come from a background scan; poll until it lands."""
    deadline = time.monotonic() + timeout
    files = panel._mention_file_candidates()
    while not files and time.monotonic() < deadline:
        time.sleep(0.02)
        files = panel._mention_file_candidates()
    return files


def test_composer_popups_use_compact_row_slabs(qapp, app_state) -> None:
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    panel = ChatPanel(app_state)
    panel.input.setPlainText("/co")
    assert isinstance(panel.input._slash_popup.itemDelegate(), CompactRowDelegate)
    panel.input.setPlainText("@")
    assert isinstance(panel.input._mention_popup.itemDelegate(), CompactRowDelegate)
    panel.close()


def test_popup_filters_and_executes_command(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)

    panel.input.setPlainText("/k")
    assert panel.input._slash_popup.isVisible()
    assert panel.input._slash_popup.count() == 1
    item = panel.input._slash_popup.item(0)
    assert str(item.data(Qt.ItemDataRole.UserRole)) == "/kilo"

    panel.input._accept_slash_item(item)
    assert not panel.input._slash_popup.isVisible()
    assert "Kilo" in panel.status_label.text()


def test_popup_hides_for_plain_text_and_unknown_token(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)

    panel.input.setPlainText("plain prompt")
    assert not panel.input._slash_popup.isVisible()

    panel.input.setPlainText("/zzz")
    assert not panel.input._slash_popup.isVisible()


def test_mention_popup_lists_quick_contexts_and_files(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("print('hi')\n", encoding="utf-8")

    panel.input.setPlainText("explain @")
    _await_mention_files(panel)
    # Re-typing the token refreshes the popup from the completed scan.
    panel.input.setPlainText("explain @")
    popup = panel.input._mention_popup
    assert popup.isVisible()
    texts = [popup.item(i).text() for i in range(popup.count())]
    assert any("Active Editor File" in t for t in texts)
    assert any("@app/main.py" in t for t in texts)

    # Accepting the file entry replaces the token and attaches the content.
    file_row = next(i for i, t in enumerate(texts) if "@app/main.py" in t)
    popup.setCurrentRow(file_row)
    panel.input._accept_mention_item(popup.currentItem())
    assert "@app/main.py " in panel.input.toPlainText()
    assert any(label == "File: app/main.py" for label, _ in panel._attached_contexts)


def test_mention_quick_context_emits_signal(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)
    emitted: list[str] = []
    panel.context_requested.connect(emitted.append)

    panel.input.setPlainText("attach @diff")
    popup = panel.input._mention_popup
    assert popup.isVisible()
    panel.input._accept_mention_item(popup.currentItem())
    assert emitted and emitted[0] == "git_diff"
    assert "@diff" not in panel.input.toPlainText()


def test_mention_files_scan_skips_ignored_dirs(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.cpython.pyc").write_bytes(b"\x00\x01")

    files = _await_mention_files(panel)
    assert "src/a.py" in files
    assert not any("__pycache__" in f for f in files)


def test_command_table_matches_web() -> None:
    cmds = [c for c, _ in SLASH_COMMANDS]
    for expected in ("/kilo", "/new", "/fork", "/stop", "/steer", "/undo", "/export", "/clear", "/help"):
        assert expected in cmds
    for removed in ("/code", "/plan", "/ask", "/debug", "/review", "/diff", "/context"):
        assert removed not in cmds
