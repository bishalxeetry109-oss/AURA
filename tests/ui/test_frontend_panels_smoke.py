"""Smoke coverage for frontend panels and services with no direct tests."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_preview_panel_constructs_switches_and_opens(qapp, monkeypatch, tmp_path):
    from aura.ui.widgets.preview_panel import PreviewPanel

    opened: list[str] = []
    monkeypatch.setattr(
        "aura.ui.widgets.preview_panel.QDesktopServices.openUrl",
        lambda url: opened.append(url.toString()) or True,
    )
    panel = PreviewPanel()
    panel._switch_mode(1)
    assert panel.stack.currentIndex() == 1
    panel._switch_mode(0)
    assert panel.stack.currentIndex() == 0
    panel.set_workspace(tmp_path)
    panel.check_runtime()
    panel.url_edit.setText("127.0.0.1:3000")
    panel.open_external()
    assert opened == ["http://127.0.0.1:3000"]
    panel.deleteLater()


def test_activity_panel_uses_depth_empty_state(qapp):
    from aura.ui.widgets.activity_panel import ActivityPanel
    from aura.ui.widgets.depth_empty import DepthEmptyState

    panel = ActivityPanel()
    assert isinstance(panel.empty, DepthEmptyState)
    panel.deleteLater()


def test_changes_panel_constructs_and_reports_empty(qapp, tmp_path):
    from aura.storage.db import Storage
    from aura.ui.widgets.changes_panel import ChangesPanel
    from aura.ui.widgets.sidebar_3d import CompactRowDelegate

    storage = Storage(tmp_path / "state.db")
    panel = ChangesPanel(storage, project_root=str(tmp_path))
    panel.refresh()
    assert panel._selected_record() is None
    assert isinstance(panel._records, list)
    assert isinstance(panel.change_list.itemDelegate(), CompactRowDelegate)
    panel.set_project_root(str(tmp_path))
    panel.deleteLater()


def test_chat_composer_mention_and_slash_popups(qapp):
    from aura.ui.widgets.chat_composer import _TaskInput

    composer = _TaskInput()
    composer.attach_slash_commands(
        [("/plan", "Plan the work"), ("/review", "Review changes")], lambda _cmd: None
    )
    composer.set_file_provider(lambda: ["src/app.py", "README.md"])
    composer.setPlainText("/pl")
    assert composer._maybe_update_slash_popup() is True
    assert composer._slash_popup.count() >= 1
    composer.setPlainText("@app")
    composer._maybe_update_mention_popup()
    assert composer._mention_popup.count() >= 1
    composer.setPlainText("plain text")
    composer._maybe_update_mention_popup()
    assert composer._mention_popup.isHidden() is True
    composer.deleteLater()


def test_provider_health_service_lifecycle(qapp):
    from aura.services.provider_health_service import ProviderHealthService

    service = ProviderHealthService()

    async def list_models():
        return []

    assert isinstance(service.is_running, bool)
    service.cancel()
    service.shutdown()
    service.deleteLater()
