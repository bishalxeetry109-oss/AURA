from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.widgets.project_explorer import ProjectExplorer


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_explorer_folder_chips_switch_roots(qapp, tmp_path: Path) -> None:
    root_a = tmp_path / "alpha"
    root_b = tmp_path / "beta"
    root_a.mkdir()
    root_b.mkdir()
    (root_a / "a.py").write_text("a = 1\n", encoding="utf-8")
    (root_b / "b.py").write_text("b = 2\n", encoding="utf-8")

    explorer = ProjectExplorer()
    explorer.set_roots([str(root_a), str(root_b)])
    qapp.processEvents()
    assert explorer.workspace_roots() == [str(root_a), str(root_b)]
    assert not explorer.folder_strip.isHidden()
    assert len(explorer._folder_chips) == 2
    assert explorer._folder_chips[str(root_a)].isChecked()
    explorer._folder_chips[str(root_b)].click()
    assert explorer._root == str(root_b)
    assert explorer.workspace_label.text() == "beta"
    assert explorer._folder_chips[str(root_b)].isChecked()

    explorer.reveal_path(str(root_a / "a.py"))
    qapp.processEvents()
    assert explorer._root == str(root_a)

    explorer.set_root(str(root_a))
    assert explorer.folder_strip.isHidden()
    explorer.close()


def test_main_window_adds_and_removes_workspace_folder(qapp, tmp_path: Path) -> None:
    root_a = tmp_path / "one"
    root_b = tmp_path / "two"
    root_a.mkdir()
    root_b.mkdir()
    (root_a / "one.txt").write_text("one\n", encoding="utf-8")
    (root_b / "two.txt").write_text("two\n", encoding="utf-8")

    win = _window(tmp_path)
    win.show()
    win.open_workspace(str(root_a))
    win.open_additional_workspace(str(root_b))
    qapp.processEvents()
    roots = [str(r.resolve()) for r in win.state.workspace.roots]
    assert str(root_a.resolve()) in roots and str(root_b.resolve()) in roots
    assert not win.explorer.folder_strip.isHidden()
    assert set(win.search_panel._roots) == set(roots)

    win._remove_workspace_folder(str(root_b))
    qapp.processEvents()
    remaining = [str(r.resolve()) for r in win.state.workspace.roots]
    assert remaining == [str(root_a.resolve())]
    assert win.explorer.folder_strip.isHidden()
    win.close()
