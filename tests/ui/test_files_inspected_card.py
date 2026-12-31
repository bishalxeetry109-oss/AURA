"""Stage UI-05: files-inspected card in the agent trace."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.qt import QApplication, QPushButton, QToolButton
from aura.ui.widgets.chat_cards import _FilesInspectedCard


def test_files_inspected_card_lists_and_emits(qapp) -> None:
    card = _FilesInspectedCard(["src/a.py", "src/b.py", "src/c.py"])
    assert "3" in card.header.text()
    opened: list[str] = []
    copied: list[str] = []
    card.open_requested.connect(opened.append)
    card.copy_requested.connect(copied.append)
    buttons = card.findChildren(QPushButton)
    assert len(buttons) == 3
    buttons[1].click()
    assert opened == ["src/b.py"]
    copy_buttons = card.findChildren(QToolButton)
    copy_btn = next(b for b in copy_buttons if b.text() == "Copy")
    copy_btn.click()
    assert copied
    assert QApplication.clipboard().text() in ("src/a.py", "src/b.py", "src/c.py")


def test_files_inspected_card_truncates_long_lists(qapp) -> None:
    paths = [f"src/file_{i}.py" for i in range(8)]
    card = _FilesInspectedCard(paths, max_rows=3)
    assert len(card.findChildren(QPushButton)) == 3
    assert card.paths() == paths


def test_files_inspected_card_collapses(qapp) -> None:
    card = _FilesInspectedCard(["src/a.py"])
    card.header.setChecked(False)
    assert not card.body_host.isVisible() or card.body_host.isHidden()
    card.header.setChecked(True)
    assert "▾" in card.header.text()
