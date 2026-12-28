"""Read-only snapshot of unsaved editor buffers for the MCP context server (G-06).

The IDE writes a small JSON file at task start; the separately spawned
``ide_context_server`` reads it and overlays unsaved buffer text on read/search
responses. The snapshot is workspace-scoped: the server ignores it when the
embedded root does not match its own workspace root.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

OVERLAY_FILENAME = "unsaved_overlay.json"
OVERLAY_VERSION = 1
MAX_OVERLAY_FILE_CHARS = 512_000


def overlay_path(data_dir: Path) -> Path:
    return Path(data_dir) / OVERLAY_FILENAME


def write_unsaved_overlay(
    data_dir: Path,
    root: Path,
    files: dict[str, str] | None,
    *,
    state: dict | None = None,
) -> Path:
    """Atomically write the workspace's unsaved-buffer snapshot.

    Entries outside ``root`` (or non-string entries) are dropped. An empty
    mapping is still written so a previously stale snapshot is cleared.
    ``state`` carries optional read-only IDE state (open editors, diagnostics,
    last test result) for the ``ide_*`` tools.
    """
    resolved_root = Path(root).resolve()
    clean: dict[str, str] = {}
    for rel, text in (files or {}).items():
        if not isinstance(rel, str) or not isinstance(text, str):
            continue
        try:
            target = (resolved_root / rel).resolve()
            rel_norm = target.relative_to(resolved_root).as_posix()
        except (OSError, ValueError):
            continue
        clean[rel_norm] = text[:MAX_OVERLAY_FILE_CHARS]
    target_path = overlay_path(data_dir)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict = {
        "version": OVERLAY_VERSION,
        "root": str(resolved_root),
        "files": clean,
    }
    if isinstance(state, dict):
        for key in ("open_editors", "diagnostics", "test_results"):
            if key in state and state[key] is not None:
                payload[key] = state[key]
    tmp = target_path.with_name(target_path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, target_path)
    return target_path
