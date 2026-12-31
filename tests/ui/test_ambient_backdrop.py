"""Ambient canvas + agent-dock stylesheet contract."""

from aura.ui.theme.chat_qss import CHAT_COLUMN_MAX, ambient_spec
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.ambient_backdrop import ambient_pixmap, clear_ambient_cache


def test_ambient_spec_covers_every_theme() -> None:
    for theme in ("dark", "light", "cursor", "cyber"):
        spec = ambient_spec(theme)
        assert spec["canvas"].startswith("#")
        assert len(spec["glows"]) >= 2
    assert CHAT_COLUMN_MAX >= 600


def test_ambient_pixmap_is_cached_by_size_theme(qapp) -> None:
    clear_ambient_cache()
    first = ambient_pixmap(320, 200, "dark")
    second = ambient_pixmap(320, 200, "dark")
    assert not first.isNull()
    assert first is second
    other = ambient_pixmap(321, 200, "dark")
    assert other is not first
    light = ambient_pixmap(320, 200, "light")
    assert light is not first
    clear_ambient_cache()


def test_chat_qss_is_the_final_balanced_layer() -> None:
    for theme in ("dark", "light", "cursor", "cyber"):
        qss = build_qss(theme)
        assert "Capy-style canvas" in qss
        assert qss.count("{") == qss.count("}")
        assert qss.index("Capy-style canvas") > qss.index("Clean Lightweight")
