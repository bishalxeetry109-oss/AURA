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


def test_quick_open_file_line_suffix(qapp, tmp_path: Path):
    alpha = tmp_path / "alpha.py"
    alpha.write_text("x = 1\ny = 2\n", encoding="utf-8")
    dlg = QuickOpenDialog(str(tmp_path))
    picked = []
    dlg.file_selected = picked.append
    dlg.file_selected_at = lambda path, line: picked.append((path, line))
    dlg.input.setText("alpha.py:12")
    qapp.processEvents()
    assert dlg.list.count() == 1
    dlg._activate_current()
    assert picked and picked[-1] == (str(alpha), 12)
    dlg.close()


def test_quick_open_without_line_uses_plain_selection(qapp, tmp_path: Path):
    alpha = tmp_path / "alpha.py"
    alpha.write_text("x = 1\n", encoding="utf-8")
    dlg = QuickOpenDialog(str(tmp_path))
    picked = []
    dlg.file_selected = picked.append
    dlg.file_selected_at = lambda path, line: picked.append((path, line))
    dlg.input.setText("alpha")
    qapp.processEvents()
    dlg._activate_current()
    assert picked and picked[-1] == str(alpha)
    dlg.close()
