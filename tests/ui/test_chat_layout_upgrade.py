"""Regression tests for the Capy-style chat layout and polish."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.chat_qss import CHAT_COLUMN_MAX
from aura.ui.widgets.chat_cards import _MessageBubble, _ThoughtCard
from aura.ui.widgets.chat_panel import ChatPanel


def test_chat_column_stays_centred_in_wide_dock(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.resize(1100, 700)
    panel.show()
    qapp.processEvents()
    panel._sync_chat_column()
    margins = panel.chat_layout.contentsMargins()
    assert margins.left() == margins.right()
    assert margins.left() >= 18
    panel.close()


def test_composer_wrapper_caps_at_column_width(qapp, app_state) -> None:
    panel = ChatPanel(app_state)
    panel.resize(1400, 700)
    panel.show()
    qapp.processEvents()
    panel._sync_chat_column()
    assert panel.composer_wrapper.width() <= CHAT_COLUMN_MAX
    panel.close()


def test_ambient_toggle_flows_into_window(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    app_state.config_service.config.ambient_background = False
    win = MainWindow(app_state)
    win._apply_theme()
    assert win._ambient_enabled is False
    app_state.config_service.config.ambient_background = True
    win._apply_theme()
    assert win._ambient_enabled is True
    win.close()


def test_streaming_caret_only_during_stream(qapp) -> None:
    bubble = _MessageBubble("Kilo", "", kind="assistant")
    bubble.append_text("Streaming answer")
    assert "\u258d" in bubble.body.text() or any(
        "\u258d" in label.text() for label in bubble.findChildren(type(bubble.body))
    )
    bubble.set_text(bubble.raw_text, final=True)
    texts = [bubble.body.text()] + [label.text() for label in bubble.findChildren(type(bubble.body))]
    assert all("\u258d" not in text for text in texts)
    bubble.close()


def test_thought_card_starts_shimmer_on_append(qapp) -> None:
    card = _ThoughtCard()
    card.append_thought("weighing options ")
    assert card.title_label.text().startswith("Thinking")
    assert card._shimmer_timer.isActive()
    card.close()
