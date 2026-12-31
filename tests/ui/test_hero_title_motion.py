"""Hero gradient title breathing animation."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)


def test_gradient_title_animates_and_respects_reduced_motion(qapp) -> None:
    from aura.ui.theme.tokens import tokens_for
    from aura.ui.widgets.welcome_hero import GradientTitle

    title = GradientTitle("KALI IDE", tokens_for("aurora"))
    title.show()
    qapp.processEvents()
    assert title._animated is True
    assert title._title_timer.isActive()
    title._tick_title()
    title.set_animated(False)
    assert title._title_timer.isActive() is False
    title.set_animated(True)
    assert title._title_timer.isActive()
    title.close()
