import json

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.widgets.settings_workspace import SettingsWorkspace


def test_settings_search_filters_categories_and_rows(qapp) -> None:
    ws = SettingsWorkspace(AppConfig())
    ws.search_edit.setText("wrap")
    qapp.processEvents()
    assert ws.navigation.currentRow() == 1  # Editor
    assert not ws.navigation.item(1).isHidden()
    assert ws.navigation.item(0).isHidden()  # General filtered out
    ws.search_edit.setText("")
    qapp.processEvents()
    for index in range(ws.navigation.count()):
        assert not ws.navigation.item(index).isHidden()
    ws.close()


def test_settings_json_view_applies_edits_to_form(qapp) -> None:
    ws = SettingsWorkspace(AppConfig())
    ws.show_json_view(True)
    qapp.processEvents()
    assert ws.body_stack.currentWidget() is ws.json_view
    data = json.loads(ws.json_editor.toPlainText())
    data["editor"]["font_size"] = 14
    ws.json_editor.setPlainText(json.dumps(data, indent=2))
    assert ws._apply_json()
    assert ws.editor_font_size.value() == 14

    ws.json_editor.setPlainText("{")
    assert not ws._apply_json()
    assert ws.json_status.text().startswith("Invalid JSON")

    ws.json_editor.setPlainText(json.dumps(data, indent=2))
    ws.show_json_view(False)
    qapp.processEvents()
    assert ws.body_stack.currentWidget() is ws._form_view
    ws.close()
