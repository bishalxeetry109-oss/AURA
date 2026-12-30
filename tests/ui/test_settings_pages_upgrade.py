"""Regression coverage for the grouped Settings pages upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.qt import QCheckBox, QLabel, QWidget
from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.settings_workspace import SettingsWorkspace

_TOGGLES = (
    "ambient_background",
    "glass_effects",
    "reduce_motion",
    "word_wrap",
    "format_on_save",
    "trim_whitespace_on_save",
    "insert_final_newline_on_save",
    "render_whitespace",
    "rulers",
    "indent_guides",
    "auto_closing_brackets",
    "bracket_colorization",
    "minimap",
    "diff_overview_rail",
    "line_numbers",
    "local_only",
    "kilo_prewarm",
)


def _workspace() -> SettingsWorkspace:
    return SettingsWorkspace(AppConfig())


def test_boolean_rows_are_bare_toggles_with_accessible_names(qapp) -> None:
    workspace = _workspace()
    for name in _TOGGLES:
        toggle = getattr(workspace, name)
        assert isinstance(toggle, QCheckBox)
        assert toggle.text() == "", f"{name} must not repeat its row label"
        assert toggle.accessibleName(), f"{name} needs an accessible name"
        assert toggle.toolTip(), f"{name} needs the original wording as a tooltip"
    # The budget switch keeps its inline wording next to the amount field.
    assert workspace.budget_enabled.text() == "Warn when session cost reaches"


def test_every_page_groups_its_rows_under_titles(qapp) -> None:
    workspace = _workspace()
    titles = [label.text() for label, _form in workspace._groups]
    for expected in (
        "Look",
        "Window layout",
        "Typography",
        "Editor display",
        "Editing",
        "On save",
        "Shell",
        "Terminal text",
        "Model",
        "Local models",
        "Sampling",
        "Session budget",
        "Approval policy",
    ):
        assert expected in titles, expected
    headings = workspace.findChildren(QLabel, "settingsGroupTitle")
    assert len(headings) == len(workspace._groups)
    budget_row = workspace.findChild(QWidget, "settingsBudgetRow")
    assert budget_row is not None
    assert workspace.budget_enabled.parent() is budget_row
    assert workspace.session_budget.parent() is budget_row


def test_search_hides_group_titles_without_matches(qapp) -> None:
    workspace = _workspace()
    workspace._apply_search("minimap")
    visible = {label.text() for label, _form in workspace._groups if not label.isHidden()}
    assert "Editor display" in visible
    assert "On save" not in visible
    assert "Look" not in visible
    workspace._apply_search("")
    expanded = {label.text() for label, _form in workspace._groups if not label.isHidden()}
    assert "On save" in expanded
    assert "Look" in expanded


def test_settings_pages_qss_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        for marker in (
            "QLabel#settingsGroupTitle",
            "QFrame#settingsPage QCheckBox::indicator",
            "QWidget#settingsBudgetRow QDoubleSpinBox",
            "QLabel#settingsUnit",
        ):
            assert marker in qss, marker
        if "Auxiliary surfaces" in qss:
            assert qss.index("Settings pages") > qss.index("Auxiliary surfaces")


def test_settings_toggles_are_keyboard_reachable_with_a_focus_ring(qapp) -> None:
    from aura.ui.qt import Qt

    workspace = _workspace()
    for name in _TOGGLES:
        toggle = getattr(workspace, name)
        policy = toggle.focusPolicy()
        assert policy & Qt.FocusPolicy.TabFocus, f"{name} must be tab reachable"
    qss = build_qss("dark")
    assert "QCheckBox:focus::indicator" in qss


def test_search_shows_a_hint_when_nothing_matches(qapp) -> None:
    workspace = _workspace()
    assert workspace.search_empty.isHidden()
    workspace._apply_search("zzzz-no-such-setting")
    assert not workspace.search_empty.isHidden()
    workspace._apply_search("minimap")
    assert workspace.search_empty.isHidden()
    workspace._apply_search("")
    assert workspace.search_empty.isHidden()


def test_prewarm_round_trip(qapp) -> None:
    from aura.core.config import AppConfig

    config = AppConfig()
    config.kilo.prewarm = False
    workspace = SettingsWorkspace(config)
    assert workspace.kilo_prewarm.isChecked() is False

    updated = workspace.updated_config()
    assert updated.kilo.prewarm is False
