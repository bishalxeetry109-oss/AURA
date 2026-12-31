from pathlib import Path

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.state import AppState
from aura.ui.main_window import MainWindow
from aura.ui.qt import QLabel, Qt
from aura.ui.widgets.editor_tabs import EditorTabs


def _window(tmp_path: Path) -> MainWindow:
    state = AppState()
    state.config_service.path = tmp_path / "config.json"
    state.initialize()
    return MainWindow(state)


def test_brand_logo_exists_as_asset() -> None:
    asset = Path(__file__).resolve().parents[2] / "src" / "aura" / "ui" / "assets" / "kali.svg"
    assert asset.exists()
    text = asset.read_text(encoding="utf-8")
    assert "<svg" in text
    assert "kaliBg" in text


def test_menu_bar_shows_the_only_logo(qapp, tmp_path: Path) -> None:
    win = _window(tmp_path)
    logo = win.brand_logo
    assert logo.objectName() == "menuBrand"
    assert not logo.pixmap().isNull()
    # The mark sits at the far left of the menu bar, before File, and no
    # duplicate copies remain in the title bar, rail or start page.
    assert win.menuBar().cornerWidget(Qt.Corner.TopLeftCorner) is logo
    assert win.titlebar.findChildren(QLabel, "kali-title-icon") == []
    assert win.titlebar.findChildren(QLabel, "kali-brand-logo") == []
    assert win.nav_rail.findChildren(QLabel, "menuBrand") == []
    win.close()


def test_editor_start_page_has_no_logo_tile(qapp) -> None:
    tabs = EditorTabs()
    assert tabs.findChildren(QLabel, "welcomeLogo") == []
    tabs.close()
