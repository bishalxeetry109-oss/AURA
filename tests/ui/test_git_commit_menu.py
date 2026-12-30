"""Git panel commit split button: Amend, Commit & Push, Commit & Sync."""
from __future__ import annotations

import pytest

try:
    import PySide6  # noqa: F401
except Exception:
    pytest.skip("No Qt binding available", allow_module_level=True)

from aura.ui.widgets.git_panel import GitPanel


class _FakeAdapter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def commit(self, message: str, *, amend: bool = False, signoff: bool = False) -> str:
        self.calls.append(("commit", (message, amend, signoff)))
        return "abc1234"

    def push(self, remote: str | None = None) -> None:
        self.calls.append(("push", remote))

    def pull(self, remote: str | None = None) -> None:
        self.calls.append(("pull", remote))


def _panel(qapp) -> tuple[GitPanel, _FakeAdapter]:
    panel = GitPanel()
    adapter = _FakeAdapter()
    panel._adapter = adapter
    panel.refresh = lambda: None
    return panel, adapter


def test_commit_menu_lists_extra_actions(qapp) -> None:
    panel, _adapter = _panel(qapp)
    labels = [a.text() for a in panel.commit_menu_btn.menu().actions() if a.text()]
    assert labels == ["Commit (Amend)", "Commit & Push", "Commit & Sync"]
    panel.close()


def test_amend_commit_passes_flag(qapp) -> None:
    panel, adapter = _panel(qapp)
    panel.commit_input.setText("fix typo")
    panel._commit(amend=True)
    assert adapter.calls == [("commit", ("fix typo", True, False))]
    assert "Amended" in panel.status_label.text()
    assert panel.commit_input.text() == ""
    panel.close()


def test_commit_and_push_runs_push(qapp) -> None:
    panel, adapter = _panel(qapp)
    panel.commit_input.setText("ship it")
    panel._commit(push=True)
    assert adapter.calls == [("commit", ("ship it", False, False)), ("push", None)]
    assert "pushed" in panel.status_label.text()
    panel.close()


def test_commit_and_sync_pulls_then_pushes(qapp) -> None:
    panel, adapter = _panel(qapp)
    panel.commit_input.setText("sync it")
    panel._commit(push=True, sync=True)
    assert [c[0] for c in adapter.calls] == ["commit", "pull", "push"]
    assert "synced" in panel.status_label.text()
    panel.close()
