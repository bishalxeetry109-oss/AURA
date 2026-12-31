"""Assistant markdown links open safely from chat bubbles."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets import chat_cards


def test_markdown_links_open_external_urls_only(qapp, monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        chat_cards.QDesktopServices,
        "openUrl",
        staticmethod(lambda url: opened.append(url.toString()) or True),
    )
    bubble = chat_cards._MessageBubble("KALI", "See [docs](https://example.com/x)", kind="assistant")
    assert bubble.body.openExternalLinks() is False
    assert bubble.body.textInteractionFlags() & chat_cards.Qt.TextInteractionFlag.LinksAccessibleByMouse

    bubble.body.linkActivated.emit("https://example.com/x")
    bubble.body.linkActivated.emit("javascript:alert(1)")
    bubble.body.linkActivated.emit("mailto:dev@example.com")
    assert opened == ["https://example.com/x", "mailto:dev@example.com"]
