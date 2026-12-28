"""The agent chat paints sculpted 3D slabs for turns, tool cards and the composer."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QImage, QPainter, QRectF
from aura.ui.theme.chat_qss import chat_qss
from aura.ui.theme.palettes import DARK, LIGHT
from aura.ui.widgets.chat_3d import ChatSlab, paint_chat_slab
from aura.ui.widgets.chat_cards import (
    _BackgroundAgentCard,
    _CodeBlock,
    _FilesInspectedCard,
    _MessageBubble,
    _PlanCard,
    _SubagentFanOutCard,
    _ThoughtCard,
    _ToolCard,
    _VerificationGateCard,
)
from aura.ui.widgets.chat_panel import ChatPanel


def _paint(kind: str, state: str = "") -> QImage:
    image = QImage(240, 64, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    try:
        paint_chat_slab(painter, QRectF(0, 0, 240, 64), DARK, kind=kind, state=state)
    finally:
        painter.end()
    return image


def _painted_pixels(image: QImage) -> int:
    return sum(
        1
        for y in range(image.height())
        for x in range(image.width())
        if image.pixelColor(x, y).alpha() > 0
    )


def test_chat_slab_paints_a_solid_body(qapp) -> None:
    image = _paint("user")
    assert image.pixelColor(120, 32).alpha() == 255
    assert _painted_pixels(image) > 240 * 40


def test_chat_slab_body_has_depth_gradient(qapp) -> None:
    image = _paint("tool")
    top = image.pixelColor(120, 12).lightness()
    bottom = image.pixelColor(120, 52).lightness()
    assert top > bottom


def test_assistant_kind_paints_nothing(qapp) -> None:
    assert _painted_pixels(_paint("assistant")) == 0


def test_failed_tool_takes_the_error_accent(qapp) -> None:
    ok = _paint("tool", state="done")
    failed = _paint("tool", state="fail")
    pixel = (120, 3)
    assert failed.pixelColor(*pixel).red() > ok.pixelColor(*pixel).red()


def test_chat_slab_tracks_state_and_tokens(qapp) -> None:
    slab = ChatSlab(kind="tool", state="done", tokens=DARK)
    try:
        slab.set_state("fail")
        slab.set_tokens(LIGHT)
        assert slab.kind() == "tool"
        assert slab.state() == "fail"
        assert slab._tokens["bg"] == LIGHT["bg"]
    finally:
        slab.close()


def test_message_bubble_uses_a_painted_slab(qapp) -> None:
    user = _MessageBubble("You", "hello", kind="user")
    assistant = _MessageBubble("KALI", "hi", kind="assistant")
    try:
        assert isinstance(user.bubble, ChatSlab)
        assert user.bubble.kind() == "user"
        # Assistant prose stays on the bare canvas - no slab behind it.
        assert assistant.bubble.kind() == "assistant"
    finally:
        user.close()
        assistant.close()


def test_tool_card_repoints_its_slab_state(qapp) -> None:
    card = _ToolCard("read_file", "ok", state="done")
    try:
        assert isinstance(card, ChatSlab)
        assert card.kind() == "tool"
        card.apply_state("fail", "boom")
        assert card.state() == "fail"
        card.set_running("working")
        assert card.state() == "running"
    finally:
        card.close()


def test_remaining_agent_cards_share_the_painted_slab(qapp) -> None:
    cards = [
        _PlanCard(),
        _SubagentFanOutCard(),
        _VerificationGateCard(),
        _FilesInspectedCard(["a.py", "b.py"]),
        _BackgroundAgentCard("run", "wt"),
    ]
    try:
        assert all(isinstance(card, ChatSlab) for card in cards)
        assert cards[0].kind() == "card"
        assert cards[1].kind() == "card"
        assert cards[2].kind() == "tool"
        assert cards[3].kind() == "card"
        assert cards[4].state() == "run"
    finally:
        for card in cards:
            card.close()


def test_code_block_and_thought_card_are_painted_slabs(qapp) -> None:
    block = _CodeBlock("python", "print('hi')")
    thought = _ThoughtCard()
    try:
        assert isinstance(block, ChatSlab)
        assert isinstance(thought, ChatSlab)
        assert block.kind() == "card"
        assert thought.kind() == "card"
    finally:
        block.close()
        thought.close()


def test_agent_card_states_follow_their_outcome(qapp) -> None:
    agent = _BackgroundAgentCard("run")
    gate = _VerificationGateCard()
    try:
        agent.finish(ok=False)
        assert agent.state() == "fail"
        gate.set_result(True, 0, "", "pytest")
        assert gate.state() == "done"
        gate.set_result(False, 1, "boom", "pytest")
        assert gate.state() == "fail"
    finally:
        agent.close()
        gate.close()


def test_composer_is_a_chat_slab_and_focus_lights_it(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        composer = panel.input.parentWidget()
        assert isinstance(composer, ChatSlab)
        assert composer.kind() == "composer"
        panel._set_composer_focus(composer, True)
        assert composer.state() == "focus"
        panel._set_composer_focus(composer, False)
        assert composer.state() == ""
    finally:
        panel.close()


def test_dock_cards_and_plan_rail_rows_are_painted_slabs(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        assert isinstance(panel.task_card, ChatSlab)
        assert isinstance(panel.approval_card, ChatSlab)
        panel.update_plan_sidebar(
            [
                {"content": "Inspect", "status": "completed"},
                {"content": "Patch", "status": "in_progress"},
            ]
        )
        qapp.processEvents()
        rows = panel.findChildren(ChatSlab, "planStepRow")
        assert len(rows) == 2
        assert {row.state() for row in rows} == {"completed", "in_progress"}
    finally:
        panel.close()


def test_context_sidebar_info_card_is_a_painted_slab(qapp) -> None:
    from aura.ui.widgets.context_sidebar import ContextSidebar

    sidebar = ContextSidebar()
    try:
        sidebar.set_content("agent", "Agent", rows=[("Model", "kilo"), ("Mode", "code")])
        qapp.processEvents()
        slabs = sidebar.findChildren(ChatSlab, "kali-card-3d")
        assert len(slabs) == 1
        assert slabs[0].kind() == "card"
    finally:
        sidebar.close()


def test_terminal_tabs_use_the_depth_tab_bar(qapp) -> None:
    from aura.ui.widgets.editor_tabs import _DepthTabBar
    from aura.ui.widgets.terminal_panel import TerminalPanel

    panel = TerminalPanel()
    try:
        assert isinstance(panel.tabs.tabBar(), _DepthTabBar)
        assert isinstance(panel.tabs_b.tabBar(), _DepthTabBar)
    finally:
        panel.close()


def test_git_commit_box_is_a_painted_slab(qapp) -> None:
    from aura.ui.widgets.git_panel import GitPanel

    panel = GitPanel()
    try:
        box = panel.findChild(ChatSlab, "gitCommitBox")
        assert box is not None
        assert box.kind() == "card"
    finally:
        panel.close()


def test_theme_change_flows_into_live_slabs(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.show()
    qapp.processEvents()
    try:
        bubble = panel._add_bubble("You", "theme me", kind="user")
        assert bubble.bubble._tokens["bg"] == panel._tokens["bg"]
        panel.apply_theme(LIGHT)
        assert bubble.bubble._tokens["bg"] == LIGHT["bg"]
        composer = panel.input.parentWidget()
        assert composer._tokens["bg"] == LIGHT["bg"]
    finally:
        panel.close()


def test_qss_leaves_painted_surfaces_transparent() -> None:
    qss = chat_qss("dark", DARK)
    assert "#chatComposer {\n    background: transparent;" in qss
    assert "#kali-tool-card-3d {\n    background: transparent;" in qss
    assert 'QFrame#kali-message-bubble-3d[kind="user"] {\n    background: transparent;' in qss
