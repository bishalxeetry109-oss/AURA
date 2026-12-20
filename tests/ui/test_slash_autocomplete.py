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


def test_popup_filters_and_executes_command(qapp, app_state, tmp_path: Path) -> None:
    panel = ChatPanel(app_state)

    panel.input.setPlainText("/co")
    assert panel.input._slash_popup.isVisible()
    assert panel.input._slash_popup.count() == 2
    item = panel.input._slash_popup.item(0)
    assert str(item.data(Qt.ItemDataRole.UserRole)) == "/code"

    panel.input._accept_slash_item(item)
    assert not panel.input._slash_popup.isVisible()
    assert _mode_of(panel).lower() == "code"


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
    for expected in ("/kilo", "/code", "/plan", "/ask", "/debug",
                     "/review", "/diff", "/context", "/new", "/fork", "/clear", "/help"):
        assert expected in cmds


def test_mention_popup_lists_kilo_agents(qapp, app_state, tmp_path: Path) -> None:
    agents_dir = tmp_path / ".kilo" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "tester.md").write_text(
        "---\ndescription: Writes and runs tests\nmode: subagent\n---\nBody\n",
        encoding="utf-8",
    )
    panel = ChatPanel(app_state)

    candidates = panel._mention_agent_candidates()
    assert ("tester", "Writes and runs tests") in candidates

    panel.input.setPlainText("have @tes")
    popup = panel.input._mention_popup
    assert popup.isVisible()
    texts = [popup.item(i).text() for i in range(popup.count())]
    assert any("@tester" in t and "Writes and runs tests" in t for t in texts)

    agent_row = next(i for i, t in enumerate(texts) if "@tester" in t)
    popup.setCurrentRow(agent_row)
    panel.input._accept_mention_item(popup.currentItem())
    assert "@tester " in panel.input.toPlainText()
    # Agent mentions are prompt text only — nothing attached as file context.
    assert panel._attached_contexts == []
