"""Regression coverage for the complete agent-section frontend upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import CHAT_COLUMN_MAX
from aura.ui.theme.tokens import apply_app_font
from aura.ui.widgets.chat_cards import _MessageBubble, _ToolCard
from aura.ui.widgets.chat_panel import ChatPanel
from aura.ui.widgets.flow_layout import FlowLayout
from aura.ui.widgets.starter_tile import StarterTile


def test_app_font_uses_the_bundled_ui_face(qapp) -> None:
    assert apply_app_font(qapp) is True
    assert qapp.font().family() == "Plus Jakarta Sans"


def test_starter_tiles_carry_descriptions(qapp) -> None:
    tile = StarterTile("Explain", "file", description="Active file")
    assert tile.height() == 68
    assert tile.description() == "Active file"
    assert "Active file" in tile.toolTip()
    tile.close()


def test_agent_empty_state_tiles_have_short_descriptions(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        tiles = panel.findChildren(StarterTile)
        assert len(tiles) == 6
        assert all(tile.description() for tile in tiles)
        # Descriptions must fit the two-column compact dock without eliding.
        assert max(len(tile.description()) for tile in tiles) <= 12
    finally:
        panel.close()


def test_composer_focus_ring_is_wired_to_the_frame(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        frame = panel.input.parentWidget()
        assert frame.objectName() == "chatComposer"
        panel.input.focus_changed.emit(True)
        qapp.processEvents()
        assert frame.property("focused") == "true"
        panel.input.focus_changed.emit(False)
        qapp.processEvents()
        assert frame.property("focused") == "false"
    finally:
        panel.close()


def test_assistant_meta_uses_quiet_time_and_badge_names(qapp) -> None:
    bubble = _MessageBubble("KALI", "hello", kind="assistant")
    assert bubble.time_label.objectName() == "chatTime"
    bubble.set_header("agent", "Hybrid → Ollama", "m1", True, "01:47 AM")
    assert bubble.header_badge.objectName() == "chatHeaderBadge"
    assert bubble.header_badge.text().startswith("ASSISTANT · ")
    user = _MessageBubble("You", "hi", kind="user")
    assert user.time_label.objectName() == "chatUserTime"
    bubble.close()
    user.close()


def test_flow_layout_wraps_actions_inside_a_narrow_card(qapp) -> None:
    from aura.ui.qt import QPushButton, QWidget

    host = QWidget()
    layout = FlowLayout(host, spacing=6)
    for index in range(4):
        layout.addWidget(QPushButton(f"Action {index}"))
    host.resize(150, 120)
    host.show()
    layout.setGeometry(host.rect())
    qapp.processEvents()
    try:
        tops = {button.y() for button in host.findChildren(QPushButton)}
        assert len(tops) >= 2
        assert layout.minimumSize().width() == 0
    finally:
        host.close()


def test_recovery_card_uses_wrapping_actions_and_column_width(qapp, app_state, tmp_path) -> None:
    from aura.core.change_proposals import ChangeProposalService
    from aura.core.change_sets import ChangeSetService
    from aura.core.coding_plans import CodingPlanService
    from aura.core.coding_recovery import CodingRecoveryService
    from aura.core.coding_tasks import CodingTaskService, CodingTaskState
    from aura.core.file_application import ApplicationStore
    from aura.services.agent_coordinator import AgentCoordinator
    from aura.ui.qt import QFrame, QPushButton

    root = tmp_path / "workspace"
    root.mkdir(parents=True)
    (root / "service.py").write_text("def run():\n    return 1\n", encoding="utf-8")
    store = ApplicationStore(tmp_path / "app-data")
    tasks = CodingTaskService(workflow_store=store)
    plans = CodingPlanService(workflow_store=store)
    proposal_service = ChangeProposalService(
        coordinator=AgentCoordinator(), application_root=tmp_path / "app-data"
    )
    change_sets = ChangeSetService(proposal_service)
    task = tasks.create_task(
        task_id="task-frontend-rec",
        workspace_root=root,
        title="Interrupted task",
        request_summary="Resume",
    )
    tasks.transition(task.task_id, CodingTaskState.QUEUED)
    tasks.transition(task.task_id, CodingTaskState.INSPECTING)
    recovery = CodingRecoveryService(tasks, plans, change_sets)
    recovery.recover_on_startup()
    app_state.coding_recovery_service = recovery

    panel = ChatPanel(app_state)
    panel.resize(484, 820)
    panel.show()
    panel.show_coding_recovery()
    qapp.processEvents()
    try:
        card = next(iter(panel._recovery_cards.values()))
        assert isinstance(card, QFrame)
        assert card.maximumWidth() == CHAT_COLUMN_MAX
        action_layouts = [
            card.layout().itemAt(i).layout()
            for i in range(card.layout().count())
            if card.layout().itemAt(i).layout() is not None
        ]
        assert any(isinstance(lay, FlowLayout) for lay in action_layouts)
        assert card.findChildren(QPushButton)
        # Startup recovery stays collapsed so the conversation stays calm.
        assert card.parentWidget() is panel._recovery_group_body
        assert panel._recovery_group_body.isHidden()
        panel._recovery_group_header.setChecked(True)
        assert not panel._recovery_group_body.isHidden()
    finally:
        panel.close()


def test_placeholder_shortens_long_model_names(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.kilo_model.addItem("Local Ollama · granite4.1:3b")
    panel.kilo_model.setCurrentText("Local Ollama · granite4.1:3b")
    panel._update_placeholder()
    text = panel.input.placeholderText()
    assert "granite4.1:3b" in text
    assert "Local Ollama" not in text
    assert len(text) < 60
    panel.close()


def test_prompt_renders_user_bubble_and_persists_turn(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel._kilo_task_title = "Fix the login bug"
    panel._render_kilo_prompt()
    try:
        bubbles = [w for w in panel.findChildren(_MessageBubble) if w.kind == "user"]
        assert bubbles and "Fix the login bug" in bubbles[-1].raw_text
        record = app_state.storage.load_session(panel._ide_session_id)
        assert record is not None
        assert record.messages[-1] == {"role": "user", "content": "Fix the login bug"}
        assert record.title == "Fix the login bug"
        panel._append_session_message("assistant", "Patched the login flow.")
        record = app_state.storage.load_session(panel._ide_session_id)
        assert record is not None
        assert record.messages[-1] == {"role": "assistant", "content": "Patched the login flow."}
        panel._add_tool_row("read_file", "src/app.py", ok=True)
        record = app_state.storage.load_session(panel._ide_session_id)
        assert record is not None
        tool_message = record.messages[-1]
        assert tool_message["role"] == "tool"
        assert tool_message["title"] == "read_file"
        assert tool_message["detail"] == "src/app.py"
        assert tool_message["ok"] is True
    finally:
        panel.close()


def test_load_session_restores_saved_conversation(qapp, app_state) -> None:
    from aura.storage.db import SessionRecord

    record = SessionRecord(
        id="saved-greeting",
        workspace_root=str(app_state.workspace.root),
        mode="kilo",
        messages=[
            {"role": "user", "content": "Hello there"},
            {
                "role": "tool",
                "content": "src/main.py",
                "title": "read_file",
                "detail": "src/main.py",
                "ok": True,
            },
            {"role": "assistant", "content": "Hi — ready to help."},
        ],
        title="Greeting session",
    )
    app_state.storage.save_session(record)
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        assert panel.load_session("saved-greeting") is True
        qapp.processEvents()
        from aura.ui.qt import QFrame

        visible_cards = [
            card
            for card in panel.findChildren(QFrame, "kali-empty-card")
            if card.isVisible()
        ]
        assert visible_cards == []
        assert panel._ide_session_id == "saved-greeting"
        assert panel.header_title.text() == "Greeting session"
        bubbles = [(w.kind, w.raw_text) for w in panel.findChildren(_MessageBubble)]
        assert ("user", "Hello there") in bubbles
        assert any(kind == "assistant" and "ready to help" in text for kind, text in bubbles)
        tool_cards = panel.findChildren(_ToolCard)
        assert any(card.title_label.text() == "read_file" for card in tool_cards)
        assert panel.session.id == "saved-greeting"
        assert panel.load_session("does-not-exist") is False
    finally:
        panel.close()


def test_chat_find_highlights_and_cycles_matching_turns(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._add_bubble("You", "alpha beta", kind="user")
        panel._add_bubble("Kilo", "beta gamma beta", kind="assistant")
        panel._add_bubble("Kilo", "delta only", kind="assistant")

        assert panel._chat_find_bar.isHidden()
        panel.show_chat_find()
        assert not panel._chat_find_bar.isHidden()
        panel._chat_find_input.setText("beta")
        assert len(panel._chat_find_matches) == 2
        assert panel._chat_find_count.text() == "1 of 2"
        assert panel._chat_find_matches[0].property("search") == "active"
        assert panel._chat_find_matches[1].property("search") == "match"

        panel._chat_find_next()
        assert panel._chat_find_count.text() == "2 of 2"
        assert panel._chat_find_matches[1].property("search") == "active"
        panel._chat_find_next()
        assert panel._chat_find_count.text() == "1 of 2"
        panel._chat_find_prev()
        assert panel._chat_find_count.text() == "2 of 2"

        panel._chat_find_input.setText("zzz")
        assert panel._chat_find_count.text() == "No matches"
        bubbling = panel.chat_body.findChildren(_MessageBubble)
        panel._chat_find_input.setText("beta")
        panel.hide_chat_find()
        assert panel._chat_find_bar.isHidden()
        assert all((bubble.property("search") or "") == "" for bubble in bubbling)
        panel._add_bubble("Kilo", "beta again", kind="assistant")
        panel.show_chat_find()
        panel._chat_find_input.setText("beta")
        assert len(panel._chat_find_matches) == 3
        panel.clear_chat()
        assert panel._chat_find_bar.isHidden()
        assert panel._chat_find_input.text() == ""
    finally:
        panel.close()


def test_shell_refreshes_sessions_rail_when_agent_persists_turn(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    try:
        panel = win.chat_panel
        panel._kilo_task_title = "Summarise the repository"
        panel._render_kilo_prompt()
        session_id = panel._ide_session_id
        assert session_id
        sidebar = win.sessions_sidebar
        assert sidebar._active_id == session_id
        assert session_id in sidebar._rows
        assert any(chip_id == session_id for chip_id, _ in win._recent_session_chips())
        assert panel.load_session(session_id) is True
        assert sidebar._active_id == session_id
        app_state.storage.rename_session(session_id, "Renamed in rail")
        sidebar.sessions_changed.emit()
        assert panel.header_title.text() == "Renamed in rail"
        assert any(title == "Renamed in rail" for _, title in win._recent_session_chips())
        panel.input.setPlainText("unsent draft")
        panel.clear_chat()
        assert panel._ide_session_id == ""
        assert sidebar._active_id == ""
        assert panel.input.toPlainText() == ""
    finally:
        win.close()
        win.deleteLater()


def test_load_session_refuses_records_without_renderable_turns(qapp, app_state) -> None:
    from aura.storage.db import SessionRecord

    record = SessionRecord(
        id="system-only",
        workspace_root=str(app_state.workspace.root),
        mode="kilo",
        messages=[{"role": "system", "content": "internal only"}],
        title="System only",
    )
    app_state.storage.save_session(record)
    panel = ChatPanel(app_state)
    try:
        panel._add_bubble("You", "Keep this conversation", kind="user")
        assert panel.load_session("system-only") is False
        assert panel._ide_session_id == ""
        assert any(
            w.kind == "user" and "Keep this conversation" in w.raw_text
            for w in panel.findChildren(_MessageBubble)
        )
    finally:
        panel.close()


def test_shell_clears_chat_when_active_session_is_deleted(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    try:
        panel = win.chat_panel
        panel._kilo_task_title = "Delete me"
        panel._render_kilo_prompt()
        session_id = panel._ide_session_id
        assert session_id
        assert win.sessions_sidebar._active_id == session_id
        app_state.storage.delete_session(session_id)
        win.sessions_sidebar.sessions_changed.emit()
        assert panel._ide_session_id == ""
        assert win.sessions_sidebar._active_id == ""
    finally:
        win.close()
        win.deleteLater()


def test_session_updates_signal_the_shell_to_refresh(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    seen: list[str] = []
    panel.session_updated.connect(seen.append)
    try:
        panel._kilo_task_title = "Persist me"
        panel._render_kilo_prompt()
        assert seen and seen[-1] == panel._ide_session_id
        panel._append_session_message("assistant", "Done.")
        assert len(seen) >= 2
    finally:
        panel.close()


def test_tool_record_state_resets_between_chats(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._kilo_task_title = "First chat"
        panel._render_kilo_prompt()
        panel._record_tool_card("shared-tool", "read_file", "a.py")
        first_session = panel._ide_session_id
        first = app_state.storage.load_session(first_session)
        assert first is not None and first.messages[-1]["detail"] == "a.py"
        panel._kilo_pending_prompt = "leftover"
        panel._pending_kilo_permission = {"id": "perm"}
        panel._kilo_connect_pending = {"req": 1}
        panel._kilo_files_inspected = ["src/a.py"]
        panel._kilo_approval_bar.setVisible(True)
        panel.clear_chat()
        assert panel._kilo_pending_prompt == ""
        assert panel._pending_kilo_permission is None
        assert panel._kilo_connect_pending is None
        assert panel._kilo_files_inspected == []
        assert panel._kilo_approval_bar.isHidden()
        panel._kilo_task_title = "Second chat"
        panel._render_kilo_prompt()
        panel._record_tool_card("shared-tool", "read_file", "b.py")
        second_session = panel._ide_session_id
        assert second_session != first_session
        second = app_state.storage.load_session(second_session)
        assert second is not None and second.messages[-1]["detail"] == "b.py"
    finally:
        panel.close()


def test_shell_command_opens_conversation_find(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.show()
    try:
        assert win.chat_panel._chat_find_bar.isHidden()
        win._agent_find_in_conversation()
        qapp.processEvents()
        assert not win.chat_panel._chat_find_bar.isHidden()
    finally:
        win.close()
        win.deleteLater()
