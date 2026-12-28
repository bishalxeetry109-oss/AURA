"""Keybindings, extensions and editor preference handlers for the main window."""
from __future__ import annotations

from pathlib import Path

from aura.ui.qt import QAction, QKeySequence
from aura.ui.widgets.keybindings_editor import KeybindingsDialog


class MainWindowOptionsMixin:
    def _keybinding_actions(self) -> dict[str, tuple[str, QAction]]:
        """Flatten menu commands into stable id -> (label, QAction) entries."""
        result: dict[str, tuple[str, QAction]] = {}

        def walk(menu) -> None:
            for action in menu.actions():
                if action.isSeparator():
                    continue
                submenu = action.menu()
                if submenu is not None:
                    walk(submenu)
                    continue
                text = action.text().replace("&", "").replace("...", "").strip()
                if not text:
                    continue
                slug = "_".join(
                    "".join(ch.lower() if ch.isalnum() else " " for ch in text).split()
                )
                if not slug:
                    continue
                key = slug
                suffix = 2
                while key in result:
                    key = f"{slug}_{suffix}"
                    suffix += 1
                result[key] = (text, action)

        for top in self.menuBar().actions():
            menu = top.menu()
            if menu is not None:
                walk(menu)
        return result

    def _apply_saved_keybindings(self) -> None:
        actions = self._keybinding_actions()
        saved = getattr(self.state.config_service.config, "keybindings", {}) or {}
        for command_id, sequence in saved.items():
            entry = actions.get(command_id)
            if entry is not None and sequence:
                entry[1].setShortcut(QKeySequence(sequence))

    def show_keybindings_dialog(self) -> None:
        actions = self._keybinding_actions()
        entries = [
            (cid, label, action.shortcut().toString(QKeySequence.SequenceFormat.PortableText))
            for cid, (label, action) in actions.items()
        ]
        dialog = KeybindingsDialog(entries, self)
        dialog.shortcut_changed.connect(self._set_keybinding)
        dialog.exec()

    def _set_keybinding(self, command_id: str, sequence: str) -> None:
        actions = self._keybinding_actions()
        entry = actions.get(command_id)
        if entry is None:
            return
        sequence = (sequence or "").strip()
        if sequence:
            for other_id, (_label, action) in actions.items():
                if other_id == command_id:
                    continue
                if action.shortcut().toString(QKeySequence.SequenceFormat.PortableText) == sequence:
                    action.setShortcut(QKeySequence())
                    self.state.config_service.config.keybindings.pop(other_id, None)
        entry[1].setShortcut(QKeySequence(sequence) if sequence else QKeySequence())
        keybindings = self.state.config_service.config.keybindings
        if sequence:
            keybindings[command_id] = sequence
        else:
            keybindings.pop(command_id, None)
        self.state.config_service.save()
        state = f"Shortcut set: {entry[0]} → {sequence}" if sequence else f"Shortcut cleared: {entry[0]}"
        self.statusBar().showMessage(state, 3000)

    def _refresh_extensions(self) -> None:
        self.extensions_view.refresh_from_manager(self._workspace_mcp_manager())

    def _workspace_mcp_manager(self):
        from aura.integrations.mcp_client import mcp_manager_for_workspace

        return mcp_manager_for_workspace(
            self.state.workspace.root, getattr(self.state, "mcp_manager", None)
        )

    def _on_extension_install(self, extension_id: str) -> None:
        """Install a curated marketplace MCP server into the manager config."""
        from aura.core.extension_catalog import build_server_config, catalog_entry

        entry = catalog_entry(extension_id)
        if entry is None:
            return
        manager = self._workspace_mcp_manager()
        if manager is None:
            self.statusBar().showMessage("MCP manager is unavailable", 3000)
            return
        root = str(self.state.workspace.root) if self.state.workspace.root else ""
        if entry.needs_workspace and not root:
            self.statusBar().showMessage(f"{entry.name} needs an open folder", 3500)
            return
        try:
            manager.add_server(build_server_config(entry, root))
        except Exception as exc:
            self.statusBar().showMessage(f"Could not install {entry.name}: {exc}", 4000)
            return
        self._refresh_extensions()
        self.notify("Extension installed", f"{entry.name} MCP server added", "success", 3000)

    def _on_extension_toggled(self, name: str, enabled: bool) -> None:
        manager = self._workspace_mcp_manager()
        if manager is None:
            return
        try:
            manager.set_enabled(name, enabled)
        except Exception as exc:
            self.statusBar().showMessage(f"Could not update extension: {exc}", 4000)
            return
        self._refresh_extensions()
        state = "enabled" if enabled else "disabled"
        self.notify("Extension updated", f"{name} {state}", "success", 2500)

    def _set_auto_save(self, enabled: bool) -> None:
        enabled = bool(enabled)
        self.state.config_service.config.editor.auto_save = enabled
        self.state.config_service.save()
        action = getattr(self, "_auto_save_action", None)
        if action is not None and action.isChecked() != enabled:
            action.setChecked(enabled)
        self.statusBar().showMessage(f"Auto save: {'on' if enabled else 'off'}", 2500)
        if enabled:
            self._queue_auto_save()

    def _toggle_auto_save(self) -> None:
        cfg = self.state.config_service.config
        self._set_auto_save(not bool(getattr(cfg.editor, "auto_save", False)))

    def _toggle_format_on_save(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.format_on_save = not bool(getattr(cfg.editor, "format_on_save", False))
        self._apply_format_on_save(cfg.editor.format_on_save)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Format on save: {'on' if cfg.editor.format_on_save else 'off'}", 2000
        )

    def _queue_auto_save(self) -> None:
        if not getattr(self.state.config_service.config.editor, "auto_save", False):
            return
        if getattr(self, "_auto_saving", False):
            return
        timer = getattr(self, "_auto_save_timer", None)
        if timer is not None:
            timer.start()

    def _auto_save_now(self) -> None:
        if not getattr(self.state.config_service.config.editor, "auto_save", False):
            return
        if getattr(self, "_auto_saving", False):
            return
        self._auto_saving = True
        try:
            for group in self._editor_groups():
                for i in range(group.count()):
                    editor = group.widget(i)
                    if editor is None or not hasattr(editor, "is_dirty"):
                        continue
                    if editor.is_dirty() and getattr(editor, "path", ""):
                        group.save_editor(editor)
        finally:
            self._auto_saving = False

    def _toggle_word_wrap(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.word_wrap = not bool(cfg.editor.word_wrap)
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self._sync_editor_toolbar_state()
        self.statusBar().showMessage(
            f"Word wrap: {'on' if cfg.editor.word_wrap else 'off'}", 2500
        )

    def _apply_sticky_scroll(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_sticky_scroll"):
                group.set_sticky_scroll(enabled)

    def _apply_format_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_format_on_save"):
                group.set_format_on_save(enabled)

    def _apply_trim_whitespace_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_trim_whitespace_on_save"):
                group.set_trim_whitespace_on_save(enabled)

    def _apply_insert_final_newline_on_save(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_insert_final_newline_on_save"):
                group.set_insert_final_newline_on_save(enabled)

    def _apply_render_whitespace(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_render_whitespace"):
                group.set_render_whitespace(enabled)

    def _apply_rulers(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_rulers"):
                group.set_rulers(enabled)

    def _apply_indent_guides(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_indent_guides"):
                group.set_indent_guides(enabled)

    def _apply_auto_closing_brackets(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_auto_closing_brackets"):
                group.set_auto_closing_brackets(enabled)

    def _apply_bracket_colorization(self, enabled: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_bracket_colorization"):
                group.set_bracket_colorization(enabled)

    def _apply_line_numbers(self, visible: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_line_numbers_visible"):
                group.set_line_numbers_visible(visible)
        action = getattr(self, "_line_numbers_action", None)
        if action is not None:
            action.setChecked(bool(visible))

    def _apply_minimap(self, visible: bool) -> None:
        for group in self._editor_groups():
            if hasattr(group, "set_minimap_visible"):
                group.set_minimap_visible(visible)

    def _apply_diff_overview_rail(self, visible: bool) -> None:
        from aura.ui.widgets.diff_view import DiffView, set_overview_rail_default

        set_overview_rail_default(visible)
        for view in self.findChildren(DiffView):
            view.set_overview_rail_visible(visible)

    def _toggle_bracket_colorization(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.bracket_colorization = not bool(
            getattr(cfg.editor, "bracket_colorization", True)
        )
        self._apply_bracket_colorization(cfg.editor.bracket_colorization)
        self.state.config_service.save()
        action = getattr(self, "_bracket_colors_action", None)
        if action is not None:
            action.setChecked(bool(cfg.editor.bracket_colorization))
        self.statusBar().showMessage(
            f"Bracket colorization: {'on' if cfg.editor.bracket_colorization else 'off'}",
            2500,
        )

    def _toggle_indent_guides(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.indent_guides = not bool(getattr(cfg.editor, "indent_guides", True))
        self._apply_indent_guides(cfg.editor.indent_guides)
        self.state.config_service.save()
        action = getattr(self, "_indent_guides_action", None)
        if action is not None:
            action.setChecked(bool(cfg.editor.indent_guides))
        self.statusBar().showMessage(
            f"Indent guides: {'on' if cfg.editor.indent_guides else 'off'}", 2500
        )

    def _toggle_rulers(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.rulers = not bool(getattr(cfg.editor, "rulers", False))
        self._apply_rulers(cfg.editor.rulers)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Column rulers: {'on' if cfg.editor.rulers else 'off'}", 2500
        )

    def _toggle_render_whitespace(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.render_whitespace = not bool(
            getattr(cfg.editor, "render_whitespace", False)
        )
        self._apply_render_whitespace(cfg.editor.render_whitespace)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Render whitespace: {'on' if cfg.editor.render_whitespace else 'off'}", 2500
        )

    def _toggle_sticky_scroll(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.sticky_scroll = not bool(getattr(cfg.editor, "sticky_scroll", True))
        self._apply_sticky_scroll(cfg.editor.sticky_scroll)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Sticky scroll: {'on' if cfg.editor.sticky_scroll else 'off'}", 2500
        )

    def _zoom_editor(self, delta: int) -> None:
        cfg = self.state.config_service.config
        size = max(8, min(32, int(cfg.editor.font_size) + int(delta)))
        if size == cfg.editor.font_size:
            return
        cfg.editor.font_size = size
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self.statusBar().showMessage(f"Editor zoom: {size} pt", 2500)

    def _reset_zoom(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.font_size = 11
        self._editor_set_preferences(
            cfg.editor.font_family,
            cfg.editor.font_size,
            cfg.editor.tab_width,
            cfg.editor.word_wrap,
        )
        self.state.config_service.save()
        self.statusBar().showMessage("Editor zoom reset", 2500)

    def _open_markdown_preview(self) -> None:
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a Markdown file to preview", 2500)
            return
        if Path(editor.path).suffix.lower() not in {".md", ".markdown", ".mdx"}:
            self.statusBar().showMessage("Markdown preview is only available for Markdown files", 2500)
            return
        self.editor_tabs.open_markdown_preview(editor.path, editor.text())

    def _open_markdown_preview_to_side(self) -> None:
        """Open the Markdown preview in the side editor group (VS Code Ctrl+K V)."""
        editor = self._active_editor()
        if editor is None or not editor.path:
            self.statusBar().showMessage("Open a Markdown file to preview", 2500)
            return
        if Path(editor.path).suffix.lower() not in {".md", ".markdown", ".mdx"}:
            self.statusBar().showMessage("Markdown preview is only available for Markdown files", 2500)
            return
        self._open_in_split_group(editor.path)
        group_b = self.editor_tabs_b
        group_b.open_markdown_preview(editor.path, editor.text())
        group_b.setFocus()

    def _toggle_line_numbers(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.line_numbers = not bool(getattr(cfg.editor, "line_numbers", True))
        self._apply_line_numbers(cfg.editor.line_numbers)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Line numbers: {'shown' if cfg.editor.line_numbers else 'hidden'}", 2000
        )

    def _toggle_minimap(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.minimap = not bool(getattr(cfg.editor, "minimap", True))
        self._apply_minimap(cfg.editor.minimap)
        self.state.config_service.save()
        self._sync_editor_toolbar_state()
        self.statusBar().showMessage(
            f"Minimap: {'on' if cfg.editor.minimap else 'off'}", 2000
        )

    def _toggle_diff_overview_rail(self) -> None:
        cfg = self.state.config_service.config
        cfg.editor.diff_overview_rail = not bool(
            getattr(cfg.editor, "diff_overview_rail", True)
        )
        self._apply_diff_overview_rail(cfg.editor.diff_overview_rail)
        self.state.config_service.save()
        self.statusBar().showMessage(
            f"Diff change rail: {'on' if cfg.editor.diff_overview_rail else 'off'}", 2000
        )
