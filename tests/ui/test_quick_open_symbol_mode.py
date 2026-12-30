"""Quick Open @ symbol mode."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_quick_open_at_prefix_lists_editor_symbols(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow
    from aura.ui.widgets.command_palette import QuickOpenDialog

    source = tmp_path / "demo.py"
    source.write_text(
        "class Widget:\n    def paint(self):\n        pass\n\n\ndef helper():\n    return 1\n",
        encoding="utf-8",
    )
    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win.editor_tabs.open_file(str(source))
    qapp.processEvents()

    dialog = QuickOpenDialog(str(tmp_path), win, symbol_provider=win._palette_symbol_rows)
    dialog.input.setText("@")
    qapp.processEvents()
    assert dialog.prefix.text() == "@"
    labels = []
    for row in range(dialog.list.count()):
        widget = dialog.list.itemWidget(dialog.list.item(row))
        label = getattr(widget, "label", None)
        if label is not None:
            labels.append(label.text())
    assert any("helper" in label or "Widget" in label for label in labels)

    dialog.input.setText("@paint")
    qapp.processEvents()
    filtered = []
    for row in range(dialog.list.count()):
        widget = dialog.list.itemWidget(dialog.list.item(row))
        label = getattr(widget, "label", None)
        if label is not None:
            filtered.append(label.text())
    assert any("paint" in label for label in filtered)

    dialog.input.setText("")
    qapp.processEvents()
    assert dialog.prefix.text() != "@"
    dialog.reject()
    for group in win._editor_groups():
        group.close_all(force=True)
    win.close()
