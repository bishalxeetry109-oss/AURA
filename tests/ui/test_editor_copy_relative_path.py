import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.editor_tabs import EditorTabs


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_relative_path_for_inside_and_outside_workspace(qapp, tmp_path):
    tabs = EditorTabs()
    tabs.set_workspace_root(str(tmp_path))
    inside = tmp_path / "pkg" / "a.py"
    assert tabs.relative_path_for(str(inside)) == "pkg/a.py"
    outside = tmp_path.parent / "elsewhere" / "b.py"
    assert tabs.relative_path_for(str(outside)) == str(outside)
    tabs.close()
