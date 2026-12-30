"""Checkpoint and rollback system for file safety.

Provides the ability to create snapshots of files before agent modifications
and restore them later. Checkpoints are independent of git and work even
when git is not available.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from platformdirs import user_data_path


@dataclass
class CheckpointFile:
    """Information about a file in a checkpoint."""

    path: str  # Relative path from project root
    sha256: str
    existed: bool
    mode: int  # File permissions


@dataclass
class Checkpoint:
    """A checkpoint containing file snapshots."""

    id: str
    label: str
    created_at: float
    project_root: str
    files: list[CheckpointFile] = field(default_factory=list)


class CheckpointManager:
    """Manages checkpoints for a project.

    Checkpoints are stored in `<data_dir>/checkpoints/<checkpoint_id>/`
    with a manifest.json file containing metadata.
    """

    def __init__(self, data_dir: Path | None = None) -> None:
        if data_dir is None:
            data_dir = user_data_path("aura-ide", ensure_exists=True)
        self._checkpoints_dir = data_dir / "checkpoints"
        self._checkpoints_dir.mkdir(parents=True, exist_ok=True)

    def _checkpoint_dir(self, checkpoint_id: str) -> Path:
        """Get the directory for a specific checkpoint."""
        return self._checkpoints_dir / checkpoint_id

    def _manifest_path(self, checkpoint_id: str) -> Path:
        """Get the manifest file path for a checkpoint."""
        return self._checkpoint_dir(checkpoint_id) / "manifest.json"

    def _file_path(self, checkpoint_id: str, rel_path: str) -> Path:
        """Get the stored file path for a checkpointed file."""
        # Replace / with __ to avoid subdirectory issues
        safe_name = rel_path.replace("/", "__").replace("\\", "__")
        return self._checkpoint_dir(checkpoint_id) / safe_name

    def stored_path(self, checkpoint_id: str, rel_path: str) -> Path:
        """Return the on-disk copy of one checkpointed file."""
        return self._file_path(checkpoint_id, rel_path)

    def _sha256(self, path: Path) -> str:
        """Calculate SHA256 hash of a file."""
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                hasher.update(chunk)
        return hasher.hexdigest()

    def create(
        self,
        label: str,
        project_root: Path,
        files: list[Path],
    ) -> str:
        """Create a checkpoint with snapshots of the given files.

        Args:
            label: Human-readable label for the checkpoint
            project_root: Root directory of the project
            files: List of file paths to snapshot (relative or absolute)

        Returns:
            Checkpoint ID
        """
        checkpoint_id = f"{int(time.time() * 1000)}_{hash(label) & 0xFFFFFFFF:08x}"
        checkpoint_dir = self._checkpoint_dir(checkpoint_id)
        checkpoint_dir.mkdir(parents=True, exist_ok=True)

        root = Path(project_root).resolve()
        resolved_files = [Path(item) for item in files]

        def snapshot_one(file_path: Path) -> dict[str, Any] | None:
            # Resolve relative to project root
            if not file_path.is_absolute():
                file_path = root / file_path
            file_path = file_path.resolve()
            try:
                rel_path = str(file_path.relative_to(root))
            except ValueError:
                return None

            existed = file_path.exists()
            sha256 = ""
            mode = 0o644
            if existed and file_path.is_file():
                # Copy and hash in a single read pass.
                stored_path = self._file_path(checkpoint_id, rel_path)
                hasher = hashlib.sha256()
                try:
                    with file_path.open("rb") as src, stored_path.open("wb") as dst:
                        for chunk in iter(lambda: src.read(1024 * 1024), b""):
                            hasher.update(chunk)
                            dst.write(chunk)
                    shutil.copystat(file_path, stored_path)
                    sha256 = hasher.hexdigest()
                    mode = file_path.stat().st_mode
                except OSError:
                    return None
            return {
                "path": rel_path,
                "sha256": sha256,
                "existed": existed,
                "mode": mode,
            }

        if len(resolved_files) > 1:
            workers = min(8, len(resolved_files))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                rows = list(pool.map(snapshot_one, resolved_files))
        else:
            rows = [snapshot_one(item) for item in resolved_files]
        manifest: list[dict[str, Any]] = [row for row in rows if row is not None]

        # Write manifest
        checkpoint_data = {
            "id": checkpoint_id,
            "label": label,
            "created_at": time.time(),
            "project_root": str(root),
            "files": manifest,
        }

        manifest_path = self._manifest_path(checkpoint_id)
        manifest_path.write_text(json.dumps(checkpoint_data, indent=2), encoding="utf-8")
        summary_path = checkpoint_dir / "summary.json"
        summary_path.write_text(
            json.dumps(
                {
                    "id": checkpoint_data["id"],
                    "label": checkpoint_data["label"],
                    "created_at": checkpoint_data["created_at"],
                    "project_root": checkpoint_data["project_root"],
                    "files_count": len(manifest),
                }
            ),
            encoding="utf-8",
        )

        return checkpoint_id

    def get(self, checkpoint_id: str) -> Checkpoint | None:
        """Get checkpoint metadata by ID."""
        manifest_path = self._manifest_path(checkpoint_id)
        if not manifest_path.exists():
            return None

        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            files = [
                CheckpointFile(
                    path=f["path"],
                    sha256=f["sha256"],
                    existed=f["existed"],
                    mode=f["mode"],
                )
                for f in data["files"]
            ]
            return Checkpoint(
                id=data["id"],
                label=data["label"],
                created_at=data["created_at"],
                project_root=data["project_root"],
                files=files,
            )
        except Exception:
            return None

    def list(self, project_root: Path) -> list[Checkpoint]:
        """List all checkpoints for a project, newest first."""
        root_str = str(Path(project_root).resolve())
        checkpoints: list[Checkpoint] = []

        for checkpoint_dir in self._checkpoints_dir.iterdir():
            if not checkpoint_dir.is_dir():
                continue

            manifest_path = checkpoint_dir / "manifest.json"
            if not manifest_path.exists():
                continue

            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                if data.get("project_root") == root_str:
                    files = [
                        CheckpointFile(
                            path=f["path"],
                            sha256=f["sha256"],
                            existed=f["existed"],
                            mode=f["mode"],
                        )
                        for f in data["files"]
                    ]
                    checkpoints.append(
                        Checkpoint(
                            id=data["id"],
                            label=data["label"],
                            created_at=data["created_at"],
                            project_root=data["project_root"],
                            files=files,
                        )
                    )
            except Exception:
                continue

        checkpoints.sort(key=lambda c: c.created_at, reverse=True)
        return checkpoints

    def list_summaries(
        self, project_root: Path, *, limit: int = 25
    ) -> list[tuple[str, str, float, int]]:
        """Newest checkpoints for a project as (id, label, created_at, file_count).

        Checkpoint ids start with the creation time in milliseconds, so the
        directories sort newest-first and only the first ``limit`` manifests
        for the project have to be parsed.
        """
        root_str = str(Path(project_root).resolve())
        candidates = sorted(
            (d for d in self._checkpoints_dir.iterdir() if d.is_dir()),
            key=lambda d: d.name,
            reverse=True,
        )
        rows: list[tuple[str, str, float, int]] = []
        for checkpoint_dir in candidates:
            manifest_path = checkpoint_dir / "manifest.json"
            summary_path = checkpoint_dir / "summary.json"
            data: dict[str, Any] | None = None
            if summary_path.exists():
                try:
                    data = json.loads(summary_path.read_text(encoding="utf-8"))
                except Exception:
                    data = None
            if not isinstance(data, dict):
                if not manifest_path.exists():
                    continue
                try:
                    data = json.loads(manifest_path.read_text(encoding="utf-8"))
                except Exception:
                    continue
                try:
                    summary_path.write_text(
                        json.dumps(
                            {
                                "id": data.get("id", ""),
                                "label": data.get("label", ""),
                                "created_at": data.get("created_at", 0.0),
                                "project_root": data.get("project_root", ""),
                                "files_count": len(data.get("files") or []),
                            }
                        ),
                        encoding="utf-8",
                    )
                except OSError:
                    pass
            if data.get("project_root") != root_str:
                continue
            files_count = data.get("files_count")
            if files_count is None:
                files_count = len(data.get("files") or [])
            rows.append(
                (
                    str(data.get("id", "")),
                    str(data.get("label", "")),
                    float(data.get("created_at", 0.0)),
                    int(files_count),
                )
            )
            if len(rows) >= limit:
                break
        rows.sort(key=lambda row: row[2], reverse=True)
        return rows

    def restore_file(self, checkpoint_id: str, file_path: Path) -> bool:
        """Restore a single file from a checkpoint.

        Args:
            checkpoint_id: Checkpoint ID
            file_path: Path to restore (relative or absolute to project root)

        Returns:
            True if restored successfully, False otherwise
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return False

        root = Path(checkpoint.project_root).resolve()
        file_path = Path(file_path)
        if not file_path.is_absolute():
            file_path = root / file_path
        file_path = file_path.resolve()

        try:
            rel_path = str(file_path.relative_to(root))
        except ValueError:
            return False

        # Find the file in the checkpoint
        checkpoint_file = None
        for cf in checkpoint.files:
            if cf.path == rel_path:
                checkpoint_file = cf
                break

        if checkpoint_file is None:
            return False

        # If the file didn't exist before, delete it
        if not checkpoint_file.existed:
            if file_path.exists():
                file_path.unlink()
            return True

        # Restore from checkpoint
        stored_path = self._file_path(checkpoint_id, rel_path)
        if not stored_path.exists():
            return False

        # Ensure parent directory exists
        file_path.parent.mkdir(parents=True, exist_ok=True)

        # Copy file back
        shutil.copy2(stored_path, file_path)
        # Restore permissions
        file_path.chmod(checkpoint_file.mode)

        return True

    def restore_all(self, checkpoint_id: str) -> bool:
        """Restore all files from a checkpoint.

        Args:
            checkpoint_id: Checkpoint ID

        Returns:
            True if all files restored successfully, False otherwise
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return False

        root = Path(checkpoint.project_root).resolve()
        success = True

        for cf in checkpoint.files:
            file_path = (root / cf.path).resolve()
            try:
                file_path.relative_to(root)
            except ValueError:
                success = False
                continue
            try:
                if not cf.existed:
                    if file_path.exists():
                        file_path.unlink()
                else:
                    stored_path = self._file_path(checkpoint_id, cf.path)
                    if stored_path.exists():
                        file_path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(stored_path, file_path)
                        file_path.chmod(cf.mode)
                    else:
                        success = False
            except Exception:
                success = False

        return success

    def diff_against(self, checkpoint_id: str, file_path: Path) -> tuple[str, str] | None:
        """Get the old and new content of a file for diffing.

        Args:
            checkpoint_id: Checkpoint ID
            file_path: Path to diff (relative or absolute to project root)

        Returns:
            Tuple of (old_content, new_content) or None if not found
        """
        checkpoint = self.get(checkpoint_id)
        if checkpoint is None:
            return None

        root = Path(checkpoint.project_root).resolve()
        file_path = Path(file_path)
        if not file_path.is_absolute():
            file_path = root / file_path
        file_path = file_path.resolve()

        try:
            rel_path = str(file_path.relative_to(root))
        except ValueError:
            return None

        # Find the file in the checkpoint
        checkpoint_file = None
        for cf in checkpoint.files:
            if cf.path == rel_path:
                checkpoint_file = cf
                break

        if checkpoint_file is None:
            return None

        # Get old content from checkpoint
        old_content = ""
        if checkpoint_file.existed:
            stored_path = self._file_path(checkpoint_id, rel_path)
            if stored_path.exists():
                old_content = stored_path.read_text(encoding="utf-8", errors="replace")

        # Get new content from current file
        new_content = ""
        if file_path.exists():
            new_content = file_path.read_text(encoding="utf-8", errors="replace")

        return old_content, new_content

    def delete(self, checkpoint_id: str) -> bool:
        """Delete a checkpoint and all its files.

        Args:
            checkpoint_id: Checkpoint ID

        Returns:
            True if deleted successfully, False otherwise
        """
        checkpoint_dir = self._checkpoint_dir(checkpoint_id)
        if not checkpoint_dir.exists():
            return False

        try:
            shutil.rmtree(checkpoint_dir)
            return True
        except Exception:
            return False

    def cleanup_old(self, project_root: Path, max_count: int = 10) -> int:
        """Delete old checkpoints beyond max_count.

        Args:
            project_root: Project root path
            max_count: Maximum number of checkpoints to keep

        Returns:
            Number of checkpoints deleted
        """
        checkpoints = self.list(project_root)
        if len(checkpoints) <= max_count:
            return 0

        to_delete = checkpoints[max_count:]
        deleted = 0
        for checkpoint in to_delete:
            if self.delete(checkpoint.id):
                deleted += 1

        return deleted
