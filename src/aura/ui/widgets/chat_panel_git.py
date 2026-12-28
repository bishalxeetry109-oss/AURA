"""ChatPanel git-strip mixin: asynchronous branch/dirty status for the project pills."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QThreadPool, Slot
from aura.ui.widgets.chat_workers import _GitStripStatusWorker


class ChatPanelGitMixin:
    def _refresh_git_strip(self) -> None:
        """Queue an asynchronous Git strip refresh for the active workspace."""
        if not hasattr(self, "git_pill") or self._git_strip_closed:
            return
        root = self.state.workspace.root
        self._git_strip_generation += 1
        generation = self._git_strip_generation
        if root is None:
            self._git_strip_root = ""
            self._git_strip_pending = False
            self.project_pill.setText("Local project  —")
            self.project_pill.setToolTip("Open a workspace to see its folder.")
            self.git_pill.setText("Git  —")
            self.git_pill.setToolTip("Open a Git repository to see its branch.")
            return
        root_str = str(Path(root))
        self._git_strip_root = root_str
        name = Path(root_str).name or root_str
        self.project_pill.setText(f"Local project  {name}")
        self.project_pill.setToolTip(root_str)
        if self._git_strip_worker is not None:
            self._git_strip_pending = True
            self._git_strip_pending_generation = generation
            self._git_strip_pending_root = root_str
            return
        self.git_pill.setText("Git  …")
        self.git_pill.setToolTip("Reading Git status…")
        self._start_git_strip_worker(root_str, generation)

    def _start_git_strip_worker(self, root: str, generation: int) -> None:
        if self._git_strip_closed:
            return
        worker = _GitStripStatusWorker(root, generation)
        worker.signals.done.connect(self._on_git_strip_done)
        worker.signals.failed.connect(self._on_git_strip_failed)
        self._git_strip_worker = worker
        self._git_strip_inflight_root = root
        self._git_strip_inflight_generation = generation
        QThreadPool.globalInstance().start(worker)

    def _finish_git_strip_worker(self, root: str, generation: int) -> None:
        if (
            self._git_strip_inflight_root == root
            and self._git_strip_inflight_generation == generation
        ):
            self._git_strip_worker = None
            self._git_strip_inflight_root = ""
            self._git_strip_inflight_generation = 0

    def _git_strip_result_is_current(self, root: str, generation: int) -> bool:
        if self._git_strip_closed:
            return False
        if generation != self._git_strip_generation or root != self._git_strip_root:
            return False
        return str(self.state.workspace.root or "") == root

    def _start_pending_git_strip(self) -> None:
        if self._git_strip_closed or not self._git_strip_pending:
            return
        root = self._git_strip_pending_root
        generation = self._git_strip_pending_generation
        self._git_strip_pending = False
        if (
            root
            and root == self._git_strip_root
            and generation == self._git_strip_generation
        ):
            self._start_git_strip_worker(root, generation)

    @Slot(object)
    def _on_git_strip_done(self, payload: object) -> None:
        data = payload if isinstance(payload, dict) else {}
        root = str(data.get("root", ""))
        try:
            generation = int(data.get("generation", 0))
        except (TypeError, ValueError):
            generation = 0
        self._finish_git_strip_worker(root, generation)
        if self._git_strip_closed:
            return
        if not self._git_strip_result_is_current(root, generation):
            current_root = str(self.state.workspace.root or "")
            if current_root and current_root != self._git_strip_root:
                self._refresh_git_strip()
            else:
                self._start_pending_git_strip()
            return
        if not data.get("is_repo"):
            self.git_pill.setText("Git  no repo")
            self.git_pill.setToolTip(f"{root}\nNot a Git repository")
        else:
            branch = str(data.get("branch") or "HEAD")
            if branch.lower().startswith("no commits yet"):
                branch = branch.rsplit(" on ", 1)[-1] or "HEAD"
            dirty = int(data.get("dirty", 0) or 0)
            text = f"Git  {branch}"
            if dirty:
                text += f" · {dirty}"
            self.git_pill.setText(text)
            self.git_pill.setToolTip(
                f"Branch: {branch}\nDirty files: {dirty}\nClick to open the Git panel"
            )
        self._start_pending_git_strip()

    @Slot(object, str)
    def _on_git_strip_failed(self, payload: object, message: str) -> None:
        data = payload if isinstance(payload, dict) else {}
        root = str(data.get("root", ""))
        try:
            generation = int(data.get("generation", 0))
        except (TypeError, ValueError):
            generation = 0
        self._finish_git_strip_worker(root, generation)
        if self._git_strip_closed:
            return
        if not self._git_strip_result_is_current(root, generation):
            current_root = str(self.state.workspace.root or "")
            if current_root and current_root != self._git_strip_root:
                self._refresh_git_strip()
            else:
                self._start_pending_git_strip()
            return
        self.git_pill.setText("Git  unavailable")
        self.git_pill.setToolTip(f"Could not read Git status for {root}: {message}")
        self._start_pending_git_strip()

    def _shutdown_git_refresh(self) -> None:
        self._git_strip_closed = True
        self._git_strip_generation += 1
        self._git_strip_pending = False
        self._git_strip_worker = None
        self._git_strip_inflight_root = ""
        self._git_strip_inflight_generation = 0
