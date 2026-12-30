"""Command palette construction for the main window."""

from __future__ import annotations

from pathlib import Path

from aura.ui.widgets.command_palette import CommandPalette
from aura.ui.widgets.explorer_panel import TAB_FILES, TAB_GIT, TAB_SEARCH


class MainWindowPaletteMixin:
    def _build_command_palette(self) -> CommandPalette:
        palette = CommandPalette(self)
        palette.set_symbol_provider(self._palette_symbol_rows)
        cfg = self.state.config_service.config
        palette.set_recent_labels(list(getattr(cfg, "palette_recents", []) or []))
        root = self.state.workspace.root
        palette.add_command("new_file", "File: New File", self.editor_tabs.new_untitled, "new_file")
        palette.add_command("open_file", "File: Open File", self.open_file_dialog, "file")
        palette.add_command("open_folder", "File: Open Folder", self.open_folder_dialog, "open_folder")
        palette.add_command("close_folder", "File: Close Folder", self._close_workspace, "folder")
        for _recent_file in list(getattr(cfg, "recent_files", []) or [])[:8]:
            _recent_path = Path(_recent_file)
            if not _recent_file or not _recent_path.is_file():
                continue
            palette.add_command(
                f"recent_file:{_recent_file}",
                f"File: Open Recent \u2014 {_recent_path.name}",
                lambda _p=str(_recent_path): self.editor_tabs.open_file(_p),
                "file",
            )
        for _recent_root in list(getattr(cfg, "recent_workspaces", []) or [])[:5]:
            _recent_dir = Path(_recent_root)
            if not _recent_root or not _recent_dir.is_dir():
                continue
            palette.add_command(
                f"recent_workspace:{_recent_root}",
                f"File: Open Recent Folder \u2014 {_recent_dir.name}",
                lambda _p=str(_recent_dir): self.open_workspace(_p),
                "folder",
            )
        palette.add_command("save", "File: Save", self._save_active_editor, "save")
        palette.add_command("toggle_auto_save", "File: Toggle Auto Save", self._toggle_auto_save, "save")
        palette.add_command(
            "toggle_format_on_save",
            "File: Toggle Format On Save",
            self._toggle_format_on_save,
            "save",
        )
        palette.add_command(
            "save_without_formatting",
            "File: Save Without Formatting",
            self._save_without_formatting,
            "save",
        )
        palette.add_command("save_all", "File: Save All", self._save_all_editors, "save")
        palette.add_command("save_as", "File: Save As...", self._save_active_editor_as, "save")
        palette.add_command("revert_file", "File: Revert File", self._revert_active_file, "save")
        palette.add_command("compare_saved", "File: Compare Active File with Saved", self._compare_active_file, "save")
        palette.add_command("compare_file", "File: Compare Active File With...", self._compare_active_with_file, "save")
        palette.add_command(
            "compare_clipboard",
            "File: Compare Active File with Clipboard",
            self._compare_active_with_clipboard,
            "save",
        )
        palette.add_command("close_saved", "File: Close Saved Editors", self._close_saved_editors, "close")
        palette.add_command("close_editor", "File: Close Editor", self._close_active_editor, "close")
        palette.add_command("close_others", "File: Close Other Editors", self._close_other_editors, "close")
        palette.add_command(
            "close_to_right", "File: Close Editors to the Right", self._close_editors_to_the_right, "close"
        )
        palette.add_command(
            "close_to_left", "File: Close Editors to the Left", self._close_editors_to_the_left, "close"
        )
        palette.add_command("close_all", "File: Close All Editors", self._close_all_editors, "close")
        palette.add_command("split_editor", "View: Split Editor", self._toggle_split_editor, "split")
        palette.add_command("split_editor_down", "View: Split Editor Down", self._toggle_vertical_split_editor, "split")
        for group_index in range(5):
            palette.add_command(
                f"focus_group_{group_index + 1}",
                f"View: Focus Editor Group {group_index + 1}",
                lambda i=group_index: self._focus_editor_group(i),
                "split",
            )
        palette.add_command(
            "split_editor_third", "View: Split Editor into Three Groups", self._toggle_third_editor_group, "split"
        )
        palette.add_command(
            "split_editor_fourth", "View: Split Editor into Four Groups", self._toggle_fourth_editor_group, "split"
        )
        palette.add_command("switch_editor", "View: Switch Editor (Recently Used)", self._show_editor_switcher, "file")
        palette.add_command(
            "maximize_group",
            "View: Toggle Maximize Editor Group",
            self._toggle_maximize_editor_group,
            "split",
        )
        palette.add_command(
            "next_editor",
            "View: Open Next Editor",
            lambda: self._cycle_editor_tab(1),
            "file",
        )
        palette.add_command(
            "prev_editor",
            "View: Open Previous Editor",
            lambda: self._cycle_editor_tab(-1),
            "file",
        )
        palette.add_command(
            "next_group",
            "View: Focus Next Editor Group",
            lambda: self._focus_adjacent_editor_group(1),
            "split",
        )
        palette.add_command(
            "prev_group",
            "View: Focus Previous Editor Group",
            lambda: self._focus_adjacent_editor_group(-1),
            "split",
        )
        palette.add_command(
            "markdown_preview_side",
            "View: Open Markdown Preview to the Side",
            self._open_markdown_preview_to_side,
            "file",
        )
        palette.add_command("toggle_find", "Edit: Find / Replace", self._toggle_find, "search")
        palette.add_command(
            "toggle_replace",
            "Edit: Replace...",
            lambda: self._run_editor_op("toggle_replace"),
            "search",
        )
        palette.add_command(
            "replace_in_files",
            "Edit: Replace in Files",
            self._replace_in_files,
            "search",
        )
        palette.add_command("find_next", "Edit: Find Next", lambda: self._run_editor_op("find_next"), "search")
        palette.add_command("find_prev", "Edit: Find Previous", lambda: self._run_editor_op("find_prev"), "search")
        palette.add_command(
            "select_all_find_matches",
            "Selection: Select All Find Matches",
            lambda: self._run_editor_op("select_all_find_matches"),
            "search",
        )
        palette.add_command(
            "show_explorer", "View: Explorer", lambda: self._focus_explorer_tab(TAB_FILES), "open_folder"
        )
        palette.add_command(
            "collapse_folders",
            "Explorer: Collapse Folders in Explorer",
            lambda: self.explorer.tree.collapseAll(),
            "folder",
        )
        palette.add_command(
            "expand_folders",
            "Explorer: Expand All Folders",
            lambda: self.explorer.tree.expandAll(),
            "folder",
        )
        palette.add_command(
            "reveal_active_file",
            "View: Reveal Active File in Explorer",
            self._reveal_active_in_explorer,
            "folder",
        )
        palette.add_command("show_search", "View: Search", lambda: self._focus_explorer_tab(TAB_SEARCH), "search")
        palette.add_command("show_git", "View: Git", lambda: self._focus_explorer_tab(TAB_GIT), "git_branch")
        palette.add_command("show_chat", "View: KALI Agent", lambda: self._select_workspace("agent"), "chat")
        palette.add_command("show_editor", "View: Full Editor", lambda: self._select_workspace("editor"), "file")
        palette.add_command(
            "show_models", "View: Ollama & Kilo Models", lambda: self._select_workspace("models"), "models"
        )
        palette.add_command(
            "show_history", "View: Session History", lambda: self._select_workspace("history"), "history"
        )
        palette.add_command("new_session", "Agent: New Chat Session", self._on_new_session, "chat")
        palette.add_command(
            "agent_find",
            "Agent: Find in Conversation",
            self._agent_find_in_conversation,
            "search",
        )
        palette.add_command(
            "agent_select_messages",
            "Agent: Select Messages…",
            self._agent_select_messages,
            "chat",
        )
        palette.add_command(
            "agent_rename_chat",
            "Agent: Rename Current Chat",
            self.chat_panel.rename_current_session,
            "chat",
        )
        palette.add_command(
            "agent_clear_chat",
            "Agent: Clear Conversation",
            self.chat_panel.clear_chat,
            "chat",
        )
        palette.add_command(
            "agent_jump_latest",
            "Agent: Jump to Latest Message",
            lambda: self.chat_panel._scroll_chat_to_bottom(force=True),
            "chat",
        )
        palette.add_command(
            "agent_select_chats",
            "Agent: Select Chats in Side Bar",
            self._agent_select_chats,
            "chat",
        )
        palette.add_command(
            "history_select_chats",
            "Agent: Select Chats in Session History",
            self._agent_select_history,
            "history",
        )
        palette.add_command("cycle_theme", "View: Cycle Theme", self._cycle_theme, "theme")
        for _theme_key, _theme_label in (
            ("dark", "Dark"),
            ("light", "Light"),
            ("cursor", "Cursor"),
            ("cyber", "Cyber"),
            ("aurora", "Aurora"),
            ("kali", "KALI"),
            ("nord", "Nord"),
            ("solar", "Solar"),
            ("sakura", "Sakura"),
            ("obsidian", "Obsidian"),
            ("system", "System"),
        ):
            palette.add_command(
                f"theme_pick_{_theme_key}",
                f"Preferences: Color Theme \u2014 {_theme_label}",
                lambda k=_theme_key: self._switch_theme_from_palette(k),
                "theme",
            )
        palette.add_command(
            "theme_summary",
            "Preferences: Current Theme Summary",
            self._show_theme_summary,
            "theme",
        )
        palette.add_command("toggle_privacy", "View: Toggle Local-Only Privacy", self._toggle_privacy_mode, "shield")
        palette.add_command("show_terminal", "View: Terminal", lambda: self._show_panel_tab("Terminal"), "terminal")
        palette.add_command("ai_model", "Tools: AI Model", self.open_model_dialog, "models")
        palette.add_command("settings", "Tools: Settings", self.open_settings, "settings")
        palette.add_command(
            "settings_export",
            "Preferences: Export Settings (Sync)",
            self.export_settings_sync,
            "save",
        )
        palette.add_command(
            "settings_import",
            "Preferences: Import Settings (Sync)",
            self.import_settings_sync,
            "file",
        )
        palette.add_command("settings_json", "Preferences: Open Settings (JSON)", self.open_settings_json, "settings")
        palette.add_command("quick_open", "Go: Quick Open", self.show_quick_open, "file")
        palette.add_command("go_back", "Go: Back", self._go_back, "chevron_right")
        palette.add_command("go_forward", "Go: Forward", self._go_forward, "chevron_right")
        palette.add_command("go_to_line", "Go: Go to Line/Column...", self._go_to_line, "search")
        palette.add_command(
            "last_edit_location", "Go: Go to Last Edit Location", self._go_to_last_edit_location, "chevron_right"
        )
        palette.add_command("go_to_definition", "Go: Go to Definition", self._go_to_definition, "search")
        palette.add_command(
            "go_to_definition_side",
            "Go: Go to Definition to the Side",
            self._go_to_definition_to_side,
            "split",
        )
        palette.add_command(
            "go_peek_definition",
            "Go: Peek Definition",
            self._peek_definition,
            "search",
        )
        palette.add_command(
            "go_to_implementation",
            "Go: Go to Implementation",
            self._go_to_implementation,
            "search",
        )
        palette.add_command("go_symbol", "Go: Go to Symbol in Editor", self._go_to_symbol, "search")
        palette.add_command(
            "change_language_mode",
            "Change Language Mode",
            self._show_language_menu,
            "code",
        )
        palette.add_command("go_bracket", "Go: Go to Bracket", self._go_to_bracket, "code")
        palette.add_command(
            "go_workspace_symbol", "Go: Go to Symbol in Workspace", self._go_to_workspace_symbol, "search"
        )
        palette.add_command(
            "show_tasks",
            "View: Tasks & Tests",
            lambda: self._show_panel_tab("Tasks"),
            "activity",
        )
        palette.add_command("problems", "View: Problems", self._focus_diagnostics, "alert")
        palette.add_command("output_panel", "View: Output", lambda: self._show_panel_tab("Output"), "panel")
        palette.add_command(
            "debug_console_panel",
            "View: Debug Console",
            lambda: self._show_panel_tab("Debug Console"),
            "panel",
        )
        palette.add_command("next_problem", "Go: Next Problem", lambda: self._navigate_problem(1), "alert")
        palette.add_command("prev_problem", "Go: Previous Problem", lambda: self._navigate_problem(-1), "alert")
        palette.add_command("toggle_panel", "View: Toggle Panel", self._toggle_panel, "panel")
        palette.add_command(
            "panel_pos_bottom",
            "View: Move Panel to Bottom",
            lambda: self._set_panel_position("bottom"),
            "panel",
        )
        palette.add_command(
            "panel_pos_right",
            "View: Move Panel to Right",
            lambda: self._set_panel_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_pos_top",
            "View: Move Panel to Top",
            lambda: self._set_panel_position("top"),
            "panel",
        )
        palette.add_command(
            "activity_bar_left",
            "View: Move Activity Bar to Left",
            lambda: self._set_activity_bar_position("left"),
            "panel",
        )
        palette.add_command(
            "activity_bar_right",
            "View: Move Activity Bar to Right",
            lambda: self._set_activity_bar_position("right"),
            "panel",
        )
        palette.add_command(
            "activity_bar_hidden",
            "View: Hide Activity Bar",
            lambda: self._set_activity_bar_position("hidden"),
            "panel",
        )
        palette.add_command(
            "density_comfortable",
            "View: UI Density \u2014 Comfortable",
            lambda: self._set_ui_density("comfortable"),
            "panel",
        )
        palette.add_command(
            "density_compact",
            "View: UI Density \u2014 Compact",
            lambda: self._set_ui_density("compact"),
            "panel",
        )
        palette.add_command("toggle_sidebar", "View: Toggle Primary Side Bar", self._toggle_context, "folder")
        palette.add_command("toggle_agent_sidebar", "View: Toggle Agent Side Bar", self._toggle_chat_dock, "chat")
        palette.add_command(
            "toggle_agent_chats", "View: Toggle Agent Chats Side Bar", self.chat_panel.toggle_agent_chats, "chat"
        )
        palette.add_command(
            "toggle_agent_plan", "View: Toggle Agent Plan Side Bar", self.chat_panel.toggle_agent_plan, "plan"
        )
        palette.add_command("toggle_terminal", "Terminal: Toggle Terminal", self._toggle_terminal, "terminal")
        palette.add_command("new_terminal", "Terminal: New Terminal", self._new_terminal, "terminal")
        palette.add_command("clear_terminal", "Terminal: Clear", self._clear_terminal, "trash")
        palette.add_command(
            "kill_terminal",
            "Terminal: Kill the Active Terminal Instance",
            self._kill_terminal,
            "stop",
        )
        palette.add_command("split_terminal", "Terminal: Split Terminal", self._toggle_terminal_split, "split")
        palette.add_command(
            "run_active_file", "Run: Run Active File in Terminal", self._run_active_file_in_terminal, "activity"
        )
        palette.add_command(
            "run_selected_text",
            "Terminal: Run Selected Text in Active Terminal",
            self._run_selected_text_in_terminal,
            "terminal",
        )
        palette.add_command("start_debugging", "Run: Start Debugging", self._start_debugging, "play")
        palette.add_command("stop_debugging", "Run: Stop", self._stop_debugging, "stop")
        palette.add_command(
            "open_debug_console",
            "Debug: Open Debug Console",
            lambda: self._show_panel_tab("Debug Console"),
            "play",
        )
        palette.add_command("toggle_breakpoint", "Run: Toggle Breakpoint", self._toggle_breakpoint, "activity")
        palette.add_command(
            "keybindings", "Preferences: Open Keyboard Shortcuts", self.show_keybindings_dialog, "settings"
        )
        palette.add_command("run_checks", "Run: Run Checks", self._on_chat_run_checks, "check")
        palette.add_command("zen_mode", "View: Toggle Zen Mode", self._toggle_zen_mode, "expand")
        palette.add_command(
            "reduce_motion",
            "Preferences: Toggle Reduced Motion",
            self._toggle_reduced_motion,
            "theme",
        )
        palette.add_command(
            "ambient_background",
            "Preferences: Toggle Ambient Aurora Background",
            self._toggle_ambient_background,
            "theme",
        )
        for _depth_key, _depth_label in (
            ("subtle", "Subtle"),
            ("balanced", "Balanced"),
            ("cinematic", "Cinematic"),
        ):
            palette.add_command(
                f"depth_{_depth_key}",
                f"Preferences: Depth Level — {_depth_label}",
                lambda _k=_depth_key: self._set_depth_level(_k),
                "theme",
            )
        palette.add_command(
            "depth_cycle",
            "Preferences: Cycle 3D Depth Level",
            self._cycle_depth_level,
            "theme",
        )
        from aura.ui.theme.palettes import ACCENT_PRESETS

        for _accent_key, (_accent_hex, _accent_label) in ACCENT_PRESETS.items():
            palette.add_command(
                f"accent_{_accent_key}",
                f"Preferences: Accent Color — {_accent_label}",
                lambda _h=_accent_hex: self._set_accent_color(_h),
                "theme",
            )
        for _preset_key, _preset_label in self._LAYOUT_PRESETS:
            palette.add_command(
                f"layout_{_preset_key}",
                f"View: Layout \u2014 {_preset_label}",
                lambda _k=_preset_key: self._apply_layout_preset(_k),
                "panel",
            )
        palette.add_command(
            "toggle_glass",
            "View: Toggle Glass Effects",
            lambda: self._set_glass_effects(not bool(getattr(self.state.config_service.config, "glass_effects", True))),
            "theme",
        )
        palette.add_command(
            "sidebar_left",
            "View: Move Side Bar to Left",
            lambda: self._set_sidebar_position("left"),
            "panel",
        )
        palette.add_command(
            "sidebar_right",
            "View: Move Side Bar to Right",
            lambda: self._set_sidebar_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_bottom",
            "View: Move Panel to Bottom",
            lambda: self._set_panel_position("bottom"),
            "panel",
        )
        palette.add_command(
            "panel_right",
            "View: Move Panel to Right",
            lambda: self._set_panel_position("right"),
            "panel",
        )
        palette.add_command(
            "panel_top",
            "View: Move Panel to Top",
            lambda: self._set_panel_position("top"),
            "panel",
        )
        palette.add_command(
            "activity_left",
            "View: Move Activity Bar to Left",
            lambda: self._set_activity_bar_position("left"),
            "panel",
        )
        palette.add_command(
            "activity_right",
            "View: Move Activity Bar to Right",
            lambda: self._set_activity_bar_position("right"),
            "panel",
        )
        palette.add_command(
            "activity_hidden",
            "View: Hide Activity Bar",
            lambda: self._set_activity_bar_position("hidden"),
            "panel",
        )
        palette.add_command(
            "toggle_status_bar",
            "View: Toggle Status Bar",
            lambda: self._apply_status_bar_visibility(
                not bool(getattr(self.state.config_service.config.sidebar, "status_bar_visible", True)),
                announce=True,
            ),
            "panel",
        )
        palette.add_command(
            "density_comfortable",
            "View: UI Density \u2014 Comfortable",
            lambda: self._set_ui_density("comfortable"),
            "panel",
        )
        palette.add_command(
            "density_compact",
            "View: UI Density \u2014 Compact",
            lambda: self._set_ui_density("compact"),
            "panel",
        )
        palette.add_command("fullscreen", "View: Toggle Full Screen", self._toggle_fullscreen, "expand")
        palette.add_command("toggle_minimap", "View: Toggle Minimap", self._toggle_minimap, "panel")
        palette.add_command(
            "toggle_diff_rail",
            "View: Toggle Diff Change Rail",
            self._toggle_diff_overview_rail,
            "panel",
        )
        palette.add_command("toggle_line_numbers", "View: Toggle Line Numbers", self._toggle_line_numbers, "panel")
        palette.add_command("toggle_breadcrumbs", "View: Toggle Breadcrumbs", self._breadcrumbs_action.trigger, "code")
        palette.add_command("toggle_word_wrap", "View: Toggle Word Wrap", self._toggle_word_wrap, "file")
        palette.add_command("toggle_sticky_scroll", "View: Toggle Sticky Scroll", self._toggle_sticky_scroll, "panel")
        palette.add_command("quick_fix", "Edit: Quick Fix", self._show_quick_fix, "code")
        palette.add_command(
            "transform_uppercase",
            "Selection: Transform to Uppercase",
            lambda: self._run_editor_op("transform_uppercase"),
            "code",
        )
        palette.add_command(
            "transform_lowercase",
            "Selection: Transform to Lowercase",
            lambda: self._run_editor_op("transform_lowercase"),
            "code",
        )
        palette.add_command(
            "transform_titlecase",
            "Selection: Transform to Title Case",
            lambda: self._run_editor_op("transform_titlecase"),
            "code",
        )
        palette.add_command(
            "transform_snake",
            "Selection: Transform to Snake Case",
            lambda: self._run_editor_op("transform_snake_case"),
            "code",
        )
        palette.add_command(
            "transform_kebab",
            "Selection: Transform to Kebab Case",
            lambda: self._run_editor_op("transform_kebab_case"),
            "code",
        )
        palette.add_command(
            "transform_camel",
            "Selection: Transform to Camel Case",
            lambda: self._run_editor_op("transform_camel_case"),
            "code",
        )
        palette.add_command(
            "transform_pascal",
            "Selection: Transform to Pascal Case",
            lambda: self._run_editor_op("transform_pascal_case"),
            "code",
        )
        palette.add_command(
            "sort_lines", "Selection: Sort Lines Ascending", lambda: self._run_editor_op("sort_lines_ascending"), "code"
        )
        palette.add_command(
            "sort_lines_desc",
            "Selection: Sort Lines Descending",
            lambda: self._run_editor_op("sort_lines_descending"),
            "code",
        )
        palette.add_command(
            "render_whitespace", "View: Toggle Render Whitespace", self._toggle_render_whitespace, "code"
        )
        palette.add_command("rulers", "View: Toggle Column Rulers", self._toggle_rulers, "code")
        palette.add_command(
            "indent_guides",
            "View: Toggle Indent Guides",
            self._toggle_indent_guides,
            "code",
        )
        palette.add_command(
            "bracket_colorization",
            "View: Toggle Bracket Pair Colorization",
            self._toggle_bracket_colorization,
            "code",
        )
        palette.add_command(
            "fold_at_cursor", "View: Fold at Cursor", lambda: self._run_editor_op("fold_at_cursor"), "code"
        )
        palette.add_command(
            "unfold_at_cursor", "View: Unfold at Cursor", lambda: self._run_editor_op("unfold_at_cursor"), "code"
        )
        palette.add_command("fold_all", "View: Fold All", lambda: self._run_editor_op("fold_all"), "code")
        palette.add_command("unfold_all", "View: Unfold All", lambda: self._run_editor_op("unfold_all"), "code")
        palette.add_command(
            "format_document", "Format Document", lambda: self._run_editor_op("format_document"), "code"
        )
        palette.add_command(
            "format_selection", "Edit: Format Selection", lambda: self._run_editor_op("format_selection"), "code"
        )
        palette.add_command("rename_symbol", "Rename Symbol", lambda: self._run_editor_op("rename_symbol"), "code")
        palette.add_command(
            "rename_symbol_workspace",
            "Rename Symbol in Workspace",
            self.rename_symbol_in_workspace,
            "code",
        )
        palette.add_command(
            "toggle_auto_save",
            "File: Toggle Auto Save",
            lambda: self._set_auto_save(not bool(self.state.config_service.config.editor.auto_save)),
            "save",
        )
        palette.add_command(
            "convert_indent_spaces",
            "View: Convert Indentation to Spaces",
            lambda: self._convert_indentation(False),
            "code",
        )
        palette.add_command(
            "convert_indent_tabs",
            "View: Convert Indentation to Tabs",
            lambda: self._convert_indentation(True),
            "code",
        )
        palette.add_command("zoom_in", "View: Zoom In", lambda: self._zoom_editor(1), "search")
        palette.add_command("zoom_out", "View: Zoom Out", lambda: self._zoom_editor(-1), "search")
        palette.add_command("zoom_reset", "View: Reset Zoom", self._reset_zoom, "search")
        palette.add_command(
            "toggle_comment", "Edit: Toggle Line Comment", lambda: self._run_editor_op("toggle_line_comment"), "code"
        )
        palette.add_command(
            "toggle_block_comment",
            "Edit: Toggle Block Comment",
            lambda: self._run_editor_op("toggle_block_comment"),
            "code",
        )
        palette.add_command(
            "trim_trailing_whitespace",
            "Edit: Trim Trailing Whitespace",
            lambda: self._run_editor_op("trim_trailing_whitespace"),
            "code",
        )
        palette.add_command(
            "add_cursors_line_ends",
            "Selection: Add Cursors to Line Ends",
            lambda: self._run_editor_op("add_cursors_to_line_ends"),
            "code",
        )
        palette.add_command(
            "add_cursor_above",
            "Selection: Add Cursor Above",
            lambda: self._run_editor_op("add_cursor_above"),
            "code",
        )
        palette.add_command(
            "add_cursor_below",
            "Selection: Add Cursor Below",
            lambda: self._run_editor_op("add_cursor_below"),
            "code",
        )
        palette.add_command(
            "select_line",
            "Selection: Select Line",
            lambda: self._run_editor_op("select_line"),
            "code",
        )
        palette.add_command(
            "add_next_occurrence",
            "Selection: Add Next Occurrence",
            lambda: self._run_editor_op("add_next_occurrence"),
            "code",
        )
        palette.add_command(
            "select_all_occurrences",
            "Selection: Select All Occurrences",
            lambda: self._run_editor_op("select_all_occurrences"),
            "code",
        )
        palette.add_command("indent_line", "Edit: Indent Line", lambda: self._run_editor_op("indent_lines"), "code")
        palette.add_command("outdent_line", "Edit: Outdent Line", lambda: self._run_editor_op("outdent_lines"), "code")
        palette.add_command("copy_line_up", "Edit: Copy Line Up", lambda: self._run_editor_op("copy_line_up"), "copy")
        palette.add_command(
            "duplicate_line", "Edit: Copy Line Down", lambda: self._run_editor_op("duplicate_line"), "copy"
        )
        palette.add_command(
            "insert_line_above",
            "Edit: Insert Line Above",
            lambda: self._run_editor_op("insert_line_above"),
            "code",
        )
        palette.add_command(
            "insert_line_below",
            "Edit: Insert Line Below",
            lambda: self._run_editor_op("insert_line_below"),
            "code",
        )
        palette.add_command("join_lines", "Edit: Join Lines", lambda: self._run_editor_op("join_lines"), "code")
        palette.add_command(
            "expand_selection",
            "Selection: Expand Selection",
            lambda: self._run_editor_op("expand_selection"),
            "code",
        )
        palette.add_command(
            "shrink_selection",
            "Selection: Shrink Selection",
            lambda: self._run_editor_op("shrink_selection"),
            "code",
        )
        palette.add_command(
            "select_to_bracket",
            "Selection: Select to Bracket",
            lambda: self._run_editor_op("select_to_bracket"),
            "code",
        )
        palette.add_command(
            "duplicate_selection",
            "Edit: Duplicate Selection",
            lambda: self._run_editor_op("duplicate_selection"),
            "copy",
        )
        palette.add_command(
            "transpose_characters",
            "Edit: Transpose Characters",
            lambda: self._run_editor_op("transpose_characters"),
            "code",
        )
        palette.add_command(
            "delete_all_left",
            "Edit: Delete All Left",
            lambda: self._run_editor_op("delete_all_left"),
            "code",
        )
        palette.add_command(
            "delete_all_right",
            "Edit: Delete All Right",
            lambda: self._run_editor_op("delete_all_right"),
            "code",
        )
        palette.add_command(
            "move_line_up", "Edit: Move Line Up", lambda: self._run_editor_op("move_line", True), "arrow_up"
        )
        palette.add_command(
            "move_line_down", "Edit: Move Line Down", lambda: self._run_editor_op("move_line", False), "arrow_down"
        )
        palette.add_command("reopen_closed", "File: Reopen Closed Editor", self._reopen_closed_editor, "refresh")
        palette.add_command(
            "copy_active_path",
            "File: Copy Path of Active File",
            lambda: self._copy_active_path(False),
            "copy",
        )
        palette.add_command(
            "copy_active_relative_path",
            "File: Copy Relative Path of Active File",
            lambda: self._copy_active_path(True),
            "copy",
        )
        palette.add_command("notifications", "View: Show Notifications", self._show_notifications_menu, "info")
        palette.add_command("about", "Help: About KALI", self.show_about, "info")
        palette.add_command("refresh_outline", "View: Refresh Outline", self._refresh_outline, "refresh")
        palette.add_command(
            "agent_review_file", "Agent: Review Active File", lambda: self._trigger_editor_action("review"), "activity"
        )
        palette.add_command(
            "agent_explain_sel",
            "Agent: Explain Selection or File",
            lambda: self._trigger_editor_action("explain"),
            "activity",
        )
        palette.add_command(
            "agent_docs_file", "Agent: Generate Docstrings", lambda: self._trigger_editor_action("docs"), "activity"
        )
        palette.add_command("kilo_fork", "Kilo: Fork Active Session", self.chat_panel.fork_kilo_session, "chat")
        palette.add_command("kilo_close", "Kilo: Close Active Session", self.chat_panel.close_kilo_session, "chat")
        if root:
            palette.add_command("refresh_git", "Git: Refresh", self.git_panel.refresh, "refresh")
        self._attach_palette_shortcuts(palette)
        return palette
