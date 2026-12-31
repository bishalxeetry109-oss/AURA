"""New chat entries enter with a forward lift and fade."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

import aura.ui.widgets.chat_panel_ui as chat_ui
from aura.ui.widgets.chat_panel_ui import ChatPanelUIMixin


class _Layout:
    def __init__(self) -> None:
        self.inserted = []

    def count(self) -> int:
        return 1

    def insertWidget(self, index, widget) -> None:  # noqa: N802 (Qt API)
        self.inserted.append((index, widget))


class _Group:
    def __init__(self, parent=None) -> None:
        self.cards = []

    def add_card(self, card) -> None:
        self.cards.append(card)


def _panel(state=None) -> ChatPanelUIMixin:
    panel = ChatPanelUIMixin()
    panel.state = state
    panel.chat_body = None
    panel.chat_layout = _Layout()
    panel._active_tool_group = None
    return panel


def test_animate_in_uses_a_forward_lift_and_fade(qapp, monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(chat_ui, "fade_in", lambda widget, duration=0, **kw: seen.append((widget, duration, kw)))
    panel = _panel()
    widget = object()
    panel._animate_in(widget)
    assert seen == [(widget, 190, {"rise": 9})]


def test_animate_in_skips_when_reduced_motion(qapp, monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(chat_ui, "fade_in", lambda *a, **k: seen.append(a))
    state = SimpleNamespace(config_service=SimpleNamespace(config=SimpleNamespace(reduce_motion=True)))
    _panel(state)._animate_in(object())
    assert seen == []


def test_new_tool_activity_group_lifts_in(qapp, monkeypatch) -> None:
    seen = []
    monkeypatch.setattr(chat_ui, "fade_in", lambda widget, duration=0, **kw: seen.append((widget, duration, kw)))
    monkeypatch.setattr(chat_ui, "_ToolActivityGroup", _Group)
    panel = _panel()
    panel._place_tool_card(object())
    assert len(seen) == 1
    group, duration, kwargs = seen[0]
    assert isinstance(group, _Group)
    assert kwargs.get("rise") == 9
    assert panel.chat_layout.inserted and panel.chat_layout.inserted[0][1] is group
