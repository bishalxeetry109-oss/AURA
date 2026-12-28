"""ChatPanel prompt-context mixin: attachments, freshness, context bar, budget chip."""
from __future__ import annotations

from aura.core.context_budget import budget_summary
from aura.ui.qt import QPushButton


def _format_token_count(count: int) -> str:
    if count >= 1000:
        return f"{count / 1000:.1f}k".replace(".0k", "k")
    return str(count)


class ChatPanelContextMixin:
    def set_lsp_diagnostics_provider(self, provider) -> None:
        """Install a callable returning live LSP diagnostics text (or '')."""
        self._lsp_diagnostics_provider = provider

    def set_editor_context_provider(self, provider) -> None:
        """Install a callable returning the active editor context block (or '')."""
        self._editor_context_provider = provider

    def _editor_context_for_prompt(self) -> str:
        """Return the compact active-editor block unless the user attached the file."""
        provider = getattr(self, "_editor_context_provider", None)
        if not callable(provider):
            return ""
        try:
            block = str(provider() or "").strip()
        except Exception:
            return ""
        if not block:
            return ""
        first_line = block.splitlines()[0].strip()
        if first_line.startswith("File: "):
            name = first_line[len("File: "):].split(" (", 1)[0].strip()
            if name and any(name in label for label, _ in self._attached_contexts):
                return ""
        return block
    def _collect_lsp_diagnostics(self) -> str:
        provider = getattr(self, "_lsp_diagnostics_provider", None)
        if not callable(provider):
            return ""
        try:
            return str(provider() or "")
        except Exception:
            return ""

    def set_git_context_provider(self, provider) -> None:
        """Install a callable returning a compact git state block (or '')."""
        self._git_context_provider = provider

    def _git_context_for_prompt(self) -> str:
        provider = getattr(self, "_git_context_provider", None)
        if not callable(provider):
            return ""
        try:
            block = str(provider() or "").strip()
        except Exception:
            return ""
        if not block:
            return ""
        for label, _body in self._attached_contexts:
            if "git" in label.lower():
                return ""
        return block[:4000]

    def _auto_diagnostics_context(self, raw_text: str) -> str:
        """Include live diagnostics when the prompt is about a problem."""
        lowered = str(raw_text or "").lower()
        triggers = (
            "error", "bug", "fail", "traceback", "exception", "crash",
            "broken", "warning", "problem", "diagnostic", "doesn't work",
            "not working", "why",
        )
        if not any(token in lowered for token in triggers):
            return ""
        for label, _body in self._attached_contexts:
            if "diagnostic" in label.lower():
                return ""
        text = self._collect_lsp_diagnostics().strip()
        if not text:
            return ""
        return text[:4000]
    def attach_context(self, label: str, content: str, *, source: str = "") -> None:
        clean_label = label.strip() or "Context"
        clean_body = content.strip()
        if not clean_body:
            self._set_status(f"Nothing to attach for {clean_label}")
            return
        # Deduplicate by label so clicking twice refreshes the attachment.
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != clean_label
        ]
        stored = clean_body[:16000]
        self._attached_contexts.append((clean_label, stored))
        clean_source = str(source or "").strip()
        if clean_source:
            self._attachment_sources[clean_label] = clean_source
            self._attachment_digests[clean_label] = self._attachment_digest(stored)
        else:
            self._attachment_sources.pop(clean_label, None)
            self._attachment_digests.pop(clean_label, None)
        self._rebuild_context_bar()
        self._set_status(f"Attached: {clean_label}")

    @staticmethod
    def _attachment_digest(text: str) -> str:
        import hashlib

        return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()

    def set_attachment_freshness_provider(self, provider) -> None:
        """Install a callable mapping a source path to its latest text (or None)."""
        self._attachment_freshness_provider = provider

    def _refresh_stale_attachments(self) -> list[str]:
        """Refresh file-backed attachments whose source changed since attach."""
        provider = getattr(self, "_attachment_freshness_provider", None)
        if not callable(provider) or not self._attachment_sources:
            return []
        refreshed: list[str] = []
        updated = list(self._attached_contexts)
        for index, (label, _body) in enumerate(updated):
            source = self._attachment_sources.get(label, "")
            if not source:
                continue
            try:
                fresh = provider(source)
            except Exception:
                fresh = None
            if not isinstance(fresh, str):
                continue
            fresh_body = fresh.strip()[:16000]
            if not fresh_body:
                continue
            digest = self._attachment_digest(fresh_body)
            if digest == self._attachment_digests.get(label):
                continue
            updated[index] = (label, fresh_body)
            self._attachment_digests[label] = digest
            refreshed.append(label)
        if refreshed:
            self._attached_contexts = updated
            self._rebuild_context_bar()
            self._set_status(f"Refreshed {len(refreshed)} attachment(s) from editor")
        return refreshed

    def remove_context(self, label: str) -> None:
        self._attached_contexts = [
            (lbl, body) for (lbl, body) in self._attached_contexts if lbl != label
        ]
        self._attachment_sources.pop(label, None)
        self._attachment_digests.pop(label, None)
        self._rebuild_context_bar()

    def set_prefilled_prompt(self, text: str, *, auto_send: bool = False) -> None:
        self.input.setPlainText(text)
        self.input.setFocus()
        if auto_send and text.strip() and not self.is_running():
            self.send_message()

    def clear_contexts(self) -> None:
        had_contexts = bool(self._attached_contexts)
        self._attached_contexts.clear()
        self._attachment_sources.clear()
        self._attachment_digests.clear()
        if had_contexts:
            self._rebuild_context_bar()

    def _rebuild_context_bar(self) -> None:
        while self._context_layout.count() > 1:
            item = self._context_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        total_chars = 0
        for label, body in self._attached_contexts:
            total_chars += len(body)
            chip = QPushButton(f"{label}  ×")
            chip.setObjectName("kali-chip-3d")
            chip.setToolTip(f"{len(body)} chars attached — click to remove")
            chip.clicked.connect(lambda _=False, lbl=label: self.remove_context(lbl))
            self._context_layout.insertWidget(self._context_layout.count() - 1, chip)
        count = len(self._attached_contexts)
        if count > 1:
            clear_btn = QPushButton("Clear")
            clear_btn.setObjectName("kali-chip-3d")
            clear_btn.setToolTip("Clear all attached prompt context")
            clear_btn.clicked.connect(self.clear_contexts)
            self._context_layout.insertWidget(self._context_layout.count() - 1, clear_btn)
        if count > 0:
            est_tok = max(1, (total_chars + 3) // 4)
            self.context_btn.setText(f"@ Context ({count})")
            self.context_btn.setToolTip(
                f"{count} context item(s) attached (~{est_tok} tokens). Click to add more."
            )
        else:
            self.context_btn.setText("@ Context")
            self.context_btn.setToolTip(
                "Attach active file, selection, Git diff, or workspace context"
            )
        self._context_bar.setVisible(bool(self._attached_contexts))
        self._update_budget_chip()

    def _update_budget_chip(self) -> None:
        """Refresh the context-window budget chip from live session state."""
        if not hasattr(self, "budget_chip"):
            return
        num_ctx = self.ctx_combo.currentData()
        if not isinstance(num_ctx, int) or num_ctx <= 0:
            num_ctx = 32768
        budget = budget_summary(
            attachments=[body for _, body in self._attached_contexts],
            history=[
                line
                for line in self.transcript.toPlainText().splitlines()
                if line.strip()
            ],
            draft=self.input.toPlainText(),
            num_ctx=num_ctx,
        )
        self.budget_chip.setText(
            f"~{_format_token_count(budget.total_tokens)} tok ({budget.pct}%)"
        )
        self.budget_chip.setProperty(
            "state", {"ok": "", "warn": "warn", "crit": "fail"}[budget.level]
        )
        self.budget_chip.setToolTip(
            f"Context window budget\n"
            f"Attachments: ~{budget.attachment_tokens:,} tok\n"
            f"History: ~{budget.history_tokens:,} tok\n"
            f"Draft: ~{budget.draft_tokens:,} tok\n"
            f"Window: {budget.num_ctx:,} tokens — amber at 65%, red at 85%"
        )
        self.budget_chip.style().unpolish(self.budget_chip)
        self.budget_chip.style().polish(self.budget_chip)
