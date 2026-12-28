"""ChatPanel @-mention mixin: workspace file and agent candidates."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from aura.ui.widgets.chat_composer import (
    _MENTION_AGENT_DIRS,
    _MENTION_CACHE_SECONDS,
    _MENTION_MAX_AGENTS,
    _MENTION_MAX_FILES,
    _MENTION_SKIP_DIRS,
    _agent_file_description,
)


class ChatPanelMentionMixin:
    def _mention_file_candidates(self) -> list[str]:
        """Workspace-relative file paths for the @-mention popup (cached).

        The directory walk runs on a background thread; callers always get
        the last completed scan (or an empty list on first use) so the GUI
        thread never blocks on large workspaces.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_files_root != root:
            self._mention_files_root = root
            self._mention_files_cache = None
            self._mention_files_ts = 0.0
        now = time.monotonic()
        if self._mention_files_cache is not None and now - self._mention_files_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_files_cache
        if not self._mention_scan_pending:
            self._mention_scan_pending = True
            threading.Thread(
                target=self._scan_mention_files,
                args=(root,),
                daemon=True,
                name="mention-file-scan",
            ).start()
        return self._mention_files_cache or []

    def _scan_mention_files(self, root: Path) -> None:
        try:
            files: list[str] = []
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if d not in _MENTION_SKIP_DIRS]
                for name in filenames:
                    rel = (Path(dirpath) / name).relative_to(root).as_posix()
                    files.append(rel)
                    if len(files) >= _MENTION_MAX_FILES:
                        break
                if len(files) >= _MENTION_MAX_FILES:
                    break
            files.sort()
            # Atomic attribute swaps; the GUI thread only reads these.
            self._mention_files_cache = files
            self._mention_files_ts = time.monotonic()
        finally:
            self._mention_scan_pending = False

    def _mention_agent_candidates(self) -> list[tuple[str, str]]:
        """Kilo subagent (name, description) pairs for the @-mention popup.

        Scans ``.kilo``/``.kilocode`` agent dirs under the workspace root plus
        the global Kilo config dir. Agent dirs are tiny, so this scans
        synchronously with the same short TTL cache as file mentions.
        """
        root = self.state.workspace.root
        if root is None:
            return []
        root = Path(root)
        if self._mention_agents_root != root:
            self._mention_agents_root = root
            self._mention_agents_cache = None
            self._mention_agents_ts = 0.0
        now = time.monotonic()
        if self._mention_agents_cache is not None and now - self._mention_agents_ts < (
            _MENTION_CACHE_SECONDS
        ):
            return self._mention_agents_cache
        agents = self._scan_mention_agents(root)
        self._mention_agents_cache = agents
        self._mention_agents_ts = now
        return agents

    def _scan_mention_agents(self, root: Path) -> list[tuple[str, str]]:
        agents: list[tuple[str, str]] = []
        seen: set[str] = set()
        dirs = [root / rel for rel in _MENTION_AGENT_DIRS]
        dirs.append(Path.home() / ".config" / "kilo" / "agents")
        for agent_dir in dirs:
            if not agent_dir.is_dir():
                continue
            try:
                paths = sorted(agent_dir.rglob("*.md"))
            except OSError:
                continue
            for md in paths:
                try:
                    name = md.relative_to(agent_dir).with_suffix("").as_posix()
                except (OSError, ValueError):
                    name = md.stem
                if not name or name in seen:
                    continue
                seen.add(name)
                agents.append((name, _agent_file_description(md)))
                if len(agents) >= _MENTION_MAX_AGENTS:
                    return agents
        return agents

    def _attach_mentioned_file(self, rel_path: str) -> None:
        """Attach the content of an @-mentioned workspace file to the prompt."""
        root = self.state.workspace.root
        if root is None:
            self._set_status("Open a workspace first")
            return
        path = Path(root) / rel_path
        try:
            raw = path.read_bytes()
        except OSError as exc:
            self._set_status(f"Cannot read {rel_path}: {exc}")
            return
        if b"\0" in raw[:8192]:
            self._set_status(f"Skipped binary file: {rel_path}")
            return
        text = raw.decode("utf-8", errors="replace")
        if not text.strip():
            self._set_status(f"Skipped empty file: {rel_path}")
            return
        self.attach_context(f"File: {rel_path}", text[:24000])

    # -- theme ---------------------------------------------------------
