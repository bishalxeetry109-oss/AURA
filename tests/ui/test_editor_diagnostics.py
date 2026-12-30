from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.code_editor import CodeEditor


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_editor_diagnostics_squiggles_and_lookup(qapp, tmp_path: Path) -> None:
    target = tmp_path / "app.py"
    target.write_text("def f():\n    return 1\n", encoding="utf-8")
    editor = CodeEditor(str(target), engine="native")
    editor.resize(640, 300)
    editor.show()
    qapp.processEvents()
    editor.set_diagnostics(
        [
            {
                "line": 2,
                "column": 5,
                "endLine": 2,
                "endColumn": 11,
                "severity": 1,
                "message": "Undefined name",
                "source": "pyright",
            }
        ]
    )
    widget = editor.editor
    assert widget.diagnostic_at(2, 7)["message"] == "Undefined name"
    assert widget.diagnostic_at(2, 1) is None
    assert widget.diagnostic_at(1, 1) is None
    widget.repaint()
    qapp.processEvents()
    editor.set_diagnostics([])
    assert widget.diagnostic_at(2, 7) is None
    editor.close()
