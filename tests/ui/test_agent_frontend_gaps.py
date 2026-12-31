"""Regression coverage for the agent frontend gap fixes."""

from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import SessionRecord
from aura.ui.qt import QMessageBox
from aura.ui.widgets.chat_panel import ChatPanel


def test_chat_find_matches_tool_cards(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._add_tool_row("Read file", "unique tool payload")
        panel.show_chat_find()
        panel._chat_find_input.setText("unique tool payload")
        assert len(panel._chat_find_matches) == 1
        assert panel._chat_find_matches[0].property("search") == "active"
        panel.hide_chat_find()
    finally:
        panel.close()


def test_retry_resends_previous_prompt_and_drops_later_turns(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        calls: list[tuple[str, bool]] = []
        panel.set_prefilled_prompt = lambda text, auto_send=False: calls.append((text, auto_send))
        panel._add_bubble("You", "original prompt", kind="user")
        answer = panel._add_bubble("Kilo", "first answer", kind="assistant")
        panel._add_bubble("Kilo", "extra answer", kind="assistant")

        panel._retry_from_bubble(answer)

        assert calls == [("original prompt", True)]
        bubbles = panel._message_bubbles()
        assert len(bubbles) == 1
        assert bubbles[0].raw_text == "original prompt"
    finally:
        panel.close()


def test_delete_message_removes_bubble_and_persists(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._add_bubble("You", "keep me", kind="user")
        doomed = panel._add_bubble("Kilo", "delete me", kind="assistant")
        panel._append_session_message("user", "keep me")
        panel._append_session_message("assistant", "delete me")
        session_id = panel._ide_session_id
        assert session_id
        record = app_state.storage.load_session(session_id)
        assert [m["content"] for m in record.messages] == ["keep me", "delete me"]

        panel._delete_bubble(doomed)

        assert all(b.raw_text != "delete me" for b in panel._message_bubbles())
        record = app_state.storage.load_session(session_id)
        assert [m["content"] for m in record.messages] == ["keep me"]
    finally:
        panel.close()


def test_plan_steps_toggle_in_card_and_sidebar(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel.plan_card.set_steps(
            [
                {"content": "Write code", "status": "pending"},
                {"content": "Run tests", "status": "completed"},
            ]
        )
        panel.update_plan_sidebar(panel.plan_card.steps())
        panel.plan_card._toggle_step(0)
        qapp.processEvents()
        assert panel.plan_card.steps()[0]["status"] == "completed"
        assert panel._plan_steps[0]["status"] == "completed"
        assert panel.plan_rail_progress.text() == "2/2 done"
    finally:
        panel.close()


def test_checkpoint_diff_and_restore_update_files(qapp, app_state, tmp_path, monkeypatch) -> None:
    panel = ChatPanel(app_state)
    try:
        root = Path(app_state.workspace.root)
        target = root / "example.txt"
        target.write_text("before\n", encoding="utf-8")
        manager = CheckpointManager(Path(app_state.storage.path).parent)
        checkpoint_id = manager.create("turn", root, ["example.txt"])
        target.write_text("after\n", encoding="utf-8")

        panel._on_checkpoint_diff(checkpoint_id)
        assert "Checkpoint diff" in panel.status_label.text()

        monkeypatch.setattr(
            QMessageBox, "question", lambda *args, **kwargs: QMessageBox.StandardButton.Yes
        )
        panel._on_checkpoint_restore(checkpoint_id)
        assert target.read_text(encoding="utf-8") == "before\n"
        assert "Checkpoint restored" in panel.status_label.text()
    finally:
        panel.close()


def test_clear_chat_resets_agent_cards(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._checkpoint_bar.setVisible(True)
        panel._checkpoint_bar.add_checkpoint("cp-1", "turn", 1, 0.0)
        panel.clear_chat()

        assert panel._checkpoint_bar.isHidden()
        assert panel._edit_source_bubble is None
    finally:
        panel.close()


def test_load_session_restores_plan_verification_and_checkpoints(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        record = SessionRecord(
            id="sess-restore-state",
            workspace_root=str(app_state.workspace.root),
            mode="kilo",
            title="Restored state",
            messages=[
                {"role": "user", "content": "do the thing"},
                {"role": "assistant", "content": "done"},
                {
                    "role": "plan",
                    "content": '[{"content": "Step one", "status": "completed"}]',
                },
                {
                    "role": "verification",
                    "content": "pytest -q",
                    "exit_code": 0,
                    "ok": True,
                    "output": "1 passed",
                },
                {
                    "role": "checkpoint",
                    "content": "Turn: do the thing",
                    "checkpoint_id": "cp-restored",
                    "file_count": 1,
                    "timestamp": 1.0,
                },
            ],
        )
        app_state.storage.save_session(record)
        assert panel.load_session(record.id) is True

        assert panel.plan_card.steps()[0]["content"] == "Step one"
        assert not panel._checkpoint_bar.isHidden()
        assert [c["id"] for c in panel._checkpoint_bar._checkpoints] == ["cp-restored"]
    finally:
        panel.close()


def test_shell_plan_panel_steps_are_toggleable(qapp) -> None:
    from aura.ui.widgets.plan_panel import PlanPanel

    panel = PlanPanel()
    try:
        edited: list[list[dict]] = []
        panel.steps_edited.connect(edited.append)
        panel.set_steps([{"content": "Step one", "status": "pending"}])
        panel._toggle_step(0)
        assert edited
        assert edited[0][0]["status"] == "completed"
        assert panel.steps()[0]["status"] == "completed"
    finally:
        panel.close()


def test_plan_steps_can_be_reordered_and_removed(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._apply_plan_steps(
            [
                {"content": "First", "status": "pending"},
                {"content": "Second", "status": "pending"},
            ]
        )
        panel._move_plan_step(0, 1)
        assert [s["content"] for s in panel._plan_steps] == ["Second", "First"]
        panel._remove_plan_step(0)
        assert [s["content"] for s in panel._plan_steps] == ["First"]
    finally:
        panel.close()


def test_shell_plan_panel_can_add_edit_and_remove_steps(qapp, monkeypatch) -> None:
    from aura.ui.widgets.plan_panel import PlanPanel

    panel = PlanPanel()
    try:
        edited: list[list[dict]] = []
        panel.steps_edited.connect(edited.append)
        panel.set_steps([{"content": "Old text", "status": "pending"}])
        monkeypatch.setattr(
            "aura.ui.qt.QInputDialog.getText",
            lambda *args, **kwargs: ("Edited text", True),
        )
        panel._edit_step(0)
        assert edited[-1][0]["content"] == "Edited text"
        monkeypatch.setattr(
            "aura.ui.qt.QInputDialog.getText",
            lambda *args, **kwargs: ("Added step", True),
        )
        panel._add_step()
        assert len(edited[-1]) == 2
        panel._remove_step(0)
        assert [s["content"] for s in edited[-1]] == ["Added step"]
    finally:
        panel.close()


def test_empty_state_lists_recent_chats_and_loads_one(qapp, app_state) -> None:
    record = SessionRecord(
        id="sess-recent-chip",
        workspace_root=str(app_state.workspace.root),
        mode="kilo",
        title="Refactor parser",
        messages=[{"role": "user", "content": "hello from recent"}],
    )
    app_state.storage.save_session(record)
    panel = ChatPanel(app_state)
    try:
        assert not panel._empty_recents_widget.isHidden()
        buttons = panel._empty_recents_widget.findChildren(type(panel._jump_latest_btn))
        titles = [button.text() for button in buttons]
        assert any("Refactor parser" in title for title in titles)
        target = next(button for button in buttons if "Refactor parser" in button.text())
        target.click()
        qapp.processEvents()
        assert panel._ide_session_id == "sess-recent-chip"
        assert any(b.raw_text == "hello from recent" for b in panel._message_bubbles())
    finally:
        panel.close()


def test_fork_local_session_clones_saved_record(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    try:
        panel._append_session_message("user", "fork me")
        panel._append_session_message("assistant", "forked answer")
        source_id = panel._ide_session_id
        source = app_state.storage.load_session(source_id)
        assert source is not None
        app_state.storage.rename_session(source_id, "Original chat")
        panel.set_prefilled_prompt("ignored")
        panel.input.clear()
        panel.fork_local_session()
        fork_id = panel._ide_session_id
        assert fork_id and fork_id != source_id
        forked = app_state.storage.load_session(fork_id)
        assert forked is not None
        assert forked.title == "Original chat (Fork)"
        assert [m["content"] for m in forked.messages] == ["fork me", "forked answer"]
        assert panel.header_title.text() == "Original chat (Fork)"
    finally:
        panel.close()
