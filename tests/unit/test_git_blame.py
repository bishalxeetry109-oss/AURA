import os
import subprocess
from pathlib import Path

import pytest

from aura.integrations.git import GitAdapter


def test_git_blame_line_returns_metadata(tmp_path: Path) -> None:
    try:
        subprocess.run(["git", "--version"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not installed")
    env = {
        "GIT_AUTHOR_NAME": "Ada Lovelace",
        "GIT_AUTHOR_EMAIL": "ada@example.com",
        "GIT_COMMITTER_NAME": "Ada Lovelace",
        "GIT_COMMITTER_EMAIL": "ada@example.com",
        "PATH": os.environ.get("PATH", ""),
    }
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=env, check=True)
    target = tmp_path / "app.py"
    target.write_text("x = 1\ny = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, env=env, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial line"], cwd=tmp_path, env=env, check=True)
    adapter = GitAdapter(tmp_path)
    info = adapter.blame_line("app.py", 2)
    assert info is not None
    assert info["author"] == "Ada Lovelace"
    assert info["summary"] == "initial line"
    assert len(info["hash"]) == 40
    assert isinstance(info["timestamp"], int)
    assert adapter.blame_line("app.py", 999) is None
