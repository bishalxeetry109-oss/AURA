"""File → Save As... exposure."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_file_menu_has_save_as(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    target = app_state.workspace.root / "save_as_target.txt"
    target.write_text("hello\n", encoding="utf-8")
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    win.editor_tabs.open_file(str(target))
    qapp.processEvents()
    file_menu = None
    for action in win.menuBar().actions():
        try:
            if action.text().replace("&", "") == "File":
                file_menu = action.menu()
                break
        except RuntimeError:
            continue
    assert file_menu is not None
    save_as = next((a for a in file_menu.actions() if a.text() == "Save As..."), None)
    assert save_as is not None
    called: list[bool] = []
    win.editor_tabs.save_editor_as = lambda *_args, **_kwargs: called.append(True)
    save_as.trigger()
    assert called == [True]
    win.close()
