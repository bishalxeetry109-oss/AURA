"""Git integration: thin subprocess adapter."""
from __future__ import annotations

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class GitError(Exception):
    pass


CONFLICT_STATUSES = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})


@dataclass
class GitStatusEntry:
    path: str
    index_status: str
    worktree_status: str
    renamed_from: str = ""

    @property
    def is_conflict(self) -> bool:
        """True when the porcelain status pair denotes an unmerged path."""
        return f"{self.index_status}{self.worktree_status}" in CONFLICT_STATUSES


@dataclass
class GitStatus:
    branch: str = ""
    ahead: int = 0
    behind: int = 0
    entries: list[GitStatusEntry] = field(default_factory=list)

    @property
    def conflicts(self) -> list[GitStatusEntry]:
        return [entry for entry in self.entries if entry.is_conflict]


@dataclass
class GitWorktree:
    path: str
    head: str = ""
    branch: str = ""
    bare: bool = False
    locked: bool = False
    detached: bool = False


def split_diff_hunks(diff_text: str) -> tuple[str, list[str]]:
    """Split unified diff output into (header, [hunk texts]).

    The header keeps every line before the first ``@@`` hunk marker
    (``diff --git``, ``index``, ``---``, ``+++``) so a subset of hunks can be
    reassembled into a valid patch.
    """
    header_lines: list[str] = []
    hunks: list[list[str]] = []
    current: list[str] | None = None
    for line in diff_text.splitlines(keepends=True):
        if line.startswith("@@"):
            if current is not None:
                hunks.append(current)
            current = [line]
        elif current is None:
            header_lines.append(line)
        else:
            current.append(line)
    if current is not None:
        hunks.append(current)
    return "".join(header_lines), ["".join(h) for h in hunks]


class GitAdapter:
    def __init__(self, cwd: str | Path) -> None:
        self.cwd = Path(cwd)

    def _run(self, args: list[str], check: bool = True, timeout: int = 30) -> subprocess.CompletedProcess:
        try:
            proc = subprocess.run(
                ["git", *args],
                cwd=str(self.cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise GitError("git command not found") from exc
        except subprocess.TimeoutExpired as exc:
            raise GitError(f"git timed out: {' '.join(args)}") from exc
        if check and proc.returncode != 0:
            err = proc.stderr.strip() or proc.stdout.strip()
            raise GitError(f"git {' '.join(args)} failed: {err}")
        return proc

    def is_repo(self) -> bool:
        try:
            r = self._run(["rev-parse", "--is-inside-work-tree"], check=False)
            return r.returncode == 0 and r.stdout.strip() == "true"
        except GitError:
            return False

    def status(self) -> GitStatus:
        if not self.is_repo():
            return GitStatus(branch="(not a git repository)")
        proc = self._run(["status", "--porcelain=v1", "--branch"])
        out = GitStatus()
        for line in proc.stdout.splitlines():
            if line.startswith("## "):
                branch_info = line[3:]
                out.branch = branch_info.split("...", 1)[0]
                if "ahead " in branch_info:
                    out.ahead = int(branch_info.split("ahead ", 1)[1].split(",", 1)[0].split("]", 1)[0])
                if "behind " in branch_info:
                    out.behind = int(branch_info.split("behind ", 1)[1].split(",", 1)[0].split("]", 1)[0])
                continue
            if len(line) < 4:
                continue
            x, y = line[0], line[1]
            rest = line[3:]
            renamed_from = ""
            if " -> " in rest:
                renamed_from, path = rest.split(" -> ", 1)
            else:
                path = rest
            out.entries.append(GitStatusEntry(path=path, index_status=x, worktree_status=y, renamed_from=renamed_from))
        return out

    def diff(self, path: str | None = None, staged: bool = False) -> str:
        args = ["diff", "--no-color", "--no-ext-diff"]
        if staged:
            args.append("--cached")
        if path:
            args.extend(["--", path])
        return self._run(args).stdout

    def stage(self, paths: list[str]) -> None:
        if not paths:
            raise GitError("no paths to stage")
        self._ensure_repo()
        self._run(["add", "--", *paths])

    def stage_all(self) -> None:
        self._ensure_repo()
        self._run(["add", "--all"])

    def unstage(self, paths: list[str]) -> None:
        if not paths:
            raise GitError("no paths to unstage")
        self._ensure_repo()
        self._run(["reset", "HEAD", "--", *paths])

    def unstage_all(self) -> None:
        self._ensure_repo()
        self._run(["reset", "HEAD"])

    def apply_index_patch(self, patch: str, reverse: bool = False) -> None:
        """Apply a unified-diff patch to the index only (``git apply --cached``).

        ``reverse=True`` un-applies it, used for unstaging selected hunks.
        """
        self._ensure_repo()
        if not patch.strip():
            raise GitError("empty patch")
        with tempfile.NamedTemporaryFile(
            "w", suffix=".patch", delete=False, encoding="utf-8", newline=""
        ) as handle:
            handle.write(patch)
            patch_path = handle.name
        try:
            args = ["apply", "--cached", "--whitespace=nowarn"]
            if reverse:
                args.append("-R")
            args.append(patch_path)
            self._run(args)
        finally:
            Path(patch_path).unlink(missing_ok=True)

    def commit(self, message: str, *, amend: bool = False, signoff: bool = False) -> str:
        """Commit the staged index; returns the new commit's short hash."""
        if not message.strip():
            raise GitError("commit message is required")
        self._ensure_repo()
        args = ["commit", "-m", message]
        if amend:
            args.append("--amend")
        if signoff:
            args.append("--signoff")
        self._run(args)
        proc = self._run(["rev-parse", "--short", "HEAD"])
        return proc.stdout.strip()

    def branch_overview(self) -> dict[str, Any]:
        """Current branch plus local and remote branch names."""
        self._ensure_repo()
        current = self.current_branch()
        local = [b for b in self.branches() if b and not b.startswith("(")]
        remote: list[str] = []
        proc = self._run(["branch", "-r", "--format=%(refname:short)"])
        for line in proc.stdout.splitlines():
            name = line.strip()
            if not name or name.endswith("/HEAD"):
                continue
            if name not in remote:
                remote.append(name)
        return {"current": current, "local": local, "remote": remote}

    def diff_unstaged_for(self, path: str) -> str:
        return self.diff(path, staged=False)

    def diff_staged_for(self, path: str) -> str:
        return self.diff(path, staged=True)

    def log(self, n: int = 25) -> list[dict[str, Any]]:
        fmt = "%H%x1f%an%x1f%ad%x1f%s%x1f%d"
        proc = self._run(["log", f"--pretty=format:{fmt}", f"-n{n}", "--date=short"])
        out = []
        # One commit per line; fields are separated by the ASCII unit separator
        # so commit subjects containing spaces or tabs stay intact.
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("\x1f")
            if len(parts) < 4:
                continue
            out.append({
                "hash": parts[0],
                "author": parts[1],
                "date": parts[2],
                "subject": parts[3],
                "refs": parts[4] if len(parts) > 4 else "",
            })
        return out

    def repo_root(self) -> str:
        """Absolute top-level directory of the repository (empty if none)."""
        proc = self._run(["rev-parse", "--show-toplevel"], check=False)
        return proc.stdout.strip() if proc.returncode == 0 else ""

    def file_log(self, path: str, n: int = 25) -> list[dict[str, Any]]:
        """Commits touching one path (newest first, follows renames)."""
        fmt = "%H%x1f%an%x1f%aI%x1f%s"
        proc = self._run(
            ["log", "--follow", f"--pretty=format:{fmt}", f"-n{n}", "--", str(path)],
            check=False,
        )
        if proc.returncode != 0:
            return []
        out = []
        for line in proc.stdout.splitlines():
            parts = line.split("\x1f")
            if len(parts) < 4:
                continue
            out.append(
                {
                    "hash": parts[0],
                    "author": parts[1],
                    "date": parts[2],
                    "subject": parts[3],
                }
            )
        return out

    def blame_line(self, path: str, line: int) -> dict[str, Any] | None:
        """Blame metadata (hash/author/timestamp/summary) for one line."""
        proc = self._run(
            ["blame", "--porcelain", "-L", f"{int(line)},{int(line)}", "--", str(path)],
            check=False,
        )
        if proc.returncode != 0:
            return None
        info: dict[str, Any] = {}
        for raw in proc.stdout.splitlines():
            if raw.startswith("\t"):
                break
            parts = raw.split()
            if len(parts) >= 1 and len(parts[0]) == 40 and (len(raw) == 40 or raw[40] == " "):
                info["hash"] = parts[0]
            elif raw.startswith("author "):
                info["author"] = raw[len("author ") :]
            elif raw.startswith("author-time "):
                try:
                    info["timestamp"] = int(raw[len("author-time ") :])
                except ValueError:
                    pass
            elif raw.startswith("summary "):
                info["summary"] = raw[len("summary ") :]
        return info if info.get("hash") else None

    def file_at_rev(self, path: str, rev: str) -> str:
        """Contents of ``path`` at commit ``rev`` (empty when unavailable)."""
        proc = self._run(["show", f"{rev}:{path}"], check=False)
        return proc.stdout if proc.returncode == 0 else ""

    def branches(self) -> list[str]:
        proc = self._run(["branch", "--format=%(refname:short)"])
        return [b for b in proc.stdout.splitlines() if b]

    def _ensure_repo(self) -> None:
        if not self.is_repo():
            raise GitError("not a git repository")

    def current_branch(self) -> str:
        self._ensure_repo()
        proc = self._run(["rev-parse", "--abbrev-ref", "HEAD"])
        return proc.stdout.strip()

    def create_branch(self, name: str, start_point: str | None = None) -> None:
        if not name:
            raise GitError("branch name is required")
        self._ensure_repo()
        args = ["branch", name] if not start_point else ["branch", name, start_point]
        self._run(args)

    def switch_branch(self, name: str) -> None:
        if not name:
            raise GitError("branch name is required")
        self._ensure_repo()
        self._run(["switch", name])

    def rename_branch(self, old: str, new: str) -> None:
        if not old or not new:
            raise GitError("branch names are required")
        if old == self.current_branch():
            raise GitError("cannot rename the currently checked out branch")
        self._ensure_repo()
        self._run(["branch", "-m", old, new])

    def rename_current_branch(self, new: str) -> None:
        if not new:
            raise GitError("branch name is required")
        self._ensure_repo()
        self._run(["branch", "-m", new])

    def delete_branch(self, name: str) -> None:
        if not name:
            raise GitError("branch name is required")
        if name == self.current_branch():
            raise GitError("cannot delete the currently checked out branch")
        self._ensure_repo()
        self._run(["branch", "-d", name])

    def remotes(self) -> list[str]:
        proc = self._run(["remote"])
        return [r for r in proc.stdout.split() if r]

    def remote_url(self, name: str) -> str:
        proc = self._run(["remote", "get-url", name])
        return proc.stdout.strip()

    def fetch(self, remote: str | None = None) -> None:
        self._ensure_repo()
        args = ["fetch"] if not remote else ["fetch", remote]
        self._run(args)

    def pull(self, remote: str | None = None) -> None:
        self._ensure_repo()
        args = ["pull"] if not remote else ["pull", remote]
        self._run(args)

    def push(self, remote: str | None = None) -> None:
        self._ensure_repo()
        args = ["push"] if not remote else ["push", remote]
        self._run(args)

    def stash_push(self, message: str | None = None) -> None:
        self._ensure_repo()
        args = ["stash", "push"]
        if message:
            args += ["-m", message]
        self._run(args)

    def stash_pop(self, index: int | None = None) -> None:
        self._ensure_repo()
        args = ["stash", "pop"]
        if index is not None:
            args.append(f"stash@{{{int(index)}}}")
        self._run(args)

    def stash_list(self) -> list[str]:
        self._ensure_repo()
        proc = self._run(["stash", "list"])
        return [line for line in proc.stdout.splitlines() if line.strip()]

    def discard_changes(self, path: str) -> None:
        self._ensure_repo()
        tracked = self._run(["ls-files", "--error-unmatch", "--", path], check=False)
        if tracked.returncode == 0:
            self._run(["restore", "--staged", "--worktree", "--", path])
            return
        target = Path(path)
        if not target.is_absolute():
            target = self.cwd / target
        if target.is_file():
            target.unlink(missing_ok=True)

    # -- worktrees (parallel per-task checkouts) -------------------------
    def worktrees(self) -> list[GitWorktree]:
        self._ensure_repo()
        proc = self._run(["worktree", "list", "--porcelain"])
        out: list[GitWorktree] = []
        current: GitWorktree | None = None
        for line in proc.stdout.splitlines():
            if line.startswith("worktree "):
                if current is not None:
                    out.append(current)
                current = GitWorktree(path=line[len("worktree ") :].strip())
            elif current is None:
                continue
            elif line.startswith("HEAD "):
                current.head = line[len("HEAD ") :].strip()
            elif line.startswith("branch "):
                ref = line[len("branch ") :].strip()
                current.branch = ref[len("refs/heads/") :] if ref.startswith("refs/heads/") else ref
            elif line == "bare":
                current.bare = True
            elif line == "detached":
                current.detached = True
            elif line.startswith("locked"):
                current.locked = True
        if current is not None:
            out.append(current)
        return out

    def add_worktree(self, path: str | Path, branch: str | None = None, *, create_branch: bool = True) -> str:
        """Create a linked worktree at ``path``; new branch unless told otherwise."""
        self._ensure_repo()
        target = Path(path)
        args = ["worktree", "add"]
        if branch:
            if create_branch:
                args += ["-b", branch, str(target)]
            else:
                args += [str(target), branch]
        else:
            args.append(str(target))
        self._run(args, timeout=120)
        return str(target)

    def remove_worktree(self, path: str | Path, *, force: bool = False, delete_branch: bool = False) -> None:
        """Remove a linked worktree; optionally delete its branch afterwards."""
        self._ensure_repo()
        branch = ""
        if delete_branch:
            match = next((w for w in self.worktrees() if Path(w.path) == Path(path)), None)
            branch = match.branch if match else ""
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        args.append(str(path))
        self._run(args, timeout=120)
        if branch:
            try:
                self._run(["branch", "-D", branch])
            except GitError:
                pass  # worktree is gone; an unmerged branch may remain by design

    def prune_worktrees(self) -> None:
        self._ensure_repo()
        self._run(["worktree", "prune"])
