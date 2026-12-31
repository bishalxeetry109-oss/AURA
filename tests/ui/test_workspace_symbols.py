from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.workspace_symbols import WorkspaceSymbolDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_scan_finds_symbols_across_workspace(qapp, tmp_path: Path):
    (tmp_path / "alpha.py").write_text(
        "class Foo:\n    def bar(self):\n        return 1\n\ndef baz():\n    pass\n",
        encoding="utf-8",
    )
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "beta.py").write_text("def remote_helper():\n    pass\n", encoding="utf-8")

    dialog = WorkspaceSymbolDialog([str(tmp_path)])
    symbols = dialog.scan_now()
    names = {sym[0] for sym in symbols}
    assert {"Foo", "bar", "baz", "remote_helper"} <= names
    assert dialog.list.count() >= 1
    dialog.close()


def test_filter_and_activation_emits_path_and_line(qapp, tmp_path: Path):
    target = tmp_path / "alpha.py"
    target.write_text("class Foo:\n    pass\n", encoding="utf-8")
    other = str(tmp_path / "other.py")
    dialog = WorkspaceSymbolDialog([str(tmp_path)])
    dialog.set_symbols(
        [
            ("WidgetRenderer", "class", str(target), 1, "class WidgetRenderer"),
            ("render_row", "method", other, 12, "def render_row(row)"),
        ]
    )
    dialog.input.setText("render")
    qapp.processEvents()
    assert dialog.list.count() >= 1
    selected = []
    dialog.symbol_selected.connect(lambda path, line: selected.append((path, line)))
    dialog.list.setCurrentRow(0)
    dialog._activate_current()
    assert selected and selected[0][0] in (str(target), other)
    assert selected[0][1] in (1, 12)
    dialog.close()
