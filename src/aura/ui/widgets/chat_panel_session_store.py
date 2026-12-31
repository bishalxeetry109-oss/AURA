"""Session persistence helpers for the chat panel: drafts, saved turns, titles."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from aura.ui.motion import single_shot
from aura.ui.qt import Slot
from aura.ui.widgets.chat_panel_ui import _esc


class ChatPanelSessionStoreMixin:
    def _draft_key(self) -> str:
        return str(
            getattr(self, "_ide_session_id", "") or getattr(self, "_kilo_session_id", "") or ""
        )

    def _stash_composer_draft(self) -> None:
        """Keep unsent composer text for the current chat before switching."""
        key = self._draft_key()
        if not key or not hasattr(self, "input"):
            return
        drafts = getattr(self, "_composer_drafts", None)
        if drafts is None:
            drafts = {}
            self._composer_drafts = drafts
        text = self.input.toPlainText()
        if text.strip():
            drafts[key] = text
        else:
            drafts.pop(key, None)

    def _restore_composer_draft(self) -> None:
        """Restore an unsent draft when returning to a chat."""
        key = self._draft_key()
        drafts = getattr(self, "_composer_drafts", {})
        if key and key in drafts and hasattr(self, "input"):
            self.input.setPlainText(drafts[key])

    @Slot(int)
    def _on_kilo_session_selected(self, index: int) -> None:
        if index < 0:
            return
        session_id = str(self.kilo_session_combo.itemData(index) or "")
        root = self.state.workspace.root
        self._stash_composer_draft()
        if not session_id or root is None:
            self._kilo_session_id = ""
            self._kilo_session_cwd = ""
            self._kilo_resume_selected = False
            self._restore_composer_draft()
            self._sync_kilo_session_actions()
            return
        self._kilo_session_id = session_id
        self._kilo_session_cwd = str(root)
        self._kilo_resume_selected = True
        self._restore_composer_draft()
        self._sync_kilo_session_actions()
        self._set_status("Kilo session selected")

    def _apply_session_title(self, session_id: str, title: str) -> None:
        if not title:
            return
        try:
            self.state.storage.rename_session(session_id, title)
        except Exception:
            return
        self._refresh_kilo_session_choices()
        if getattr(self, "header_title", None) is not None and self._kilo_session_id == session_id:
            self.header_title.setText(title)

    def _set_saved_kilo_session_status(self, session_id: str, status: str) -> None:
        storage = self.state.storage
        if storage is None or not session_id:
            return
        try:
            storage.update_kilo_session_status(session_id, status)
            self._refresh_kilo_session_choices(session_id)
        except (OSError, sqlite3.Error) as exc:
            self._append_html(
                f"<pre>[Kilo session storage error] {_esc(str(exc))}</pre>"
            )

    def _append_session_message(self, role: str, content: str, *, meta: dict | None = None) -> None:
        """Persist one conversation turn to the active agent SessionRecord."""
        text = str(content or "").strip()
        if not text:
            return
        storage = getattr(self.state, "storage", None)
        root = getattr(getattr(self.state, "workspace", None), "root", None)
        if storage is None or root is None:
            return
        session_id = self._ensure_ide_session(root, title=text if role == "user" else "")
        if not session_id:
            return
        try:
            record = storage.load_session(session_id)
        except Exception:
            return
        if record is None:
            return
        messages = list(record.messages or [])
        entry = {"role": role, "content": text}
        if meta:
            entry.update(meta)
        messages.append(entry)
        record.messages = messages
        record.mode = "kilo"
        if role == "user" and (not record.title or record.title == "Kilo chat"):
            record.title = " ".join(text.split())[:80]
        try:
            storage.save_session(record)
        except Exception:
            pass
        self.session_updated.emit(session_id)

    def load_session(self, session_id: str) -> bool:
        """Restore a saved agent session back into the chat feed."""
        if not session_id:
            return False
        if self._kilo_worker is not None:
            self._set_status("Finish or cancel the running turn before switching chats")
            return False
        storage = getattr(self.state, "storage", None)
        if storage is None:
            return False
        try:
            record = storage.load_session(session_id)
        except Exception:
            return False
        if record is None:
            return False
        current_root = getattr(getattr(self.state, "workspace", None), "root", None)
        record_root = str(getattr(record, "workspace_root", "") or "").strip()
        if current_root is None or not record_root:
            self._set_status("Saved chat has no matching workspace")
            return False
        try:
            same_root = Path(record_root).resolve() == Path(current_root).resolve()
        except OSError:
            same_root = record_root == str(current_root)
        if not same_root:
            self._set_status("Saved chat belongs to another workspace")
            return False
        messages = [m for m in (record.messages or []) if isinstance(m, dict)]
        if not messages:
            return False
        renderable = any(
            str(message.get("role", "")).lower() in {"user", "human", "assistant", "ai", "tool"}
            and bool(self._content_text(message.get("content")).strip())
            for message in messages
        )
        if not renderable:
            return False
        self.clear_chat()
        self._ide_session_id = session_id
        self._restore_composer_draft()
        self._ide_session_root = str(record.workspace_root or "")
        self._kilo_task_title = str(record.title or "Saved chat")
        self._kilo_prompt_rendered = True
        self._dismiss_empty_state()
        rendered = 0
        for message in messages:
            role = str(message.get("role", "")).lower()
            content = self._content_text(message.get("content"))
            if not content.strip():
                continue
            if role in {"user", "human"}:
                self._add_bubble("You", content, kind="user")
            elif role in {"assistant", "ai"}:
                self._add_bubble("Kilo", content, kind="assistant")
            elif role == "tool":
                title = str(message.get("title") or "").strip()
                detail = str(message.get("detail") or "").strip()
                if title:
                    self._add_tool_row(
                        title,
                        detail,
                        ok=bool(message.get("ok", True)),
                        persist=False,
                    )
                else:
                    self._add_bubble("Tool", content, kind="tool")
            elif role == "plan":
                try:
                    steps = json.loads(content)
                except (ValueError, TypeError):
                    continue
                if isinstance(steps, list):
                    self.plan_card.set_steps(steps)
                    self.update_plan_sidebar(steps)
                continue
            elif role == "checkpoint":
                bar = getattr(self, "_checkpoint_bar", None)
                checkpoint_id = str(message.get("checkpoint_id") or "")
                if bar is not None and checkpoint_id:
                    bar.setVisible(True)
                    bar.add_checkpoint(
                        checkpoint_id,
                        content,
                        int(message.get("file_count", 0) or 0),
                        float(message.get("timestamp", 0.0) or 0.0),
                    )
                continue
            else:
                continue
            rendered += 1
        if rendered == 0:
            return False
        self._update_strip()
        self._set_status("Session loaded")
        self.session_updated.emit(session_id)
        single_shot(self, 0, self._scroll_chat_to_bottom)
        return True

    def _truncate_session_from_widget(self, widget, *, remove_only: bool = False) -> None:
        """Remove / truncate persisted turns matching a deleted feed bubble."""
        if widget is None:
            return
        storage = getattr(self.state, "storage", None)
        session_id = str(getattr(self, "_ide_session_id", "") or "")
        if storage is None or not session_id:
            return
        kind = str(getattr(widget, "kind", "") or "")
        role = {"user": "user", "assistant": "assistant", "tool": "tool"}.get(kind, kind)
        text = str(getattr(widget, "raw_text", "") or "").strip()
        if not role or not text:
            return
        try:
            record = storage.load_session(session_id)
        except Exception:
            return
        if record is None:
            return
        messages = list(record.messages or [])
        match = -1
        for index in range(len(messages) - 1, -1, -1):
            message = messages[index]
            if not isinstance(message, dict):
                continue
            if (
                str(message.get("role", "")).lower() == role
                and str(message.get("content", "")).strip() == text
            ):
                match = index
                break
        if match < 0:
            return
        if remove_only:
            del messages[match]
        else:
            del messages[match:]
        record.messages = messages
        try:
            storage.save_session(record)
        except Exception:
            return
        self.session_updated.emit(session_id)

    def rename_current_session(self) -> None:
        """Rename the saved chat behind the header title (double-click)."""
        session_id = str(getattr(self, "_ide_session_id", "") or "")
        storage = getattr(self.state, "storage", None)
        if not session_id or storage is None:
            self._set_status("Send a message first to name this chat")
            return
        try:
            record = storage.load_session(session_id)
        except Exception:
            record = None
        if record is None:
            self._set_status("This chat is not saved yet")
            return
        from aura.ui.widgets import chat_panel as _chat_panel

        name, ok = _chat_panel.QInputDialog.getText(
            self, "Rename Chat", "Chat title:", text=record.title or ""
        )
        if not ok or not name.strip():
            return
        try:
            storage.rename_session(session_id, name.strip())
        except Exception:
            self._set_status("Could not rename chat")
            return
        self._kilo_task_title = name.strip()
        self._update_strip()
        self.session_updated.emit(session_id)
        self._set_status("Renamed chat")
