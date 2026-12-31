from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import Qt
from aura.ui.widgets.command_palette import CommandPalette, QuickOpenDialog


def test_command_palette_filters_activates_and_tracks_recent(qapp) -> None:
    pal = CommandPalette()
    called: list[str] = []
    pal.add_command("new", "File: New File", lambda: called.append("new"), "new_file")
    pal.add_command("zen", "View: Toggle Zen Mode", lambda: called.append("zen"), "expand")
    pal.add_command("split", "View: Split Editor", lambda: called.append("split"), "split")
    pal._filter()
    assert pal.list.count() == 3

    pal.input.setText("view")
    qapp.processEvents()
    labels = [pal.list.itemWidget(pal.list.item(i)).label.text() for i in range(pal.list.count())]
    assert sorted(labels) == ["View: Split Editor", "View: Toggle Zen Mode"]

    pal.list.setCurrentRow(0)
    pal._activate_current()
    assert len(called) == 1 and called[0] in {"zen", "split"}

    fresh = CommandPalette()
    fresh.add_command("new", "File: New File", lambda: None, "new_file")
    fresh.add_command("zen", "View: Toggle Zen Mode", lambda: None, "expand")
    fresh._filter()
    assert not (fresh.list.item(0).flags() & Qt.ItemFlag.ItemIsSelectable)
    assert fresh.list.item(0).text() == "recently used"
    fresh.close()
    pal.close()


def test_palette_mounts_shared_pointer_light(qapp) -> None:
    from aura.ui.widgets.living_chrome import ChromePointerLight

    pal = CommandPalette()
    pal.add_command("zen", "View: Toggle Zen Mode", lambda: None, "expand")
    pal._filter()
    pal.show()
    qapp.processEvents()
    light = pal.surface.findChild(ChromePointerLight)
    assert light is not None
    assert light.isVisible()
    assert light.geometry() == pal.surface.rect()
    pal.close()


def test_palette_selected_row_catches_a_sheen(qapp) -> None:
    pal = CommandPalette()
    pal.add_command("new", "File: New File", lambda: None, "new_file")
    pal.add_command("open", "File: Open File", lambda: None, "open_file")
    pal._filter()
    pal.show()
    qapp.processEvents()
    pal.list.setCurrentRow(1)
    qapp.processEvents()
    row = pal.list.itemWidget(pal.list.item(1))
    assert row.is_selected()
    assert row.is_sheening()
    pal.close()


def test_palette_row_hover_snaps_under_reduced_motion(qapp, monkeypatch) -> None:
    monkeypatch.setenv("AURA_REDUCED_MOTION", "1")
    pal = CommandPalette()
    pal.add_command("new", "File: New File", lambda: None, "new_file")
    pal._filter()
    pal.show()
    qapp.processEvents()
    row = pal.list.itemWidget(pal.list.item(0))
    row._animate_hover(1.0)
    assert row._hover == 1.0
    row._animate_hover(0.0)
    assert row._hover == 0.0
    pal.close()


def test_command_palette_shows_command_shortcut(qapp) -> None:
    pal = CommandPalette()
    pal.add_command("zen", "View: Toggle Zen Mode", lambda: None, "expand", "Ctrl+K, Z")
    pal.set_recent_labels([])
    pal._filter()
    row = next(
        widget
        for index in range(pal.list.count())
        if (widget := pal.list.itemWidget(pal.list.item(index))) is not None
    )
    assert row.shortcut_label is not None
    assert row.shortcut_label.text() == "Ctrl+K, Z"
    pal.close()


def test_quick_open_filters_files_and_emits_selection(qapp, tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    alpha = tmp_path / "pkg" / "alpha.py"
    alpha.write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "beta.txt").write_text("y\n", encoding="utf-8")

    dlg = QuickOpenDialog(str(tmp_path))
    picked: list[str] = []
    dlg.file_selected = picked.append
    dlg.input.setText("alpha")
    qapp.processEvents()
    assert dlg.list.count() == 1
    assert dlg.list.itemWidget(dlg.list.item(0)).label.text() == "alpha.py"
    dlg._activate_current()
    assert picked and Path(picked[0]).name == "alpha.py"
    dlg.close()


def test_command_palette_accepts_persisted_recent_labels(qapp) -> None:
    pal = CommandPalette()
    commands = []
    pal.add_command("a", "File: New File", lambda: commands.append("a"), "new_file")
    pal.add_command("b", "View: Toggle Zen Mode", lambda: commands.append("b"), "expand")
    pal.set_recent_labels(["View: Toggle Zen Mode"])
    pal._filter()
    assert pal.list.item(0).text() == "recently used"
    row = pal.list.itemWidget(pal.list.item(1))
    assert row.label.text() == "View: Toggle Zen Mode"
    pal.list.setCurrentRow(1)
    pal._activate_current()
    assert pal.recent_labels()[0] == "View: Toggle Zen Mode"
    assert commands == ["b"]
    assert "File: New File" not in pal.recent_labels()
    pal.close()
