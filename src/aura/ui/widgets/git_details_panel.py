"""Bottom-panel Git details: read-only repository summary (Stage UI-07).

Uses the existing ``GitAdapter``; never mutates the repository.
"""
from __future__ import annotations

import html
from pathlib import Path

from aura.integrations.git import GitAdapter
from aura.ui.qt import (
    QHBoxLayout,
    QLabel,
    QObject,
    QPushButton,
    QRunnable,
    QTextEdit,
    QThreadPool,
    QVBoxLayout,
    QWidget,
    Signal,
)
from aura.ui.theme.tokens import active_tokens


class _GitDetailsSignals(QObject):
    done = Signal(str, object)


class _GitDetailsWorker(QRunnable):
    """Collects git status/log off the GUI thread for the details panel."""

    def __init__(self, root: str) -> None:
        super().__init__()
        self.root = root
        self.signals = _GitDetailsSignals()

    def run(self) -> None:  # noqa: D102 (QRunnable API)
        data: dict[str, object] = {"is_repo": True, "error": ""}
        try:
            adapter = GitAdapter(self.root)
            if not adapter.is_repo():
                data["is_repo"] = False
            else:
                status = adapter.status()
                data["branch"] = status.branch
                data["ahead"] = status.ahead
                data["behind"] = status.behind
                data["entries"] = [
                    (entry.path, entry.index_status, entry.worktree_status, bool(entry.is_conflict))
                    for entry in status.entries
                ]
                try:
                    data["log"] = adapter.log(5)
                except Exception as exc:
                    if "does not have any commits yet" in str(exc):
                        data["log"] = []
                    else:
                        raise
        except Exception as exc:
            data["error"] = str(exc)
        self.signals.done.emit(self.root, data)


class GitDetailsPanel(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("gitDetailsPanel")
        self._root: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        bar = QWidget(self)
        bar.setObjectName("panelToolbar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(8)
        self.summary_label = QLabel("Git details", bar)
        self.summary_label.setObjectName("kali-text-muted")
        row.addWidget(self.summary_label, 1)
        self.refresh_button = QPushButton("Refresh", bar)
        self.refresh_button.setObjectName("compactButton")
        self.refresh_button.setProperty("secondary", True)
        self.refresh_button.clicked.connect(self.refresh_async)
        row.addWidget(self.refresh_button)
        layout.addWidget(bar)

        self.body = QTextEdit(self)
        self.body.setObjectName("gitDetailsBody")
        self.body.setReadOnly(True)
        self.body.setPlaceholderText("Open a workspace to see repository details.")
        layout.addWidget(self.body, 1)

    def set_root(self, path: str) -> None:
        self._root = str(path or "")
        if self.isVisible():
            self.refresh_async()

    def refresh_async(self) -> None:
        """Refresh without blocking the UI thread on git subprocesses."""
        root = self._root
        if not root:
            self.body.setPlainText("Open a workspace to see repository details.")
            self.summary_label.setText("Git details")
            return
        worker = _GitDetailsWorker(root)
        worker.signals.done.connect(self._apply_details)
        QThreadPool.globalInstance().start(worker)

    def _apply_details(self, root: str, data: object) -> None:
        if root != self._root:
            return
        payload = data if isinstance(data, dict) else {}
        if payload.get("error"):
            self.body.setPlainText(f"Git details unavailable: {payload['error']}")
            return
        if not payload.get("is_repo", True):
            self.body.setPlainText("This workspace is not a Git repository.")
            self.summary_label.setText("Git details")
            return
        entries = [
            (str(path), str(index), str(worktree), bool(conflict))
            for path, index, worktree, conflict in payload.get("entries", []) or []
        ]
        log = payload.get("log", []) or []
        self._render_details(
            root,
            str(payload.get("branch") or "(detached)"),
            int(payload.get("ahead") or 0),
            int(payload.get("behind") or 0),
            entries,
            log,
        )

    def refresh(self) -> None:
        """Synchronous refresh, kept for direct callers and tests."""
        root = self._root
        if not root:
            self.body.setPlainText("Open a workspace to see repository details.")
            self.summary_label.setText("Git details")
            return
        adapter = GitAdapter(root)
        if not adapter.is_repo():
            self.body.setPlainText("This workspace is not a Git repository.")
            self.summary_label.setText("Git details")
            return
        try:
            status = adapter.status()
        except Exception as exc:
            self.body.setPlainText(f"Git details unavailable: {exc}")
            return
        try:
            log = adapter.log(5)
        except Exception as exc:
            if "does not have any commits yet" in str(exc):
                log = []
            else:
                self.body.setPlainText(f"Git details unavailable: {exc}")
                return
        entries = [
            (entry.path, entry.index_status, entry.worktree_status, bool(entry.is_conflict))
            for entry in status.entries
        ]
        self._render_details(
            root,
            status.branch or "(detached)",
            status.ahead,
            status.behind,
            entries,
            log,
        )

    def _render_details(
        self,
        root: str,
        branch: str,
        ahead: int,
        behind: int,
        entries: list[tuple[str, str, str, bool]],
        log: list[dict],
    ) -> None:
        counts = f"\u2191{ahead} \u2193{behind}" if (ahead or behind) else ""
        self.summary_label.setText(f"Git · {branch} {counts}".strip())
        tokens = active_tokens()
        text = str(tokens.get("text") or "#e7eaf0")
        muted = str(tokens.get("text_muted") or "#8b8e96")
        accent = str(tokens.get("accent_soft") or tokens.get("accent") or "#8aabf9")
        success = str(tokens.get("success") or "#3ccf91")
        warning = str(tokens.get("warning") or "#f4b544")
        error = str(tokens.get("error") or "#f06464")
        rows: list[str] = []
        branch_html = f'<span style="color:{accent};font-weight:700;">{html.escape(branch)}</span>'
        if counts:
            branch_html += f' <span style="color:{warning};font-weight:600;">{html.escape(counts)}</span>'
        rows.append(f'<div><span style="color:{muted};">Branch:</span> {branch_html}</div>')
        rows.append(
            f'<div><span style="color:{muted};">Repository:</span> '
            f'<span style="color:{text};">{html.escape(str(Path(root)))}</span></div>'
        )
        rows.append('<div style="height:8px;"></div>')
        rows.append(
            f'<div style="color:{text};font-weight:700;">'
            f'Changed files ({len(entries)}):</div>'
        )
        if entries:
            for path, index_status, worktree_status, is_conflict in entries[:80]:
                if is_conflict:
                    marker = "!"
                    marker_color = error
                elif worktree_status.strip():
                    marker = worktree_status
                    marker_color = warning if marker != "?" else accent
                else:
                    marker = index_status
                    marker_color = success
                rows.append(
                    f'<div>&nbsp;&nbsp;<span style="color:{marker_color};font-weight:700;">'
                    f'{html.escape(marker)}</span> '
                    f'<span style="color:{text};">{html.escape(str(path))}</span></div>'
                )
            if len(entries) > 80:
                rows.append(
                    f'<div style="color:{muted};">&nbsp;&nbsp;'
                    f'… {len(entries) - 80} more</div>'
                )
        else:
            rows.append(f'<div style="color:{muted};">&nbsp;&nbsp;(working tree clean)</div>')
        rows.append('<div style="height:8px;"></div>')
        rows.append(f'<div style="color:{text};font-weight:700;">Recent commits:</div>')
        if log:
            for commit in log:
                short = str(commit.get("short", commit.get("hash", "")))[:8]
                subject = commit.get("subject", commit.get("message", ""))
                author = commit.get("author", "")
                when = commit.get("date", "")
                row = (
                    f'<div>&nbsp;&nbsp;<span style="color:{accent};font-weight:600;">'
                    f'{html.escape(short)}</span>  '
                    f'<span style="color:{text};">{html.escape(str(subject))}</span>'
                )
                if author:
                    row += (
                        f' <span style="color:{muted};">— {html.escape(str(author))}'
                        f'{", " + html.escape(str(when)) if when else ""}</span>'
                    )
                rows.append(row + "</div>")
        else:
            rows.append(f'<div style="color:{muted};">&nbsp;&nbsp;(no commits)</div>')
        self.body.setHtml(
            "<html><body style=\"font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace; "
            f"font-size: 9pt; color: {text};\">"
            + "".join(rows)
            + "</body></html>"
        )

    def showEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.refresh_async()
