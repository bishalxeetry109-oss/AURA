"""Editor group management for the main window: splits, focus, layout and motion."""
from __future__ import annotations

from aura.ui.motion import single_shot
from aura.ui.qt import QApplication, QPoint, QRect, Qt
from aura.ui.widgets.editor_tabs import EditorTabs
from aura.ui.widgets.living_chrome import SplitReveal


class MainWindowEditorGroupsMixin:
    def _editor_groups(self) -> list[EditorTabs]:
        """All editor groups (primary, side splits and the bottom split)."""
        groups = [self.editor_tabs]
        for attr in ("editor_tabs_b", "editor_tabs_c", "editor_tabs_d", "editor_tabs_e"):
            group = getattr(self, attr, None)
            if group is not None:
                groups.append(group)
        return groups

    def _active_editor_group(self) -> EditorTabs:
        """The editor group that currently owns keyboard focus, else the first."""
        focus = QApplication.focusWidget()
        if focus is not None:
            for group in self._editor_groups():
                if focus is group or group.isAncestorOf(focus):
                    return group
        for group in self._editor_groups():
            if group.isVisible() and group.count():
                return group
        return self.editor_tabs

    def _cycle_editor_tab(self, delta: int) -> None:
        """Open the next/previous editor tab in the active group (Ctrl+PgDn/PgUp)."""
        group = self._active_editor_group()
        count = group.count()
        if count < 2:
            return
        group.setCurrentIndex((group.currentIndex() + delta) % count)
        group.setFocus()

    def _focus_adjacent_editor_group(self, delta: int) -> None:
        """Move keyboard focus to the next/previous visible editor group."""
        visible = [group for group in self._editor_groups() if group.isVisible()]
        if len(visible) < 2:
            self.statusBar().showMessage("Only one editor group is visible", 2000)
            return
        current = self._active_editor_group()
        index = visible.index(current) if current in visible else 0
        target = visible[(index + delta) % len(visible)]
        editor = target.current_editor()
        if editor is not None:
            editor.setFocus()
        else:
            target.setFocus()
        self._sync_editor_context()
        self.statusBar().showMessage(f"Group {self._editor_groups().index(target) + 1}", 1500)

    def _toggle_maximize_editor_group(self) -> None:
        """VS Code parity: give the active editor group the whole editor area."""
        if getattr(self, "_editor_group_maximized", None) is not None:
            self._restore_editor_groups()
            return
        target = self._active_editor_group()
        others = [group for group in self._editor_groups() if group is not target and group.isVisible()]
        if not others:
            self.statusBar().showMessage("Only one editor group is visible", 2000)
            self._update_maximize_group_action()
            return
        self._editor_group_maximized = target
        self._max_group_hidden = others
        for group in others:
            group.hide()
        self._update_maximize_group_action()
        self.statusBar().showMessage("Editor group maximized (Ctrl+Alt+E to restore)", 2500)

    def _restore_editor_groups(self) -> None:
        for group in getattr(self, "_max_group_hidden", []) or []:
            try:
                group.show()
            except RuntimeError:
                pass
        self._editor_group_maximized = None
        self._max_group_hidden = []
        self._update_maximize_group_action()
        self.statusBar().showMessage("Editor group restored", 1800)

    def _update_maximize_group_action(self) -> None:
        action = getattr(self, "_maximize_group_action", None)
        if action is not None:
            action.setChecked(self._editor_group_maximized is not None)

    def _layout_editor_groups(self) -> None:
        """Give each visible group an even share of the splitter."""
        horizontal = [
            group
            for group in (
                self.editor_tabs,
                self.editor_tabs_b,
                self.editor_tabs_c,
                self.editor_tabs_d,
            )
            if group.isVisible()
        ]
        vertical = self.editor_splitter.orientation() == Qt.Orientation.Vertical
        span = self.editor_splitter.height() if vertical else self.editor_splitter.width()
        total = max(span, 320 * max(1, len(horizontal)))
        share = total // max(1, len(horizontal))
        self.editor_splitter.setSizes([share for _ in horizontal] or [1])

    def _play_split_reveal(self, group) -> None:
        """Spatial reveal for a freshly opened editor group.

        The pane starts under a curtain of its own background while a rim
        light and specular band settle over its boundary. The overlay is
        click-through and only paints; it never touches splitter geometry.
        """
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return

        def _start() -> None:
            host = getattr(self, "editor_split_container", None)
            if host is None or group is None:
                return
            try:
                overlay = getattr(self, "_split_reveal", None)
                if overlay is None:
                    overlay = self._split_reveal = SplitReveal(
                        host, getattr(self, "_tokens", None)
                    )
                origin = group.mapTo(host, QPoint(0, 0))
                pane = QRect(origin, group.size())
                if pane.width() < 8 or pane.height() < 8:
                    return
                overlay.set_tokens(getattr(self, "_tokens", None))
                overlay.play(pane)
            except RuntimeError:
                return

        single_shot(self, 0, _start)

    def _play_split_settle(self, group) -> None:
        """Settle-out echo for an editor group that is about to collapse."""
        if not getattr(self, "_motion_ok", True) or not self.isVisible():
            return
        host = getattr(self, "editor_split_container", None)
        if host is None or group is None:
            return
        try:
            origin = group.mapTo(host, QPoint(0, 0))
            pane = QRect(origin, group.size())
            survivor = QRect()
            base = getattr(self, "editor_tabs", None)
            if base is not None and base is not group:
                base_origin = base.mapTo(host, QPoint(0, 0))
                survivor = QRect(base_origin, base.size()).united(pane)
        except RuntimeError:
            return
        if pane.width() < 8 or pane.height() < 8:
            return

        def _start() -> None:
            try:
                overlay = getattr(self, "_split_reveal", None)
                if overlay is None:
                    overlay = self._split_reveal = SplitReveal(
                        host, getattr(self, "_tokens", None)
                    )
                overlay.set_tokens(getattr(self, "_tokens", None))
                overlay.play_close(pane, survivor)
            except RuntimeError:
                return

        single_shot(self, 0, _start)

    def _editor_set_preferences(self, *args) -> None:
        for group in self._editor_groups():
            group.set_preferences(*args)

    def _editor_set_completion(self, *args, **kwargs) -> None:
        for group in self._editor_groups():
            group.set_completion_settings(*args, **kwargs)

    def _sync_external_change(self, path: str) -> None:
        for group in self._editor_groups():
            group.handle_external_change(path)

    def _sync_external_delete(self, path: str) -> None:
        for group in self._editor_groups():
            group.handle_external_delete(path)

    def _toggle_split_editor(self) -> None:
        """Toggle the second editor group (VS Code Ctrl+\\ parity)."""
        group_b = self.editor_tabs_b
        if group_b.isVisible():
            self._play_split_settle(group_b)
            group_b.hide()
            self._split_close_btn.hide()
            self._split_close_btn.setToolTip("Open group B (Ctrl+\\)")
            self.editor_splitter.setOrientation(Qt.Orientation.Horizontal)
            self._layout_editor_groups()
            self.editor_tabs.setFocus()
            self.statusBar().showMessage("Split editor: off", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_b.open_file(active.path)
        else:
            group_b.new_untitled()
        group_b.show()
        self._split_close_btn.show()
        self._split_close_btn.setToolTip("Collapse group B (Ctrl+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_b)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor", 2000)

    def _focus_editor_group(self, index: int) -> None:
        """Focus editor group ``index`` (Ctrl+1..4) when it is visible."""
        groups = self._editor_groups()
        if index < 0 or index >= len(groups):
            return
        group = groups[index]
        if not group.isVisible():
            self.statusBar().showMessage(f"Editor group {index + 1} is not open", 2000)
            return
        editor = group.current_editor()
        if editor is not None:
            editor.setFocus()
        else:
            group.setFocus()
        self._sync_editor_context()

    def _toggle_third_editor_group(self) -> None:
        """Toggle the third editor group for three-column layouts."""
        group_c = self.editor_tabs_c
        if group_c.isVisible():
            self._play_split_settle(group_c)
            group_c.hide()
            self._split_close_btn_c.hide()
            self._split_close_btn_c.setToolTip("Open group C (Ctrl+Alt+\\)")
            self._layout_editor_groups()
            self.statusBar().showMessage("Third editor group closed", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_c.open_file(active.path)
        else:
            group_c.new_untitled()
        group_c.show()
        self._split_close_btn_c.show()
        self._split_close_btn_c.setToolTip("Collapse group C (Ctrl+Alt+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_c)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor: third group", 2000)

    def _toggle_fourth_editor_group(self) -> None:
        """Toggle the fourth editor group for four-column layouts."""
        group_d = self.editor_tabs_d
        if group_d.isVisible():
            self._play_split_settle(group_d)
            group_d.hide()
            self._split_close_btn_d.hide()
            self._split_close_btn_d.setToolTip("Open group D (Ctrl+Alt+Shift+\\)")
            self._layout_editor_groups()
            self.statusBar().showMessage("Fourth editor group closed", 2000)
            return
        active = self.editor_tabs.current_editor()
        if active is not None and getattr(active, "path", None):
            group_d.open_file(active.path)
        else:
            group_d.new_untitled()
        group_d.show()
        self._split_close_btn_d.show()
        self._split_close_btn_d.setToolTip("Collapse group D (Ctrl+Alt+Shift+\\)")
        self._layout_editor_groups()
        self._play_split_reveal(group_d)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor: fourth group", 2000)

    def _toggle_vertical_split_editor(self) -> None:
        """Toggle the bottom editor group for a stacked split layout."""
        group_e = self.editor_tabs_e
        if group_e.isVisible():
            self._play_split_settle(group_e)
            group_e.hide()
            self._split_close_btn_e.hide()
            self._split_close_btn_e.setToolTip("Open group E (Split Down)")
            self.statusBar().showMessage("Split editor down: off", 2000)
            return
        active = self._active_editor_group().current_editor()
        if active is not None and getattr(active, "path", None):
            group_e.open_file(active.path)
        else:
            group_e.new_untitled()
        group_e.show()
        self._split_close_btn_e.show()
        self._split_close_btn_e.setToolTip("Collapse group E (Split Down)")
        total = max(self.editor_vsplitter.height(), 400)
        top = (total * 2) // 3
        self.editor_vsplitter.setSizes([top, total - top])
        self._play_split_reveal(group_e)
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Split editor down", 2000)

    def _open_in_split_group(self, path: str, line: int | None = None) -> None:
        group_b = self.editor_tabs_b
        if not group_b.isVisible():
            group_b.show()
            self._split_close_btn.show()
            self._split_close_btn.setToolTip("Collapse group B (Ctrl+\\)")
            total = max(self.editor_splitter.width(), 400)
            half = total // 2
            self.editor_splitter.setSizes([half, total - half])
            self._play_split_reveal(group_b)
        if path:
            group_b.open_file(path, line)
        else:
            group_b.new_untitled()
        group_b.replay_tab_lift()
        self.workspace_stack.setCurrentWidget(self.editor_split_container)
        self.statusBar().showMessage("Opened in split group", 2000)
