"""Git merge-conflict detection on status entries."""
from __future__ import annotations

from aura.integrations.git import GitStatus, GitStatusEntry


def test_conflict_status_pairs_are_detected() -> None:
    for pair in ("DD", "AU", "UD", "UA", "DU", "AA", "UU"):
        entry = GitStatusEntry("f.py", pair[0], pair[1])
        assert entry.is_conflict, pair
    for pair in (" M", "M ", "??", "A ", " D"):
        entry = GitStatusEntry("f.py", pair[0], pair[1])
        assert not entry.is_conflict, pair


def test_status_exposes_conflict_list() -> None:
    status = GitStatus(
        entries=[
            GitStatusEntry("a.py", "U", "U"),
            GitStatusEntry("b.py", " ", "M"),
            GitStatusEntry("c.py", "A", "A"),
        ]
    )
    assert [e.path for e in status.conflicts] == ["a.py", "c.py"]
