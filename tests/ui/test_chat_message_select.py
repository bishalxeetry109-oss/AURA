"""Per-message selection in the chat feed: checkboxes, select all, bulk copy."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QEvent, QKeyEvent, Qt
from aura.ui.widgets.chat_panel import ChatPanel


def test_message_selection_select_all_copy_and_exit(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    first = panel._add_bubble("You", "First question", kind="user")
    second = panel._add_bubble("KALI", "Second answer", kind="assistant")
    assert not panel.is_selecting_messages()

    panel._select_messages_action.trigger()
    assert panel.is_selecting_messages()
    assert not panel.message_select_bar.isHidden()
    assert first.select_check.isVisibleTo(panel)
    assert not first.is_selected()

    panel.toggle_select_all_messages()
    assert panel.selected_messages() == [first, second]
    assert panel._msg_select_count.text() == "2 messages selected"
    assert panel._msg_select_all_btn.text() == "Deselect all"

    QApplication.clipboard().setText("")
    panel.copy_selected_messages()
    copied = QApplication.clipboard().text()
    assert "First question" in copied
    assert "Second answer" in copied

    panel.toggle_select_all_messages()
    assert panel.selected_messages() == []
    assert panel._msg_select_all_btn.text() == "Select all"

    first.select_check.setChecked(True)
    assert panel.selected_messages() == [first]
    assert panel._msg_select_count.text() == "1 message selected"

    panel.exit_message_selection()
    assert not panel.is_selecting_messages()
    assert panel.message_select_bar.isHidden()
    assert not first.select_check.isVisible()
    assert not first.is_selected()
    panel.close()


def test_message_context_select_and_ctrl_a_in_selection_mode(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    first = panel._add_bubble("You", "First question", kind="user")
    second = panel._add_bubble("KALI", "Second answer", kind="assistant")

    first.select_check.setChecked(True)
    assert panel.is_selecting_messages()
    assert panel.selected_messages() == [first]

    QApplication.clipboard().setText("sentinel")
    event = QKeyEvent(
        QEvent.Type.KeyPress,
        Qt.Key.Key_A,
        Qt.KeyboardModifier.ControlModifier,
    )
    QApplication.sendEvent(second.body, event)
    assert panel.selected_messages() == [first, second]
    assert QApplication.clipboard().text() == "sentinel"

    panel.exit_message_selection()
    first.select_all_requested.emit()
    assert panel.is_selecting_messages()
    assert panel.selected_messages() == [first, second]
    panel.close()


def test_select_find_matches(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    first = panel._add_bubble("You", "fix the bug in parser", kind="user")
    panel._add_bubble("KALI", "unrelated answer", kind="assistant")
    third = panel._add_bubble("KALI", "another bug fixed", kind="assistant")

    panel.show_chat_find()
    panel._chat_find_input.setText("bug")
    qapp.processEvents()
    assert panel._chat_find_select_btn.isEnabled()

    assert panel.select_found_messages() == 2
    assert panel.is_selecting_messages()
    assert panel.selected_messages() == [first, third]
    assert panel._msg_select_count.text() == "2 messages selected"

    panel._chat_find_input.setText("")
    qapp.processEvents()
    assert not panel._chat_find_select_btn.isEnabled()
    panel.close()


def test_export_selected_markdown(qapp, app_state, tmp_path, monkeypatch) -> None:
    from aura.ui.widgets import chat_panel_ui as ui_mod

    panel = ChatPanel(app_state)
    panel._add_bubble("You", "First question", kind="user")
    panel._add_bubble("KALI", "Second answer", kind="assistant")
    panel.enter_message_selection()
    panel.select_all_messages()

    out = tmp_path / "selection.md"
    monkeypatch.setattr(
        ui_mod.QFileDialog,
        "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out), "Markdown (*.md)")),
    )
    panel.export_selected_markdown()
    text = out.read_text(encoding="utf-8")
    assert "First question" in text
    assert "Second answer" in text
    assert "\n\n---\n\n" in text
    panel.close()


def test_click_and_shift_click_range_on_messages(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    first = panel._add_bubble("You", "One", kind="user")
    second = panel._add_bubble("KALI", "Two", kind="assistant")
    third = panel._add_bubble("You", "Three", kind="user")

    panel.enter_message_selection()
    panel._on_message_clicked(first)
    assert panel.selected_messages() == [first]

    panel._on_message_clicked(third, shift=True)
    assert panel.selected_messages() == [first, second, third]

    panel._on_message_clicked(second)
    assert panel.selected_messages() == [first, third]
    panel.close()


def test_select_messages_by_kind(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    user = panel._add_bubble("You", "Question", kind="user")
    first = panel._add_bubble("KALI", "Answer one", kind="assistant")
    second = panel._add_bubble("KALI", "Answer two", kind="assistant")

    assert panel.select_messages_by_kind("assistant") == 2
    assert panel.is_selecting_messages()
    assert panel.selected_messages() == [first, second]
    assert not user.is_selected()

    panel.clear_message_selection()
    assert panel.select_messages_by_kind("user") == 1
    assert panel.selected_messages() == [user]
    panel.close()


def test_bubbles_added_during_selection_are_selectable(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._add_bubble("You", "Before selection", kind="user")
    panel.enter_message_selection()
    late = panel._add_bubble("KALI", "Added while selecting", kind="assistant")
    assert late.select_check.isVisibleTo(panel)
    assert panel.select_all_messages() == 2
    assert panel.toggle_message_selection() is None
    assert not panel.is_selecting_messages()
    panel.close()
