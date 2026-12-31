"""Chat section v2 QSS layer and header status dot."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.chat_panel import ChatPanel


def test_chat_v2_layer_is_balanced_and_last() -> None:
    for theme in ("dark", "light", "aurora", "kali", "cyber", "nord", "solar"):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}"), theme
        assert "Chat section v2" in qss
        assert qss.index("Chat section v2") > qss.index("Agent dock cards")
    qss = build_qss("dark")
    for selector in (
        "QFrame#chatHeaderBar",
        "QFrame#chatComposer[focused=\"true\"]",
        "QPushButton#jumpLatestBtn",
        "QToolButton#chatFindButton",
        "QFrame#starterCard:hover",
    ):
        assert selector in qss, selector


def test_consecutive_tool_rows_group_into_collapsible_activity(qapp, app_state) -> None:
    from aura.ui.widgets.chat_cards import _ToolActivityGroup

    panel = ChatPanel(app_state)
    panel._add_bubble("KALI", "Working on it", kind="assistant")
    first = panel._add_tool_row("read_file", "src/app.py")
    second = panel._add_tool_row("apply_patch", "src/app.py")

    groups = panel.chat_body.findChildren(_ToolActivityGroup)
    assert len(groups) == 1
    group = groups[0]
    assert group.cards() == [first, second]
    assert group.is_expanded()
    assert "2 steps" in group.header.text()

    group.header.click()
    assert not group.is_expanded()
    group.header.click()
    assert group.is_expanded()

    first.set_running()
    assert "1 running" in group.header.text()
    first.set_failed()
    assert "1 failed" in group.header.text()

    panel._add_bubble("You", "Next task", kind="user")
    assert not group.is_expanded()
    panel._add_tool_row("run_command", "pytest -q")
    assert len(panel.chat_body.findChildren(_ToolActivityGroup)) == 2
    panel.close()


def test_user_bubble_edit_loads_composer(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    bubble = panel._add_bubble("You", "make it better", kind="user")
    assert bubble.edit_msg_btn is not None
    bubble.edit_msg_btn.click()
    assert panel.input.toPlainText() == "make it better"
    panel.close()


def test_user_bubble_has_copy_button(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    bubble = panel._add_bubble("You", "copy me", kind="user")
    assert bubble.copy_msg_btn is not None
    assert bubble.time_label.objectName() == "chatUserTime"
    panel.close()


def test_auto_scroll_pauses_when_user_scrolls_up(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.resize(420, 360)
    panel.show()
    for i in range(25):
        panel._add_bubble("KALI", f"Message {i} " + "lorem ipsum " * 24, kind="assistant")
    for _ in range(6):
        qapp.processEvents()
    bar = panel.chat_scroll.verticalScrollBar()
    assert bar.maximum() > 100

    bar.setValue(max(0, bar.maximum() // 2))
    qapp.processEvents()
    assert panel._chat_follow_tail is False
    scrolled_value = bar.value()

    panel._add_bubble("KALI", "Another long message " + "dolor sit " * 30, kind="assistant")
    for _ in range(6):
        qapp.processEvents()
    assert bar.value() == scrolled_value

    panel._scroll_chat_to_bottom(force=True)
    assert bar.value() == bar.maximum()
    assert panel._chat_follow_tail is True
    panel.close()


def test_header_double_click_renames_saved_chat(qapp, app_state, monkeypatch) -> None:
    from aura.storage.db import SessionRecord
    from aura.ui.widgets import chat_panel as cp

    panel = ChatPanel(app_state)
    session_id = "sess-rename"
    app_state.storage.save_session(
        SessionRecord(
            id=session_id,
            workspace_root=str(app_state.workspace.root),
            mode="kilo",
            messages=[],
            updated_at=1.0,
            title="Old title",
        )
    )
    panel._ide_session_id = session_id
    monkeypatch.setattr(
        cp.QInputDialog,
        "getText",
        staticmethod(lambda *a, **k: ("Fresh title", True)),
    )
    panel.rename_current_session()
    assert app_state.storage.load_session(session_id).title == "Fresh title"
    assert panel.header_title.text() == "Fresh title"
    panel.close()


def test_jump_latest_counts_new_messages_while_scrolled_up(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._add_bubble("KALI", "starter", kind="assistant")
    panel._chat_follow_tail = False
    panel._add_bubble("KALI", "one", kind="assistant")
    assert panel._unseen_messages == 1
    assert "1 new message" in panel._jump_latest_btn.text()

    panel._add_tool_row("read_file", "src/x.py", persist=False)
    assert panel._unseen_messages == 2
    assert "2 new messages" in panel._jump_latest_btn.text()

    panel._scroll_chat_to_bottom(force=True)
    assert panel._unseen_messages == 0
    assert panel._jump_latest_btn.text() == "↓  Jump to latest"
    panel.close()


def test_composer_draft_survives_session_switch(qapp, app_state) -> None:
    from aura.storage.db import SessionRecord

    root = str(app_state.workspace.root)
    for sid in ("s1", "s2"):
        app_state.storage.save_session(
            SessionRecord(
                id=sid,
                workspace_root=root,
                mode="kilo",
                messages=[{"role": "user", "content": "hello"}],
                updated_at=1.0,
                title=sid.upper(),
            )
        )
    panel = ChatPanel(app_state)
    assert panel.load_session("s1")
    panel.input.setPlainText("unfinished prompt")
    assert panel.load_session("s2")
    assert panel.input.toPlainText() == ""
    assert panel.load_session("s1")
    assert panel.input.toPlainText() == "unfinished prompt"
    panel.close()


def test_composer_up_down_recalls_prompt_history(qapp, app_state) -> None:
    from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt

    panel = ChatPanel(app_state)
    panel._prompt_history = ["first prompt", "second prompt"]
    panel.input.setPlainText("current draft")
    cursor = panel.input.textCursor()
    cursor.movePosition(cursor.MoveOperation.Start)
    panel.input.setTextCursor(cursor)

    def press(key) -> None:
        event = QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(panel.input, event)

    press(Qt.Key.Key_Up)
    assert panel.input.toPlainText() == "second prompt"
    press(Qt.Key.Key_Up)
    assert panel.input.toPlainText() == "first prompt"
    press(Qt.Key.Key_Down)
    assert panel.input.toPlainText() == "second prompt"
    press(Qt.Key.Key_Down)
    assert panel.input.toPlainText() == "current draft"
    panel.close()


def test_header_mode_chip_follows_agent_mode(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._set_mode_label("Code")
    assert panel.header_mode_chip.text() == "Code"
    assert "Code" in panel.header_mode_chip.toolTip()
    panel._set_mode_label("Plan")
    assert panel.header_mode_chip.text() == "Plan"
    panel.close()


def test_chat_minimap_shows_for_long_chats_and_jumps(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.resize(420, 320)
    panel.show()
    panel._add_bubble("KALI", "Short chat", kind="assistant")
    for _ in range(4):
        qapp.processEvents()
    panel._sync_chat_minimap()
    assert panel._chat_minimap.isHidden()

    for i in range(25):
        panel._add_bubble("KALI", f"Message {i} " + "lorem ipsum " * 20, kind="assistant")
    panel._add_bubble("You", "Question", kind="user")
    for _ in range(6):
        qapp.processEvents()
    panel._sync_chat_minimap()
    assert not panel._chat_minimap.isHidden()
    assert len(panel._chat_minimap._markers) >= 27

    bar = panel.chat_scroll.verticalScrollBar()
    panel._jump_to_chat_ratio(1.0)
    qapp.processEvents()
    assert bar.value() == bar.maximum()
    panel._jump_to_chat_ratio(0.0)
    assert bar.value() == 0
    panel.close()


def test_header_status_dot_tracks_running_state(qapp, app_state, monkeypatch) -> None:
    panel = ChatPanel(app_state)
    assert panel.header_status_dot.objectName() == "chatHeaderDot"
    assert panel.header_status_dot.property("state") == "idle"

    monkeypatch.setattr(panel, "is_running", lambda: True)
    panel._update_strip()
    assert panel.header_status_dot.property("state") == "busy"
    assert "working" in panel.header_status_dot.toolTip().lower()

    monkeypatch.setattr(panel, "is_running", lambda: False)
    panel._update_strip()
    assert panel.header_status_dot.property("state") == "idle"
    panel.close()
