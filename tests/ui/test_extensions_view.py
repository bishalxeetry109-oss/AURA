import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QWidget
from aura.ui.widgets.explorer_panel import ExplorerPanel
from aura.ui.widgets.extensions_view import ExtensionsView


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _view_with_builtins():
    view = ExtensionsView()
    view.refresh_from_manager()
    return view


def test_extensions_list_and_search(qapp):
    view = _view_with_builtins()
    names = [item["name"] for item in view.items()]
    assert "Python Language Support" in names
    assert view.count_label.text().startswith(str(len(names)))
    assert view.card_for("builtin.python") is not None

    view.search_edit.setText("python")
    qapp.processEvents()
    assert view.count_label.text() == "1 extension"
    assert view.card_for("builtin.python") is not None
    assert view.card_for("builtin.git") is None

    view.search_edit.setText("zzzz-no-match")
    qapp.processEvents()
    assert view.count_label.text() == "0 extensions"
    assert not view.empty_label.isHidden()
    view.close()


def test_explorer_hosts_extensions_view(qapp):
    panel = ExplorerPanel(QWidget(), QWidget(), QWidget(), extensions=ExtensionsView())
    panel.switch_tab("extensions")
    assert panel.current_tab() == "extensions"
    assert panel.section_body("extensions") is not None
    panel.switch_tab("files")
    panel.close()
