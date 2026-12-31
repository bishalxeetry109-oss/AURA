"""Minimap thumb polish: hover feedback and a rounded viewport."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.code_editor import CodeEditor


def _minimap(qapp):
    editor = CodeEditor(None, engine="native")
    editor.set_text("\n".join(f"value_{i} = {i} * 3" for i in range(400)) + "\n")
    editor.resize(800, 420)
    minimap = editor.minimap
    minimap.resize(84, 200)
    return editor, minimap


def test_minimap_starts_unhovered_and_toggles(qapp) -> None:
    editor, minimap = _minimap(qapp)
    try:
        assert minimap._hover is False
        minimap._hover = True
        minimap.grab()  # hover paint path must not raise
        minimap._hover = False
        minimap.grab()
    finally:
        editor.close()


def test_minimap_density_is_readable_and_bounded(qapp) -> None:
    editor, minimap = _minimap(qapp)
    try:
        pixmap = minimap._render(200)
        assert not pixmap.isNull()
        assert pixmap.height() <= 200
        rect = minimap._viewport_rect()
        assert rect.top() >= 0
        assert rect.bottom() <= 200
    finally:
        editor.close()
