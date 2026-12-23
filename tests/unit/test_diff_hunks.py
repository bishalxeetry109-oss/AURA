"""Unit tests for diff hunk parsing and selective application."""
from __future__ import annotations

from aura.ui.widgets.diff_view import Hunk, apply_hunks, diff_hunks

OLD = """line 1
line 2
line 3
line 4
line 5
line 6
line 7
line 8
line 9
line 10
"""

NEW = """line 1
CHANGED 2
line 3
line 4
ADDED 4.5
line 5
line 6
REMOVED 7
line 8
line 9
line 10
"""


def test_diff_hunks_detects_changes() -> None:
    hunks = diff_hunks(OLD, NEW)
    assert len(hunks) >= 1
    assert any(h.lines for h in hunks)


def test_diff_hunks_no_change() -> None:
    hunks = diff_hunks(OLD, OLD)
    assert not any(h.lines for h in hunks)


def test_apply_all_hunks_reproduces_new() -> None:
    hunks = diff_hunks(OLD, NEW)
    accept = {i for i, h in enumerate(hunks) if h.lines}
    result = apply_hunks(OLD, hunks, accept)
    assert result == NEW


def test_apply_no_hunks_returns_old() -> None:
    hunks = diff_hunks(OLD, NEW)
    result = apply_hunks(OLD, hunks, set())
    assert result == OLD


def test_apply_partial_hunks() -> None:
    hunks = diff_hunks(OLD, NEW)
    # Accept only the first hunk.
    accept = {0}
    result = apply_hunks(OLD, hunks, accept)
    # Must not raise and must contain unchanged lines.
    assert "line 1" in result
    assert "line 10" in result


def test_hunk_has_header_and_lines() -> None:
    hunks = diff_hunks(OLD, NEW)
    real = [h for h in hunks if h.lines]
    assert real
    h = real[0]
    assert isinstance(h, Hunk)
    assert h.header.startswith("@@")
    assert isinstance(h.lines, list)
    assert h.start_old >= 1
    assert h.start_new >= 1


def test_side_by_side_parse_aligns_rows() -> None:
    from aura.ui.widgets.diff_view import SideBySideDiffView

    diff = (
        "diff --git a/x.py b/x.py\n"
        "index 111..222 100644\n"
        "--- a/x.py\n"
        "+++ b/x.py\n"
        "@@ -1,3 +1,3 @@\n"
        " ctx\n"
        "-old\n"
        "+new\n"
        " tail\n"
    )
    rows = SideBySideDiffView._parse(diff)
    assert rows[0] == (("meta", "diff --git a/x.py b/x.py"), None)
    assert rows[0][1] is None
    hunk = [r for r in rows if r[0] and r[0][0] == "hunk"]
    assert hunk and hunk[0][0][1].startswith("@@")
    body = rows[-4:]
    assert body[0] == (("same", "ctx"), ("same", "ctx"))
    assert body[1] == (("del", "old"), None)
    assert body[2] == (None, ("add", "new"))
    assert body[3] == (("same", "tail"), ("same", "tail"))
