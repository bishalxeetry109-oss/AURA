"""Quick Open `#` mode lists workspace symbols."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.command_palette import QuickOpenDialog, _PaletteRow


def _label_texts(dialog: QuickOpenDialog) -> list[str]:
    labels: list[str] = []
    for row in range(dialog.list.count()):
        widget = dialog.list.itemWidget(dialog.list.item(row))
        if isinstance(widget, _PaletteRow):
            labels.append(widget.label.text())
    return labels


def test_hash_prefix_lists_workspace_symbols(qapp, tmp_path) -> None:
    opened: list[str] = []
    provider_rows = [
        (
            "quick_helper",
            "function \u00b7 demo.py:1",
            lambda: opened.append("quick_helper"),
        )
    ]
    dialog = QuickOpenDialog(
        str(tmp_path),
        recent_files=[],
        workspace_symbol_provider=lambda _query: provider_rows,
    )
    dialog.input.setText("#help")
    qapp.processEvents()
    assert dialog.prefix.text() == "#"
    assert "quick_helper" in _label_texts(dialog)
    dialog._activate_current()
    assert opened == ["quick_helper"]

    dialog.input.setText("demo.py")
    qapp.processEvents()
    assert dialog.prefix.text() != "#"
    dialog.reject()


def test_main_window_provider_scans_workspace(qapp, app_state, tmp_path) -> None:
    from aura.ui.main_window import MainWindow

    (tmp_path / "demo.py").write_text(
        "def quick_helper():\n    return 1\n", encoding="utf-8"
    )
    win = MainWindow(app_state)
    win.state.workspace.roots = [tmp_path]
    win.state.workspace.root = tmp_path
    win._quick_symbol_key = None
    win._quick_symbol_cache = []
    rows = win._quick_workspace_symbol_rows("quick_helper")
    assert any(row[0] == "quick_helper" for row in rows)
    assert all("demo.py" in row[1] for row in rows)
    missing = win._quick_workspace_symbol_rows("definitely_missing_symbol")
    assert missing == []
    win.close()
