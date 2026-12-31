"""A successful save plays a one-shot accent rim pulse on the editor plane."""
from __future__ import annotations

from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.editor_tabs import EditorTabs


def test_saving_a_file_pulses_the_editor_rim(qapp, tmp_path: Path) -> None:
    target = tmp_path / "save_me.py"
    target.write_text("x = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    try:
        tabs.resize(700, 400)
        tabs.show()
        qapp.processEvents()
        editor = tabs.open_file(str(target))
        editor.set_text("x = 2\n")
        qapp.processEvents()
        rim = tabs._depth_rim
        rim._anim.stop()
        rim._pulsing = False
        assert tabs.save_editor(editor)
        assert rim._pulsing is True
        rim._anim.stop()
        rim._pulsing = False
    finally:
        tabs.close()


def test_reduced_motion_skips_the_save_pulse(qapp, tmp_path: Path) -> None:
    target = tmp_path / "calm.py"
    target.write_text("y = 1\n", encoding="utf-8")
    tabs = EditorTabs()
    try:
        tabs.set_motion_enabled(False)
        tabs.show()
        qapp.processEvents()
        editor = tabs.open_file(str(target))
        editor.set_text("y = 2\n")
        rim = tabs._depth_rim
        rim._anim.stop()
        rim._pulsing = False
        assert tabs.save_editor(editor)
        assert rim._pulsing is False
    finally:
        tabs.close()
