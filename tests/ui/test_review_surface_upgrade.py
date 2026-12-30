"""Regression coverage for the review-surface (diff + review dialog) upgrade."""

from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.theme.palettes import PALETTES
from aura.ui.theme.tokens import build_qss
from aura.ui.widgets.diff_review import DiffReviewDialog
from aura.ui.widgets.diff_view import SideBySideDiffView


def test_side_by_side_diff_labels_columns_and_drops_file_headers(qapp) -> None:
    view = SideBySideDiffView()
    view.set_tokens(PALETTES["dark"])
    view.set_files("sample.py · original", "sample.py · proposed")
    assert view.column_labels() == ("sample.py · original", "sample.py · proposed")
    assert view._column_bar.objectName() == "diffColumnBar"
    assert view._left_header.objectName() == "diffColumnHeader"
    text = "\n".join(
        [
            "--- a/sample.py",
            "+++ b/sample.py",
            "@@ -1,2 +1,2 @@",
            " a = 1",
            "-b = 2",
            "+b = 3",
        ]
    )
    view.set_diff_text(text)
    assert "--- a/sample.py" not in view._left.toPlainText()
    assert "+++ b/sample.py" not in view._right.toPlainText()
    assert "b = 2" in view._left.toPlainText()
    assert "b = 3" in view._right.toPlainText()
    assert view._hunk_rows()
    view.close()


def test_review_dialog_ships_the_header_card_and_mode_toggle(qapp) -> None:
    from aura.ui.qt import QFrame

    dialog = DiffReviewDialog(
        None,
        title="Review AI edit",
        path="/tmp/demo/sample.py",
        original="def value():\n    return 1\n",
        proposed="def value():\n    return 2\n",
        tokens=PALETTES["dark"],
    )
    try:
        assert dialog.objectName() == "diffReviewDialog"
        assert dialog.findChild(QFrame, "reviewHeaderCard") is not None
        assert dialog.findChild(QFrame, "reviewModeBar") is not None
        assert dialog.findChild(QFrame, "reviewActionBar") is not None
        assert dialog.inline_btn.objectName() == "reviewModeButton"
        assert dialog.side_btn.objectName() == "reviewModeButton"
        assert dialog.summary_label.objectName() == "reviewSummary"
        dialog.side_view.set_diff_text(
            "\n".join(["@@ -1,2 +1,2 @@", " a", "-b", "+c"])
        )
        headers = dialog.side_view.column_labels()
        assert headers[0].startswith("sample.py")
        assert headers[1].startswith("sample.py")
        dialog._reset_hunk_widgets()
        assert dialog.hunk_container.findChildren(QFrame, "reviewHunkCard")
        previews = dialog.hunk_container.findChildren(QFrame, "reviewHunkPreview")
        assert isinstance(previews, list)
    finally:
        dialog.close()


def test_review_surface_qss_ships_last_and_balanced() -> None:
    for theme in sorted(PALETTES):
        qss = build_qss(theme)
        assert qss.count("{") == qss.count("}")
        assert "Review surface" in qss
        for marker in (
            "QFrame#reviewHeaderCard",
            "QPushButton#reviewModeButton",
            "QLabel#proposalStatusLabel",
            "QFrame#reviewHunkCard",
            "QLabel#diffColumnHeader",
            "QDialog#diffReviewDialog",
        ):
            assert marker in qss, marker
        if "Sidebar Suite" in qss:
            assert qss.index("Review surface") > qss.index("Sidebar Suite")
