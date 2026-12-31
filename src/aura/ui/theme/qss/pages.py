"""Shared page-header and workspace-page styles."""
from __future__ import annotations

from typing import Any

from aura.ui.theme.metrics import TYPE_PT


def page_shell_qss(t: dict[str, Any]) -> str:
    heading = TYPE_PT["heading"]
    body = TYPE_PT["body"]
    recessed = t.get("surface_recessed", t["surface_alt"])
    return f"""
/* ======================================================
   Shared workspace page header
   ====================================================== */
QWidget#pageHeader {{
    background: transparent;
}}
QLabel#pageTitle {{
    color: {t["text"]};
    font-size: {heading}pt;
    font-weight: 600;
}}
QLabel#pageSubtitle {{
    color: {t["text_muted"]};
    font-size: {body}pt;
}}
QWidget#pageSurface {{
    background: transparent;
}}

/* ======================================================
   Premium 3D page surfaces (hero, glass sections, cards)
   ====================================================== */
QFrame#glassSection {{
    background: transparent;
    border: none;
}}
QLabel#glassSectionTitle {{
    color: {t["text"]};
    font-size: 11.5pt;
    font-weight: 600;
}}
QLabel#glassSectionSubtitle {{
    color: {t["text_muted"]};
    font-size: 8.75pt;
}}
QWidget#statPill,
QWidget#emptyStage {{
    background: transparent;
}}
QLabel#emptyStageTitle {{
    color: {t["text"]};
    font-size: 13pt;
    font-weight: 600;
}}
QLabel#emptyStageSubtitle {{
    color: {t["text_muted"]};
    font-size: 9pt;
}}
QWidget#modelsPagePanel QScrollArea,
QWidget#modelsPagePanel QScrollArea > QWidget > QWidget,
QWidget#modelsBody {{
    background: transparent;
    border: none;
}}
QWidget#modelsBody QListWidget {{
    background: {recessed};
    border: 1px solid {t["border"]};
    border-radius: 10px;
    padding: 4px;
    outline: none;
}}
QWidget#modelsBody QLabel#mutedLabel {{
    color: {t["text_muted"]};
}}
QScrollArea#settingsScroll,
QWidget#settingsPage {{
    background: transparent;
    border: none;
}}
QListWidget#historyList {{
    background: transparent;
    border: none;
    padding: 0;
    outline: none;
}}
QListWidget#historyList::item {{
    padding: 0;
    margin: 0;
    border: none;
    background: transparent;
}}
QListWidget#historyList::item:hover,
QListWidget#historyList::item:selected {{
    background: transparent;
}}
QPushButton#historyToolButton:hover {{
    border-color: {t["accent"]};
}}
QTableWidget#historyShelf {{
    background: transparent;
    border: none;
    outline: none;
    padding: 0;
    selection-background-color: transparent;
    alternate-background-color: transparent;
}}
QTableWidget#historyShelf::item {{
    background: transparent;
    border: none;
    padding: 0 14px;
    color: {t["text"]};
    font-size: 10pt;
}}
QTableWidget#historyShelf::item:hover,
QTableWidget#historyShelf::item:selected {{
    background: transparent;
    color: {t["text"]};
}}
QTableWidget#historyShelf QHeaderView {{
    background: transparent;
    border: none;
}}
QTableWidget#historyShelf QHeaderView::section {{
    background: transparent;
    color: {t["text_muted"]};
    border: none;
    border-bottom: 1px solid {t["border"]};
    padding: 8px 14px;
    font-size: 9pt;
    font-weight: 600;
}}
QTableWidget#historyShelf QTableCornerButton::section {{
    background: transparent;
    border: none;
}}
"""
