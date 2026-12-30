import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication
from aura.ui.widgets.command_palette import CommandPalette


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_at_prefix_shows_symbols_from_provider(qapp):
    palette = CommandPalette()
    calls = []
    palette.set_symbol_provider(
        lambda query: [
            ("build_ui", "method  ·  line 40", lambda: calls.append("build_ui")),
            ("build_menu", "method  ·  line 80", lambda: calls.append("build_menu")),
        ]
    )
    palette.input.setText("@build")
    qapp.processEvents()
    assert palette.prefix.text() == "@"
    assert palette.list.count() == 2
    first = palette.list.itemWidget(palette.list.item(0))
    assert first.label.text() == "build_ui"
    palette._activate_current()
    assert calls == ["build_ui"]
    palette.close()


def test_command_mode_restores_prefix_and_commands(qapp):
    palette = CommandPalette()
    palette.set_symbol_provider(lambda query: [])
    palette.add_command("cmd", "View: Toggle Zen Mode", lambda: None, "panel")
    palette.input.setText("@x")
    qapp.processEvents()
    palette.input.setText("Toggle Zen")
    qapp.processEvents()
    assert palette.prefix.text() == ">"
    assert palette.list.count() == 1
    assert palette.list.itemWidget(palette.list.item(0)).label.text() == "View: Toggle Zen Mode"
    palette.close()
