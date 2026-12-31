"""Review surface — diff viewer and review dialog chrome.

The review experience (the side-by-side diff columns and the proposal /
change-set review dialogs) is the moment where the user decides whether to
trust an agent edit, so it gets the same glass language as the rest of the
shell: a header card, capsule mode toggle, hunk cards, a framed status block
and a lit action bar.
"""
from __future__ import annotations

from typing import Any

from aura.ui.theme.color import _rgba
from aura.ui.theme.materials import material_for
from aura.ui.theme.palettes import LIGHT_THEMES, _mix_hex
from aura.ui.theme.qss.glass import glass_tokens


def review_surface_qss(theme: str, t: dict[str, Any]) -> str:
    light = theme in LIGHT_THEMES
    g = glass_tokens(theme, t)
    accent = t["accent"]
    accent_soft = t.get("accent_soft", accent)
    editor_bg = t["editor_bg"]
    surface = str(t.get("surface") or t.get("bg") or "#191a1f")
    surface_alt = str(t.get("surface_alt") or surface)
    text = t["text"]
    muted = t["text_muted"]
    faint = t.get("text_faint") or muted
    error = t["error"]
    primary_fg = "#061018" if theme == "cyber" else "#ffffff"
    material = material_for(theme)
    shadow_weight = max(0.04, min(0.8, float(material.shadow)))
    specular_weight = max(0.2, min(1.0, float(material.specular)))

    stroke_soft = (
        _rgba("#0f172a", min(0.18, 0.06 + shadow_weight * 0.4))
        if light
        else _rgba("#ffffff", min(0.16, 0.03 + shadow_weight * 0.11))
    )
    specular = (
        _rgba("#ffffff", 0.92)
        if light
        else _rgba("#ffffff", min(0.32, 0.23 * specular_weight / 0.88))
    )
    accent_12 = _rgba(accent, 0.12)
    accent_22 = _rgba(accent, 0.22)
    accent_35 = _rgba(accent, 0.35)
    accent_45 = _rgba(accent, 0.45)
    accent_55 = _rgba(accent, 0.55)
    error_12 = _rgba(error, 0.12)
    error_45 = _rgba(error, 0.45)

    dialog_bg = _mix_hex(surface, "#ffffff", 0.35 if light else 0.03)
    header_left = _mix_hex(surface, accent, 0.12 if light else 0.10)
    header_right = surface

    return f"""
/* ======================================================
   Review surface — diff columns and review dialogs
   ====================================================== */

QDialog#diffReviewDialog,
QDialog#changeSetReviewDialog {{
    background: {dialog_bg};
}}
QDialog#diffReviewDialog QScrollArea,
QDialog#diffReviewDialog QScrollArea > QWidget > QWidget {{
    background: transparent;
    border: none;
}}

/* ---- Review header card ------------------------------------------ */
QFrame#reviewHeaderCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 {header_left}, stop:0.55 {header_right}, stop:1 {header_right});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 14px;
}}
QLabel#reviewFileIcon {{
    background: {accent_12};
    border: 1px solid {accent_35};
    border-radius: 10px;
}}
QLabel#reviewTitle {{
    color: {text};
    font-size: 13pt;
    font-weight: 600;
    background: transparent;
}}
QLabel#reviewSubtitle {{
    color: {muted};
    font-size: 9pt;
    background: transparent;
}}
QLabel#reviewSectionCaption {{
    color: {muted};
    font-size: 8.25pt;
    font-weight: 600;
    background: transparent;
    padding: 0 2px;
}}
QLabel#reviewStatChip {{
    color: {accent_soft};
    background: {accent_12};
    border: 1px solid {accent_35};
    border-radius: 9px;
    padding: 3px 10px;
    font-family: "JetBrains Mono";
    font-size: 8.25pt;
    font-weight: 600;
}}
QLabel#reviewNote {{
    color: {muted};
    font-size: 8.5pt;
    background: transparent;
}}

/* ---- Mode toggle + summary --------------------------------------- */
QFrame#reviewModeBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 11px;
}}
QPushButton#reviewModeButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px 14px;
    color: {muted};
    font-size: 8.5pt;
    font-weight: 600;
}}
QPushButton#reviewModeButton:hover {{
    background: {accent_12};
    color: {text};
}}
QPushButton#reviewModeButton:checked {{
    background: {accent_22};
    border-color: {accent_55};
    color: {text};
}}
QLabel#reviewSummary {{
    color: {muted};
    font-size: 8.5pt;
    background: transparent;
}}

/* ---- Status block: monospace proposal facts ---------------------- */
QLabel#proposalStatusLabel,
QLabel#changeSetStatusLabel {{
    color: {muted};
    background: {editor_bg};
    border: 1px solid {stroke_soft};
    border-radius: 10px;
    padding: 9px 11px;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8pt;
}}

/* ---- Hunk cards --------------------------------------------------- */
QFrame#reviewHunkCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {g["glass_a"]}, stop:1 {g["glass_b"]});
    border: 1px solid {stroke_soft};
    border-top-color: {specular};
    border-radius: 12px;
}}
QLabel#reviewHunkPreview {{
    color: {muted};
    background: transparent;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.25pt;
}}

/* ---- Action bar + buttons ---------------------------------------- */
QFrame#reviewActionBar {{
    background: transparent;
    border: none;
    border-top: 1px solid {stroke_soft};
}}
QPushButton#reviewProposalButton,
QPushButton#reviewChangeSetButton,
QPushButton#reviewChangeSetFileButton,
QPushButton#includeChangeSetFileButton,
QPushButton#excludeChangeSetFileButton {{
    background: {accent_12};
    border: 1px solid {accent_35};
    border-radius: 8px;
    padding: 5px 12px;
    color: {text};
    font-weight: 600;
}}
QPushButton#reviewProposalButton:hover {{
    background: {accent_22};
    border-color: {accent_55};
}}
QPushButton#approveProposalButton,
QPushButton#applyProposalButton,
QPushButton#approveChangeSetButton,
QPushButton#applyChangeSetButton {{
    background: {accent};
    border: 1px solid {accent};
    border-radius: 8px;
    padding: 5px 13px;
    color: {primary_fg};
    font-weight: 700;
}}
QPushButton#approveProposalButton:hover {{
    background: {accent_soft};
    border-color: {accent_soft};
}}
QPushButton#rejectProposalButton,
QPushButton#rejectChangeSetButton {{
    background: transparent;
    border: 1px solid {error_45};
    border-radius: 8px;
    padding: 5px 12px;
    color: {error};
    font-weight: 600;
}}
QPushButton#rejectProposalButton:hover {{
    background: {error_12};
}}
QPushButton#verifyProposalButton,
QPushButton#rollbackProposalButton,
QPushButton#verifyChangeSetButton,
QPushButton#rollbackChangeSetButton {{
    background: transparent;
    border: 1px solid {stroke_soft};
    border-radius: 8px;
    padding: 5px 12px;
    color: {text};
    font-weight: 600;
}}
QPushButton#verifyProposalButton:hover {{
    background: {accent_12};
    border-color: {accent_45};
}}
QPushButton#reviewProposalButton:disabled,
QPushButton#approveProposalButton:disabled,
QPushButton#applyProposalButton:disabled,
QPushButton#rejectProposalButton:disabled,
QPushButton#verifyProposalButton:disabled,
QPushButton#rollbackProposalButton:disabled,
QPushButton#reviewChangeSetButton:disabled,
QPushButton#approveChangeSetButton:disabled,
QPushButton#applyChangeSetButton:disabled,
QPushButton#rejectChangeSetButton:disabled,
QPushButton#verifyChangeSetButton:disabled,
QPushButton#rollbackChangeSetButton:disabled {{
    background: transparent;
    border-color: {stroke_soft};
    color: {faint};
}}

/* ---- Side-by-side diff column bar -------------------------------- */
QFrame#diffColumnBar {{
    background: transparent;
}}
QLabel#diffColumnHeader {{
    color: {muted};
    background: {surface_alt};
    border: 1px solid {stroke_soft};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 4px 10px;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 8.25pt;
    font-weight: 600;
}}

/* ---- Change-set file list ---------------------------------------- */
QDialog#changeSetReviewDialog QListWidget#reviewFileList {{
    background: {editor_bg};
    border: 1px solid {stroke_soft};
    border-radius: 10px;
    padding: 4px;
}}
"""
