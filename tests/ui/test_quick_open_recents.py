from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.command_palette import QuickOpenDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_quick_open_shows_recent_files_first(qapp, tmp_path: Path):
    recent = tmp_path / "recent.py"
    recent.write_text("a = 1\n", encoding="utf-8")
    other = tmp_path / "other.py"
    other.write_text("b = 2\n", encoding="utf-8")
    missing = tmp_path / "gone.py"

    dlg = QuickOpenDialog(str(tmp_path), recent_files=[str(recent), str(missing)])
    dlg._filter()
    qapp.processEvents()
    labels = [
        dlg.list.itemWidget(dlg.list.item(i)).label.text()
        for i in range(dlg.list.count())
        if dlg.list.itemWidget(dlg.list.item(i)) is not None
    ]
    assert labels[0] == "recent.py"
    assert "other.py" in labels
    assert "gone.py" not in labels
    text_items = [
        dlg.list.item(i).text() for i in range(dlg.list.count()) if dlg.list.item(i).text()
    ]
    assert "recently opened" in text_items
    dlg.close()
