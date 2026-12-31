"""ChatPanel message-selection mixin: selecting, copying and bulk actions."""
from __future__ import annotations

from aura.ui.qt import QApplication
from aura.ui.widgets.chat_cards import _MessageBubble


class ChatPanelSelectionMixin:
    def select_all_chat(self) -> str:
        """Select the whole conversation, matching browser Ctrl+A behavior."""
        text = self.transcript.toPlainText().strip()
        if not text:
            return ""
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        for bubble in self.chat_body.findChildren(_MessageBubble):
            bubble.select_all_text()
        self._set_status("Selected all chat · copied to clipboard")
        return text

    # -- message selection -----------------------------------------------

    def _message_bubbles(self) -> list[_MessageBubble]:
        return list(self.chat_body.findChildren(_MessageBubble))

    def is_selecting_messages(self) -> bool:
        return bool(getattr(self, "_message_selecting", False))

    def toggle_message_selection(self) -> None:
        if self.is_selecting_messages():
            self.exit_message_selection()
        else:
            self.enter_message_selection()

    def enter_message_selection(self) -> None:
        self._message_selecting = True
        self._message_selection_anchor = None
        for bubble in self._message_bubbles():
            bubble.set_selectable(True)
        self._refresh_message_select_bar()

    def exit_message_selection(self) -> None:
        self._message_selecting = False
        self._message_selection_anchor = None
        for bubble in self._message_bubbles():
            bubble.set_selectable(False)
            bubble.set_selected(False)
        self._refresh_message_select_bar()

    def _on_message_clicked(self, bubble: _MessageBubble, shift: bool = False) -> None:
        if not self.is_selecting_messages():
            return
        bubbles = self._message_bubbles()
        anchor = getattr(self, "_message_selection_anchor", None)
        if shift and anchor in bubbles and bubble in bubbles:
            start = bubbles.index(anchor)
            end = bubbles.index(bubble)
            low, high = sorted((start, end))
            for item in bubbles[low : high + 1]:
                item.set_selected(True)
            self._refresh_message_select_bar()
            return
        bubble.set_selected(not bubble.is_selected())
        self._message_selection_anchor = bubble
        self._refresh_message_select_bar()

    def selected_messages(self) -> list[_MessageBubble]:
        if not self.is_selecting_messages():
            return []
        return [bubble for bubble in self._message_bubbles() if bubble.is_selected()]

    def select_all_messages(self) -> int:
        if not self.is_selecting_messages():
            self.enter_message_selection()
        bubbles = self._message_bubbles()
        for bubble in bubbles:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(bubbles)

    def select_messages_by_kind(self, kind: str) -> int:
        if not self.is_selecting_messages():
            self.enter_message_selection()
        bubbles = [bubble for bubble in self._message_bubbles() if bubble.kind == kind]
        for bubble in bubbles:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(bubbles)

    def select_found_messages(self) -> int:
        matches = [
            match
            for match in getattr(self, "_chat_find_matches", [])
            if isinstance(match, _MessageBubble)
        ]
        if not matches:
            return 0
        self.enter_message_selection()
        for bubble in matches:
            bubble.set_selected(True)
        self._refresh_message_select_bar()
        return len(matches)

    def clear_message_selection(self) -> None:
        for bubble in self._message_bubbles():
            bubble.set_selected(False)
        self._refresh_message_select_bar()

    def toggle_select_all_messages(self) -> None:
        if not self.is_selecting_messages():
            self.select_all_messages()
            return
        bubbles = self._message_bubbles()
        if bubbles and all(bubble.is_selected() for bubble in bubbles):
            self.clear_message_selection()
        else:
            self.select_all_messages()

    def _on_message_selection_toggled(
        self, bubble: _MessageBubble, checked: bool
    ) -> None:
        if checked and not self.is_selecting_messages():
            self.enter_message_selection()
            self._message_selection_anchor = bubble
            return
        if self.is_selecting_messages():
            if checked:
                self._message_selection_anchor = bubble
            self._refresh_message_select_bar()

    def _refresh_message_select_bar(self) -> None:
        bar = getattr(self, "message_select_bar", None)
        if bar is None:
            return
        selecting = self.is_selecting_messages()
        bar.setVisible(selecting)
        if not selecting:
            return
        bubbles = self._message_bubbles()
        selected = [bubble for bubble in bubbles if bubble.is_selected()]
        all_selected = bool(bubbles) and len(selected) == len(bubbles)
        self._msg_select_count.setText(
            f"{len(selected)} message{'s' if len(selected) != 1 else ''} selected"
        )
        self._msg_select_all_btn.setText("Deselect all" if all_selected else "Select all")
        self._msg_select_all_btn.setEnabled(bool(bubbles))
        self._msg_copy_selected_btn.setEnabled(bool(selected))
        self._msg_export_selected_btn.setEnabled(bool(selected))

    def copy_selected_messages(self) -> str:
        selected = self.selected_messages()
        text = "\n\n".join(bubble.raw_text for bubble in selected if bubble.raw_text).strip()
        clipboard = QApplication.clipboard()
        if clipboard is not None and text:
            clipboard.setText(text)
        if selected:
            self._set_status(
                f"Copied {len(selected)} message{'s' if len(selected) != 1 else ''}"
            )
        return text
