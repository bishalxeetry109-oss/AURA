"""G-13: file-backed chat attachments refresh when their source changes."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.chat_panel import ChatPanel


def test_attached_file_refreshes_when_source_changes(qapp, app_state):
    panel = ChatPanel(app_state)
    panel.attach_context("File: a.py", "old content", source="/ws/a.py")
    panel.set_attachment_freshness_provider(lambda source: "new content")
    prompt = panel._compose_prompt_with_attachments("what changed?")
    assert "new content" in prompt
    assert "old content" not in prompt
    assert "Refreshed 1 attachment" in panel._status_text
    panel.deleteLater()


def test_unchanged_or_unavailable_source_keeps_attachment(qapp, app_state):
    panel = ChatPanel(app_state)
    panel.attach_context("File: a.py", "same", source="/ws/a.py")
    panel.set_attachment_freshness_provider(lambda source: "same")
    assert panel._refresh_stale_attachments() == []
    panel.set_attachment_freshness_provider(lambda source: None)
    assert panel._refresh_stale_attachments() == []
    assert panel._attached_contexts[0][1] == "same"
    panel.deleteLater()


def test_manual_attachment_without_source_is_not_refreshed(qapp, app_state):
    panel = ChatPanel(app_state)
    panel.attach_context("Selection: a.py", "selected text")
    panel.set_attachment_freshness_provider(lambda source: "different")
    assert panel._refresh_stale_attachments() == []
    assert panel._attached_contexts[0][1] == "selected text"
    panel.deleteLater()


def test_clear_and_remove_drop_freshness_metadata(qapp, app_state):
    panel = ChatPanel(app_state)
    panel.attach_context("File: a.py", "x", source="/ws/a.py")
    panel.remove_context("File: a.py")
    assert panel._attachment_sources == {}
    assert panel._attachment_digests == {}
    panel.attach_context("File: b.py", "y", source="/ws/b.py")
    panel.clear_contexts()
    assert panel._attachment_sources == {}
    assert panel._attachment_digests == {}
    panel.deleteLater()


def test_main_window_refreshes_attachment_from_live_editor_buffer(qapp, app_state):
    from aura.ui.main_window import MainWindow

    root = Path(app_state.workspace.root)
    target = root / "a.py"
    target.write_text("x = 1\n", encoding="utf-8")
    win = MainWindow(app_state)
    try:
        editor = win.editor_tabs.open_file(str(target))
        editor.set_text("x = 1\n")
        editor._dirty = True  # noqa: SLF001 (test simulates an unsaved edit)
        win._attach_workspace_context("active_file")
        assert win.chat_panel._attachment_sources
        editor.set_text("x = 999\n")
        editor._dirty = True  # noqa: SLF001
        prompt = win.chat_panel._compose_prompt_with_attachments("what is x?")
        assert "x = 999" in prompt
        assert "x = 1" not in prompt
        assert win._attachment_fresh_text(str(target)) == "x = 999\n"
    finally:
        win.close()
        win.deleteLater()
