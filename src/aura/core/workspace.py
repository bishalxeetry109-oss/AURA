"""Workspace management with multi-root support and path sandbox helpers."""
from __future__ import annotations

from pathlib import Path


class WorkspaceManager:
    """Holds one or more open workspace roots.

    The first root is treated as the *primary* root (backward compatible with
    code that reads ``workspace.root``). All roots are scanned for symbols,
    project memory, ripgrep search, and path sandboxing.
    """

    def __init__(self) -> None:
        self.roots: list[Path] = []
        self.root: Path | None = None  # backward-compatible primary root

    @property
    def primary(self) -> Path | None:
        return self.root

    # -- open / close ---------------------------------------------------

    def open(self, path: str | Path, *, primary: bool = True) -> Path:
        """Add ``path`` as an open workspace root.

        If ``primary`` is True and there is no primary root yet, this becomes
        the primary. Returns the resolved path.
        """
        root = Path(path).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise ValueError(f"Workspace does not exist: {root}")
        if root not in self.roots:
            self.roots.append(root)
        if primary and self.root is None:
            self.root = root
        return root

    def close(self, path: str | Path | None = None) -> None:
        """Close a specific root, or all roots if ``path`` is None."""
        if path is None:
            self.roots = []
            self.root = None
            return
        root = Path(path).expanduser().resolve()
        if root in self.roots:
            self.roots.remove(root)
        if self.root == root:
            self.root = self.roots[0] if self.roots else None

    def close_all(self) -> None:
        self.close(None)

    # -- path sandbox ----------------------------------------------------

    def resolve(self, path: str | Path) -> Path:
        """Resolve ``path`` against any open root; require it to be within one."""
        candidate = Path(path)
        if not candidate.is_absolute():
            base = self.root if self.root else (self.roots[0] if self.roots else None)
            if base is None:
                raise RuntimeError("No workspace open")
            candidate = base / candidate
        resolved = candidate.resolve()
        for root in self.roots:
            root_resolved = root.resolve()
            try:
                resolved.relative_to(root_resolved)
                return resolved
            except ValueError:
                continue
        raise PermissionError(f"Path outside all workspace roots: {resolved}")

    def is_within_workspace(self, path: str | Path) -> bool:
        try:
            self.resolve(path)
            return True
        except Exception:
            return False

    def root_for_path(self, path: str | Path) -> Path | None:
        """Return the workspace root that contains ``path``, or None."""
        try:
            resolved = Path(path).resolve()
        except Exception:
            return None
        for root in self.roots:
            root_resolved = root.resolve()
            try:
                resolved.relative_to(root_resolved)
                return root
            except ValueError:
                continue
        return None
