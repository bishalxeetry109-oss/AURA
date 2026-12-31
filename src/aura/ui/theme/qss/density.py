"""Compact UI density layer.

Appended after every other theme layer when ``AppConfig.ui_density`` is
``"compact"``. It only tightens paddings and control heights so the shell
keeps its glass look while showing more content, like VS Code's compact
density mode.
"""
from __future__ import annotations

from typing import Any


def compact_qss(t: dict[str, Any]) -> str:
    """Return the compact-density overrides for one concrete theme."""
    text = t.get("text", "#e8e9ee")
    muted = t.get("text_muted", "#989aa3")
    return f"""
/* ======================================================
   Compact density — tighter chrome, same glass grammar
   ====================================================== */
QMenuBar {{
    padding: 1px 6px;
    font-size: 8.5pt;
}}
QMenuBar::item {{
    padding: 2px 7px;
}}
QMenu {{
    padding: 4px;
}}
QMenu::item {{
    padding: 4px 18px 4px 10px;
}}
QPushButton {{
    padding: 3px 8px;
}}
QToolButton {{
    padding: 2px 5px;
}}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
    padding: 2px 6px;
    min-height: 18px;
}}
QTabBar::tab {{
    padding: 3px 9px;
    min-height: 18px;
}}
QTreeView::item, QListView::item, QListWidget::item, QListWidget::item:selected {{
    padding: 2px 5px;
}}
QStatusBar {{
    min-height: 20px;
}}
QStatusBar QToolButton {{
    min-height: 16px;
    padding: 0 4px;
}}
QToolButton#railButton {{
    padding: 0;
}}
QToolButton#railButton:checked {{
    padding: 0;
}}
QFrame#chatComposer {{
    border-radius: 10px;
}}
QLabel#welcomeSubtitle {{
    color: {muted};
}}
QLabel#paletteRow, QWidget#paletteRow {{
    padding: 0;
}}
QTableWidget::item, QTableView::item {{
    padding: 3px 6px;
}}
QLabel#dockTitleLabel {{
    padding-left: 6px;
}}
QWidget#explorerFilterBar QLineEdit {{
    padding: 2px 6px;
}}
QPushButton#heroCard, QWidget#heroCard {{
    color: {text};
}}
"""
