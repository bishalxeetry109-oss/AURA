"""Comfortable / compact interface density."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.core.config import AppConfig
from aura.ui.theme.tokens import build_qss


def test_density_defaults_and_layer_is_opt_in() -> None:
    assert AppConfig().ui_density == "comfortable"
    comfortable = build_qss("cursor")
    compact = build_qss("cursor", density="compact")
    assert "Compact density" not in comfortable
    assert "Compact density" in compact
    assert compact.count("{") == compact.count("}")
    assert len(compact) > len(comfortable)


def test_compact_density_balances_for_every_theme_and_flat_fallback() -> None:
    for name in ("dark", "light", "cursor", "cyber", "aurora", "kali"):
        qss = build_qss(name, density="compact")
        assert "Compact density" in qss
        assert qss.count("{") == qss.count("}")
    flat = build_qss("cursor", glass=False, density="compact")
    assert "Compact density" in flat
    assert "Aurora Glass" not in flat


def test_main_window_switches_density_and_persists(qapp, app_state) -> None:
    from aura.ui.main_window import MainWindow

    win = MainWindow(app_state)
    win.resize(1280, 800)
    win.show()
    qapp.processEvents()
    win._set_ui_density("compact")
    qapp.processEvents()
    assert app_state.config_service.config.ui_density == "compact"
    assert win._density_group.checkedAction().data() == "compact"
    assert "Compact density" in win.styleSheet()
    win._set_ui_density("comfortable")
    qapp.processEvents()
    assert app_state.config_service.config.ui_density == "comfortable"
    assert win._density_group.checkedAction().data() == "comfortable"
    assert "Compact density" not in win.styleSheet()
    win.close()
