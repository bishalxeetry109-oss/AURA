from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QToolButton
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_breadcrumb_directory_segments_are_buttons(qapp, tmp_path: Path):
    pkg = tmp_path / "pkg" / "sub"
    pkg.mkdir(parents=True)
    target = pkg / "app.py"
    target.write_text("x = 1\n", encoding="utf-8")
    (pkg / "alpha.py").write_text("a = 1\n", encoding="utf-8")
    (pkg / "beta.txt").write_text("b\n", encoding="utf-8")

    editor = CodeEditor(str(target), engine="native", workspace_root=str(tmp_path))
    buttons = [
        b for b in editor.breadcrumb.findChildren(QToolButton)
        if b.objectName() == "breadcrumbSegment"
    ]
    assert [b.text() for b in buttons] == ["pkg", "sub"]
    assert Path(buttons[1].toolTip()) == pkg

    files = editor._breadcrumb_directory_files(str(pkg))
    assert [Path(f).name for f in files] == ["alpha.py", "app.py", "beta.txt"]
    editor.close()


def test_breadcrumb_file_signal_relay(qapp, tmp_path: Path):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text("a = 1\n", encoding="utf-8")
    b.write_text("b = 2\n", encoding="utf-8")
    editor = CodeEditor(str(a), engine="native", workspace_root=str(tmp_path))
    opened = []
    editor.file_activated.connect(opened.append)
    editor.file_activated.emit(str(b))
    assert opened == [str(b)]
    editor.close()
