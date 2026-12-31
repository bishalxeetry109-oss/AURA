"""Baseline and reconciliation for agent-produced project file changes."""
from __future__ import annotations

import hashlib
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from aura.storage.checkpoints import CheckpointManager
from aura.storage.db import AgentChangeRecord, Storage

IGNORED_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".idea", ".vscode",
}


@dataclass(frozen=True)
class _Snapshot:
    sha256: str = ""
    text: str | None = None
    existed: bool = True
    mtime_ns: int = 0
    size: int = 0


class AgentChangeTracker:
    """Capture project baselines and reconcile actual filesystem changes."""

    MAX_TEXT_BYTES = 2_000_000

    def __init__(
        self,
        storage: Storage | None,
        checkpoint_manager: CheckpointManager | None = None,
    ) -> None:
        self.storage = storage
        self.checkpoint_manager = checkpoint_manager or CheckpointManager()
        self._baselines: dict[str, dict[str, _Snapshot]] = {}
        self._checkpoints: dict[str, str] = {}

    def start_task(
        self,
        project_root: Path | str,
        *,
        task_id: str | None = None,
        kilo_session_id: str = "",
        project_id: str = "",
    ) -> str:
        root = Path(project_root).resolve()
        tid = task_id or uuid.uuid4().hex[:12]
        # Stat-only baseline: no file contents are read here. Only files whose
        # mtime/size changed are hashed and diffed at finalize.
        self._baselines[tid] = self._snapshot_metadata(root)

        files = [root / rel for rel in self._baselines[tid]]
        try:
            checkpoint_id = self.checkpoint_manager.create(
                f"Agent task {tid}",
                root,
                files,
            )
        except Exception:
            checkpoint_id = ""
        self._checkpoints[tid] = checkpoint_id
        return tid

    def finalize_task(
        self,
        task_id: str,
        project_root: Path | str,
        *,
        kilo_session_id: str = "",
        project_id: str = "",
    ) -> list[AgentChangeRecord]:
        root = Path(project_root).resolve()
        baseline = self._baselines.get(task_id)
        if baseline is None:
            baseline = self._snapshot_metadata(root)

        final = self._snapshot_metadata(root)
        paths = sorted(set(baseline) | set(final))
        records: list[AgentChangeRecord] = []
        checkpoint_id = self._checkpoints.get(task_id, "")
        now = time.time()

        for rel in paths:
            before = baseline.get(rel)
            after = final.get(rel)
            if before is not None and after is not None:
                if before.mtime_ns == after.mtime_ns and before.size == after.size:
                    continue
                before_path = root / rel
                if checkpoint_id:
                    stored = self.checkpoint_manager.stored_path(checkpoint_id, rel)
                    if stored.is_file():
                        before_path = stored
                original_text = self._read_text(before_path)
                new_text = self._read_text(root / rel)
                original_hash = self._hash_file(before_path)
                new_hash = self._hash_file(root / rel)
                if original_hash == new_hash:
                    continue
                change_type = "modified"
            elif before is not None:
                change_type = "deleted"
                before_path = root / rel
                if checkpoint_id:
                    stored = self.checkpoint_manager.stored_path(checkpoint_id, rel)
                    if stored.is_file():
                        before_path = stored
                original_text = self._read_text(before_path)
                new_text = None
                original_hash = self._hash_file(before_path)
                new_hash = ""
            else:
                change_type = "created"
                original_text = None
                new_text = self._read_text(root / rel) if after is not None else None
                original_hash = ""
                new_hash = self._hash_file(root / rel) if after is not None else ""

            record = AgentChangeRecord(
                task_id=task_id,
                kilo_session_id=kilo_session_id,
                project_id=project_id,
                file_path=rel,
                change_type=change_type,
                original_content=original_text,
                new_content=new_text,
                original_hash=original_hash,
                new_hash=new_hash,
                status="pending",
                checkpoint_id=checkpoint_id,
                timestamp=now,
                conflict=False,
            )
            records.append(record)
            if self.storage is not None:
                self.storage.save_agent_change(record)

        return records

    def list_changes(
        self,
        task_id: str | None = None,
        project_id: str | None = None,
    ) -> list[AgentChangeRecord]:
        if self.storage is None:
            return []
        return self.storage.list_agent_changes(task_id=task_id, project_id=project_id)

    def accept(self, record: AgentChangeRecord) -> bool:
        if self.storage is None:
            return False
        record.status = "accepted"
        record.conflict = False
        self.storage.save_agent_change(record)
        return True

    def reject(self, record: AgentChangeRecord, project_root: Path | str) -> tuple[bool, str]:
        root = Path(project_root).resolve()
        target = (root / record.file_path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return False, "The change is outside the project root."

        current_hash = self._hash_file(target) if target.is_file() else ""
        if record.change_type == "created":
            expected_hash = record.new_hash
        elif record.change_type == "deleted":
            expected_hash = ""
        else:
            expected_hash = record.new_hash

        if current_hash != expected_hash:
            record.status = "conflicted"
            record.conflict = True
            if self.storage is not None:
                self.storage.save_agent_change(record)
            return False, "The file changed after the agent task. Nothing was overwritten."

        try:
            if record.change_type == "created":
                if target.exists():
                    target.unlink()
            elif record.change_type == "deleted":
                if record.original_content is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(record.original_content, encoding="utf-8")
            else:
                if record.original_content is None:
                    return False, "No original content is available."
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(record.original_content, encoding="utf-8")
        except OSError as exc:
            return False, str(exc)

        record.status = "rejected"
        record.conflict = False
        if self.storage is not None:
            self.storage.save_agent_change(record)
        return True, ""

    def apply_hunks(
        self,
        record: AgentChangeRecord,
        new_content: str,
        project_root: Path | str,
    ) -> tuple[bool, str]:
        """Persist a reconstructed file content as an accepted change.

        ``new_content`` is the file text after applying the user's accepted
        hunks. Writes it to disk and marks the record accepted.
        """
        root = Path(project_root).resolve()
        target = (root / record.file_path).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            return False, "The change is outside the project root."
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new_content, encoding="utf-8")
        except OSError as exc:
            return False, str(exc)
        record.new_content = new_content
        record.new_hash = self._hash_file(target)
        record.status = "accepted"
        record.conflict = False
        if self.storage is not None:
            self.storage.save_agent_change(record)
        return True, ""

    def accept_task(self, task_id: str) -> int:
        count = 0
        for record in self.list_changes(task_id=task_id):
            if record.status in {"pending", "conflicted"}:
                if self.accept(record):
                    count += 1
        return count

    def reject_task(self, task_id: str, project_root: Path | str) -> tuple[int, list[str]]:
        rejected = 0
        conflicts: list[str] = []
        for record in self.list_changes(task_id=task_id):
            if record.status not in {"pending", "conflicted"}:
                continue
            ok, error = self.reject(record, project_root)
            if ok:
                rejected += 1
            elif error:
                conflicts.append(f"{record.file_path}: {error}")
        return rejected, conflicts

    def _snapshot_metadata(self, root: Path) -> dict[str, _Snapshot]:
        """Walk the project recording only stat metadata (no file reads)."""
        result: dict[str, _Snapshot] = {}
        if not root.is_dir():
            return result
        root = root.resolve()
        stack: list[tuple[str, str]] = [(str(root), "")]
        while stack:
            dir_path, prefix = stack.pop()
            try:
                with os.scandir(dir_path) as entries:
                    items = sorted(entries, key=lambda entry: entry.name)
            except OSError:
                continue
            subdirs: list[tuple[str, str]] = []
            for entry in items:
                if entry.is_dir():
                    if entry.name in IGNORED_DIRS:
                        continue
                    subdirs.append((entry.path, f"{prefix}{entry.name}/"))
                    continue
                if not entry.is_file():
                    continue
                try:
                    stat = entry.stat()
                except OSError:
                    continue
                rel = f"{prefix}{entry.name}".replace("\\", "/")
                result[rel] = _Snapshot(
                    existed=True,
                    mtime_ns=int(stat.st_mtime_ns),
                    size=int(stat.st_size),
                )
            stack.extend(reversed(subdirs))
        return result

    def _read_text(self, path: Path) -> str | None:
        try:
            if path.stat().st_size > self.MAX_TEXT_BYTES:
                return None
            return path.read_bytes().decode("utf-8", errors="replace")
        except OSError:
            return None

    @staticmethod
    def _hash_file(path: Path) -> str:
        if not path.is_file():
            return ""
        hasher = hashlib.sha256()
        try:
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    hasher.update(chunk)
        except OSError:
            return ""
        return hasher.hexdigest()
