import subprocess
import time

from aura.ui.widgets.chat_panel import ChatPanel


def _git(repo, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_chat_footer_shows_project_and_git(qapp, app_state, tmp_path) -> None:
    _git(tmp_path, "init")
    panel = ChatPanel(app_state)

    assert "Local project" in panel.project_pill.text()
    assert tmp_path.name in panel.project_pill.toolTip()
    assert "Git" in panel.git_pill.text()
    for _ in range(100):
        qapp.processEvents()
        if not panel.git_pill.text().endswith("…"):
            break
        time.sleep(0.02)

    # The throwaway Storage writes state.db (+ WAL sidecars) into the workspace;
    # keep them out of the dirty count so only change.txt is reported.
    (tmp_path / ".gitignore").write_text("state.db*\n", encoding="utf-8")

    # Commit whatever the panel/state already wrote (e.g. state.db and its
    # WAL sidecars) so the dirty count below reflects only change.txt.
    _git(tmp_path, "add", "-A")
    _git(
        tmp_path,
        "-c", "user.email=test@example.com",
        "-c", "user.name=test",
        "commit", "-qm", "baseline",
    )

    (tmp_path / "change.txt").write_text("change", encoding="utf-8")
    panel._refresh_git_strip()
    for _ in range(100):
        qapp.processEvents()
        if "· 1" in panel.git_pill.text():
            break
        time.sleep(0.02)
    assert "· 1" in panel.git_pill.text()

    seen: list[int] = []
    panel.open_git_requested.connect(lambda: seen.append(1))
    panel.git_pill.click()
    assert seen == [1]