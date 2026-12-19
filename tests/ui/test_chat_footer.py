import subprocess

from aura.ui.widgets.chat_panel import ChatPanel


def _git(repo, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_chat_footer_shows_project_and_git(qapp, app_state, tmp_path) -> None:
    _git(tmp_path, "init")
    panel = ChatPanel(app_state)

    assert "Local project" in panel.project_pill.text()
    assert tmp_path.name in panel.project_pill.toolTip()
    assert "Git" in panel.git_pill.text()

    (tmp_path / "change.txt").write_text("change", encoding="utf-8")
    panel._refresh_git_strip()
    assert "· 1" in panel.git_pill.text()

    seen: list[int] = []
    panel.open_git_requested.connect(lambda: seen.append(1))
    panel.git_pill.click()
    assert seen == [1]