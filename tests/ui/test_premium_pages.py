"""Premium 3D page surfaces: hero, glass sections, stat pills and cards."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

try:
    import PySide6  # noqa: F401
except Exception:  # pragma: no cover - non-Qt environments
    pytest.skip("No Qt binding available", allow_module_level=True)


def _record(session_id: str, title: str, *, pinned: bool = False, archived: bool = False, age: float = 0.0):
    return SimpleNamespace(
        id=session_id,
        title=title,
        mode="agent",
        messages=[{"role": "user", "content": "hello"}],
        updated_at=1_000.0 + age,
        pinned=pinned,
        archived=archived,
        workspace_root="C:/proj",
    )


class _StubStorage:
    def __init__(self, records):
        self._records = list(records)

    def list_sessions(self, _root):
        return list(self._records)


def test_page_header_keeps_the_legacy_contract(qapp) -> None:
    from aura.ui.widgets.page_header import PageHeader

    header = PageHeader("Settings", "Configure things.", icon="settings")
    assert header.objectName() == "pageHeader"
    assert header.title_label.text() == "Settings"
    assert header.subtitle_label.text() == "Configure things."
    header.set_subtitle("Updated copy")
    assert header.subtitle_label.text() == "Updated copy"
    header.resize(900, 120)
    header.show()
    qapp.processEvents()
    try:
        assert not header.grab().toImage().isNull()
    finally:
        header.close()


def test_page_header_animation_stops_when_disabled(qapp) -> None:
    from aura.ui.widgets.page_header import PageHeader

    header = PageHeader("Local Models", "Manage models.", icon="models")
    header.show()
    qapp.processEvents()
    try:
        assert header._timer.isActive()
        idle = header.grab().toImage()
        header.set_animated(False)
        assert not header._timer.isActive()
        assert not header.emblem._timer.isActive()
        header._px = 0.8
        header._py = -0.5
        header.update()
        qapp.processEvents()
        assert not header.grab().toImage().isNull()
        assert not idle.isNull()
    finally:
        header.close()


def test_glass_section_hosts_body_widgets(qapp) -> None:
    from aura.ui.qt import QLabel
    from aura.ui.widgets.premium_pages import GlassSection

    section = GlassSection("Ollama runtime", "Runtime health.", icon="activity")
    label = QLabel("body")
    section.add_widget(label)
    assert section.title_label.text() == "Ollama runtime"
    assert section.subtitle_label.text() == "Runtime health."
    assert section.body_layout.indexOf(label) >= 0
    section.resize(600, 180)
    section.show()
    qapp.processEvents()
    try:
        assert not section.grab().toImage().isNull()
    finally:
        section.close()


def test_glass_section_hover_lifts_and_sweeps(qapp) -> None:
    from aura.ui.widgets.premium_pages import GlassSection

    section = GlassSection("Installed models", "Models on this machine.", icon="models")
    section.resize(520, 180)
    section.show()
    qapp.processEvents()
    try:
        idle = section.grab().toImage()
        section._hover = 1.0
        section._sheen = 0.5
        section.update()
        qapp.processEvents()
        assert section.grab().toImage() != idle
        section.set_motion_enabled(False)
        assert section._hover == 0.0 and section._sheen is None
    finally:
        section.close()


def test_glass_section_tracks_child_hover(qapp) -> None:
    from aura.ui.qt import QEvent, QLabel
    from aura.ui.widgets.premium_pages import GlassSection

    section = GlassSection("Card", "", icon="models")
    child = QLabel("inner", section)
    section.add_widget(child)
    section.show()
    qapp.processEvents()
    try:
        assert section.eventFilter(child, QEvent(QEvent.Type.Enter)) is False
        assert section._hover_anim.state().name != "Stopped"
    finally:
        section.close()


def test_stat_pill_updates_value(qapp) -> None:
    from aura.ui.widgets.premium_pages import StatPill

    pill = StatPill("Active", "0")
    first = pill.grab().toImage()
    pill.set_value(4)
    second = pill.grab().toImage()
    assert not first.isNull() and not second.isNull()
    assert first != second


def test_history_page_uses_cards_pills_and_empty_stage(qapp) -> None:
    from aura.ui.widgets.premium_pages import SessionCardDelegate
    from aura.ui.widgets.session_history import SessionHistoryPage

    page = SessionHistoryPage()
    page.resize(1100, 720)
    page.show()
    qapp.processEvents()
    try:
        assert isinstance(page.list.itemDelegate(), SessionCardDelegate)
        assert page.empty_state.isVisible()
        storage = _StubStorage(
            [
                _record("s1", "Pinned chat", pinned=True, age=30.0),
                _record("s2", "Active chat", age=10.0),
                _record("s3", "Old chat", archived=True, age=5.0),
            ]
        )
        page.refresh(storage, "C:/proj", "s2")
        qapp.processEvents()
        assert page.list.count() == 2
        assert page.list.isVisible()
        assert not page.empty_state.isVisible()
        assert page.active_pill._value == "2"
        assert page.pinned_pill._value == "1"
        assert page.archived_pill._value == "1"
        page._set_filter("pinned")
        qapp.processEvents()
        assert page.list.count() == 1
        page.search_edit.setText("no-such-session")
        qapp.processEvents()
        assert not page.list.isVisible()
        assert page.empty_state.isVisible()
        assert "No matching" in page.empty_state.title.text()
    finally:
        page.close()


def test_history_shelf_paints_a_lit_tray(qapp) -> None:
    from aura.ui.theme.palettes import PALETTES
    from aura.ui.widgets.premium_pages import HistoryShelf

    shelf = HistoryShelf()
    shelf.resize(520, 320)
    shelf.set_tokens(PALETTES["aurora"])
    shelf.show()
    qapp.processEvents()
    try:
        image = shelf.grab().toImage()
        assert not image.isNull()
        center = image.pixelColor(image.width() // 2, image.height() // 2)
        assert center.alpha() > 40
    finally:
        shelf.close()


def test_history_page_hosts_the_shelf(qapp) -> None:
    from aura.ui.widgets.premium_pages import HistoryShelf
    from aura.ui.widgets.session_history import SessionHistoryPage

    page = SessionHistoryPage()
    page.resize(1000, 640)
    page.show()
    qapp.processEvents()
    try:
        assert isinstance(page.list_shelf, HistoryShelf)
        assert page.list.parentWidget() is page.list_shelf
    finally:
        page.close()


def test_history_card_delegate_paints_selection_state(qapp) -> None:
    from aura.ui.qt import QListWidget, QListWidgetItem
    from aura.ui.widgets.premium_pages import (
        FLAGS_ROLE,
        META_ROLE,
        TITLE_ROLE,
        SessionCardDelegate,
    )

    widget = QListWidget()
    widget.setItemDelegate(SessionCardDelegate(widget))
    widget.resize(640, 240)
    item = QListWidgetItem("Demo\nagent · 2 msg(s)")
    item.setData(TITLE_ROLE, "Demo")
    item.setData(META_ROLE, "agent · 2 msg(s)")
    item.setData(FLAGS_ROLE, ["Pinned"])
    widget.addItem(item)
    widget.show()
    qapp.processEvents()
    try:
        idle = widget.viewport().grab().toImage()
        widget.setCurrentRow(0)
        qapp.processEvents()
        selected = widget.viewport().grab().toImage()
        assert not idle.isNull() and not selected.isNull()
        assert idle != selected
    finally:
        widget.close()


def test_welcome_hero_emits_recent_session_chip(qapp) -> None:
    from aura.ui.widgets.welcome_hero import WelcomeHero

    hero = WelcomeHero()
    hero.resize(900, 700)
    hero.show()
    qapp.processEvents()
    try:
        assert hero._sessions_wrap.isHidden()
        hero.set_recent_sessions([("sess-1", "Debug crash"), ("sess-2", "Refactor parser")])
        assert not hero._sessions_wrap.isHidden()
        assert len(hero._session_chips) == 2
        emitted: list[str] = []
        hero.session_requested.connect(emitted.append)
        hero._session_chips[0].clicked.emit(hero._session_chips[0]._payload)
        assert emitted == ["sess-1"]
        hero.set_recent_sessions([])
        assert hero._sessions_wrap.isHidden()
    finally:
        hero.close()


def test_models_page_sections_are_glass_cards(qapp) -> None:
    from aura.ui.widgets.local_models_panel import LocalModelsPanel
    from aura.ui.widgets.premium_pages import GlassSection

    panel = LocalModelsPanel()
    sections = panel.findChildren(GlassSection)
    assert len(sections) >= 5
    titles = {section.title_label.text() for section in sections}
    assert {"Ollama runtime", "Installed models", "Download model (explicit)"} <= titles
    panel.deleteLater()
